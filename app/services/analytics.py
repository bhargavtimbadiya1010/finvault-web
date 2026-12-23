"""Financial analytics engine: KPIs, cash flow, heatmaps, health score, and insights."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from dateutil.relativedelta import relativedelta

from app.money import format_inr, safe_pct
from app.repository import FinanceRepository


def get_month_bounds(month_year: str) -> tuple[str, str, int]:
    y, m = map(int, month_year.split("-"))
    last = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last:02d}", last


def shift_month(month_year: str, delta: int) -> str:
    y, m = map(int, month_year.split("-"))
    dt = date(y, m, 1) + relativedelta(months=delta)
    return dt.strftime("%Y-%m")


def month_label(month_year: str, *, short: bool = False) -> str:
    y, m = map(int, month_year.split("-"))
    fmt = "%b %Y" if short else "%B %Y"
    return date(y, m, 1).strftime(fmt)


def delta_pct(current: int, previous: int) -> float | None:
    """Return percent change vs previous; None when previous is zero and current > 0."""
    if previous == 0:
        return None if current != 0 else 0.0
    return safe_pct(current - previous, abs(previous))


def _month_totals(repo: FinanceRepository, user_id: int, month_year: str) -> tuple[int, int]:
    start, end, _ = get_month_bounds(month_year)
    with repo.db.read() as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_paise ELSE 0 END), 0) AS inc,
                COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS exp
            FROM transactions
            WHERE user_id = ? AND tx_date BETWEEN ? AND ?
            """,
            (user_id, start, end),
        ).fetchone()
    return int(row["inc"]), int(row["exp"])


def get_account_summary(
    repo: FinanceRepository,
    user_id: int,
    *,
    accounts: list[dict[str, Any]] | None = None,
    goals: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    acc_list = accounts if accounts is not None else repo.list_accounts(user_id, include_archived=False)
    net_worth = 0
    liquid = 0
    investments = 0
    debt = 0
    credit_limit = 0
    credit_used = 0
    for a in acc_list:
        bal = int(a["balance_paise"])
        net_worth += bal
        atype = a["account_type"]
        if atype in ("bank", "savings", "upi", "cash"):
            liquid += bal
        elif atype == "investment":
            investments += bal
        elif atype == "credit_card":
            if bal < 0:
                debt += abs(bal)
                credit_used += abs(bal)
            credit_limit += max(0, int(a["credit_limit_paise"]))
    goal_list = goals if goals is not None else repo.list_goals(user_id)
    goal_allocated = sum(int(g["current_paise"]) for g in goal_list)
    return {
        "net_worth_paise": net_worth,
        "liquid_paise": liquid,
        "investments_paise": investments,
        "debt_paise": debt,
        "credit_limit_paise": credit_limit,
        "credit_used_paise": credit_used,
        "goal_allocated_paise": goal_allocated,
        "account_count": len(acc_list),
    }


def get_dashboard_kpis(
    repo: FinanceRepository,
    user_id: int,
    month_year: str,
    *,
    cashflow: list[dict[str, Any]] | None = None,
    acc_sum: dict[str, int] | None = None,
) -> dict[str, Any]:
    summary = acc_sum if acc_sum is not None else get_account_summary(repo, user_id)
    cf = cashflow if cashflow is not None else get_monthly_cashflow(repo, user_id, month_year, months=6, acc_sum=summary)
    by_ym = {item["month_year"]: (int(item["income_paise"]), int(item["expense_paise"])) for item in cf}

    inc, exp = by_ym.get(month_year) or _month_totals(repo, user_id, month_year)
    net = inc - exp
    savings_rate = safe_pct(net, inc) if inc > 0 else (0.0 if exp == 0 else -100.0)

    prev_ym = shift_month(month_year, -1)
    p_inc, p_exp = by_ym.get(prev_ym) or _month_totals(repo, user_id, prev_ym)
    p_net = p_inc - p_exp

    # 6-month sparklines ending at selected month (reusing single cashflow query)
    spark_inc, spark_exp, spark_net = [], [], []
    for offset in range(-5, 1):
        ym = shift_month(month_year, offset)
        mi, me = by_ym.get(ym) or _month_totals(repo, user_id, ym)
        spark_inc.append(mi)
        spark_exp.append(me)
        spark_net.append(mi - me)

    return {
        **summary,
        "month_year": month_year,
        "income_paise": inc,
        "expense_paise": exp,
        "net_savings_paise": net,
        "savings_rate_pct": savings_rate,
        "prev_income_paise": p_inc,
        "prev_expense_paise": p_exp,
        "prev_net_paise": p_net,
        "income_delta_pct": delta_pct(inc, p_inc),
        "expense_delta_pct": delta_pct(exp, p_exp),
        "savings_delta_pct": delta_pct(net, p_net),
        "spark_income": spark_inc,
        "spark_expense": spark_exp,
        "spark_net": spark_net,
    }


def get_monthly_cashflow(
    repo: FinanceRepository,
    user_id: int,
    end_month_year: str,
    months: int = 12,
    *,
    acc_sum: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Return exact monthly Income, Expense, Net Savings, and reconstructed Net Worth."""
    yms = [shift_month(end_month_year, i) for i in range(-(months - 1), 1)]
    start_iso = get_month_bounds(yms[0])[0]
    end_iso = get_month_bounds(yms[-1])[1]

    with repo.db.read() as conn:
        rows = conn.execute(
            """
            SELECT
                substr(tx_date, 1, 7) AS ym,
                COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_paise ELSE 0 END), 0) AS inc,
                COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS exp
            FROM transactions
            WHERE user_id = ? AND tx_date BETWEEN ? AND ?
            GROUP BY substr(tx_date, 1, 7)
            """,
            (user_id, start_iso, end_iso),
        ).fetchall()
        after_row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN tx_type = 'income' THEN amount_paise ELSE 0 END), 0) -
                COALESCE(SUM(CASE WHEN tx_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS after_net
            FROM transactions
            WHERE user_id = ? AND tx_date > ?
            """,
            (user_id, end_iso),
        ).fetchone()

    by_ym = {r["ym"]: (int(r["inc"]), int(r["exp"])) for r in rows}
    current_nw = (acc_sum if acc_sum is not None else get_account_summary(repo, user_id))["net_worth_paise"]
    # Exact Net Worth at end of end_month_year = current_nw - net cashflow strictly after end_iso
    end_nw = current_nw - int(after_row["after_net"])

    items = []
    for ym in yms:
        inc, exp = by_ym.get(ym, (0, 0))
        net = inc - exp
        items.append(
            {
                "month_year": ym,
                "label": month_label(ym, short=True).split()[0],
                "full_label": month_label(ym, short=True),
                "income_paise": inc,
                "expense_paise": exp,
                "net_paise": net,
                "savings_rate_pct": safe_pct(net, inc) if inc > 0 else 0.0,
            }
        )

    # Walk backwards to compute exact end-of-month Net Worth
    running_nw = end_nw
    for item in reversed(items):
        item["net_worth_paise"] = running_nw
        running_nw -= item["net_paise"]
    return items


def get_category_breakdown(
    repo: FinanceRepository,
    user_id: int,
    date_from: str,
    date_to: str,
    tx_type: str = "expense",
) -> list[dict[str, Any]]:
    with repo.db.read() as conn:
        rows = conn.execute(
            """
            SELECT
                t.category_id,
                COALESCE(c.name, 'Uncategorized') AS name,
                COALESCE(c.color, '#64748B') AS color,
                COALESCE(c.icon, 'tag') AS icon,
                SUM(t.amount_paise) AS amount_paise,
                COUNT(*) AS tx_count
            FROM transactions t
            LEFT JOIN categories c ON c.id = t.category_id
            WHERE t.user_id = ? AND t.tx_type = ? AND t.tx_date BETWEEN ? AND ?
            GROUP BY t.category_id, c.name, c.color, c.icon
            ORDER BY amount_paise DESC
            """,
            (user_id, tx_type, date_from, date_to),
        ).fetchall()
    total = sum(int(r["amount_paise"]) for r in rows)
    result = []
    for r in rows:
        amt = int(r["amount_paise"])
        cnt = int(r["tx_count"])
        result.append(
            {
                "category_id": r["category_id"],
                "name": r["name"],
                "color": r["color"],
                "icon": r["icon"],
                "amount_paise": amt,
                "tx_count": cnt,
                "avg_paise": amt // cnt if cnt > 0 else 0,
                "pct": safe_pct(amt, total),
            }
        )
    return result


def get_daily_spending_heatmap(
    repo: FinanceRepository, user_id: int, month_year: str
) -> dict[str, Any]:
    start_iso, end_iso, days_in_month = get_month_bounds(month_year)
    with repo.db.read() as conn:
        rows = conn.execute(
            """
            SELECT tx_date, SUM(amount_paise) AS total_paise, COUNT(*) AS cnt
            FROM transactions
            WHERE user_id = ? AND tx_type = 'expense' AND tx_date BETWEEN ? AND ?
            GROUP BY tx_date
            """,
            (user_id, start_iso, end_iso),
        ).fetchall()
    y, m = map(int, month_year.split("-"))
    by_day = {int(r["tx_date"][-2:]): (int(r["total_paise"]), int(r["cnt"])) for r in rows}
    days = []
    for d in range(1, days_in_month + 1):
        amt, cnt = by_day.get(d, (0, 0))
        days.append(
            {
                "day": d,
                "iso_date": f"{y:04d}-{m:02d}-{d:02d}",
                "weekday": date(y, m, d).weekday(),  # 0=Mon..6=Sun
                "amount_paise": amt,
                "tx_count": cnt,
            }
        )
    total = sum(x["amount_paise"] for x in days)
    max_amt = max((x["amount_paise"] for x in days), default=0)
    active_days = sum(1 for x in days if x["amount_paise"] > 0)
    return {
        "month_year": month_year,
        "days": days,
        "first_weekday": date(y, m, 1).weekday(),
        "total_paise": total,
        "max_day_paise": max_amt,
        "active_days": active_days,
        "avg_day_paise": total // days_in_month if days_in_month else 0,
    }


def get_weekday_spending(
    repo: FinanceRepository, user_id: int, date_from: str, date_to: str
) -> list[dict[str, Any]]:
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    totals = [0] * 7
    counts = [0] * 7
    with repo.db.read() as conn:
        rows = conn.execute(
            """
            SELECT tx_date, amount_paise FROM transactions
            WHERE user_id = ? AND tx_type = 'expense' AND tx_date BETWEEN ? AND ?
            """,
            (user_id, date_from, date_to),
        ).fetchall()
    for r in rows:
        wd = date.fromisoformat(r["tx_date"]).weekday()
        totals[wd] += int(r["amount_paise"])
        counts[wd] += 1
    return [
        {"day": names[i], "amount_paise": totals[i], "tx_count": counts[i]}
        for i in range(7)
    ]


def get_top_merchants(
    repo: FinanceRepository, user_id: int, date_from: str, date_to: str, limit: int = 5
) -> list[dict[str, Any]]:
    with repo.db.read() as conn:
        rows = conn.execute(
            """
            SELECT MAX(title) AS title, SUM(amount_paise) AS total_paise, COUNT(*) AS cnt
            FROM transactions
            WHERE user_id = ? AND tx_type = 'expense' AND tx_date BETWEEN ? AND ?
            GROUP BY LOWER(TRIM(title))
            ORDER BY total_paise DESC
            LIMIT ?
            """,
            (user_id, date_from, date_to, limit),
        ).fetchall()
    return [
        {"title": r["title"], "amount_paise": int(r["total_paise"]), "tx_count": int(r["cnt"])}
        for r in rows
    ]


def compute_financial_health_score(
    repo: FinanceRepository,
    user_id: int,
    month_year: str,
    *,
    today: date | None = None,
    acc_sum: dict[str, int] | None = None,
    budgets: list[dict[str, Any]] | None = None,
    bills: list[dict[str, Any]] | None = None,
    goals: list[dict[str, Any]] | None = None,
    cashflow: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Transparent 0–100 Financial Health Score across 5 weighted pillars."""
    cf_map = {item["month_year"]: (int(item["income_paise"]), int(item["expense_paise"])) for item in (cashflow or [])}
    inc, exp = cf_map.get(month_year) or _month_totals(repo, user_id, month_year)
    acc = acc_sum if acc_sum is not None else get_account_summary(repo, user_id)
    budgets = budgets if budgets is not None else repo.get_budgets_with_spent(user_id, month_year, today=today)
    bills = bills if bills is not None else repo.list_bills(user_id, include_inactive=False, today=today)
    goals = goals if goals is not None else repo.list_goals(user_id, today=today)

    # 1. Savings Rate (35 pts): >=30% full score
    if inc > 0:
        sr = (inc - exp) * 100.0 / inc
        if sr >= 30:
            s_pts = 35
        elif sr >= 0:
            s_pts = int(round(sr / 30.0 * 35))
        else:
            s_pts = 0
        s_note = f"Savings rate is {sr:.1f}% (target: 20–30%+)."
    elif exp > 0:
        s_pts = 0
        s_note = "No income recorded yet this month."
    else:
        s_pts = 18
        s_note = "Add income & expense entries to calculate accurately."

    # 2. Budget Adherence (25 pts)
    if budgets:
        on_track = sum(1 for b in budgets if b["status"] == "on_track")
        warning = sum(1 for b in budgets if b["status"] == "warning")
        ratio = (on_track * 1.0 + warning * 0.6) / len(budgets)
        b_pts = int(round(ratio * 25))
        over_cnt = sum(1 for b in budgets if b["status"] == "exceeded")
        b_note = (
            f"{on_track}/{len(budgets)} budgets on track."
            if over_cnt == 0
            else f"{over_cnt} budget(s) exceeded this month."
        )
    else:
        b_pts = 14
        b_note = "No monthly budgets configured yet."

    # 3. Expense Stability vs 3-Month Prior Average (15 pts)
    prior_exps = [
        (cf_map[shift_month(month_year, -k)][1] if shift_month(month_year, -k) in cf_map else _month_totals(repo, user_id, shift_month(month_year, -k))[1])
        for k in (1, 2, 3)
    ]
    nonzero_prior = [x for x in prior_exps if x > 0]
    if nonzero_prior and exp > 0:
        avg_p = sum(nonzero_prior) / len(nonzero_prior)
        ratio = exp / avg_p
        if ratio <= 1.0:
            e_pts = 15
            e_note = f"Spending is {((1 - ratio) * 100):.0f}% below 3-month average."
        elif ratio <= 1.2:
            e_pts = int(round(15 - (ratio - 1.0) / 0.2 * 8))
            e_note = f"Spending is {((ratio - 1) * 100):.0f}% above 3-month average."
        else:
            e_pts = max(0, int(round(7 - (ratio - 1.2) / 0.3 * 7)))
            e_note = f"Spending spiked {((ratio - 1) * 100):.0f}% above recent average."
    else:
        e_pts = 10
        e_note = "More monthly history will refine stability scoring."

    # 4. Liquidity / Emergency Cushion & Credit Utilization (15 pts)
    monthly_ref = exp if exp > 0 else (int(sum(nonzero_prior) / len(nonzero_prior)) if nonzero_prior else 0)
    if monthly_ref > 0:
        months_cover = acc["liquid_paise"] / monthly_ref
        liq_pts = min(10, int(round(min(months_cover, 6.0) / 6.0 * 10)))
    else:
        months_cover = 0.0
        liq_pts = 6
    if acc["credit_limit_paise"] > 0:
        util = acc["credit_used_paise"] * 100.0 / acc["credit_limit_paise"]
        cc_pts = 5 if util <= 30 else (3 if util <= 60 else 1)
        l_note = f"{months_cover:.1f} mo liquid cover, {util:.0f}% credit utilization."
    else:
        cc_pts = 5
        l_note = f"{months_cover:.1f} months of liquid emergency coverage."
    l_pts = liq_pts + cc_pts

    # 5. Goal & Bill Discipline (10 pts)
    overdue = sum(1 for b in bills if b["status"] == "overdue")
    bill_pts = max(0, 5 - overdue * 2) if bills else 3
    if goals:
        avg_goal = sum(g["pct"] for g in goals) / len(goals)
        goal_pts = min(5, int(round(avg_goal / 100.0 * 5)) + (1 if avg_goal > 0 else 0))
        goal_pts = min(5, goal_pts)
    else:
        goal_pts = 2
    d_pts = bill_pts + goal_pts
    d_note = (
        f"{overdue} overdue bill(s); {len(goals)} active goal(s)."
        if overdue > 0
        else f"Zero overdue bills; {len(goals)} goal(s) actively tracked."
    )

    total = max(0, min(100, s_pts + b_pts + e_pts + l_pts + d_pts))
    if total >= 85:
        grade, label, color = "A+", "Excellent", "#10B981"
    elif total >= 75:
        grade, label, color = "A", "Strong", "#06B6D4"
    elif total >= 62:
        grade, label, color = "B", "Good", "#6366F1"
    elif total >= 48:
        grade, label, color = "C", "Fair", "#F59E0B"
    else:
        grade, label, color = "D", "Needs Attention", "#F43F5E"

    return {
        "score": total,
        "grade": grade,
        "label": label,
        "color": color,
        "pillars": [
            {"name": "Savings Rate", "score": s_pts, "max": 35, "note": s_note},
            {"name": "Budget Adherence", "score": b_pts, "max": 25, "note": b_note},
            {"name": "Expense Stability", "score": e_pts, "max": 15, "note": e_note},
            {"name": "Liquidity & Credit", "score": l_pts, "max": 15, "note": l_note},
            {"name": "Bill & Goal Discipline", "score": d_pts, "max": 10, "note": d_note},
        ],
    }


def generate_smart_insights(
    repo: FinanceRepository, user_id: int, month_year: str, *, today: date | None = None
) -> list[dict[str, str]]:
    """Produce accurate, data-grounded financial insights for the selected month."""
    insights: list[dict[str, str]] = []
    start, end, _ = get_month_bounds(month_year)
    p_ym = shift_month(month_year, -1)
    p_start, p_end, _ = get_month_bounds(p_ym)

    inc, exp = _month_totals(repo, user_id, month_year)
    p_inc, p_exp = _month_totals(repo, user_id, p_ym)

    if inc == 0 and exp == 0:
        return [
            {
                "level": "info",
                "title": "Start tracking this month",
                "detail": "Add your income and expenses to unlock personalized spending patterns, savings insights, and alerts.",
                "metric": "No data",
            }
        ]

    # 1. Savings Rate vs 20% benchmark (50/30/20 rule)
    if inc > 0:
        net = inc - exp
        sr = safe_pct(net, inc)
        if sr >= 25:
            insights.append(
                {
                    "level": "success",
                    "title": "Strong savings momentum",
                    "detail": f"You saved {format_inr(net, show_paise=False)} ({sr:.1f}% of income) in {month_label(month_year, short=True)}, beating the 20% benchmark.",
                    "metric": f"{sr:.1f}%",
                }
            )
        elif sr >= 0:
            insights.append(
                {
                    "level": "warning",
                    "title": "Room to boost savings",
                    "detail": f"Current savings rate is {sr:.1f}%. Setting aside an extra {format_inr(max(0, int(inc * 0.2) - net), show_paise=False)} hits the 20% guideline.",
                    "metric": f"{sr:.1f}%",
                }
            )
        else:
            insights.append(
                {
                    "level": "danger",
                    "title": "Spending exceeded income",
                    "detail": f"Outflow exceeded inflow by {format_inr(abs(net), show_paise=False)} this month. Review high-spend categories below.",
                    "metric": f"-{format_inr(abs(net), show_paise=False)}",
                }
            )

    # 2. Month-over-Month category spike or drop
    curr_cats = get_category_breakdown(repo, user_id, start, end, "expense")
    prev_cats = {c["name"]: c["amount_paise"] for c in get_category_breakdown(repo, user_id, p_start, p_end, "expense")}

    biggest_spike = None
    biggest_drop = None
    for c in curr_cats:
        prev_amt = prev_cats.get(c["name"], 0)
        if prev_amt >= 1_000_00:  # >= ₹1,000 baseline avoids noisy tiny spikes
            diff = c["amount_paise"] - prev_amt
            pct = safe_pct(diff, prev_amt)
            if diff >= 1_000_00 and (biggest_spike is None or diff > biggest_spike[0]):
                biggest_spike = (diff, pct, c["name"], c["amount_paise"], prev_amt)
            elif diff <= -1_000_00 and (biggest_drop is None or diff < biggest_drop[0]):
                biggest_drop = (diff, pct, c["name"], c["amount_paise"], prev_amt)

    if biggest_spike:
        diff, pct, name, cur_a, prev_a = biggest_spike
        insights.append(
            {
                "level": "warning",
                "title": f"{name} increased vs last month",
                "detail": f"Up {pct:.1f}% ({format_inr(cur_a, show_paise=False)} vs {format_inr(prev_a, show_paise=False)} in {month_label(p_ym, short=True)}).",
                "metric": f"+{pct:.0f}%",
            }
        )
    if biggest_drop:
        diff, pct, name, cur_a, prev_a = biggest_drop
        insights.append(
            {
                "level": "success",
                "title": f"Great cutback on {name}",
                "detail": f"Down {abs(pct):.1f}% — saved {format_inr(abs(diff), show_paise=False)} compared to {month_label(p_ym, short=True)}.",
                "metric": f"{pct:.0f}%",
            }
        )

    # 3. Top Expense Category dominance
    if curr_cats:
        top = curr_cats[0]
        insights.append(
            {
                "level": "info",
                "title": f"Largest expense: {top['name']}",
                "detail": f"Accounted for {top['pct']:.1f}% of monthly outflow ({format_inr(top['amount_paise'], show_paise=False)} across {top['tx_count']} transaction(s)).",
                "metric": f"{top['pct']:.1f}%",
            }
        )

    # 4. Fixed recurring commitment burden
    bills = repo.list_bills(user_id, include_inactive=False, today=today)
    if bills and inc > 0:
        monthly_fixed = sum(int(b["monthly_equiv_paise"]) for b in bills)
        fixed_pct = safe_pct(monthly_fixed, inc)
        insights.append(
            {
                "level": "warning" if fixed_pct > 55 else "info",
                "title": "Fixed recurring commitments",
                "detail": f"Active bills & SIPs average {format_inr(monthly_fixed, show_paise=False)}/month ({fixed_pct:.1f}% of this month's income).",
                "metric": f"{fixed_pct:.1f}%",
            }
        )

    # 5. Weekend vs Weekday spending habit
    wd = get_weekday_spending(repo, user_id, start, end)
    weekday_avg = sum(d["amount_paise"] for d in wd[:5]) / 5.0
    weekend_avg = sum(d["amount_paise"] for d in wd[5:]) / 2.0
    if weekend_avg > weekday_avg * 1.25 and weekend_avg > 500_00:
        ratio = safe_pct(int(weekend_avg - weekday_avg), int(max(1, weekday_avg)))
        insights.append(
            {
                "level": "info",
                "title": "Weekend spending pattern",
                "detail": f"Your average weekend day spend ({format_inr(int(weekend_avg), show_paise=False)}) is {ratio:.0f}% higher than weekdays.",
                "metric": f"+{ratio:.0f}%",
            }
        )

    # 6. Credit card utilization
    acc = get_account_summary(repo, user_id)
    if acc["credit_limit_paise"] > 0:
        util = safe_pct(acc["credit_used_paise"], acc["credit_limit_paise"])
        if util >= 30:
            insights.append(
                {
                    "level": "warning" if util < 60 else "danger",
                    "title": "Credit utilization watch",
                    "detail": f"Currently using {util:.1f}% of your {format_inr(acc['credit_limit_paise'], show_paise=False)} limit. Keeping below 30% protects credit score.",
                    "metric": f"{util:.0f}%",
                }
            )

    # 7. Overall MoM Expense Change
    if p_exp > 0 and exp > 0:
        pct = safe_pct(exp - p_exp, p_exp)
        if abs(pct) >= 5:
            insights.append(
                {
                    "level": "success" if pct < 0 else "info",
                    "title": "Monthly spending trend",
                    "detail": f"Total expenses are {'down' if pct < 0 else 'up'} {abs(pct):.1f}% vs {month_label(p_ym, short=True)} ({format_inr(p_exp, show_paise=False)}).",
                    "metric": f"{'+' if pct > 0 else ''}{pct:.1f}%",
                }
            )

    return insights[:6]
