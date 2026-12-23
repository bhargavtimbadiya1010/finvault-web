"""Dual-backend database wrapper: SQLite 3 (local dev) + PostgreSQL (Render cloud).

If DATABASE_URL env var is set (e.g. Render Postgres / Supabase / Neon), uses
PostgreSQL via psycopg2 with transparent SQL placeholder & row compatibility.
Otherwise uses local SQLite 3 with WAL mode and strict foreign keys.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.config import DATABASE_URL, DB_PATH

SCHEMA_VERSION = 1

SQLITE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    theme TEXT NOT NULL DEFAULT 'dark' CHECK (theme IN ('dark', 'light')),
    monthly_income_target_paise INTEGER NOT NULL DEFAULT 0,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (
        account_type IN ('bank', 'upi', 'cash', 'credit_card', 'investment', 'savings')
    ),
    institution TEXT NOT NULL DEFAULT '',
    last4 TEXT NOT NULL DEFAULT '',
    opening_balance_paise INTEGER NOT NULL DEFAULT 0,
    balance_paise INTEGER NOT NULL DEFAULT 0,
    credit_limit_paise INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#6366F1',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, name)
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    cat_type TEXT NOT NULL CHECK (cat_type IN ('income', 'expense')),
    icon TEXT NOT NULL DEFAULT 'tag',
    color TEXT NOT NULL DEFAULT '#6366F1',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, name, cat_type)
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    to_account_id INTEGER,
    category_id INTEGER,
    tx_type TEXT NOT NULL CHECK (tx_type IN ('income', 'expense', 'transfer')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    tx_date TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    import_hash TEXT,
    is_recurring INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE RESTRICT,
    FOREIGN KEY (to_account_id) REFERENCES accounts(id) ON DELETE RESTRICT,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
    CHECK (
        (tx_type = 'transfer' AND to_account_id IS NOT NULL AND to_account_id != account_id)
        OR (tx_type != 'transfer' AND to_account_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, tx_date DESC);
CREATE INDEX IF NOT EXISTS idx_tx_user_type_date ON transactions(user_id, tx_type, tx_date DESC);
CREATE INDEX IF NOT EXISTS idx_tx_account ON transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_tx_to_account ON transactions(to_account_id);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tx_import_hash
    ON transactions(user_id, import_hash) WHERE import_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS budgets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category_id INTEGER,
    month_year TEXT NOT NULL,
    limit_paise INTEGER NOT NULL CHECK (limit_paise > 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_budget_unique
    ON budgets(user_id, COALESCE(category_id, 0), month_year);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    target_paise INTEGER NOT NULL CHECK (target_paise > 0),
    current_paise INTEGER NOT NULL DEFAULT 0 CHECK (current_paise >= 0),
    deadline TEXT,
    color TEXT NOT NULL DEFAULT '#10B981',
    icon TEXT NOT NULL DEFAULT 'shield',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'paused')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS goal_contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    goal_id INTEGER NOT NULL,
    account_id INTEGER,
    transaction_id INTEGER,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('deposit', 'withdraw')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    note TEXT NOT NULL DEFAULT '',
    entry_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL,
    FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS recurring_bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    category_id INTEGER,
    account_id INTEGER,
    frequency TEXT NOT NULL CHECK (frequency IN ('weekly', 'monthly', 'quarterly', 'yearly')),
    day_anchor INTEGER NOT NULL DEFAULT 1 CHECK (day_anchor BETWEEN 1 AND 31),
    next_due_date TEXT NOT NULL,
    last_paid_date TEXT,
    auto_remind_days INTEGER NOT NULL DEFAULT 5 CHECK (auto_remind_days BETWEEN 0 AND 30),
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS bill_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    bill_id INTEGER NOT NULL,
    transaction_id INTEGER,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    paid_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (bill_id) REFERENCES recurring_bills(id) ON DELETE CASCADE,
    FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    level TEXT NOT NULL CHECK (level IN ('info', 'warning', 'danger', 'success')),
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    dedupe_key TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    UNIQUE(user_id, dedupe_key)
);
"""

POSTGRES_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    theme TEXT NOT NULL DEFAULT 'dark' CHECK (theme IN ('dark', 'light')),
    monthly_income_target_paise BIGINT NOT NULL DEFAULT 0,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    updated_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users(LOWER(email));

CREATE TABLE IF NOT EXISTS accounts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (
        account_type IN ('bank', 'upi', 'cash', 'credit_card', 'investment', 'savings')
    ),
    institution TEXT NOT NULL DEFAULT '',
    last4 TEXT NOT NULL DEFAULT '',
    opening_balance_paise BIGINT NOT NULL DEFAULT 0,
    balance_paise BIGINT NOT NULL DEFAULT 0,
    credit_limit_paise BIGINT NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#6366F1',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    UNIQUE(user_id, name)
);

CREATE TABLE IF NOT EXISTS categories (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    cat_type TEXT NOT NULL CHECK (cat_type IN ('income', 'expense')),
    icon TEXT NOT NULL DEFAULT 'tag',
    color TEXT NOT NULL DEFAULT '#6366F1',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    UNIQUE(user_id, name, cat_type)
);

CREATE TABLE IF NOT EXISTS transactions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    account_id BIGINT NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    to_account_id BIGINT REFERENCES accounts(id) ON DELETE RESTRICT,
    category_id BIGINT REFERENCES categories(id) ON DELETE SET NULL,
    tx_type TEXT NOT NULL CHECK (tx_type IN ('income', 'expense', 'transfer')),
    amount_paise BIGINT NOT NULL CHECK (amount_paise > 0),
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    tx_date TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    import_hash TEXT,
    is_recurring INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    updated_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    CHECK (
        (tx_type = 'transfer' AND to_account_id IS NOT NULL AND to_account_id != account_id)
        OR (tx_type != 'transfer' AND to_account_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, tx_date DESC);
CREATE INDEX IF NOT EXISTS idx_tx_user_type_date ON transactions(user_id, tx_type, tx_date DESC);
CREATE INDEX IF NOT EXISTS idx_tx_account ON transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_tx_to_account ON transactions(to_account_id);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tx_import_hash
    ON transactions(user_id, import_hash) WHERE import_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS budgets (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id BIGINT REFERENCES categories(id) ON DELETE CASCADE,
    month_year TEXT NOT NULL,
    limit_paise BIGINT NOT NULL CHECK (limit_paise > 0),
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_budget_unique
    ON budgets(user_id, COALESCE(category_id, 0), month_year);

CREATE TABLE IF NOT EXISTS goals (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    target_paise BIGINT NOT NULL CHECK (target_paise > 0),
    current_paise BIGINT NOT NULL DEFAULT 0 CHECK (current_paise >= 0),
    deadline TEXT,
    color TEXT NOT NULL DEFAULT '#10B981',
    icon TEXT NOT NULL DEFAULT 'shield',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'paused')),
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE TABLE IF NOT EXISTS goal_contributions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    goal_id BIGINT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    account_id BIGINT REFERENCES accounts(id) ON DELETE SET NULL,
    transaction_id BIGINT REFERENCES transactions(id) ON DELETE SET NULL,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('deposit', 'withdraw')),
    amount_paise BIGINT NOT NULL CHECK (amount_paise > 0),
    note TEXT NOT NULL DEFAULT '',
    entry_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE TABLE IF NOT EXISTS recurring_bills (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    amount_paise BIGINT NOT NULL CHECK (amount_paise > 0),
    category_id BIGINT REFERENCES categories(id) ON DELETE SET NULL,
    account_id BIGINT REFERENCES accounts(id) ON DELETE SET NULL,
    frequency TEXT NOT NULL CHECK (frequency IN ('weekly', 'monthly', 'quarterly', 'yearly')),
    day_anchor INTEGER NOT NULL DEFAULT 1 CHECK (day_anchor BETWEEN 1 AND 31),
    next_due_date TEXT NOT NULL,
    last_paid_date TEXT,
    auto_remind_days INTEGER NOT NULL DEFAULT 5 CHECK (auto_remind_days BETWEEN 0 AND 30),
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE TABLE IF NOT EXISTS bill_payments (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bill_id BIGINT NOT NULL REFERENCES recurring_bills(id) ON DELETE CASCADE,
    transaction_id BIGINT REFERENCES transactions(id) ON DELETE SET NULL,
    amount_paise BIGINT NOT NULL CHECK (amount_paise > 0),
    paid_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')
);

CREATE TABLE IF NOT EXISTS alerts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    level TEXT NOT NULL CHECK (level IN ('info', 'warning', 'danger', 'success')),
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    dedupe_key TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS'),
    UNIQUE(user_id, dedupe_key)
);
"""


class _CompatRow(dict):
    """Dict row that also supports integer indexing (row[0]) like sqlite3.Row."""

    def __init__(self, names: list[str], values: tuple[Any, ...]) -> None:
        super().__init__(zip(names, values))
        self._values = values

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


_INSERT_ID_TABLES = {
    "users", "accounts", "categories", "transactions",
    "budgets", "goals", "goal_contributions", "recurring_bills",
    "bill_payments", "alerts",
}


def _translate_sql_for_pg(sql: str) -> tuple[str, bool]:
    """Translate repository SQLite-dialect SQL cleanly into PostgreSQL SQL."""
    s = sql.strip()
    s = s.replace("datetime('now', 'localtime')", "TO_CHAR(NOW(), 'YYYY-MM-DD HH24:MI:SS')")
    s = re.sub(r"\bIFNULL\(", "COALESCE(", s, flags=re.IGNORECASE)

    is_or_ignore = bool(re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", s, flags=re.IGNORECASE))
    if is_or_ignore:
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", s, flags=re.IGNORECASE)

    if re.search(r"INSERT\s+OR\s+REPLACE\s+INTO\s+schema_meta", s, flags=re.IGNORECASE):
        s = (
            "INSERT INTO schema_meta(key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
        )
        return s, False

    # Replace SQLite '?' placeholders and LIKE -> ILIKE only outside single-quoted string literals
    out: list[str] = []
    buf: list[str] = []
    in_single = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "'":
            if not in_single:
                seg = re.sub(r"\bLIKE\b", "ILIKE", "".join(buf))
                out.append(seg)
                buf.clear()
                in_single = True
            else:
                out.append("".join(buf))
                buf.clear()
                in_single = False
            out.append(ch)
        elif ch == "?" and not in_single:
            buf.append("%s")
        else:
            buf.append(ch)
        i += 1
    if buf:
        tail = "".join(buf)
        out.append(tail if in_single else re.sub(r"\bLIKE\b", "ILIKE", tail))
    s = "".join(out)

    wants_returning = False
    if is_or_ignore:
        s = s.rstrip(";") + " ON CONFLICT DO NOTHING"
    else:
        m = re.match(r"^INSERT\s+INTO\s+([a-z_]+)\b", s, flags=re.IGNORECASE)
        if m and m.group(1).lower() in _INSERT_ID_TABLES and "RETURNING" not in s.upper():
            s = s.rstrip(";") + " RETURNING id"
            wants_returning = True
    return s, wants_returning


class _PgCursor:
    def __init__(self, cur, lastrowid: int | None = None) -> None:
        self._cur = cur
        self.lastrowid = lastrowid
        self.rowcount = cur.rowcount

    def _wrap(self, row):
        if row is None:
            return None
        names = [d[0] for d in self._cur.description]
        return _CompatRow(names, tuple(row))

    def fetchone(self):
        return self._wrap(self._cur.fetchone())

    def fetchall(self):
        rows = self._cur.fetchall()
        if not rows:
            return []
        names = [d[0] for d in self._cur.description]
        return [_CompatRow(names, tuple(r)) for r in rows]


class _PgConnection:
    def __init__(self, raw_conn) -> None:
        self._conn = raw_conn
        self.in_transaction = False

    def execute(self, sql: str, params: tuple | list = ()) -> _PgCursor:
        up = sql.strip().upper()
        if up.startswith("BEGIN"):
            self.in_transaction = True
            return _PgCursor(self._conn.cursor())
        if up.startswith("COMMIT"):
            self._conn.commit()
            self.in_transaction = False
            return _PgCursor(self._conn.cursor())
        if up.startswith("ROLLBACK"):
            self._conn.rollback()
            self.in_transaction = False
            return _PgCursor(self._conn.cursor())

        pg_sql, wants_returning = _translate_sql_for_pg(sql)
        cur = self._conn.cursor()
        try:
            cur.execute(pg_sql, tuple(params) if params else None)
        except Exception as exc:
            # Normalize unique-constraint error message so repository.py matches cleanly
            if "UniqueViolation" in type(exc).__name__ or "duplicate key value violates unique constraint" in str(exc):
                raise ValueError(f"UNIQUE constraint failed: {exc}") from exc
            raise

        last_id = None
        if wants_returning:
            row = cur.fetchone()
            last_id = int(row[0]) if row else None
        return _PgCursor(cur, lastrowid=last_id)

    def executemany(self, sql: str, seq_of_params) -> None:
        pg_sql, _ = _translate_sql_for_pg(sql)
        # Strip RETURNING id for batch inserts
        pg_sql = re.sub(r"\s+RETURNING\s+id$", "", pg_sql, flags=re.IGNORECASE)
        cur = self._conn.cursor()
        cur.executemany(pg_sql, [tuple(p) for p in seq_of_params])

    def executescript(self, script: str) -> None:
        cur = self._conn.cursor()
        cur.execute(script)

    def close(self) -> None:
        self._conn.close()


class Database:
    """Thread-safe SQLite (local) or pooled PostgreSQL (Render cloud) database wrapper."""

    def __init__(self, db_path: Path | str | None = None, database_url: str | None = None) -> None:
        raw_url = (DATABASE_URL if database_url is None else database_url).strip()
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql://" + raw_url[len("postgres://") :]
        self.database_url = raw_url
        self.backend = "postgres" if bool(self.database_url) else "sqlite"
        self.db_path = Path(db_path) if db_path is not None else Path(DB_PATH)
        self._pg_pool = None
        if self.backend == "sqlite":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            from psycopg2.pool import ThreadedConnectionPool

            self._pg_pool = ThreadedConnectionPool(
                minconn=1,
                maxconn=10,
                dsn=self.database_url,
                keepalives=1,
                keepalives_idle=30,
                keepalives_interval=10,
                keepalives_count=3,
            )
        self.init_schema()

    def _borrow_pg(self):
        raw = self._pg_pool.getconn()
        if raw.closed:
            self._pg_pool.putconn(raw, close=True)
            raw = self._pg_pool.getconn()
        raw.autocommit = False
        return raw

    def _release_pg(self, raw, *, broken: bool = False) -> None:
        if raw is None or self._pg_pool is None:
            return
        try:
            if not raw.closed and not broken:
                raw.rollback()
        except Exception:
            broken = True
        try:
            self._pg_pool.putconn(raw, close=bool(broken or raw.closed))
        except Exception:
            pass

    def connect(self):
        if self.backend == "postgres":
            return _PgConnection(self._borrow_pg())

        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA busy_timeout = 15000;")
        return conn

    @contextmanager
    def read(self) -> Iterator[Any]:
        if self.backend == "postgres":
            raw = self._borrow_pg()
            broken = False
            try:
                yield _PgConnection(raw)
            except Exception as exc:
                if "OperationalError" in type(exc).__name__ or "InterfaceError" in type(exc).__name__ or raw.closed:
                    broken = True
                raise
            finally:
                self._release_pg(raw, broken=broken)
            return

        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        if self.backend == "postgres":
            raw = self._borrow_pg()
            conn = _PgConnection(raw)
            broken = False
            try:
                conn.execute("BEGIN IMMEDIATE;")
                yield conn
                conn.execute("COMMIT;")
            except Exception as exc:
                if "OperationalError" in type(exc).__name__ or "InterfaceError" in type(exc).__name__ or raw.closed:
                    broken = True
                elif not raw.closed:
                    raw.rollback()
                raise
            finally:
                self._release_pg(raw, broken=broken)
            return

        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        if self.backend == "postgres":
            raw = self._borrow_pg()
            conn = _PgConnection(raw)
            broken = False
            try:
                conn.executescript(POSTGRES_SCHEMA_SQL)
                conn.execute(
                    "INSERT OR REPLACE INTO schema_meta(key, value) VALUES (?, ?)",
                    ("schema_version", str(SCHEMA_VERSION)),
                )
                conn.execute("COMMIT;")
            except Exception:
                broken = True
                raise
            finally:
                self._release_pg(raw, broken=broken)
        else:
            conn = self.connect()
            try:
                conn.executescript(SQLITE_SCHEMA_SQL)
                conn.execute(
                    "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            finally:
                conn.close()

    def integrity_check(self) -> tuple[bool, str]:
        if self.backend == "postgres":
            with self.read() as conn:
                cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            return True, f"PostgreSQL connection healthy ({cnt} user profile(s) verified)."
        with self.read() as conn:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            status = row[0] if row else "unknown"
            fk_rows = conn.execute("PRAGMA foreign_key_check;").fetchall()
            if status != "ok":
                return False, f"SQLite integrity error: {status}"
            if fk_rows:
                return False, f"Found {len(fk_rows)} foreign key violations."
            return True, "Database integrity verified (SQLite OK, 0 FK errors)."

    def backup_to(self, target_path: Path | str) -> Path:
        if self.backend != "sqlite":
            raise RuntimeError("Direct .db file backup is available in local SQLite mode; use Excel/CSV export on PostgreSQL.")
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        src = self.connect()
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return target

    def restore_from(self, source_path: Path | str) -> None:
        if self.backend != "sqlite":
            raise RuntimeError("Direct .db file restore is available in local SQLite mode.")
        source = Path(source_path)
        if not source.exists():
            raise FileNotFoundError(f"Backup file not found: {source}")
        probe = sqlite3.connect(str(source))
        try:
            check = probe.execute("PRAGMA integrity_check;").fetchone()
            if not check or check[0] != "ok":
                raise ValueError("Selected file is not a valid or healthy SQLite database.")
            tables = {
                r[0]
                for r in probe.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if not {"users", "accounts", "categories", "transactions"}.issubset(tables):
                raise ValueError("Selected database is missing required FinVault tables.")
        finally:
            probe.close()
        src = sqlite3.connect(str(source))
        dst = self.connect()
        try:
            src.backup(dst)
            dst.executescript(SQLITE_SCHEMA_SQL)
        finally:
            dst.close()
            src.close()
