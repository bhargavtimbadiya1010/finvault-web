"""FastAPI REST API & static PWA server for FinVault Web (Render-ready)."""

from __future__ import annotations

import tempfile
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response as RawResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.auth import create_session_token, decode_session_token, evaluate_password_strength
from app.config import (
    ACCOUNT_TYPES,
    APP_NAME,
    APP_TAGLINE,
    APP_VERSION,
    CATEGORY_ICONS,
    COLOR_PALETTE,
    COOKIE_NAME,
    COOKIE_SECURE,
    DEMO_EMAIL,
    DEMO_NAME,
    DEMO_PASSWORD,
    FREQUENCIES,
    SESSION_MAX_AGE,
)
from app.database import Database
from app.money import MoneyParseError, parse_amount_to_paise
from app.repository import FinanceRepository, RepositoryError
from app.seed import ensure_demo_user
from app.services.analytics import (
    compute_financial_health_score,
    generate_smart_insights,
    get_account_summary,
    get_category_breakdown,
    get_daily_spending_heatmap,
    get_dashboard_kpis,
    get_month_bounds,
    get_monthly_cashflow,
    get_top_merchants,
    get_weekday_spending,
    month_label,
)
from app.services.csv_import import (
    auto_detect_mapping,
    commit_csv_import,
    preview_csv_import,
    read_csv_file,
)
from app.services.exports import (
    export_excel_bytes,
    export_pdf_bytes,
    export_transactions_csv_bytes,
)
from app.services.forecast import forecast_next_month_expense

STATIC_DIR = Path(__file__).resolve().parent / "static"

db = Database()
repo = FinanceRepository(db)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_demo_user(repo)
    yield


app = FastAPI(title=f"{APP_NAME} Web API", version=APP_VERSION, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.middleware("http")
async def add_cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/") and "v=" in str(request.url.query):
        response.headers["Cache-Control"] = "public, max-age=604800, immutable"
    elif path == "/":
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
_alerts_refresh_ts: dict[tuple[int, str], float] = {}


# ---------------------------------------------------------------------------
# Helpers & Auth Dependency
# ---------------------------------------------------------------------------
def _set_session_cookie(response: Response, user_id: int) -> None:
    token = create_session_token(user_id)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")


def current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(COOKIE_NAME, "")
    uid = decode_session_token(token)
    if uid is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        return repo.get_user(uid)
    except RepositoryError:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")


def _parse_money(raw: Any, *, allow_zero: bool = False, allow_negative: bool = False) -> int:
    try:
        return parse_amount_to_paise(raw, allow_zero=allow_zero, allow_negative=allow_negative)
    except MoneyParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.exception_handler(RepositoryError)
async def repo_error_handler(_request: Request, exc: RepositoryError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# ---------------------------------------------------------------------------
# Health, PWA & SPA Root
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    ok, msg = db.integrity_check()
    return {"status": "ok" if ok else "degraded", "backend": db.backend, "message": msg}


@app.get("/manifest.json")
def manifest():
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/download/apk")
def download_apk():
    apk_path = STATIC_DIR / "downloads" / "FinVault.apk"
    if not apk_path.exists():
        raise HTTPException(status_code=404, detail="Android APK is not available.")
    return FileResponse(
        apk_path,
        media_type="application/vnd.android.package-archive",
        filename="FinVault.apk",
    )


@app.get("/api/meta")
def get_meta():
    return {
        "app_name": APP_NAME,
        "app_tagline": APP_TAGLINE,
        "version": APP_VERSION,
        "db_backend": db.backend,
        "account_types": ACCOUNT_TYPES,
        "frequencies": FREQUENCIES,
        "color_palette": COLOR_PALETTE,
        "category_icons": CATEGORY_ICONS,
        "demo_email": DEMO_EMAIL,
        "demo_name": DEMO_NAME,
        "today": date.today().isoformat(),
        "current_month": date.today().strftime("%Y-%m"),
    }


# ---------------------------------------------------------------------------
# Auth & Profile Endpoints
# ---------------------------------------------------------------------------
class LoginBody(BaseModel):
    email: str
    password: str


class RegisterBody(BaseModel):
    full_name: str
    email: str
    password: str
    monthly_income_target: str | float | int | None = 0


class ProfileBody(BaseModel):
    full_name: str
    email: str
    monthly_income_target: str | float | int | None = 0


class ThemeBody(BaseModel):
    theme: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


@app.get("/api/auth/me")
def auth_me(user: dict = Depends(current_user)):
    return {"user": user}


@app.post("/api/auth/login")
def auth_login(body: LoginBody, response: Response):
    user = repo.authenticate_user(body.email, body.password)
    _set_session_cookie(response, user["id"])
    return {"user": user}


@app.post("/api/auth/register")
def auth_register(body: RegisterBody, response: Response):
    inc_paise = _parse_money(body.monthly_income_target or 0, allow_zero=True)
    user = repo.register_user(body.full_name, body.email, body.password, monthly_income_target_paise=inc_paise)
    _set_session_cookie(response, user["id"])
    return {"user": user}


@app.post("/api/auth/demo")
def auth_demo(response: Response):
    ensure_demo_user(repo)
    user = repo.authenticate_user(DEMO_EMAIL, DEMO_PASSWORD)
    _set_session_cookie(response, user["id"])
    return {"user": user}


@app.post("/api/auth/logout")
def auth_logout(response: Response):
    _clear_session_cookie(response)
    return {"ok": True}


@app.post("/api/auth/password-strength")
def password_strength(payload: dict[str, str]):
    score, label, color = evaluate_password_strength(payload.get("password", ""))
    return {"score": score, "label": label, "color": color}


@app.put("/api/auth/profile")
def update_profile(body: ProfileBody, user: dict = Depends(current_user)):
    tgt = _parse_money(body.monthly_income_target or 0, allow_zero=True)
    updated = repo.update_user_profile(user["id"], body.full_name, body.email, tgt)
    return {"user": updated}


@app.put("/api/auth/theme")
def update_theme(body: ThemeBody, user: dict = Depends(current_user)):
    repo.update_user_theme(user["id"], body.theme)
    return {"theme": body.theme}


@app.put("/api/auth/password")
def change_password(body: PasswordBody, user: dict = Depends(current_user)):
    repo.change_password(user["id"], body.current_password, body.new_password)
    return {"ok": True}


@app.post("/api/auth/reset-data")
def reset_data(user: dict = Depends(current_user)):
    repo.reset_user_data(user["id"])
    return {"ok": True}


@app.delete("/api/auth/account")
def delete_account(response: Response, user: dict = Depends(current_user)):
    repo.delete_user(user["id"])
    _clear_session_cookie(response)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Dashboard & Analytics Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def get_dashboard(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    cf_months: int = Query(default=6, ge=3, le=12),
    user: dict = Depends(current_user),
):
    uid = user["id"]
    # Refresh alerts at most once per 2 min on dashboard reads (mutations refresh immediately)
    now = time.monotonic()
    key = (uid, month)
    if now - _alerts_refresh_ts.get(key, 0.0) > 120.0:
        repo.refresh_alerts(uid, month_year=month)
        _alerts_refresh_ts[key] = now

    s_iso, e_iso, _ = get_month_bounds(month)
    all_goals = repo.list_goals(uid)
    acc_sum = get_account_summary(repo, uid, goals=all_goals)
    cashflow = get_monthly_cashflow(repo, uid, month, months=cf_months, acc_sum=acc_sum)
    kpis = get_dashboard_kpis(repo, uid, month, cashflow=cashflow, acc_sum=acc_sum)
    expense_cats = get_category_breakdown(repo, uid, s_iso, e_iso, "expense")
    all_budgets = repo.get_budgets_with_spent(uid, month)
    all_bills = repo.list_bills(uid, include_inactive=False)
    health = compute_financial_health_score(
        repo, uid, month,
        acc_sum=acc_sum, budgets=all_budgets, bills=all_bills, goals=all_goals, cashflow=cashflow,
    )
    budgets = sorted(
        all_budgets,
        key=lambda b: (0 if b["category_id"] is None else 1, -b["pct"]),
    )[:4]
    bills = all_bills[:4]
    recent, _, _ = repo.query_transactions(uid, limit=6, sort_by="tx_date", sort_dir="DESC")
    goals = all_goals[:3]
    unread = repo.unread_alert_count(uid)
    return {
        "month_year": month,
        "month_label": month_label(month),
        "kpis": kpis,
        "cashflow": cashflow,
        "expense_breakdown": expense_cats,
        "health": health,
        "budgets": budgets,
        "bills": bills,
        "recent": recent,
        "goals": goals,
        "unread_alerts": unread,
    }


@app.get("/api/analytics")
def get_analytics(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    months: int = Query(default=12, ge=3, le=12),
    user: dict = Depends(current_user),
):
    uid = user["id"]
    s_iso, e_iso, _ = get_month_bounds(month)
    all_goals = repo.list_goals(uid)
    acc_sum = get_account_summary(repo, uid, goals=all_goals)
    cashflow = get_monthly_cashflow(repo, uid, month, months=months, acc_sum=acc_sum)
    all_budgets = repo.get_budgets_with_spent(uid, month)
    all_bills = repo.list_bills(uid, include_inactive=False)
    return {
        "month_year": month,
        "month_label": month_label(month),
        "cashflow": cashflow,
        "forecast": forecast_next_month_expense(repo, uid, month),
        "health": compute_financial_health_score(
            repo, uid, month,
            acc_sum=acc_sum, budgets=all_budgets, bills=all_bills, goals=all_goals, cashflow=cashflow,
        ),
        "heatmap": get_daily_spending_heatmap(repo, uid, month),
        "weekday": get_weekday_spending(repo, uid, s_iso, e_iso),
        "income_breakdown": get_category_breakdown(repo, uid, s_iso, e_iso, "income"),
        "merchants": get_top_merchants(repo, uid, s_iso, e_iso, limit=6),
        "insights": generate_smart_insights(repo, uid, month),
    }


# ---------------------------------------------------------------------------
# Transactions + Undo + CSV Import Wizard
# ---------------------------------------------------------------------------
class TxBody(BaseModel):
    account_id: int
    tx_type: str
    amount: str | float | int
    title: str
    tx_date: str
    category_id: int | None = None
    to_account_id: int | None = None
    notes: str = ""
    tags: str = ""


@app.get("/api/transactions")
def list_transactions(
    search: str = "",
    tx_type: str | None = None,
    category_id: int | None = None,
    account_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str = "tx_date",
    sort_dir: str = "DESC",
    page: int = Query(default=0, ge=0),
    page_size: int = Query(default=25, ge=1, le=200),
    user: dict = Depends(current_user),
):
    rows, total, totals = repo.query_transactions(
        user["id"],
        search=search,
        tx_type=tx_type or None,
        category_id=category_id,
        account_id=account_id,
        date_from=date_from or None,
        date_to=date_to or None,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=page_size,
        offset=page * page_size,
    )
    return {"rows": rows, "total": total, "totals": totals, "page": page, "page_size": page_size}


@app.get("/api/transactions/{tx_id}")
def get_transaction(tx_id: int, user: dict = Depends(current_user)):
    return repo.get_transaction(user["id"], tx_id)


@app.post("/api/transactions")
def create_transaction(body: TxBody, user: dict = Depends(current_user)):
    amt = _parse_money(body.amount)
    tx_id = repo.create_transaction(
        user["id"],
        body.account_id,
        body.tx_type,
        amt,
        body.title,
        body.tx_date,
        category_id=body.category_id,
        to_account_id=body.to_account_id,
        notes=body.notes,
        tags=body.tags,
    )
    repo.refresh_alerts(user["id"], month_year=body.tx_date[:7])
    return {"id": tx_id}


@app.put("/api/transactions/{tx_id}")
def update_transaction(tx_id: int, body: TxBody, user: dict = Depends(current_user)):
    amt = _parse_money(body.amount)
    repo.update_transaction(
        user["id"],
        tx_id,
        body.account_id,
        body.tx_type,
        amt,
        body.title,
        body.tx_date,
        category_id=body.category_id,
        to_account_id=body.to_account_id,
        notes=body.notes,
        tags=body.tags,
    )
    repo.refresh_alerts(user["id"], month_year=body.tx_date[:7])
    return {"ok": True}


@app.delete("/api/transactions/{tx_id}")
def delete_transaction(tx_id: int, user: dict = Depends(current_user)):
    snapshot = repo.delete_transaction(user["id"], tx_id)
    repo.refresh_alerts(user["id"], month_year=snapshot["tx_date"][:7])
    return {"deleted": snapshot}


@app.post("/api/transactions/restore")
def restore_transaction(snapshot: dict[str, Any], user: dict = Depends(current_user)):
    tx_id = repo.create_transaction(
        user["id"],
        int(snapshot["account_id"]),
        snapshot["tx_type"],
        int(snapshot["amount_paise"]),
        snapshot["title"],
        snapshot["tx_date"],
        category_id=snapshot.get("category_id"),
        to_account_id=snapshot.get("to_account_id"),
        notes=snapshot.get("notes", ""),
        tags=snapshot.get("tags", ""),
        is_recurring=bool(snapshot.get("is_recurring", 0)),
    )
    repo.refresh_alerts(user["id"], month_year=snapshot["tx_date"][:7])
    return {"id": tx_id}


@app.post("/api/transactions/import/preview")
async def import_csv_preview(
    file: UploadFile = File(...),
    mapping_json: str = Form(default=""),
    user: dict = Depends(current_user),
):
    import json

    raw = await file.read()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    try:
        headers, rows = read_csv_file(tmp_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    mapping = json.loads(mapping_json) if mapping_json.strip() else auto_detect_mapping(headers)
    preview = []
    if mapping.get("date") and (mapping.get("amount") or (mapping.get("debit") and mapping.get("credit"))):
        preview = preview_csv_import(repo, user["id"], rows, mapping)
    return {
        "headers": headers,
        "mapping": mapping,
        "row_count": len(rows),
        "raw_rows": rows[:300],
        "preview": preview[:300],
    }


class CommitImportBody(BaseModel):
    account_id: int
    rows: list[dict[str, str]]
    mapping: dict[str, str]


@app.post("/api/transactions/import/commit")
def import_csv_commit(body: CommitImportBody, user: dict = Depends(current_user)):
    preview = preview_csv_import(repo, user["id"], body.rows, body.mapping)
    res = commit_csv_import(repo, user["id"], body.account_id, preview)
    repo.refresh_alerts(user["id"])
    return res


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
class AccountBody(BaseModel):
    name: str
    account_type: str
    institution: str = ""
    last4: str = ""
    opening_balance: str | float | int = 0
    credit_limit: str | float | int = 0
    color: str = "#6366F1"


class ReconcileBody(BaseModel):
    target_balance: str | float | int
    note: str = "Balance reconciliation adjustment"


@app.get("/api/accounts")
def list_accounts(include_archived: bool = False, user: dict = Depends(current_user)):
    return {
        "accounts": repo.list_accounts(user["id"], include_archived=include_archived),
        "summary": get_account_summary(repo, user["id"]),
    }


@app.post("/api/accounts")
def create_account(body: AccountBody, user: dict = Depends(current_user)):
    ob = _parse_money(body.opening_balance or 0, allow_negative=True, allow_zero=True)
    cl = _parse_money(body.credit_limit or 0, allow_zero=True) if body.account_type == "credit_card" else 0
    aid = repo.create_account(
        user["id"], body.name, body.account_type,
        institution=body.institution, last4=body.last4,
        opening_balance_paise=ob, credit_limit_paise=cl, color=body.color,
    )
    return {"id": aid}


@app.put("/api/accounts/{account_id}")
def update_account(account_id: int, body: AccountBody, user: dict = Depends(current_user)):
    cl = _parse_money(body.credit_limit or 0, allow_zero=True) if body.account_type == "credit_card" else 0
    repo.update_account(
        user["id"], account_id, body.name, body.account_type,
        institution=body.institution, last4=body.last4,
        credit_limit_paise=cl, color=body.color,
    )
    return {"ok": True}


@app.post("/api/accounts/{account_id}/toggle-active")
def toggle_account_active(account_id: int, user: dict = Depends(current_user)):
    acc = repo.get_account(user["id"], account_id)
    repo.set_account_active(user["id"], account_id, not bool(acc["is_active"]))
    return {"is_active": not bool(acc["is_active"])}


@app.post("/api/accounts/{account_id}/reconcile")
def reconcile_account(account_id: int, body: ReconcileBody, user: dict = Depends(current_user)):
    tgt = _parse_money(body.target_balance, allow_negative=True, allow_zero=True)
    tx_id = repo.reconcile_account_balance(user["id"], account_id, tgt, body.note)
    return {"ok": True, "adjustment_tx_id": tx_id}


@app.delete("/api/accounts/{account_id}")
def delete_account(account_id: int, user: dict = Depends(current_user)):
    repo.delete_account(user["id"], account_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
class CategoryBody(BaseModel):
    name: str
    cat_type: str = "expense"
    icon: str = "tag"
    color: str = "#6366F1"


@app.get("/api/categories")
def list_categories(cat_type: str | None = None, user: dict = Depends(current_user)):
    return {"categories": repo.list_categories(user["id"], cat_type)}


@app.post("/api/categories")
def create_category(body: CategoryBody, user: dict = Depends(current_user)):
    cid = repo.create_category(user["id"], body.name, body.cat_type, body.icon, body.color)
    return {"id": cid}


@app.put("/api/categories/{cat_id}")
def update_category(cat_id: int, body: CategoryBody, user: dict = Depends(current_user)):
    repo.update_category(user["id"], cat_id, body.name, body.icon, body.color)
    return {"ok": True}


@app.delete("/api/categories/{cat_id}")
def delete_category(cat_id: int, user: dict = Depends(current_user)):
    cats = repo.list_categories(user["id"])
    target = next((c for c in cats if c["id"] == cat_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Category not found.")
    fallback = next((c["id"] for c in cats if c["cat_type"] == target["cat_type"] and c["id"] != cat_id), None)
    repo.delete_category(user["id"], cat_id, reassign_to_id=fallback)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------
class BudgetBody(BaseModel):
    category_id: int | None = None
    month_year: str
    limit: str | float | int


@app.get("/api/budgets")
def list_budgets(month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")), user: dict = Depends(current_user)):
    return {"month_year": month, "month_label": month_label(month), "budgets": repo.get_budgets_with_spent(user["id"], month)}


@app.post("/api/budgets")
def upsert_budget(body: BudgetBody, user: dict = Depends(current_user)):
    lim = _parse_money(body.limit)
    repo.upsert_budget(user["id"], body.category_id, body.month_year, lim)
    repo.refresh_alerts(user["id"], month_year=body.month_year)
    return {"ok": True}


@app.delete("/api/budgets/{budget_id}")
def delete_budget(budget_id: int, user: dict = Depends(current_user)):
    repo.delete_budget(user["id"], budget_id)
    return {"ok": True}


@app.post("/api/budgets/copy-prev")
def copy_prev_budgets(month: str = Query(...), user: dict = Depends(current_user)):
    copied = repo.copy_budgets_from_previous_month(user["id"], month)
    repo.refresh_alerts(user["id"], month_year=month)
    return {"copied": copied}


# ---------------------------------------------------------------------------
# Savings Goals
# ---------------------------------------------------------------------------
class GoalBody(BaseModel):
    title: str
    target: str | float | int
    current: str | float | int = 0
    deadline: str | None = None
    description: str = ""
    color: str = "#10B981"
    icon: str = "shield"


class GoalAdjustBody(BaseModel):
    mode: str  # 'deposit' | 'withdraw'
    amount: str | float | int
    entry_date: str | None = None
    account_id: int | None = None
    link_transaction: bool = False
    note: str = ""


@app.get("/api/goals")
def list_goals(user: dict = Depends(current_user)):
    return {"goals": repo.list_goals(user["id"])}


@app.post("/api/goals")
def create_goal(body: GoalBody, user: dict = Depends(current_user)):
    tgt = _parse_money(body.target)
    cur = _parse_money(body.current or 0, allow_zero=True)
    gid = repo.create_goal(
        user["id"], body.title, tgt, current_paise=cur,
        deadline=body.deadline or None, description=body.description,
        color=body.color, icon=body.icon,
    )
    return {"id": gid}


@app.put("/api/goals/{goal_id}")
def update_goal(goal_id: int, body: GoalBody, user: dict = Depends(current_user)):
    tgt = _parse_money(body.target)
    repo.update_goal(
        user["id"], goal_id, body.title, tgt,
        deadline=body.deadline or None, description=body.description,
        color=body.color, icon=body.icon,
    )
    return {"ok": True}


@app.delete("/api/goals/{goal_id}")
def delete_goal(goal_id: int, user: dict = Depends(current_user)):
    repo.delete_goal(user["id"], goal_id)
    return {"ok": True}


@app.post("/api/goals/{goal_id}/adjust")
def adjust_goal(goal_id: int, body: GoalAdjustBody, user: dict = Depends(current_user)):
    amt = _parse_money(body.amount)
    if body.mode == "deposit":
        res = repo.contribute_to_goal(
            user["id"], goal_id, amt,
            entry_date=body.entry_date or None,
            account_id=body.account_id,
            record_as_expense=body.link_transaction,
            note=body.note,
        )
    elif body.mode == "withdraw":
        res = repo.withdraw_from_goal(
            user["id"], goal_id, amt,
            entry_date=body.entry_date or None,
            account_id=body.account_id,
            record_as_income=body.link_transaction,
            note=body.note,
        )
    else:
        raise HTTPException(status_code=400, detail="Mode must be 'deposit' or 'withdraw'.")
    return {"goal": res}


@app.get("/api/goals/{goal_id}/contributions")
def goal_contributions(goal_id: int, user: dict = Depends(current_user)):
    return {"contributions": repo.list_goal_contributions(user["id"], goal_id)}


# ---------------------------------------------------------------------------
# Recurring Bills & Subscriptions
# ---------------------------------------------------------------------------
class BillBody(BaseModel):
    title: str
    amount: str | float | int
    frequency: str
    next_due_date: str
    category_id: int | None = None
    account_id: int | None = None
    auto_remind_days: int = Field(default=5, ge=0, le=30)
    notes: str = ""
    is_active: bool = True


@app.get("/api/bills")
def list_bills(user: dict = Depends(current_user)):
    return {
        "bills": repo.list_bills(user["id"], include_inactive=True),
        "payments": repo.list_bill_payments(user["id"], limit=25),
    }


@app.post("/api/bills")
def create_bill(body: BillBody, user: dict = Depends(current_user)):
    amt = _parse_money(body.amount)
    bid = repo.create_bill(
        user["id"], body.title, amt, body.frequency, body.next_due_date,
        category_id=body.category_id, account_id=body.account_id,
        auto_remind_days=body.auto_remind_days, notes=body.notes,
    )
    repo.refresh_alerts(user["id"])
    return {"id": bid}


@app.put("/api/bills/{bill_id}")
def update_bill(bill_id: int, body: BillBody, user: dict = Depends(current_user)):
    amt = _parse_money(body.amount)
    repo.update_bill(
        user["id"], bill_id, body.title, amt, body.frequency, body.next_due_date,
        category_id=body.category_id, account_id=body.account_id,
        auto_remind_days=body.auto_remind_days, notes=body.notes, is_active=body.is_active,
    )
    repo.refresh_alerts(user["id"])
    return {"ok": True}


@app.delete("/api/bills/{bill_id}")
def delete_bill(bill_id: int, user: dict = Depends(current_user)):
    repo.delete_bill(user["id"], bill_id)
    return {"ok": True}


@app.post("/api/bills/{bill_id}/pay")
def pay_bill(bill_id: int, user: dict = Depends(current_user)):
    tx_id, next_due = repo.mark_bill_paid(user["id"], bill_id)
    repo.refresh_alerts(user["id"])
    return {"tx_id": tx_id, "next_due_date": next_due}


# ---------------------------------------------------------------------------
# Alerts & Audit
# ---------------------------------------------------------------------------
@app.get("/api/alerts")
def list_alerts(month: str | None = None, user: dict = Depends(current_user)):
    repo.refresh_alerts(user["id"], month_year=month or date.today().strftime("%Y-%m"))
    return {
        "alerts": repo.list_alerts(user["id"], limit=20),
        "unread_count": repo.unread_alert_count(user["id"]),
    }


@app.post("/api/alerts/{alert_id}/read")
def read_alert(alert_id: int, user: dict = Depends(current_user)):
    repo.mark_alert_read(user["id"], alert_id)
    return {"unread_count": repo.unread_alert_count(user["id"])}


@app.post("/api/alerts/read-all")
def read_all_alerts(user: dict = Depends(current_user)):
    repo.mark_all_alerts_read(user["id"])
    return {"unread_count": 0}


@app.post("/api/audit")
def run_audit(user: dict = Depends(current_user)):
    db_ok, db_msg = db.integrity_check()
    led = repo.audit_ledger_integrity(user["id"])
    repaired = 0
    if not led["ok"]:
        repaired = len(led["mismatches"])
        repo.recompute_all_balances(user["id"])
    return {"db_ok": db_ok, "db_message": db_msg, "ledger": led, "repaired": repaired}


# ---------------------------------------------------------------------------
# Reports, Exports & Local SQLite Backup/Restore
# ---------------------------------------------------------------------------
@app.get("/api/reports/preview")
def report_preview(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict = Depends(current_user),
):
    s, e = (date_from, date_to) if (date_from and date_to) else get_month_bounds(month)[:2]
    _, cnt, totals = repo.query_transactions(user["id"], date_from=s, date_to=e, limit=1)
    return {"date_from": s, "date_to": e, "count": cnt, "totals": totals, "month_label": month_label(month)}


@app.get("/api/reports/pdf")
def report_pdf(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict = Depends(current_user),
):
    data = export_pdf_bytes(repo, user["id"], month, date_from=date_from or None, date_to=date_to or None)
    return RawResponse(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="FinVault_Report_{month}.pdf"'},
    )


@app.get("/api/reports/excel")
def report_excel(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
    date_from: str | None = None,
    date_to: str | None = None,
    user: dict = Depends(current_user),
):
    data = export_excel_bytes(repo, user["id"], month, date_from=date_from or None, date_to=date_to or None)
    return RawResponse(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="FinVault_Report_{month}.xlsx"'},
    )


@app.get("/api/reports/csv")
def report_csv(
    month: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    tx_type: str | None = None,
    category_id: int | None = None,
    account_id: int | None = None,
    search: str = "",
    user: dict = Depends(current_user),
):
    if month and not (date_from and date_to):
        date_from, date_to = get_month_bounds(month)[:2]
    data = export_transactions_csv_bytes(
        repo, user["id"],
        date_from=date_from or None, date_to=date_to or None,
        tx_type=tx_type or None, category_id=category_id,
        account_id=account_id, search=search,
    )
    fname = f"FinVault_Transactions_{month or date.today().isoformat()}.csv"
    return RawResponse(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/reports/backup")
def download_backup(user: dict = Depends(current_user)):
    if db.backend != "sqlite":
        raise HTTPException(
            status_code=400,
            detail="Running on managed PostgreSQL — use Excel/CSV export for portable backups.",
        )
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp_path = Path(tmp.name)
    try:
        db.backup_to(tmp_path)
        data = tmp_path.read_bytes()
    finally:
        tmp_path.unlink(missing_ok=True)
    return RawResponse(
        content=data,
        media_type="application/x-sqlite3",
        headers={"Content-Disposition": f'attachment; filename="finvault_backup_{date.today().isoformat()}.db"'},
    )


@app.post("/api/reports/restore")
async def upload_restore(file: UploadFile = File(...), user: dict = Depends(current_user)):
    if db.backend != "sqlite":
        raise HTTPException(
            status_code=400,
            detail="Direct .db restore is only supported in local SQLite mode.",
        )
    raw = await file.read()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    try:
        db.restore_from(tmp_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)
    still_exists = True
    try:
        repo.get_user(user["id"])
    except RepositoryError:
        still_exists = False
    return {"ok": True, "user_exists": still_exists}
