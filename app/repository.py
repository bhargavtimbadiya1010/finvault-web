"""Repository layer providing atomic, user-isolated CRUD and exact ledger operations."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from dateutil.relativedelta import relativedelta

from app.auth import hash_password, validate_email, validate_password, verify_password
from app.config import DEFAULT_CATEGORIES
from app.database import Database
from app.money import safe_pct

VALID_TX_TYPES = {"income", "expense", "transfer"}
VALID_SORT_COLS = {
    "tx_date": "t.tx_date",
    "title": "LOWER(t.title)",
    "category": "LOWER(COALESCE(c.name, 'Transfer'))",
    "account": "LOWER(a.name)",
    "tx_type": "t.tx_type",
    "amount_paise": "t.amount_paise",
}


class RepositoryError(ValueError):
    """Domain validation error safe to show directly to the user."""


def _today_iso() -> str:
    return date.today().isoformat()


def _validate_iso_date(value: str, label: str = "Date") -> str:
    try:
        parsed = date.fromisoformat(str(value).strip())
        return parsed.isoformat()
    except Exception as exc:
        raise RepositoryError(f"Invalid {label}: expected YYYY-MM-DD.") from exc


def _validate_month_year(month_year: str) -> str:
    try:
        parts = str(month_year).strip().split("-")
        if len(parts) != 2:
            raise ValueError()
        y, m = int(parts[0]), int(parts[1])
        if not (1970 <= y <= 2100 and 1 <= m <= 12):
            raise ValueError()
        return f"{y:04d}-{m:02d}"
    except Exception as exc:
        raise RepositoryError(f"Invalid month format '{month_year}'. Expected YYYY-MM.") from exc


def advance_due_date(current_due: date, frequency: str, day_anchor: int) -> date:
    """Advance a recurring bill due date without permanent month-end drift."""
    anchor = max(1, min(31, int(day_anchor)))
    if frequency == "weekly":
        return current_due + timedelta(days=7)
    if frequency == "monthly":
        nxt = current_due + relativedelta(months=1)
        last_day = calendar.monthrange(nxt.year, nxt.month)[1]
        return date(nxt.year, nxt.month, min(anchor, last_day))
    if frequency == "quarterly":
        nxt = current_due + relativedelta(months=3)
        last_day = calendar.monthrange(nxt.year, nxt.month)[1]
        return date(nxt.year, nxt.month, min(anchor, last_day))
    if frequency == "yearly":
        nxt = current_due + relativedelta(years=1)
        last_day = calendar.monthrange(nxt.year, nxt.month)[1]
        return date(nxt.year, nxt.month, min(anchor, last_day))
    raise RepositoryError(f"Unsupported frequency: {frequency}")


def _apply_tx_delta(
    conn,
    user_id: int,
    tx_type: str,
    account_id: int,
    to_account_id: int | None,
    amount_paise: int,
    sign: int,
) -> None:
    """Apply (+1) or reverse (-1) exact integer-paise balance delta atomically."""
    amt = int(amount_paise) * sign
    if tx_type == "income":
        conn.execute(
            "UPDATE accounts SET balance_paise = balance_paise + ? WHERE id = ? AND user_id = ?",
            (amt, account_id, user_id),
        )
    elif tx_type == "expense":
        conn.execute(
            "UPDATE accounts SET balance_paise = balance_paise - ? WHERE id = ? AND user_id = ?",
            (amt, account_id, user_id),
        )
    elif tx_type == "transfer":
        if to_account_id is None:
            raise RepositoryError("Transfer requires a destination account.")
        conn.execute(
            "UPDATE accounts SET balance_paise = balance_paise - ? WHERE id = ? AND user_id = ?",
            (amt, account_id, user_id),
        )
        conn.execute(
            "UPDATE accounts SET balance_paise = balance_paise + ? WHERE id = ? AND user_id = ?",
            (amt, to_account_id, user_id),
        )
    else:
        raise RepositoryError(f"Invalid transaction type: {tx_type}")


class FinanceRepository:
    """All persistence and double-entry accounting logic for FinVault."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Users & Authentication
    # ------------------------------------------------------------------
    def _seed_default_categories(self, conn, user_id: int) -> None:
        conn.executemany(
            """
            INSERT OR IGNORE INTO categories (user_id, name, cat_type, icon, color, is_default)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            [(user_id, name, ctype, icon, color) for name, ctype, icon, color in DEFAULT_CATEGORIES],
        )

    def register_user(
        self,
        full_name: str,
        email: str,
        password: str,
        *,
        monthly_income_target_paise: int = 0,
        seed_default_accounts: bool = True,
        is_demo: bool = False,
    ) -> dict[str, Any]:
        name = full_name.strip()
        if len(name) < 2:
            raise RepositoryError("Full name must be at least 2 characters.")
        ok, clean_email = validate_email(email)
        if not ok:
            raise RepositoryError(clean_email)
        ok_pw, pw_msg = validate_password(password)
        if not ok_pw:
            raise RepositoryError(pw_msg)

        pw_hash, pw_salt = hash_password(password)
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (
                        full_name, email, password_hash, password_salt,
                        monthly_income_target_paise, is_demo
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        clean_email,
                        pw_hash,
                        pw_salt,
                        max(0, int(monthly_income_target_paise)),
                        1 if is_demo else 0,
                    ),
                )
                user_id = int(cur.lastrowid)
                self._seed_default_categories(conn, user_id)
                if seed_default_accounts:
                    conn.executemany(
                        """
                        INSERT INTO accounts (
                            user_id, name, account_type, institution,
                            opening_balance_paise, balance_paise, color
                        ) VALUES (?, ?, ?, ?, 0, 0, ?)
                        """,
                        [
                            (user_id, "Primary Bank", "bank", "Bank", "#6366F1"),
                            (user_id, "UPI Wallet", "upi", "UPI", "#06B6D4"),
                            (user_id, "Cash Wallet", "cash", "Cash", "#10B981"),
                        ],
                    )
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError("An account with this email already exists.") from exc
            raise
        return self.get_user(user_id)

    def authenticate_user(self, email: str, password: str) -> dict[str, Any]:
        clean_email = email.strip().lower()
        if not clean_email or not password:
            raise RepositoryError("Please enter both email and password.")
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
        if not row or not verify_password(password, row["password_hash"], row["password_salt"]):
            raise RepositoryError("Invalid email or password.")
        return self._public_user(dict(row))

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
        return self._public_user(dict(row)) if row else None

    def get_user(self, user_id: int) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise RepositoryError("User not found.")
        return self._public_user(dict(row))

    @staticmethod
    def _public_user(row: dict[str, Any]) -> dict[str, Any]:
        row.pop("password_hash", None)
        row.pop("password_salt", None)
        return row

    def update_user_profile(
        self,
        user_id: int,
        full_name: str,
        email: str,
        monthly_income_target_paise: int = 0,
    ) -> dict[str, Any]:
        name = full_name.strip()
        if len(name) < 2:
            raise RepositoryError("Full name must be at least 2 characters.")
        ok, clean_email = validate_email(email)
        if not ok:
            raise RepositoryError(clean_email)
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE users
                    SET full_name = ?, email = ?, monthly_income_target_paise = ?,
                        updated_at = datetime('now', 'localtime')
                    WHERE id = ?
                    """,
                    (name, clean_email, max(0, int(monthly_income_target_paise)), user_id),
                )
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError("Another account already uses this email.") from exc
            raise
        return self.get_user(user_id)

    def update_user_theme(self, user_id: int, theme: str) -> None:
        if theme not in ("dark", "light"):
            raise RepositoryError("Theme must be 'dark' or 'light'.")
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET theme = ?, updated_at = datetime('now', 'localtime') WHERE id = ?",
                (theme, user_id),
            )

    def change_password(self, user_id: int, current_password: str, new_password: str) -> None:
        ok_pw, msg = validate_password(new_password)
        if not ok_pw:
            raise RepositoryError(msg)
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT password_hash, password_salt FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        if not row or not verify_password(current_password, row["password_hash"], row["password_salt"]):
            raise RepositoryError("Current password is incorrect.")
        new_hash, new_salt = hash_password(new_password)
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE users SET password_hash = ?, password_salt = ?,
                    updated_at = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (new_hash, new_salt, user_id),
            )

    def delete_user(self, user_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def reset_user_data(self, user_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM alerts WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM bill_payments WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM recurring_bills WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM goal_contributions WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM goals WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM budgets WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM transactions WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM accounts WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM categories WHERE user_id = ?", (user_id,))
            self._seed_default_categories(conn, user_id)
            conn.executemany(
                """
                INSERT INTO accounts (
                    user_id, name, account_type, institution,
                    opening_balance_paise, balance_paise, color
                ) VALUES (?, ?, ?, ?, 0, 0, ?)
                """,
                [
                    (user_id, "Primary Bank", "bank", "Bank", "#6366F1"),
                    (user_id, "UPI Wallet", "upi", "UPI", "#06B6D4"),
                    (user_id, "Cash Wallet", "cash", "Cash", "#10B981"),
                ],
            )

    # ------------------------------------------------------------------
    # Accounts & Ledger Integrity
    # ------------------------------------------------------------------
    def list_accounts(self, user_id: int, *, include_archived: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM accounts WHERE user_id = ?"
        params: list[Any] = [user_id]
        if not include_archived:
            query += " AND is_active = 1"
        query += " ORDER BY is_active DESC, CASE account_type WHEN 'bank' THEN 1 WHEN 'savings' THEN 2 WHEN 'upi' THEN 3 WHEN 'cash' THEN 4 WHEN 'investment' THEN 5 ELSE 6 END, name"
        with self.db.read() as conn:
            rows = conn.execute(query, params).fetchall()
            result = [dict(r) for r in rows]
            # Attach tx counts for UX
            counts = conn.execute(
                """
                SELECT account_id, COUNT(*) AS cnt FROM (
                    SELECT account_id FROM transactions WHERE user_id = ?
                    UNION ALL
                    SELECT to_account_id AS account_id FROM transactions
                    WHERE user_id = ? AND to_account_id IS NOT NULL
                ) AS acc_refs GROUP BY account_id
                """,
                (user_id, user_id),
            ).fetchall()
            count_map = {r["account_id"]: r["cnt"] for r in counts}
        for acc in result:
            acc["tx_count"] = int(count_map.get(acc["id"], 0))
        return result

    def get_account(self, user_id: int, account_id: int) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ? AND user_id = ?",
                (account_id, user_id),
            ).fetchone()
        if not row:
            raise RepositoryError("Account not found.")
        return dict(row)

    def create_account(
        self,
        user_id: int,
        name: str,
        account_type: str,
        *,
        institution: str = "",
        last4: str = "",
        opening_balance_paise: int = 0,
        credit_limit_paise: int = 0,
        color: str = "#6366F1",
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise RepositoryError("Account name is required.")
        if account_type not in {"bank", "upi", "cash", "credit_card", "investment", "savings"}:
            raise RepositoryError("Invalid account type.")
        clean_last4 = "".join(ch for ch in last4 if ch.isdigit())[-4:]
        ob = int(opening_balance_paise)
        cl = max(0, int(credit_limit_paise))
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO accounts (
                        user_id, name, account_type, institution, last4,
                        opening_balance_paise, balance_paise, credit_limit_paise, color
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, clean_name, account_type, institution.strip(), clean_last4, ob, ob, cl, color),
                )
                return int(cur.lastrowid)
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError(f"An account named '{clean_name}' already exists.") from exc
            raise

    def update_account(
        self,
        user_id: int,
        account_id: int,
        name: str,
        account_type: str,
        *,
        institution: str = "",
        last4: str = "",
        credit_limit_paise: int = 0,
        color: str = "#6366F1",
    ) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise RepositoryError("Account name is required.")
        clean_last4 = "".join(ch for ch in last4 if ch.isdigit())[-4:]
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    """
                    UPDATE accounts
                    SET name = ?, account_type = ?, institution = ?, last4 = ?,
                        credit_limit_paise = ?, color = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (clean_name, account_type, institution.strip(), clean_last4, max(0, int(credit_limit_paise)), color, account_id, user_id),
                )
                if cur.rowcount == 0:
                    raise RepositoryError("Account not found.")
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError(f"An account named '{clean_name}' already exists.") from exc
            raise

    def set_account_active(self, user_id: int, account_id: int, is_active: bool) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE accounts SET is_active = ? WHERE id = ? AND user_id = ?",
                (1 if is_active else 0, account_id, user_id),
            )

    def delete_account(self, user_id: int, account_id: int) -> None:
        with self.db.read() as conn:
            cnt = conn.execute(
                """
                SELECT COUNT(*) FROM transactions
                WHERE user_id = ? AND (account_id = ? OR to_account_id = ?)
                """,
                (user_id, account_id, account_id),
            ).fetchone()[0]
        if cnt > 0:
            raise RepositoryError(
                f"This account has {cnt} transaction(s). Archive it instead to keep your ledger accurate."
            )
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM accounts WHERE id = ? AND user_id = ?", (account_id, user_id))

    def reconcile_account_balance(
        self,
        user_id: int,
        account_id: int,
        target_balance_paise: int,
        note: str = "Balance reconciliation adjustment",
    ) -> int | None:
        """Adjust account balance to target by inserting a proper adjustment ledger entry."""
        acc = self.get_account(user_id, account_id)
        delta = int(target_balance_paise) - int(acc["balance_paise"])
        if delta == 0:
            return None
        tx_type = "income" if delta > 0 else "expense"
        cat_name = "Other Income" if delta > 0 else "Other Expense"
        cat = self._ensure_category(user_id, cat_name, tx_type)
        return self.create_transaction(
            user_id=user_id,
            account_id=account_id,
            tx_type=tx_type,
            amount_paise=abs(delta),
            title="Balance Adjustment",
            tx_date=_today_iso(),
            category_id=cat["id"],
            notes=note.strip() or "Balance reconciliation adjustment",
            tags="reconciliation",
        )

    def _compute_expected_balances(self, conn, user_id: int) -> dict[int, int]:
        accounts = conn.execute(
            "SELECT id, opening_balance_paise FROM accounts WHERE user_id = ?", (user_id,)
        ).fetchall()
        expected = {int(r["id"]): int(r["opening_balance_paise"]) for r in accounts}

        rows = conn.execute(
            """
            SELECT account_id, to_account_id, tx_type, amount_paise
            FROM transactions WHERE user_id = ?
            """,
            (user_id,),
        ).fetchall()
        for r in rows:
            amt = int(r["amount_paise"])
            aid = int(r["account_id"])
            if r["tx_type"] == "income":
                expected[aid] = expected.get(aid, 0) + amt
            elif r["tx_type"] == "expense":
                expected[aid] = expected.get(aid, 0) - amt
            elif r["tx_type"] == "transfer":
                expected[aid] = expected.get(aid, 0) - amt
                tid = int(r["to_account_id"])
                expected[tid] = expected.get(tid, 0) + amt
        return expected

    def audit_ledger_integrity(self, user_id: int) -> dict[str, Any]:
        """Mathematically verify every account's cached balance equals its full transaction ledger."""
        with self.db.read() as conn:
            expected = self._compute_expected_balances(conn, user_id)
            rows = conn.execute(
                "SELECT id, name, balance_paise, opening_balance_paise FROM accounts WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            tx_count = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
        mismatches = []
        for r in rows:
            aid = int(r["id"])
            stored = int(r["balance_paise"])
            exp = expected.get(aid, int(r["opening_balance_paise"]))
            if stored != exp:
                mismatches.append(
                    {
                        "account_id": aid,
                        "name": r["name"],
                        "stored_paise": stored,
                        "expected_paise": exp,
                        "diff_paise": stored - exp,
                    }
                )
        return {
            "ok": len(mismatches) == 0,
            "accounts_checked": len(rows),
            "transactions_checked": int(tx_count),
            "mismatches": mismatches,
        }

    def recompute_all_balances(self, user_id: int) -> int:
        with self.db.transaction() as conn:
            expected = self._compute_expected_balances(conn, user_id)
            for aid, bal in expected.items():
                conn.execute(
                    "UPDATE accounts SET balance_paise = ? WHERE id = ? AND user_id = ?",
                    (bal, aid, user_id),
                )
            return len(expected)

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------
    def _ensure_category(self, user_id: int, name: str, cat_type: str) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM categories WHERE user_id = ? AND LOWER(name) = LOWER(?) AND cat_type = ?",
                (user_id, name, cat_type),
            ).fetchone()
        if row:
            return dict(row)
        cid = self.create_category(user_id, name, cat_type, icon="tag", color="#64748B")
        with self.db.read() as conn:
            return dict(conn.execute("SELECT * FROM categories WHERE id = ?", (cid,)).fetchone())

    def list_categories(self, user_id: int, cat_type: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT c.*,
                (SELECT COUNT(*) FROM transactions t WHERE t.category_id = c.id AND t.user_id = c.user_id) AS tx_count
            FROM categories c
            WHERE c.user_id = ?
        """
        params: list[Any] = [user_id]
        if cat_type in ("income", "expense"):
            query += " AND c.cat_type = ?"
            params.append(cat_type)
        query += " ORDER BY c.cat_type, c.name"
        with self.db.read() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    def create_category(
        self, user_id: int, name: str, cat_type: str, icon: str = "tag", color: str = "#6366F1"
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise RepositoryError("Category name is required.")
        if cat_type not in ("income", "expense"):
            raise RepositoryError("Category type must be 'income' or 'expense'.")
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO categories (user_id, name, cat_type, icon, color, is_default)
                    VALUES (?, ?, ?, ?, ?, 0)
                    """,
                    (user_id, clean_name, cat_type, icon, color),
                )
                return int(cur.lastrowid)
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError(f"Category '{clean_name}' already exists for {cat_type}.") from exc
            raise

    def update_category(
        self, user_id: int, category_id: int, name: str, icon: str, color: str
    ) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise RepositoryError("Category name is required.")
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    "UPDATE categories SET name = ?, icon = ?, color = ? WHERE id = ? AND user_id = ?",
                    (clean_name, icon, color, category_id, user_id),
                )
                if cur.rowcount == 0:
                    raise RepositoryError("Category not found.")
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise RepositoryError(f"Category '{clean_name}' already exists.") from exc
            raise

    def delete_category(
        self, user_id: int, category_id: int, reassign_to_id: int | None = None
    ) -> None:
        with self.db.transaction() as conn:
            cat = conn.execute(
                "SELECT * FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)
            ).fetchone()
            if not cat:
                raise RepositoryError("Category not found.")
            if reassign_to_id is not None:
                if reassign_to_id == category_id:
                    raise RepositoryError("Cannot reassign to the same category.")
                target = conn.execute(
                    "SELECT * FROM categories WHERE id = ? AND user_id = ? AND cat_type = ?",
                    (reassign_to_id, user_id, cat["cat_type"]),
                ).fetchone()
                if not target:
                    raise RepositoryError("Replacement category must match the same type.")
                conn.execute(
                    "UPDATE transactions SET category_id = ? WHERE category_id = ? AND user_id = ?",
                    (reassign_to_id, category_id, user_id),
                )
                conn.execute(
                    "UPDATE recurring_bills SET category_id = ? WHERE category_id = ? AND user_id = ?",
                    (reassign_to_id, category_id, user_id),
                )
                # Merge duplicate month budgets cleanly by summing? Keep target if both exist.
                old_budgets = conn.execute(
                    "SELECT month_year FROM budgets WHERE category_id = ? AND user_id = ?",
                    (category_id, user_id),
                ).fetchall()
                for b in old_budgets:
                    exists = conn.execute(
                        "SELECT 1 FROM budgets WHERE category_id = ? AND user_id = ? AND month_year = ?",
                        (reassign_to_id, user_id, b["month_year"]),
                    ).fetchone()
                    if not exists:
                        conn.execute(
                            "UPDATE budgets SET category_id = ? WHERE category_id = ? AND user_id = ? AND month_year = ?",
                            (reassign_to_id, category_id, user_id, b["month_year"]),
                        )
            conn.execute("DELETE FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id))

    # ------------------------------------------------------------------
    # Transactions (Atomic Double-Entry Updates)
    # ------------------------------------------------------------------
    def _validate_tx_inputs(
        self,
        conn,
        user_id: int,
        account_id: int,
        tx_type: str,
        amount_paise: int,
        title: str,
        tx_date: str,
        category_id: int | None,
        to_account_id: int | None,
    ) -> tuple[str, str, int | None, int | None]:
        if tx_type not in VALID_TX_TYPES:
            raise RepositoryError(f"Invalid transaction type: {tx_type}")
        amt = int(amount_paise)
        if amt <= 0:
            raise RepositoryError("Transaction amount must be greater than zero.")
        clean_title = title.strip()
        if not clean_title:
            raise RepositoryError("Title / description is required.")
        clean_date = _validate_iso_date(tx_date, "transaction date")

        acc = conn.execute(
            "SELECT id FROM accounts WHERE id = ? AND user_id = ?", (account_id, user_id)
        ).fetchone()
        if not acc:
            raise RepositoryError("Selected source account does not exist.")

        clean_to: int | None = None
        clean_cat: int | None = None
        if tx_type == "transfer":
            if to_account_id is None:
                raise RepositoryError("Please select a destination account for the transfer.")
            if int(to_account_id) == int(account_id):
                raise RepositoryError("Source and destination accounts must be different.")
            dest = conn.execute(
                "SELECT id FROM accounts WHERE id = ? AND user_id = ?", (to_account_id, user_id)
            ).fetchone()
            if not dest:
                raise RepositoryError("Selected destination account does not exist.")
            clean_to = int(to_account_id)
            clean_cat = None
        else:
            if category_id is not None:
                cat = conn.execute(
                    "SELECT id, cat_type FROM categories WHERE id = ? AND user_id = ?",
                    (category_id, user_id),
                ).fetchone()
                if not cat:
                    raise RepositoryError("Selected category does not exist.")
                if cat["cat_type"] != tx_type:
                    raise RepositoryError(
                        f"Selected category belongs to '{cat['cat_type']}', not '{tx_type}'."
                    )
                clean_cat = int(category_id)
        return clean_title, clean_date, clean_cat, clean_to

    def create_transaction(
        self,
        user_id: int,
        account_id: int,
        tx_type: str,
        amount_paise: int,
        title: str,
        tx_date: str,
        *,
        category_id: int | None = None,
        to_account_id: int | None = None,
        notes: str = "",
        tags: str = "",
        import_hash: str | None = None,
        is_recurring: bool = False,
    ) -> int:
        with self.db.transaction() as conn:
            clean_title, clean_date, clean_cat, clean_to = self._validate_tx_inputs(
                conn, user_id, account_id, tx_type, amount_paise, title, tx_date, category_id, to_account_id
            )
            cur = conn.execute(
                """
                INSERT INTO transactions (
                    user_id, account_id, to_account_id, category_id, tx_type,
                    amount_paise, title, notes, tx_date, tags, import_hash, is_recurring
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    account_id,
                    clean_to,
                    clean_cat,
                    tx_type,
                    int(amount_paise),
                    clean_title,
                    notes.strip(),
                    clean_date,
                    tags.strip(),
                    import_hash,
                    1 if is_recurring else 0,
                ),
            )
            tx_id = int(cur.lastrowid)
            _apply_tx_delta(conn, user_id, tx_type, account_id, clean_to, int(amount_paise), +1)
            return tx_id

    def update_transaction(
        self,
        user_id: int,
        tx_id: int,
        account_id: int,
        tx_type: str,
        amount_paise: int,
        title: str,
        tx_date: str,
        *,
        category_id: int | None = None,
        to_account_id: int | None = None,
        notes: str = "",
        tags: str = "",
    ) -> None:
        with self.db.transaction() as conn:
            old = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id)
            ).fetchone()
            if not old:
                raise RepositoryError("Transaction not found.")
            clean_title, clean_date, clean_cat, clean_to = self._validate_tx_inputs(
                conn, user_id, account_id, tx_type, amount_paise, title, tx_date, category_id, to_account_id
            )
            # 1) Reverse previous balance impact
            _apply_tx_delta(
                conn,
                user_id,
                old["tx_type"],
                int(old["account_id"]),
                int(old["to_account_id"]) if old["to_account_id"] is not None else None,
                int(old["amount_paise"]),
                -1,
            )
            # 2) Update record
            conn.execute(
                """
                UPDATE transactions
                SET account_id = ?, to_account_id = ?, category_id = ?, tx_type = ?,
                    amount_paise = ?, title = ?, notes = ?, tx_date = ?, tags = ?,
                    updated_at = datetime('now', 'localtime')
                WHERE id = ? AND user_id = ?
                """,
                (
                    account_id,
                    clean_to,
                    clean_cat,
                    tx_type,
                    int(amount_paise),
                    clean_title,
                    notes.strip(),
                    clean_date,
                    tags.strip(),
                    tx_id,
                    user_id,
                ),
            )
            # 3) Apply new balance impact
            _apply_tx_delta(conn, user_id, tx_type, account_id, clean_to, int(amount_paise), +1)

    def delete_transaction(self, user_id: int, tx_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            old = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id)
            ).fetchone()
            if not old:
                raise RepositoryError("Transaction not found.")
            snapshot = dict(old)
            _apply_tx_delta(
                conn,
                user_id,
                old["tx_type"],
                int(old["account_id"]),
                int(old["to_account_id"]) if old["to_account_id"] is not None else None,
                int(old["amount_paise"]),
                -1,
            )
            conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id))
            return snapshot

    def get_transaction(self, user_id: int, tx_id: int) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(
                """
                SELECT t.*,
                    a.name AS account_name,
                    ta.name AS to_account_name,
                    c.name AS category_name,
                    c.color AS category_color,
                    c.icon AS category_icon
                FROM transactions t
                JOIN accounts a ON a.id = t.account_id
                LEFT JOIN accounts ta ON ta.id = t.to_account_id
                LEFT JOIN categories c ON c.id = t.category_id
                WHERE t.id = ? AND t.user_id = ?
                """,
                (tx_id, user_id),
            ).fetchone()
        if not row:
            raise RepositoryError("Transaction not found.")
        return dict(row)

    def query_transactions(
        self,
        user_id: int,
        *,
        search: str = "",
        tx_type: str | None = None,
        category_id: int | None = None,
        account_id: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        min_paise: int | None = None,
        max_paise: int | None = None,
        sort_by: str = "tx_date",
        sort_dir: str = "DESC",
        limit: int | None = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
        where = ["t.user_id = ?"]
        params: list[Any] = [user_id]

        if search.strip():
            like = f"%{search.strip()}%"
            where.append(
                "(t.title LIKE ? OR t.notes LIKE ? OR t.tags LIKE ? OR COALESCE(c.name, '') LIKE ? OR a.name LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        if tx_type in VALID_TX_TYPES:
            where.append("t.tx_type = ?")
            params.append(tx_type)
        if category_id is not None:
            where.append("t.category_id = ?")
            params.append(int(category_id))
        if account_id is not None:
            where.append("(t.account_id = ? OR t.to_account_id = ?)")
            params.extend([int(account_id), int(account_id)])
        if date_from:
            where.append("t.tx_date >= ?")
            params.append(date_from)
        if date_to:
            where.append("t.tx_date <= ?")
            params.append(date_to)
        if min_paise is not None:
            where.append("t.amount_paise >= ?")
            params.append(int(min_paise))
        if max_paise is not None:
            where.append("t.amount_paise <= ?")
            params.append(int(max_paise))

        where_sql = " AND ".join(where)
        order_col = VALID_SORT_COLS.get(sort_by, "t.tx_date")
        direction = "ASC" if sort_dir.upper() == "ASC" else "DESC"

        base_from = """
            FROM transactions t
            JOIN accounts a ON a.id = t.account_id
            LEFT JOIN accounts ta ON ta.id = t.to_account_id
            LEFT JOIN categories c ON c.id = t.category_id
        """

        with self.db.read() as conn:
            summary_row = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_count,
                    COALESCE(SUM(CASE WHEN t.tx_type = 'income' THEN t.amount_paise ELSE 0 END), 0) AS income_paise,
                    COALESCE(SUM(CASE WHEN t.tx_type = 'expense' THEN t.amount_paise ELSE 0 END), 0) AS expense_paise,
                    COALESCE(SUM(CASE WHEN t.tx_type = 'transfer' THEN t.amount_paise ELSE 0 END), 0) AS transfer_paise
                {base_from}
                WHERE {where_sql}
                """,
                params,
            ).fetchone()

            data_sql = f"""
                SELECT t.*,
                    a.name AS account_name,
                    a.color AS account_color,
                    ta.name AS to_account_name,
                    c.name AS category_name,
                    c.color AS category_color,
                    c.icon AS category_icon
                {base_from}
                WHERE {where_sql}
                ORDER BY {order_col} {direction}, t.id DESC
            """
            data_params = list(params)
            if limit is not None:
                data_sql += " LIMIT ? OFFSET ?"
                data_params.extend([int(limit), max(0, int(offset))])
            rows = [dict(r) for r in conn.execute(data_sql, data_params).fetchall()]

        inc = int(summary_row["income_paise"])
        exp = int(summary_row["expense_paise"])
        trf = int(summary_row["transfer_paise"])
        totals = {
            "income_paise": inc,
            "expense_paise": exp,
            "transfer_paise": trf,
            "net_paise": inc - exp,
        }
        return rows, int(summary_row["total_count"]), totals

    # ------------------------------------------------------------------
    # Budgets
    # ------------------------------------------------------------------
    def upsert_budget(
        self, user_id: int, category_id: int | None, month_year: str, limit_paise: int
    ) -> None:
        ym = _validate_month_year(month_year)
        lim = int(limit_paise)
        if lim <= 0:
            raise RepositoryError("Budget limit must be greater than zero.")
        with self.db.transaction() as conn:
            if category_id is not None:
                cat = conn.execute(
                    "SELECT id FROM categories WHERE id = ? AND user_id = ? AND cat_type = 'expense'",
                    (category_id, user_id),
                ).fetchone()
                if not cat:
                    raise RepositoryError("Budgets can only be set for valid expense categories.")
            if category_id is None:
                existing = conn.execute(
                    "SELECT id FROM budgets WHERE user_id = ? AND category_id IS NULL AND month_year = ?",
                    (user_id, ym),
                ).fetchone()
            else:
                existing = conn.execute(
                    "SELECT id FROM budgets WHERE user_id = ? AND category_id = ? AND month_year = ?",
                    (user_id, category_id, ym),
                ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE budgets SET limit_paise = ? WHERE id = ?",
                    (lim, existing["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO budgets (user_id, category_id, month_year, limit_paise) VALUES (?, ?, ?, ?)",
                    (user_id, category_id, ym, lim),
                )

    def delete_budget(self, user_id: int, budget_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM budgets WHERE id = ? AND user_id = ?", (budget_id, user_id))
            conn.execute(
                """
                DELETE FROM alerts
                WHERE user_id = ? AND (dedupe_key LIKE ? OR dedupe_key LIKE ?)
                """,
                (user_id, f"budget_80_{budget_id}_%", f"budget_100_{budget_id}_%"),
            )

    def copy_budgets_from_previous_month(self, user_id: int, target_month_year: str) -> int:
        ym = _validate_month_year(target_month_year)
        y, m = map(int, ym.split("-"))
        prev_dt = date(y, m, 1) - relativedelta(months=1)
        prev_ym = prev_dt.strftime("%Y-%m")
        copied = 0
        with self.db.transaction() as conn:
            prev_rows = conn.execute(
                "SELECT category_id, limit_paise FROM budgets WHERE user_id = ? AND month_year = ?",
                (user_id, prev_ym),
            ).fetchall()
            for r in prev_rows:
                if r["category_id"] is None:
                    exists = conn.execute(
                        "SELECT 1 FROM budgets WHERE user_id = ? AND category_id IS NULL AND month_year = ?",
                        (user_id, ym),
                    ).fetchone()
                else:
                    exists = conn.execute(
                        "SELECT 1 FROM budgets WHERE user_id = ? AND category_id = ? AND month_year = ?",
                        (user_id, r["category_id"], ym),
                    ).fetchone()
                if not exists:
                    conn.execute(
                        "INSERT INTO budgets (user_id, category_id, month_year, limit_paise) VALUES (?, ?, ?, ?)",
                        (user_id, r["category_id"], ym, int(r["limit_paise"])),
                    )
                    copied += 1
        return copied

    def get_budgets_with_spent(
        self, user_id: int, month_year: str, *, today: date | None = None
    ) -> list[dict[str, Any]]:
        ym = _validate_month_year(month_year)
        y, m = map(int, ym.split("-"))
        days_in_month = calendar.monthrange(y, m)[1]
        start_iso = f"{ym}-01"
        end_iso = f"{ym}-{days_in_month:02d}"
        ref_today = today or date.today()
        if (ref_today.year, ref_today.month) == (y, m):
            elapsed_days = ref_today.day
            remaining_days = max(0, days_in_month - ref_today.day + 1)
        elif ref_today > date(y, m, days_in_month):
            elapsed_days = days_in_month
            remaining_days = 0
        else:
            elapsed_days = 0
            remaining_days = days_in_month

        with self.db.read() as conn:
            budgets = conn.execute(
                """
                SELECT b.*, c.name AS category_name, c.color AS category_color, c.icon AS category_icon
                FROM budgets b
                LEFT JOIN categories c ON c.id = b.category_id
                WHERE b.user_id = ? AND b.month_year = ?
                ORDER BY CASE WHEN b.category_id IS NULL THEN 0 ELSE 1 END, c.name
                """,
                (user_id, ym),
            ).fetchall()
            spent_rows = conn.execute(
                """
                SELECT category_id, SUM(amount_paise) AS spent_paise
                FROM transactions
                WHERE user_id = ? AND tx_type = 'expense' AND tx_date BETWEEN ? AND ?
                GROUP BY category_id
                """,
                (user_id, start_iso, end_iso),
            ).fetchall()
            total_spent = sum(int(r["spent_paise"]) for r in spent_rows)
            spent_map = {r["category_id"]: int(r["spent_paise"]) for r in spent_rows}

        result = []
        for r in budgets:
            item = dict(r)
            lim = int(item["limit_paise"])
            spent = total_spent if item["category_id"] is None else spent_map.get(item["category_id"], 0)
            remaining = lim - spent
            pct = safe_pct(spent, lim)
            daily_safe = (max(0, remaining) // remaining_days) if remaining_days > 0 else 0
            projected = (
                int(round(spent * days_in_month / elapsed_days))
                if elapsed_days > 0
                else 0
            )
            if pct >= 100.0:
                status = "exceeded"
            elif pct >= 80.0:
                status = "warning"
            else:
                status = "on_track"
            item.update(
                {
                    "label": "Overall Monthly Budget" if item["category_id"] is None else (item["category_name"] or "Deleted Category"),
                    "spent_paise": spent,
                    "remaining_paise": remaining,
                    "pct": pct,
                    "status": status,
                    "daily_safe_paise": daily_safe,
                    "remaining_days": remaining_days,
                    "projected_paise": projected,
                }
            )
            result.append(item)
        return result

    # ------------------------------------------------------------------
    # Savings Goals
    # ------------------------------------------------------------------
    def list_goals(self, user_id: int, *, today: date | None = None) -> list[dict[str, Any]]:
        ref = today or date.today()
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM goals WHERE user_id = ? ORDER BY CASE status WHEN 'active' THEN 1 WHEN 'paused' THEN 2 ELSE 3 END, created_at DESC",
                (user_id,),
            ).fetchall()
        result = []
        for r in rows:
            g = dict(r)
            target = int(g["target_paise"])
            curr = int(g["current_paise"])
            rem = max(0, target - curr)
            pct = min(100.0, safe_pct(curr, target))
            days_left = None
            months_left = None
            req_monthly = 0
            if g["deadline"]:
                try:
                    dl = date.fromisoformat(g["deadline"])
                    days_left = (dl - ref).days
                    if rem > 0 and days_left > 0:
                        months_left = max(1.0, round(days_left / 30.4375, 1))
                        req_monthly = int(round(rem / max(1, (days_left + 29) // 30)))
                    elif rem > 0:
                        months_left = 0.0
                        req_monthly = rem
                except ValueError:
                    pass
            g.update(
                {
                    "remaining_paise": rem,
                    "pct": pct,
                    "days_left": days_left,
                    "months_left": months_left,
                    "required_monthly_paise": req_monthly,
                }
            )
            result.append(g)
        return result

    def create_goal(
        self,
        user_id: int,
        title: str,
        target_paise: int,
        *,
        current_paise: int = 0,
        deadline: str | None = None,
        description: str = "",
        color: str = "#10B981",
        icon: str = "shield",
        initial_account_id: int | None = None,
        initial_note: str = "Initial saved balance",
        initial_date: str | None = None,
    ) -> int:
        clean_title = title.strip()
        if not clean_title:
            raise RepositoryError("Goal title is required.")
        tgt = int(target_paise)
        cur = max(0, int(current_paise))
        if tgt <= 0:
            raise RepositoryError("Target amount must be greater than zero.")
        dl = _validate_iso_date(deadline, "deadline") if deadline else None
        init_dt = _validate_iso_date(initial_date or _today_iso(), "initial deposit date")
        status = "completed" if cur >= tgt else "active"
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO goals (
                    user_id, title, description, target_paise, current_paise,
                    deadline, color, icon, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, clean_title, description.strip(), tgt, cur, dl, color, icon, status),
            )
            goal_id = int(cursor.lastrowid)
            if cur > 0:
                conn.execute(
                    """
                    INSERT INTO goal_contributions (
                        user_id, goal_id, account_id, transaction_id,
                        entry_type, amount_paise, note, entry_date
                    ) VALUES (?, ?, ?, NULL, 'deposit', ?, ?, ?)
                    """,
                    (user_id, goal_id, initial_account_id, cur, initial_note.strip() or "Initial saved balance", init_dt),
                )
            return goal_id

    def update_goal(
        self,
        user_id: int,
        goal_id: int,
        title: str,
        target_paise: int,
        *,
        deadline: str | None = None,
        description: str = "",
        color: str = "#10B981",
        icon: str = "shield",
        status: str | None = None,
    ) -> None:
        clean_title = title.strip()
        if not clean_title:
            raise RepositoryError("Goal title is required.")
        tgt = int(target_paise)
        if tgt <= 0:
            raise RepositoryError("Target amount must be greater than zero.")
        dl = _validate_iso_date(deadline, "deadline") if deadline else None
        with self.db.transaction() as conn:
            old = conn.execute(
                "SELECT current_paise, status FROM goals WHERE id = ? AND user_id = ?",
                (goal_id, user_id),
            ).fetchone()
            if not old:
                raise RepositoryError("Goal not found.")
            new_status = status or old["status"]
            if int(old["current_paise"]) >= tgt:
                new_status = "completed"
            elif new_status == "completed":
                new_status = "active"
            conn.execute(
                """
                UPDATE goals
                SET title = ?, description = ?, target_paise = ?, deadline = ?,
                    color = ?, icon = ?, status = ?
                WHERE id = ? AND user_id = ?
                """,
                (clean_title, description.strip(), tgt, dl, color, icon, new_status, goal_id, user_id),
            )

    def delete_goal(self, user_id: int, goal_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id))

    def contribute_to_goal(
        self,
        user_id: int,
        goal_id: int,
        amount_paise: int,
        *,
        entry_date: str | None = None,
        account_id: int | None = None,
        record_as_expense: bool = False,
        note: str = "",
    ) -> dict[str, Any]:
        amt = int(amount_paise)
        if amt <= 0:
            raise RepositoryError("Contribution must be greater than zero.")
        d_iso = _validate_iso_date(entry_date or _today_iso(), "contribution date")
        tx_id: int | None = None
        if record_as_expense:
            if account_id is None:
                raise RepositoryError("Select an account to record the savings transaction.")
            cat = self._ensure_category(user_id, "SIP & Savings", "expense")
            with self.db.read() as conn:
                g_row = conn.execute(
                    "SELECT title FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
                ).fetchone()
            if not g_row:
                raise RepositoryError("Goal not found.")
            tx_id = self.create_transaction(
                user_id=user_id,
                account_id=account_id,
                tx_type="expense",
                amount_paise=amt,
                title=f"Goal: {g_row['title']}",
                tx_date=d_iso,
                category_id=cat["id"],
                notes=note.strip() or "Savings goal contribution",
                tags="goal",
            )
        with self.db.transaction() as conn:
            g = conn.execute(
                "SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
            ).fetchone()
            if not g:
                raise RepositoryError("Goal not found.")
            new_curr = int(g["current_paise"]) + amt
            new_status = "completed" if new_curr >= int(g["target_paise"]) else "active"
            conn.execute(
                "UPDATE goals SET current_paise = ?, status = ? WHERE id = ? AND user_id = ?",
                (new_curr, new_status, goal_id, user_id),
            )
            conn.execute(
                """
                INSERT INTO goal_contributions (
                    user_id, goal_id, account_id, transaction_id,
                    entry_type, amount_paise, note, entry_date
                ) VALUES (?, ?, ?, ?, 'deposit', ?, ?, ?)
                """,
                (user_id, goal_id, account_id, tx_id, amt, note.strip(), d_iso),
            )
            updated = dict(conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone())
            updated["just_completed"] = (g["status"] != "completed" and new_status == "completed")
            return updated

    def withdraw_from_goal(
        self,
        user_id: int,
        goal_id: int,
        amount_paise: int,
        *,
        entry_date: str | None = None,
        account_id: int | None = None,
        record_as_income: bool = False,
        note: str = "",
    ) -> dict[str, Any]:
        amt = int(amount_paise)
        if amt <= 0:
            raise RepositoryError("Withdrawal amount must be greater than zero.")
        d_iso = _validate_iso_date(entry_date or _today_iso(), "withdrawal date")
        with self.db.read() as conn:
            g_check = conn.execute(
                "SELECT * FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id)
            ).fetchone()
        if not g_check:
            raise RepositoryError("Goal not found.")
        if amt > int(g_check["current_paise"]):
            raise RepositoryError("Cannot withdraw more than the current saved amount.")
        tx_id: int | None = None
        if record_as_income:
            if account_id is None:
                raise RepositoryError("Select an account to deposit the withdrawal.")
            cat = self._ensure_category(user_id, "Other Income", "income")
            tx_id = self.create_transaction(
                user_id=user_id,
                account_id=account_id,
                tx_type="income",
                amount_paise=amt,
                title=f"Goal Withdrawal: {g_check['title']}",
                tx_date=d_iso,
                category_id=cat["id"],
                notes=note.strip() or "Savings goal withdrawal",
                tags="goal",
            )
        with self.db.transaction() as conn:
            new_curr = int(g_check["current_paise"]) - amt
            new_status = "completed" if new_curr >= int(g_check["target_paise"]) else "active"
            conn.execute(
                "UPDATE goals SET current_paise = ?, status = ? WHERE id = ? AND user_id = ?",
                (new_curr, new_status, goal_id, user_id),
            )
            conn.execute(
                """
                INSERT INTO goal_contributions (
                    user_id, goal_id, account_id, transaction_id,
                    entry_type, amount_paise, note, entry_date
                ) VALUES (?, ?, ?, ?, 'withdraw', ?, ?, ?)
                """,
                (user_id, goal_id, account_id, tx_id, amt, note.strip(), d_iso),
            )
            return dict(conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone())

    def list_goal_contributions(self, user_id: int, goal_id: int) -> list[dict[str, Any]]:
        with self.db.read() as conn:
            rows = conn.execute(
                """
                SELECT gc.*, a.name AS account_name
                FROM goal_contributions gc
                LEFT JOIN accounts a ON a.id = gc.account_id
                WHERE gc.user_id = ? AND gc.goal_id = ?
                ORDER BY gc.entry_date DESC, gc.id DESC
                """,
                (user_id, goal_id),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Recurring Bills & Subscriptions
    # ------------------------------------------------------------------
    def list_bills(
        self, user_id: int, *, include_inactive: bool = True, today: date | None = None
    ) -> list[dict[str, Any]]:
        ref = today or date.today()
        query = """
            SELECT b.*, c.name AS category_name, c.color AS category_color, a.name AS account_name
            FROM recurring_bills b
            LEFT JOIN categories c ON c.id = b.category_id
            LEFT JOIN accounts a ON a.id = b.account_id
            WHERE b.user_id = ?
        """
        if not include_inactive:
            query += " AND b.is_active = 1"
        query += " ORDER BY b.is_active DESC, b.next_due_date ASC"
        with self.db.read() as conn:
            rows = [dict(r) for r in conn.execute(query, (user_id,)).fetchall()]
        for b in rows:
            due = date.fromisoformat(b["next_due_date"])
            days_left = (due - ref).days
            b["days_until_due"] = days_left
            if not b["is_active"]:
                b["status"] = "paused"
            elif days_left < 0:
                b["status"] = "overdue"
            elif days_left <= int(b["auto_remind_days"]):
                b["status"] = "due_soon"
            else:
                b["status"] = "upcoming"
            # Monthly equivalent for accurate commitment analytics
            amt = int(b["amount_paise"])
            freq = b["frequency"]
            if freq == "weekly":
                b["monthly_equiv_paise"] = int(round(amt * 52 / 12))
            elif freq == "monthly":
                b["monthly_equiv_paise"] = amt
            elif freq == "quarterly":
                b["monthly_equiv_paise"] = int(round(amt / 3))
            else:
                b["monthly_equiv_paise"] = int(round(amt / 12))
        return rows

    def create_bill(
        self,
        user_id: int,
        title: str,
        amount_paise: int,
        frequency: str,
        next_due_date: str,
        *,
        category_id: int | None = None,
        account_id: int | None = None,
        auto_remind_days: int = 5,
        notes: str = "",
    ) -> int:
        clean_title = title.strip()
        if not clean_title:
            raise RepositoryError("Bill title is required.")
        if frequency not in ("weekly", "monthly", "quarterly", "yearly"):
            raise RepositoryError("Invalid billing frequency.")
        amt = int(amount_paise)
        if amt <= 0:
            raise RepositoryError("Bill amount must be greater than zero.")
        due_iso = _validate_iso_date(next_due_date, "due date")
        due_dt = date.fromisoformat(due_iso)
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO recurring_bills (
                    user_id, title, amount_paise, category_id, account_id,
                    frequency, day_anchor, next_due_date, auto_remind_days, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    clean_title,
                    amt,
                    category_id,
                    account_id,
                    frequency,
                    due_dt.day,
                    due_iso,
                    max(0, min(30, int(auto_remind_days))),
                    notes.strip(),
                ),
            )
            return int(cur.lastrowid)

    def update_bill(
        self,
        user_id: int,
        bill_id: int,
        title: str,
        amount_paise: int,
        frequency: str,
        next_due_date: str,
        *,
        category_id: int | None = None,
        account_id: int | None = None,
        auto_remind_days: int = 5,
        notes: str = "",
        is_active: bool = True,
    ) -> None:
        clean_title = title.strip()
        if not clean_title:
            raise RepositoryError("Bill title is required.")
        amt = int(amount_paise)
        if amt <= 0:
            raise RepositoryError("Bill amount must be greater than zero.")
        due_iso = _validate_iso_date(next_due_date, "due date")
        due_dt = date.fromisoformat(due_iso)
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE recurring_bills
                SET title = ?, amount_paise = ?, category_id = ?, account_id = ?,
                    frequency = ?, day_anchor = ?, next_due_date = ?,
                    auto_remind_days = ?, notes = ?, is_active = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    clean_title,
                    amt,
                    category_id,
                    account_id,
                    frequency,
                    due_dt.day,
                    due_iso,
                    max(0, min(30, int(auto_remind_days))),
                    notes.strip(),
                    1 if is_active else 0,
                    bill_id,
                    user_id,
                ),
            )
            if cur.rowcount == 0:
                raise RepositoryError("Recurring bill not found.")

    def delete_bill(self, user_id: int, bill_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM recurring_bills WHERE id = ? AND user_id = ?", (bill_id, user_id))
            conn.execute(
                """
                DELETE FROM alerts
                WHERE user_id = ? AND (dedupe_key LIKE ? OR dedupe_key LIKE ?)
                """,
                (user_id, f"bill_overdue_{bill_id}_%", f"bill_soon_{bill_id}_%"),
            )

    def mark_bill_paid(
        self,
        user_id: int,
        bill_id: int,
        *,
        paid_date: str | None = None,
        account_id: int | None = None,
        amount_paise: int | None = None,
    ) -> tuple[int, str]:
        """Atomically record bill payment transaction and advance next_due_date."""
        p_iso = _validate_iso_date(paid_date or _today_iso(), "paid date")
        with self.db.transaction() as conn:
            b = conn.execute(
                "SELECT * FROM recurring_bills WHERE id = ? AND user_id = ?", (bill_id, user_id)
            ).fetchone()
            if not b:
                raise RepositoryError("Recurring bill not found.")
            pay_acc_id = account_id if account_id is not None else b["account_id"]
            if pay_acc_id is None:
                fallback = conn.execute(
                    "SELECT id FROM accounts WHERE user_id = ? AND is_active = 1 LIMIT 1",
                    (user_id,),
                ).fetchone()
                if not fallback:
                    raise RepositoryError("No active account available to pay this bill.")
                pay_acc_id = int(fallback["id"])
            pay_amt = int(amount_paise) if amount_paise is not None else int(b["amount_paise"])
            if pay_amt <= 0:
                raise RepositoryError("Payment amount must be greater than zero.")

            # Insert expense transaction & update account balance atomically
            cur = conn.execute(
                """
                INSERT INTO transactions (
                    user_id, account_id, to_account_id, category_id, tx_type,
                    amount_paise, title, notes, tx_date, tags, is_recurring
                ) VALUES (?, ?, NULL, ?, 'expense', ?, ?, ?, ?, 'bill,recurring', 1)
                """,
                (
                    user_id,
                    pay_acc_id,
                    b["category_id"],
                    pay_amt,
                    b["title"],
                    f"Paid recurring {b['frequency']} bill ({b['next_due_date']})",
                    p_iso,
                ),
            )
            tx_id = int(cur.lastrowid)
            _apply_tx_delta(conn, user_id, "expense", int(pay_acc_id), None, pay_amt, +1)

            conn.execute(
                """
                INSERT INTO bill_payments (user_id, bill_id, transaction_id, amount_paise, paid_date)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, bill_id, tx_id, pay_amt, p_iso),
            )
            curr_due = date.fromisoformat(b["next_due_date"])
            next_due = advance_due_date(curr_due, b["frequency"], int(b["day_anchor"]))
            conn.execute(
                """
                UPDATE recurring_bills SET last_paid_date = ?, next_due_date = ?
                WHERE id = ? AND user_id = ?
                """,
                (p_iso, next_due.isoformat(), bill_id, user_id),
            )
            return tx_id, next_due.isoformat()

    def list_bill_payments(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        with self.db.read() as conn:
            rows = conn.execute(
                """
                SELECT bp.*, rb.title AS bill_title, rb.frequency
                FROM bill_payments bp
                JOIN recurring_bills rb ON rb.id = bp.bill_id
                WHERE bp.user_id = ?
                ORDER BY bp.paid_date DESC, bp.id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Alerts / Notifications
    # ------------------------------------------------------------------
    def refresh_alerts(
        self,
        user_id: int,
        *,
        month_year: str | None = None,
        today: date | None = None,
    ) -> None:
        ref = today or date.today()
        ym = month_year or ref.strftime("%Y-%m")
        budgets = self.get_budgets_with_spent(user_id, ym, today=ref)
        bills = self.list_bills(user_id, include_inactive=False, today=ref)

        from app.money import format_inr

        new_alerts: list[tuple[str, str, str, str]] = []
        for b in budgets:
            if b["status"] == "exceeded":
                over = b["spent_paise"] - b["limit_paise"]
                new_alerts.append(
                    (
                        "danger",
                        f"Budget Exceeded: {b['label']}",
                        f"Spent {format_inr(b['spent_paise'], show_paise=False)} of {format_inr(b['limit_paise'], show_paise=False)} ({b['pct']:.0f}%) — over by {format_inr(over, show_paise=False)}.",
                        f"budget_100_{b['id']}_{ym}",
                    )
                )
            elif b["status"] == "warning":
                new_alerts.append(
                    (
                        "warning",
                        f"Budget Alert: {b['label']}",
                        f"Reached {b['pct']:.0f}% of your {ym} budget ({format_inr(b['remaining_paise'], show_paise=False)} remaining).",
                        f"budget_80_{b['id']}_{ym}",
                    )
                )

        for bill in bills:
            if bill["status"] == "overdue":
                new_alerts.append(
                    (
                        "danger",
                        f"Overdue Bill: {bill['title']}",
                        f"{format_inr(bill['amount_paise'], show_paise=False)} was due on {bill['next_due_date']} ({abs(bill['days_until_due'])} day(s) overdue).",
                        f"bill_overdue_{bill['id']}_{bill['next_due_date']}",
                    )
                )
            elif bill["status"] == "due_soon":
                when = "today" if bill["days_until_due"] == 0 else f"in {bill['days_until_due']} day(s)"
                new_alerts.append(
                    (
                        "warning",
                        f"Upcoming Bill: {bill['title']}",
                        f"{format_inr(bill['amount_paise'], show_paise=False)} is due {when} ({bill['next_due_date']}).",
                        f"bill_soon_{bill['id']}_{bill['next_due_date']}",
                    )
                )

        # Prune stale alerts pointing to deleted budgets or bills
        with self.db.transaction() as conn:
            existing_budgets = {
                int(r[0]) for r in conn.execute("SELECT id FROM budgets WHERE user_id = ?", (user_id,)).fetchall()
            }
            existing_bills = {
                int(r[0]) for r in conn.execute("SELECT id FROM recurring_bills WHERE user_id = ?", (user_id,)).fetchall()
            }
            stale_ids = []
            for al in conn.execute("SELECT id, dedupe_key FROM alerts WHERE user_id = ?", (user_id,)).fetchall():
                dk = str(al["dedupe_key"])
                parts = dk.split("_")
                if dk.startswith("budget_") and len(parts) >= 3 and parts[2].isdigit():
                    if int(parts[2]) not in existing_budgets:
                        stale_ids.append(int(al["id"]))
                elif dk.startswith("bill_") and len(parts) >= 3 and parts[2].isdigit():
                    if int(parts[2]) not in existing_bills:
                        stale_ids.append(int(al["id"]))
            if stale_ids:
                conn.executemany("DELETE FROM alerts WHERE id = ? AND user_id = ?", [(aid, user_id) for aid in stale_ids])

            if new_alerts:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO alerts (user_id, level, title, message, dedupe_key)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [(user_id, lvl, title, msg, key) for lvl, title, msg, key in new_alerts],
                )

    def list_alerts(self, user_id: int, *, unread_only: bool = False, limit: int = 40) -> list[dict[str, Any]]:
        query = "SELECT * FROM alerts WHERE user_id = ?"
        if unread_only:
            query += " AND is_read = 0"
        query += " ORDER BY is_read ASC, created_at DESC, id DESC LIMIT ?"
        with self.db.read() as conn:
            return [dict(r) for r in conn.execute(query, (user_id, limit)).fetchall()]

    def unread_alert_count(self, user_id: int) -> int:
        with self.db.read() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM alerts WHERE user_id = ? AND is_read = 0",
                    (user_id,),
                ).fetchone()[0]
            )

    def mark_alert_read(self, user_id: int, alert_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE alerts SET is_read = 1 WHERE id = ? AND user_id = ?",
                (alert_id, user_id),
            )

    def mark_all_alerts_read(self, user_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("UPDATE alerts SET is_read = 1 WHERE user_id = ?", (user_id,))
