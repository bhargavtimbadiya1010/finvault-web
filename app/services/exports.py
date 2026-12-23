"""Export services for FinVault Web: ReportLab Vector PDF, openpyxl Excel (.xlsx), and CSV."""

from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.config import ACCOUNT_TYPE_LABELS, APP_NAME
from app.money import format_inr, paise_to_float
from app.repository import FinanceRepository
from app.services.analytics import (
    compute_financial_health_score,
    generate_smart_insights,
    get_category_breakdown,
    get_dashboard_kpis,
    get_month_bounds,
    month_label,
)

_PDF_FONT_CACHE: tuple[str, str, str] | None = None


def _get_pdf_fonts() -> tuple[str, str, str]:
    """Return (regular_font, bold_font, currency_symbol) supporting ₹ when a Unicode TTF is present."""
    global _PDF_FONT_CACHE
    if _PDF_FONT_CACHE is not None:
        return _PDF_FONT_CACHE
    candidates = [
        (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf", "FVRegular", "FVBold"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "FVRegular", "FVBold"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "FVRegular", "FVBold"),
    ]
    for reg_path, bold_path, reg_name, bold_name in candidates:
        if Path(reg_path).exists() and Path(bold_path).exists():
            try:
                pdfmetrics.registerFont(TTFont(reg_name, reg_path))
                pdfmetrics.registerFont(TTFont(bold_name, bold_path))
                _PDF_FONT_CACHE = (reg_name, bold_name, "₹")
                return _PDF_FONT_CACHE
            except Exception:
                continue
    _PDF_FONT_CACHE = ("Helvetica", "Helvetica-Bold", "Rs. ")
    return _PDF_FONT_CACHE


def export_transactions_csv_bytes(
    repo: FinanceRepository,
    user_id: int,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    tx_type: str | None = None,
    category_id: int | None = None,
    account_id: int | None = None,
    search: str = "",
) -> bytes:
    rows, _, _ = repo.query_transactions(
        user_id,
        search=search,
        tx_type=tx_type,
        category_id=category_id,
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        limit=None,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Title", "Type", "Category", "Account", "To Account", "Amount (INR)", "Tags", "Notes"])
    for r in rows:
        writer.writerow(
            [
                r["tx_date"],
                r["title"],
                r["tx_type"].title(),
                r["category_name"] or ("Transfer" if r["tx_type"] == "transfer" else "Uncategorized"),
                r["account_name"],
                r["to_account_name"] or "",
                f"{paise_to_float(r['amount_paise']):.2f}",
                r["tags"],
                r["notes"],
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def export_excel_bytes(
    repo: FinanceRepository,
    user_id: int,
    month_year: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> bytes:
    user = repo.get_user(user_id)
    start_iso, end_iso = (date_from, date_to) if (date_from and date_to) else get_month_bounds(month_year)[:2]

    kpis = get_dashboard_kpis(repo, user_id, month_year)
    health = compute_financial_health_score(repo, user_id, month_year)
    cat_exp = get_category_breakdown(repo, user_id, start_iso, end_iso, "expense")
    budgets = repo.get_budgets_with_spent(user_id, month_year)
    goals = repo.list_goals(user_id)
    accounts = repo.list_accounts(user_id, include_archived=True)
    tx_rows, _, _ = repo.query_transactions(user_id, date_from=start_iso, date_to=end_iso, limit=None)

    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="1E293B")
    accent_fill = PatternFill("solid", fgColor="4F46E5")
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    card_fill = PatternFill("solid", fgColor="EEF2FF")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=16, bold=True, color="0F172A")
    sub_font = Font(name="Calibri", size=10, color="64748B")
    bold_font = Font(name="Calibri", size=11, bold=True, color="0F172A")
    inr_fmt = '₹#,##,##0.00'
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Sheet 1: Summary
    ws = wb.active
    ws.title = "Summary"
    ws.views.sheetView[0].showGridLines = False
    ws["B2"] = f"{APP_NAME} Financial Report"
    ws["B2"].font = title_font
    ws["B3"] = f"Account Holder: {user['full_name']} ({user['email']})   |   Period: {start_iso} to {end_iso}"
    ws["B3"].font = sub_font
    ws["B4"] = f"Generated: {datetime.now().strftime('%d %b %Y, %I:%M %p')}"
    ws["B4"].font = sub_font

    kpi_rows = [
        ("Net Worth (All Active Accounts)", paise_to_float(kpis["net_worth_paise"])),
        ("Liquid Cash (Bank/UPI/Cash)", paise_to_float(kpis["liquid_paise"])),
        ("Investments / FD", paise_to_float(kpis["investments_paise"])),
        ("Credit Card Debt", paise_to_float(kpis["debt_paise"])),
        ("Period Total Income", paise_to_float(sum(r["amount_paise"] for r in tx_rows if r["tx_type"] == "income"))),
        ("Period Total Expense", paise_to_float(sum(r["amount_paise"] for r in tx_rows if r["tx_type"] == "expense"))),
        ("Period Net Savings", "=C11-C12"),
        ("Financial Health Score (out of 100)", health["score"]),
    ]
    ws["B6"], ws["C6"] = "Key Metric", "Value"
    for col in ("B", "C"):
        ws[f"{col}6"].fill = accent_fill
        ws[f"{col}6"].font = header_font
        ws[f"{col}6"].alignment = Alignment(horizontal="left" if col == "B" else "right")
    for idx, (label, val) in enumerate(kpi_rows, start=7):
        ws[f"B{idx}"] = label
        ws[f"C{idx}"] = val
        ws[f"B{idx}"].font = bold_font if idx in (7, 11, 13) else Font(name="Calibri", size=11)
        ws[f"C{idx}"].font = bold_font if idx in (7, 11, 13) else Font(name="Calibri", size=11)
        ws[f"B{idx}"].fill = card_fill if idx in (7, 11, 13) else zebra_fill
        ws[f"C{idx}"].fill = card_fill if idx in (7, 11, 13) else zebra_fill
        ws[f"B{idx}"].border = border
        ws[f"C{idx}"].border = border
        if isinstance(val, float) or (isinstance(val, str) and val.startswith("=")):
            ws[f"C{idx}"].number_format = inr_fmt
    ws["C14"].number_format = '0" / 100"'

    ws["E6"], ws["F6"], ws["G6"], ws["H6"] = "Expense Category", "Amount (INR)", "Share (%)", "Transactions"
    for col in ("E", "F", "G", "H"):
        ws[f"{col}6"].fill = header_fill
        ws[f"{col}6"].font = header_font
    for i, c in enumerate(cat_exp, start=7):
        ws[f"E{i}"] = c["name"]
        ws[f"F{i}"] = paise_to_float(c["amount_paise"])
        ws[f"F{i}"].number_format = inr_fmt
        ws[f"G{i}"] = c["pct"] / 100.0
        ws[f"G{i}"].number_format = "0.0%"
        ws[f"H{i}"] = c["tx_count"]
        for col in ("E", "F", "G", "H"):
            ws[f"{col}{i}"].border = border
            if i % 2 == 0:
                ws[f"{col}{i}"].fill = zebra_fill
    if cat_exp:
        tot_r = 7 + len(cat_exp)
        ws[f"E{tot_r}"] = "TOTAL"
        ws[f"F{tot_r}"] = f"=SUM(F7:F{tot_r - 1})"
        ws[f"F{tot_r}"].number_format = inr_fmt
        ws[f"G{tot_r}"] = f"=SUM(G7:G{tot_r - 1})"
        ws[f"G{tot_r}"].number_format = "0.0%"
        ws[f"H{tot_r}"] = f"=SUM(H7:H{tot_r - 1})"
        for col in ("E", "F", "G", "H"):
            ws[f"{col}{tot_r}"].font = bold_font
            ws[f"{col}{tot_r}"].fill = card_fill
            ws[f"{col}{tot_r}"].border = border

    for col_l, w in [("A", 3), ("B", 36), ("C", 20), ("D", 4), ("E", 26), ("F", 18), ("G", 12), ("H", 14)]:
        ws.column_dimensions[col_l].width = w

    # Sheet 2: Transactions
    wt = wb.create_sheet("Transactions")
    wt.freeze_panes = "A2"
    tx_headers = ["Date", "Title", "Type", "Category", "Account", "To Account", "Amount (INR)", "Tags", "Notes"]
    wt.append(tx_headers)
    for ci in range(1, 10):
        cell = wt.cell(row=1, column=ci)
        cell.fill = header_fill
        cell.font = header_font
    for ri, r in enumerate(tx_rows, start=2):
        wt.append(
            [
                r["tx_date"], r["title"], r["tx_type"].title(),
                r["category_name"] or ("Transfer" if r["tx_type"] == "transfer" else "Uncategorized"),
                r["account_name"], r["to_account_name"] or "",
                paise_to_float(r["amount_paise"]), r["tags"], r["notes"],
            ]
        )
        ac = wt.cell(row=ri, column=7)
        ac.number_format = inr_fmt
        ac.font = Font(
            color="059669" if r["tx_type"] == "income" else ("E11D48" if r["tx_type"] == "expense" else "4F46E5"),
            bold=True,
        )
        if ri % 2 == 1:
            for ci in range(1, 10):
                wt.cell(row=ri, column=ci).fill = zebra_fill
    if tx_rows:
        lr = len(tx_rows) + 1
        wt.cell(row=lr + 2, column=6, value="Total Income").font = bold_font
        c_inc = wt.cell(row=lr + 2, column=7, value=f'=SUMIF(C2:C{lr},"Income",G2:G{lr})')
        c_inc.number_format = inr_fmt
        c_inc.font = Font(bold=True, color="059669")
        wt.cell(row=lr + 3, column=6, value="Total Expense").font = bold_font
        c_exp = wt.cell(row=lr + 3, column=7, value=f'=SUMIF(C2:C{lr},"Expense",G2:G{lr})')
        c_exp.number_format = inr_fmt
        c_exp.font = Font(bold=True, color="E11D48")
        wt.cell(row=lr + 4, column=6, value="Net Savings").font = bold_font
        c_net = wt.cell(row=lr + 4, column=7, value=f"=G{lr + 2}-G{lr + 3}")
        c_net.number_format = inr_fmt
        c_net.font = bold_font
    _autosize_sheet(wt)

    # Sheet 3: Budgets
    wb_s = wb.create_sheet("Budgets")
    wb_s.freeze_panes = "A2"
    wb_s.append(["Budget", "Month", "Limit (INR)", "Spent (INR)", "Remaining (INR)", "Used %", "Status"])
    for ci in range(1, 8):
        wb_s.cell(row=1, column=ci).fill = header_fill
        wb_s.cell(row=1, column=ci).font = header_font
    for ri, b in enumerate(budgets, start=2):
        wb_s.append([
            b["label"], b["month_year"],
            paise_to_float(b["limit_paise"]), paise_to_float(b["spent_paise"]),
            f"=C{ri}-D{ri}", f"=IF(C{ri}>0,D{ri}/C{ri},0)",
            b["status"].replace("_", " ").title(),
        ])
        for cn in (3, 4, 5):
            wb_s.cell(row=ri, column=cn).number_format = inr_fmt
        wb_s.cell(row=ri, column=6).number_format = "0.0%"
    _autosize_sheet(wb_s)

    # Sheet 4: Goals
    wg = wb.create_sheet("Goals")
    wg.freeze_panes = "A2"
    wg.append(["Goal", "Status", "Target (INR)", "Saved (INR)", "Remaining (INR)", "Progress %", "Deadline"])
    for ci in range(1, 8):
        wg.cell(row=1, column=ci).fill = header_fill
        wg.cell(row=1, column=ci).font = header_font
    for ri, g in enumerate(goals, start=2):
        wg.append([
            g["title"], g["status"].title(),
            paise_to_float(g["target_paise"]), paise_to_float(g["current_paise"]),
            f"=MAX(0,C{ri}-D{ri})", f"=IF(C{ri}>0,D{ri}/C{ri},0)", g["deadline"] or "-",
        ])
        for cn in (3, 4, 5):
            wg.cell(row=ri, column=cn).number_format = inr_fmt
        wg.cell(row=ri, column=6).number_format = "0.0%"
    _autosize_sheet(wg)

    # Sheet 5: Accounts
    wa = wb.create_sheet("Accounts")
    wa.freeze_panes = "A2"
    wa.append(["Account", "Type", "Institution", "Last 4", "Opening (INR)", "Current Balance (INR)", "Credit Limit (INR)", "Active"])
    for ci in range(1, 9):
        wa.cell(row=1, column=ci).fill = header_fill
        wa.cell(row=1, column=ci).font = header_font
    for ri, a in enumerate(accounts, start=2):
        wa.append([
            a["name"], ACCOUNT_TYPE_LABELS.get(a["account_type"], a["account_type"]),
            a["institution"], a["last4"],
            paise_to_float(a["opening_balance_paise"]), paise_to_float(a["balance_paise"]),
            paise_to_float(a["credit_limit_paise"]), "Yes" if a["is_active"] else "Archived",
        ])
        for cn in (5, 6, 7):
            wa.cell(row=ri, column=cn).number_format = inr_fmt
    if accounts:
        tot = len(accounts) + 2
        wa.cell(row=tot, column=5, value="Net Worth").font = bold_font
        nwc = wa.cell(row=tot, column=6, value=f'=SUMIF(H2:H{tot - 1},"Yes",F2:F{tot - 1})')
        nwc.number_format = inr_fmt
        nwc.font = bold_font
    _autosize_sheet(wa)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _autosize_sheet(ws) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 10
        letter = get_column_letter(col_idx)
        for row_idx in range(1, min(ws.max_row + 1, 200)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                s = str(val)
                if not s.startswith("="):
                    max_len = max(max_len, len(s))
        ws.column_dimensions[letter].width = min(44, max_len + 4)


def export_pdf_bytes(
    repo: FinanceRepository,
    user_id: int,
    month_year: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> bytes:
    """Generate a crisp vector A4 PDF financial report using ReportLab."""
    user = repo.get_user(user_id)
    start_iso, end_iso = (date_from, date_to) if (date_from and date_to) else get_month_bounds(month_year)[:2]
    f_reg, f_bold, sym = _get_pdf_fonts()

    def money(paise: int, show_sign: bool = False) -> str:
        return format_inr(paise, show_paise=False, show_sign=show_sign, symbol=sym)

    kpis = get_dashboard_kpis(repo, user_id, month_year)
    health = compute_financial_health_score(repo, user_id, month_year)
    cat_exp = get_category_breakdown(repo, user_id, start_iso, end_iso, "expense")
    budgets = repo.get_budgets_with_spent(user_id, month_year)
    insights = generate_smart_insights(repo, user_id, month_year)
    tx_rows, tx_total, totals = repo.query_transactions(user_id, date_from=start_iso, date_to=end_iso, limit=250)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    pw, ph = A4
    mx = 14 * mm
    cw = pw - 2 * mx
    page_num = 1

    def draw_footer() -> None:
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.5)
        c.line(mx, 14 * mm, pw - mx, 14 * mm)
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(f_reg, 7.5)
        c.drawString(mx, 9.5 * mm, f"{APP_NAME} Confidential Personal Finance Report  |  Generated {datetime.now().strftime('%d %b %Y, %I:%M %p')}")
        c.drawRightString(pw - mx, 9.5 * mm, f"Page {page_num}")

    def new_page(subtitle: str) -> float:
        nonlocal page_num
        draw_footer()
        c.showPage()
        page_num += 1
        c.setFillColor(colors.HexColor("#0F172A"))
        c.rect(0, ph - 16 * mm, pw, 16 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bold, 10)
        c.drawString(mx, ph - 10 * mm, f"{APP_NAME}  |  {subtitle}")
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.setFont(f_reg, 8.5)
        c.drawRightString(pw - mx, ph - 10 * mm, f"{start_iso} to {end_iso}")
        return ph - 24 * mm

    # ---- Page 1 Header Banner ----
    bh = 34 * mm
    by = ph - 14 * mm - bh
    c.setFillColor(colors.HexColor("#0F172A"))
    c.roundRect(mx, by, cw, bh, 8, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#6366F1"))
    c.roundRect(mx, by, 4 * mm, bh, 3, fill=1, stroke=0)

    c.setFillColor(colors.HexColor("#818CF8"))
    c.setFont(f_bold, 8.5)
    c.drawString(mx + 9 * mm, by + bh - 8 * mm, f"{APP_NAME.upper()}  |  FINANCIAL STATEMENT")
    c.setFillColor(colors.white)
    c.setFont(f_bold, 18)
    title_txt = month_label(month_year) if not date_from else "Custom Period Report"
    c.drawString(mx + 9 * mm, by + bh - 18 * mm, title_txt)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.setFont(f_reg, 9)
    c.drawString(mx + 9 * mm, by + 6.5 * mm, f"{user['full_name']}  ({user['email']})")

    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setFont(f_bold, 8.5)
    c.drawRightString(pw - mx - 7 * mm, by + bh - 11 * mm, f"{start_iso} to {end_iso}")
    c.setFillColor(colors.HexColor("#10B981"))
    c.setFont(f_bold, 14)
    c.drawRightString(pw - mx - 7 * mm, by + 9 * mm, f"Health: {health['score']}/100 ({health['grade']})")

    y = by - 7 * mm

    # ---- 4 KPI Cards ----
    cards = [
        ("TOTAL INCOME", money(totals["income_paise"]), "#10B981", "#ECFDF5"),
        ("TOTAL EXPENSE", money(totals["expense_paise"]), "#F43F5E", "#FFF1F2"),
        ("NET SAVINGS", money(totals["net_paise"], show_sign=True), "#6366F1", "#EEF2FF"),
        ("CURRENT NET WORTH", money(kpis["net_worth_paise"]), "#0F172A", "#F1F5F9"),
    ]
    gap = 4 * mm
    kw = (cw - gap * 3) / 4
    kh = 22 * mm
    for i, (lbl, val, accent, bg) in enumerate(cards):
        kx = mx + i * (kw + gap)
        c.setFillColor(colors.HexColor(bg))
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.roundRect(kx, y - kh, kw, kh, 6, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(accent))
        c.roundRect(kx + 4 * mm, y - 5 * mm, 8 * mm, 1.4 * mm, 1, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(f_bold, 6.8)
        c.drawString(kx + 4 * mm, y - 10 * mm, lbl)
        c.setFillColor(colors.HexColor(accent))
        c.setFont(f_bold, 11.5)
        c.drawString(kx + 4 * mm, y - 17 * mm, val)
    y -= kh + 9 * mm

    # ---- Expense Breakdown ----
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bold, 11.5)
    c.drawString(mx, y, "Expense Breakdown by Category")
    y -= 7 * mm
    if not cat_exp:
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(f_reg, 9)
        c.drawString(mx, y, "No expense transactions recorded for this period.")
        y -= 8 * mm
    else:
        max_amt = max(x["amount_paise"] for x in cat_exp)
        for cat in cat_exp[:10]:
            c.setFillColor(colors.HexColor("#1E293B"))
            c.setFont(f_reg, 8.8)
            c.drawString(mx, y, cat["name"][:28])
            bx = mx + cw * 0.30
            bw = cw * 0.42
            c.setFillColor(colors.HexColor("#E2E8F0"))
            c.roundRect(bx, y - 0.5 * mm, bw, 3.2 * mm, 2, fill=1, stroke=0)
            c.setFillColor(colors.HexColor(cat["color"]))
            c.roundRect(bx, y - 0.5 * mm, max(2 * mm, bw * (cat["amount_paise"] / max(1, max_amt))), 3.2 * mm, 2, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bold, 8.8)
            c.drawRightString(mx + cw * 0.89, y, money(cat["amount_paise"]))
            c.setFillColor(colors.HexColor("#64748B"))
            c.setFont(f_reg, 8.2)
            c.drawRightString(pw - mx, y, f"{cat['pct']:.1f}%")
            y -= 6.5 * mm
    y -= 5 * mm

    # ---- Budgets Table ----
    if budgets:
        if y < 55 * mm:
            y = new_page("Budget Performance")
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bold, 11.5)
        c.drawString(mx, y, f"Budget Performance ({month_label(month_year, short=True)})")
        y -= 7 * mm
        c.setFillColor(colors.HexColor("#F1F5F9"))
        c.rect(mx, y - 2 * mm, cw, 6.5 * mm, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#475569"))
        c.setFont(f_bold, 8)
        c.drawString(mx + 2 * mm, y, "Category")
        c.drawRightString(mx + cw * 0.52, y, "Limit")
        c.drawRightString(mx + cw * 0.68, y, "Spent")
        c.drawRightString(mx + cw * 0.85, y, "Remaining")
        c.drawRightString(pw - mx - 2 * mm, y, "Status")
        y -= 6.8 * mm
        for idx, b in enumerate(budgets[:10]):
            if y < 26 * mm:
                y = new_page("Budget Performance")
            if idx % 2 == 1:
                c.setFillColor(colors.HexColor("#F8FAFC"))
                c.rect(mx, y - 1.8 * mm, cw, 6 * mm, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#1E293B"))
            c.setFont(f_reg, 8.3)
            c.drawString(mx + 2 * mm, y, b["label"][:30])
            c.drawRightString(mx + cw * 0.52, y, money(b["limit_paise"]))
            c.drawRightString(mx + cw * 0.68, y, money(b["spent_paise"]))
            rem_col = "#10B981" if b["remaining_paise"] >= 0 else "#F43F5E"
            c.setFillColor(colors.HexColor(rem_col))
            c.drawRightString(mx + cw * 0.85, y, money(b["remaining_paise"]))
            st_lbl = "Exceeded" if b["status"] == "exceeded" else ("Warning" if b["status"] == "warning" else "On Track")
            st_col = "#F43F5E" if b["status"] == "exceeded" else ("#D97706" if b["status"] == "warning" else "#10B981")
            c.setFillColor(colors.HexColor(st_col))
            c.setFont(f_bold, 8)
            c.drawRightString(pw - mx - 2 * mm, y, st_lbl)
            y -= 6 * mm
        y -= 5 * mm

    # ---- Insights ----
    if insights:
        if y < 55 * mm:
            y = new_page("Smart Insights")
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_bold, 11.5)
        c.drawString(mx, y, "Smart Financial Insights")
        y -= 7 * mm
        for ins in insights[:5]:
            if y < 28 * mm:
                y = new_page("Smart Insights")
            acc = {"success": "#10B981", "warning": "#F59E0B", "danger": "#F43F5E"}.get(ins["level"], "#6366F1")
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.roundRect(mx, y - 8.5 * mm, cw, 11.5 * mm, 4, fill=1, stroke=0)
            c.setFillColor(colors.HexColor(acc))
            c.roundRect(mx, y - 8.5 * mm, 1.8 * mm, 11.5 * mm, 1, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bold, 8.4)
            c.drawString(mx + 4.5 * mm, y - 1.5 * mm, ins["title"].replace("₹", sym)[:70])
            c.setFillColor(colors.HexColor("#475569"))
            c.setFont(f_reg, 7.6)
            c.drawString(mx + 4.5 * mm, y - 6 * mm, ins["detail"].replace("₹", sym)[:96])
            c.setFillColor(colors.HexColor(acc))
            c.setFont(f_bold, 8.8)
            c.drawRightString(pw - mx - 3.5 * mm, y - 4 * mm, ins["metric"].replace("₹", sym))
            y -= 13.5 * mm

    # ---- Transaction Ledger ----
    y = new_page(f"Transaction Ledger ({tx_total} total)")

    def draw_tx_header(cy: float) -> float:
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(mx, cy - 2 * mm, cw, 6.5 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bold, 7.8)
        c.drawString(mx + 2 * mm, cy, "Date")
        c.drawString(mx + cw * 0.14, cy, "Description")
        c.drawString(mx + cw * 0.45, cy, "Category")
        c.drawString(mx + cw * 0.65, cy, "Account")
        c.drawRightString(pw - mx - 2 * mm, cy, "Amount")
        return cy - 6.8 * mm

    y = draw_tx_header(y)
    for idx, r in enumerate(tx_rows):
        if y < 22 * mm:
            y = new_page("Transaction Ledger (cont.)")
            y = draw_tx_header(y)
        if idx % 2 == 1:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(mx, y - 1.6 * mm, cw, 5.5 * mm, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#475569"))
        c.setFont(f_reg, 7.6)
        c.drawString(mx + 2 * mm, y, r["tx_date"])
        c.setFillColor(colors.HexColor("#0F172A"))
        title_s = r["title"] if len(r["title"]) <= 34 else r["title"][:32] + "..."
        c.drawString(mx + cw * 0.14, y, title_s)
        cat_s = r["category_name"] or ("Transfer" if r["tx_type"] == "transfer" else "-")
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(mx + cw * 0.45, y, cat_s[:19])
        acc_s = f"{r['account_name']} -> {r['to_account_name']}" if r["tx_type"] == "transfer" and r["to_account_name"] else r["account_name"]
        c.drawString(mx + cw * 0.65, y, acc_s[:22])
        if r["tx_type"] == "income":
            a_col, pref = "#059669", "+"
        elif r["tx_type"] == "expense":
            a_col, pref = "#E11D48", "-"
        else:
            a_col, pref = "#4F46E5", "<-> "
        c.setFillColor(colors.HexColor(a_col))
        c.setFont(f_bold, 7.8)
        c.drawRightString(pw - mx - 2 * mm, y, f"{pref}{money(r['amount_paise'])}")
        y -= 5.5 * mm

    if tx_total > len(tx_rows):
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(f_reg, 7.5)
        c.drawCentredString(pw / 2, max(18 * mm, y - 3 * mm), f"Showing latest {len(tx_rows)} of {tx_total} transactions. Export Excel/CSV for full ledger.")

    draw_footer()
    c.save()
    return buf.getvalue()
