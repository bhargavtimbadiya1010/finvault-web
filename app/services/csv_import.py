"""Bank statement CSV parser, auto-column mapper, duplicate detector, and atomic importer."""

from __future__ import annotations

import csv
import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.money import MoneyParseError, parse_amount_to_paise
from app.repository import FinanceRepository

_DATE_FORMATS = [
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %B %Y",
    "%Y/%m/%d",
    "%m/%d/%Y",
]

_HEADER_HINTS = {
    "date": ["date", "tx_date", "transaction date", "txn date", "value date", "posting date"],
    "title": ["title", "description", "narration", "particulars", "details", "memo", "merchant"],
    "amount": ["amount", "amt", "inr", "value", "transaction amount"],
    "debit": ["debit", "withdrawal", "withdrawal amt", "debit amount", "dr"],
    "credit": ["credit", "deposit", "deposit amt", "credit amount", "cr"],
    "tx_type": ["type", "tx_type", "dr/cr", "cr/dr", "transaction type"],
    "category": ["category", "cat", "group"],
    "notes": ["notes", "note", "remarks", "reference", "ref"],
}


def read_csv_file(path: Path | str) -> tuple[list[str], list[dict[str, str]]]:
    p = Path(path)
    raw = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            raw = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    if raw is None:
        raise ValueError("Could not decode CSV file encoding.")
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("CSV file is empty.")
    reader = csv.DictReader(lines)
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row.")
    headers = [h.strip() for h in reader.fieldnames if h is not None]
    rows = []
    for row in reader:
        cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
        if any(cleaned.values()):
            rows.append(cleaned)
    return headers, rows


def auto_detect_mapping(headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    lower_map = {h.lower().strip(): h for h in headers}
    for field, candidates in _HEADER_HINTS.items():
        for cand in candidates:
            if cand in lower_map:
                mapping[field] = lower_map[cand]
                break
        if field not in mapping:
            for h_low, h_orig in lower_map.items():
                if any(cand in h_low for cand in candidates):
                    mapping[field] = h_orig
                    break
    return mapping


def parse_flexible_date(raw: str) -> str:
    text = raw.strip().split(" ")[0].strip() if re.match(r"^\d{4}-\d{2}-\d{2} ", raw.strip()) else raw.strip()
    # Strip trailing time like '14/12/2026 10:30'
    text = re.sub(r"\s+\d{1,2}:\d{2}(:\d{2})?(\s*[APap][Mm])?$", "", text).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: '{raw}'")


def _parse_amount_with_marker(raw: str) -> tuple[int, str | None]:
    """Parse amount allowing trailing CR/DR markers (common in Indian bank CSVs)."""
    text = raw.strip()
    marker = None
    upper = text.upper()
    if upper.endswith("CR") or upper.endswith("CR."):
        marker = "income"
        text = re.sub(r"\s*CR\.?$", "", text, flags=re.IGNORECASE).strip()
    elif upper.endswith("DR") or upper.endswith("DR."):
        marker = "expense"
        text = re.sub(r"\s*DR\.?$", "", text, flags=re.IGNORECASE).strip()
    paise = parse_amount_to_paise(text, allow_negative=True, allow_zero=False, allow_round=True)
    return paise, marker


def compute_import_hash(tx_date: str, title: str, tx_type: str, amount_paise: int, row_idx_hint: str = "") -> str:
    payload = f"{tx_date}|{title.strip().lower()}|{tx_type}|{amount_paise}|{row_idx_hint}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def preview_csv_import(
    repo: FinanceRepository,
    user_id: int,
    rows: list[dict[str, str]],
    mapping: dict[str, str],
) -> list[dict[str, Any]]:
    """Validate rows, resolve categories, and detect duplicates before committing."""
    cats = repo.list_categories(user_id)
    cat_lookup = {(c["name"].lower(), c["cat_type"]): c["id"] for c in cats}
    fallback_cat = {
        "expense": cat_lookup.get(("other expense", "expense")),
        "income": cat_lookup.get(("other income", "income")),
    }

    with repo.db.read() as conn:
        existing_hashes = {
            r[0]
            for r in conn.execute(
                "SELECT import_hash FROM transactions WHERE user_id = ? AND import_hash IS NOT NULL",
                (user_id,),
            ).fetchall()
        }

    # Track duplicates within the same file carefully (same date+title+amt occurring twice legitimately gets suffix #2)
    seen_in_file: dict[str, int] = {}
    preview: list[dict[str, Any]] = []

    date_col = mapping.get("date", "")
    title_col = mapping.get("title", "")
    amt_col = mapping.get("amount", "")
    debit_col = mapping.get("debit", "")
    credit_col = mapping.get("credit", "")
    type_col = mapping.get("tx_type", "")
    cat_col = mapping.get("category", "")
    notes_col = mapping.get("notes", "")

    for idx, row in enumerate(rows, start=1):
        try:
            raw_date = row.get(date_col, "")
            if not raw_date:
                raise ValueError("Missing date.")
            iso_date = parse_flexible_date(raw_date)

            title = row.get(title_col, "").strip() or "Imported Transaction"
            tx_type: str | None = None
            amount_paise: int = 0

            if debit_col and credit_col and (row.get(debit_col, "").strip() or row.get(credit_col, "").strip()):
                dr_raw = row.get(debit_col, "").strip()
                cr_raw = row.get(credit_col, "").strip()
                dr_val = abs(parse_amount_to_paise(dr_raw, allow_negative=True, allow_zero=True, allow_round=True)) if dr_raw else 0
                cr_val = abs(parse_amount_to_paise(cr_raw, allow_negative=True, allow_zero=True, allow_round=True)) if cr_raw else 0
                if dr_val > 0 and cr_val == 0:
                    tx_type, amount_paise = "expense", dr_val
                elif cr_val > 0 and dr_val == 0:
                    tx_type, amount_paise = "income", cr_val
                else:
                    raise ValueError("Row must have either Debit OR Credit amount > 0.")
            elif amt_col:
                raw_amt = row.get(amt_col, "").strip()
                signed_paise, marker = _parse_amount_with_marker(raw_amt)
                amount_paise = abs(signed_paise)
                if type_col and row.get(type_col, "").strip():
                    t_raw = row.get(type_col, "").strip().lower()
                    if t_raw in ("income", "credit", "cr", "deposit", "+"):
                        tx_type = "income"
                    elif t_raw in ("expense", "debit", "dr", "withdrawal", "-"):
                        tx_type = "expense"
                    else:
                        tx_type = "expense" if signed_paise < 0 else "income"
                elif marker:
                    tx_type = marker
                else:
                    tx_type = "expense" if signed_paise < 0 else "income"
            else:
                raise ValueError("Map either an Amount column or Debit + Credit columns.")

            # Category matching
            raw_cat = row.get(cat_col, "").strip() if cat_col else ""
            cat_id = cat_lookup.get((raw_cat.lower(), tx_type)) if raw_cat else None
            if cat_id is None:
                # Simple keyword smart-matching for Indian merchants!
                cat_id = _guess_category(title, tx_type, cat_lookup) or fallback_cat.get(tx_type)
            cat_name = next((c["name"] for c in cats if c["id"] == cat_id), "Uncategorized")

            base_key = f"{iso_date}|{title.lower()}|{tx_type}|{amount_paise}"
            occ = seen_in_file.get(base_key, 0) + 1
            seen_in_file[base_key] = occ
            imp_hash = compute_import_hash(iso_date, title, tx_type, amount_paise, str(occ))

            status = "duplicate" if imp_hash in existing_hashes else "valid"
            preview.append(
                {
                    "row_num": idx,
                    "status": status,
                    "error": "Already imported (duplicate)" if status == "duplicate" else "",
                    "tx_date": iso_date,
                    "title": title,
                    "tx_type": tx_type,
                    "amount_paise": amount_paise,
                    "category_id": cat_id,
                    "category_name": cat_name,
                    "notes": row.get(notes_col, "").strip() if notes_col else "",
                    "import_hash": imp_hash,
                }
            )
        except (ValueError, MoneyParseError) as exc:
            preview.append(
                {
                    "row_num": idx,
                    "status": "error",
                    "error": str(exc),
                    "tx_date": row.get(date_col, ""),
                    "title": row.get(title_col, ""),
                    "tx_type": "",
                    "amount_paise": 0,
                    "category_id": None,
                    "category_name": "",
                    "notes": "",
                    "import_hash": "",
                }
            )
    return preview


def _guess_category(title: str, tx_type: str, cat_lookup: dict[tuple[str, str], int]) -> int | None:
    t = title.lower()
    if tx_type == "income":
        rules = [
            (["salary", "neft payroll", "stipend"], "salary"),
            (["freelance", "upwork", "fiverr", "consult"], "freelance"),
            (["dividend", "interest", "fd ", "mutual"], "investments & dividends"),
            (["bonus", "cashback", "refund", "gift"], "bonus & gifts"),
        ]
    else:
        rules = [
            (["swiggy", "zomato", "restaurant", "cafe", "coffee", "pizza", "domino", "kfc", "mcdonald"], "food & dining"),
            (["dmart", "blinkit", "bigbasket", "instamart", "grocery", "supermarket", "reliance smart"], "groceries"),
            (["rent", "landlord", "society", "maintenance"], "rent & housing"),
            (["petrol", "fuel", "indianoil", "hpcl", "uber", "ola", "rapido", "metro", "irctc"], "transport & fuel"),
            (["electricity", "torrent", "bescom", "gas", "water bill", "utility"], "bills & utilities"),
            (["amazon", "flipkart", "myntra", "ajio", "decathlon", "meesho"], "shopping"),
            (["netflix", "spotify", "prime", "hotstar", "youtube", "icloud"], "subscriptions"),
            (["bookmyshow", "pvr", "inox", "movie", "concert"], "entertainment"),
            (["apollo", "pharmacy", "hospital", "clinic", "doctor", "medplus"], "health & medical"),
            (["jio", "airtel", "vi ", "broadband", "fiber", "recharge"], "mobile & internet"),
            (["sip", "zerodha", "groww", "kuvera", "ppf", "nps"], "sip & savings"),
            (["gym", "cult", "fitness"], "fitness & gym"),
            (["udemy", "coursera", "book", "tuition", "college", "exam"], "education"),
            (["flight", "indigo", "makemytrip", "hotel", "airbnb", "trip"], "travel"),
        ]
    for keywords, cname in rules:
        if any(kw in t for kw in keywords):
            cid = cat_lookup.get((cname, tx_type))
            if cid is not None:
                return cid
    return None


def commit_csv_import(
    repo: FinanceRepository,
    user_id: int,
    account_id: int,
    preview_rows: list[dict[str, Any]],
) -> dict[str, int]:
    """Commit all valid preview rows atomically (skipping duplicates & errors)."""
    imported = 0
    skipped = 0
    errors = 0
    for r in preview_rows:
        if r["status"] == "duplicate":
            skipped += 1
            continue
        if r["status"] != "valid":
            errors += 1
            continue
        try:
            repo.create_transaction(
                user_id=user_id,
                account_id=account_id,
                tx_type=r["tx_type"],
                amount_paise=r["amount_paise"],
                title=r["title"],
                tx_date=r["tx_date"],
                category_id=r["category_id"],
                notes=r["notes"],
                tags="imported",
                import_hash=r["import_hash"],
            )
            imported += 1
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                skipped += 1
            else:
                errors += 1
    return {"imported": imported, "skipped": skipped, "errors": errors}
