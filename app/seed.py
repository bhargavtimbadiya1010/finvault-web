"""Realistic 12-month Indian INR demo data seeder for instant visual delight."""

from __future__ import annotations

import calendar
import random
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from app.config import DEMO_EMAIL, DEMO_NAME, DEMO_PASSWORD
from app.repository import FinanceRepository


def ensure_demo_user(repo: FinanceRepository, *, reference_date: date | None = None) -> dict:
    """Create and populate the Demo Account if missing; return public user dict."""
    existing = repo.get_user_by_email(DEMO_EMAIL)
    if existing:
        return existing

    user = repo.register_user(
        full_name=DEMO_NAME,
        email=DEMO_EMAIL,
        password=DEMO_PASSWORD,
        monthly_income_target_paise=1_25_000_00,  # ₹1,25,000
        seed_default_accounts=False,
        is_demo=True,
    )
    seed_user_demo_data(repo, user["id"], reference_date=reference_date)
    return repo.get_user(user["id"])


def seed_user_demo_data(
    repo: FinanceRepository, user_id: int, *, reference_date: date | None = None
) -> None:
    """Populate 12 months of deterministic, realistic Indian INR financial data."""
    today = reference_date or date.today()
    rng = random.Random(202612)

    # 1. Accounts (Realistic Indian banking setup)
    hdfc_id = repo.create_account(
        user_id, "HDFC Salary", "bank",
        institution="HDFC Bank", last4="4821",
        opening_balance_paise=2_45_000_00, color="#6366F1",
    )
    sbi_id = repo.create_account(
        user_id, "SBI Savings", "savings",
        institution="State Bank of India", last4="9034",
        opening_balance_paise=3_80_000_00, color="#10B981",
    )
    upi_id = repo.create_account(
        user_id, "GPay / UPI", "upi",
        institution="UPI Wallet", last4="7712",
        opening_balance_paise=18_500_00, color="#06B6D4",
    )
    cash_id = repo.create_account(
        user_id, "Cash Wallet", "cash",
        institution="Cash", last4="",
        opening_balance_paise=9_500_00, color="#F59E0B",
    )
    icici_cc_id = repo.create_account(
        user_id, "ICICI Amazon CC", "credit_card",
        institution="ICICI Bank", last4="6619",
        opening_balance_paise=-14_200_00,
        credit_limit_paise=1_50_000_00, color="#F43F5E",
    )
    groww_id = repo.create_account(
        user_id, "Groww MF / FD", "investment",
        institution="Groww", last4="",
        opening_balance_paise=4_10_000_00, color="#8B5CF6",
    )

    # Map category names
    cats = repo.list_categories(user_id)
    inc_cat = {c["name"]: c["id"] for c in cats if c["cat_type"] == "income"}
    exp_cat = {c["name"]: c["id"] for c in cats if c["cat_type"] == "expense"}

    def clamped_date(y: int, m: int, d: int) -> date:
        last_d = calendar.monthrange(y, m)[1]
        dt = date(y, m, min(d, last_d))
        return min(dt, today)

    # 2. Generate 12 months of realistic transactions (11 prior months + current month)
    for months_ago in range(11, -1, -1):
        base = date(today.year, today.month, 1) - relativedelta(months=months_ago)
        y, m = base.year, base.month
        is_current = months_ago == 0
        max_day = today.day if is_current else calendar.monthrange(y, m)[1]

        # Income: Salary (raises slightly halfway through year)
        salary_amt = 95_000_00 if months_ago >= 6 else 1_05_000_00
        if max_day >= 1:
            repo.create_transaction(
                user_id, hdfc_id, "income", salary_amt,
                "Monthly Salary — Infosys", clamped_date(y, m, 1).isoformat(),
                category_id=inc_cat["Salary"], notes="Direct NEFT salary credit", tags="salary",
            )

        # Freelance side-income (most months)
        if months_ago not in (2, 7) and max_day >= 12:
            fl_amt = rng.choice([12_000_00, 18_500_00, 22_000_00, 15_000_00, 28_000_00])
            repo.create_transaction(
                user_id, hdfc_id, "income", fl_amt,
                rng.choice(["UI Design Freelance", "Python Automation Gig", "Dashboard Consulting"]),
                clamped_date(y, m, rng.randint(10, min(20, max_day))).isoformat(),
                category_id=inc_cat["Freelance"], tags="freelance",
            )

        # Quarterly dividend / FD interest
        if m in (3, 6, 9, 12) and max_day >= 15:
            repo.create_transaction(
                user_id, sbi_id, "income", rng.choice([4_200_00, 6_850_00, 5_400_00]),
                "Quarterly FD Interest & Dividends", clamped_date(y, m, 14).isoformat(),
                category_id=inc_cat["Investments & Dividends"], tags="passive",
            )

        # Bonus during festive month (Oct/Nov)
        if m == 10 and max_day >= 22:
            repo.create_transaction(
                user_id, hdfc_id, "income", 35_000_00,
                "Diwali Performance Bonus", clamped_date(y, m, 22).isoformat(),
                category_id=inc_cat["Bonus & Gifts"], tags="bonus",
            )

        # Fixed Expenses
        fixed_entries = [
            (3, hdfc_id, 22_000_00, "House Rent — Satellite", "Rent & Housing", "rent"),
            (5, hdfc_id, 15_000_00, "Nifty 50 Index SIP", "SIP & Savings", "sip"),
            (6, upi_id, 2_350_00 + rng.randint(-200_00, 550_00), "Torrent Power Electricity", "Bills & Utilities", "utility"),
            (7, upi_id, 999_00, "JioFiber Broadband", "Mobile & Internet", "internet"),
            (8, icici_cc_id, 649_00, "Netflix Standard Plan", "Subscriptions", "subscription"),
            (9, icici_cc_id, 119_00, "Spotify Premium", "Subscriptions", "subscription"),
            (10, upi_id, 1_800_00, "Cult.fit Gym Membership", "Fitness & Gym", "gym"),
        ]
        for day_num, acc_id, amt, title, cname, tag in fixed_entries:
            if day_num <= max_day:
                repo.create_transaction(
                    user_id, acc_id, "expense", amt, title,
                    clamped_date(y, m, day_num).isoformat(),
                    category_id=exp_cat[cname], tags=tag, is_recurring=True,
                )

        # Groceries (3–4 times a month)
        for d in (4, 11, 18, 25):
            if d <= max_day:
                g_amt = rng.randint(1_400_00, 3_600_00)
                repo.create_transaction(
                    user_id, rng.choice([upi_id, icici_cc_id]), "expense", g_amt,
                    rng.choice(["DMart Grocery Haul", "Blinkit Essentials", "Reliance Smart Basket", "Fresh Sabzi Mandi"]),
                    clamped_date(y, m, d).isoformat(),
                    category_id=exp_cat["Groceries"], tags="groceries",
                )

        # Food & Dining (6–9 times a month)
        food_places = [
            "Swiggy Dinner Order", "Zomato Lunch Bowl", "Blue Tokai Coffee",
            "Gordhan Thal Family Dinner", "Honest Pav Bhaji", "South Indian Tiffin",
            "Weekend Pizza Night", "Chai Point Break",
        ]
        n_food = max(2, int(round(8 * max_day / 30)))
        for _ in range(n_food):
            d = rng.randint(1, max_day)
            f_amt = rng.randint(240_00, 1_850_00)
            repo.create_transaction(
                user_id, rng.choice([upi_id, cash_id, icici_cc_id]), "expense", f_amt,
                rng.choice(food_places), clamped_date(y, m, d).isoformat(),
                category_id=exp_cat["Food & Dining"], tags="dining",
            )

        # Transport & Fuel
        for d in (5, 13, 21, 27):
            if d <= max_day:
                repo.create_transaction(
                    user_id, rng.choice([upi_id, cash_id]), "expense",
                    rng.randint(450_00, 1_900_00),
                    rng.choice(["IndianOil Petrol Fill", "Uber Office Commute", "Metro Card Recharge"]),
                    clamped_date(y, m, d).isoformat(),
                    category_id=exp_cat["Transport & Fuel"], tags="transport",
                )

        # Shopping (varied; current month purposefully near/over budget to showcase alerts!)
        shop_count = 3 if is_current else rng.randint(1, 3)
        for _ in range(shop_count):
            d = rng.randint(1, max_day)
            s_amt = rng.randint(3_800_00, 5_600_00) if is_current else rng.randint(1_200_00, 6_500_00)
            repo.create_transaction(
                user_id, icici_cc_id, "expense", s_amt,
                rng.choice(["Amazon Electronics", "Myntra Apparel", "Decathlon Gear", "Apple Accessories"]),
                clamped_date(y, m, d).isoformat(),
                category_id=exp_cat["Shopping"], tags="shopping",
            )

        # Entertainment
        if max_day >= 12:
            repo.create_transaction(
                user_id, upi_id, "expense", rng.randint(600_00, 1_900_00),
                rng.choice(["BookMyShow IMAX Tickets", "Weekend Bowling", "Concert Pass"]),
                clamped_date(y, m, rng.randint(6, min(25, max_day))).isoformat(),
                category_id=exp_cat["Entertainment"], tags="fun",
            )

        # Occasional Health / Education / Travel
        if m in (2, 5, 8, 11) and max_day >= 16:
            repo.create_transaction(
                user_id, hdfc_id, "expense", rng.randint(1_100_00, 3_400_00),
                rng.choice(["Apollo Pharmacy", "Annual Health Checkup", "Dental Visit"]),
                clamped_date(y, m, 16).isoformat(),
                category_id=exp_cat["Health & Medical"], tags="health",
            )
        if m in (1, 4, 9) and max_day >= 19:
            repo.create_transaction(
                user_id, icici_cc_id, "expense", rng.choice([2_499_00, 4_999_00, 3_200_00]),
                rng.choice(["Udemy Python Mastery", "O'Reilly Books", "Cloud Certification"]),
                clamped_date(y, m, 19).isoformat(),
                category_id=exp_cat["Education"], tags="learning",
            )
        if m in (4, 10, 12) and max_day >= 14:
            repo.create_transaction(
                user_id, hdfc_id, "expense", rng.choice([9_500_00, 14_800_00, 8_200_00]),
                rng.choice(["Udaipur Weekend Trip", "Goa Flight Booking", "Mount Abu Resort"]),
                clamped_date(y, m, min(14, max_day)).isoformat(),
                category_id=exp_cat["Travel"], tags="travel",
            )

        # Realistic internal Transfers (NO double counting in income/expense!)
        if max_day >= 2:
            repo.create_transaction(
                user_id, hdfc_id, "transfer", 16_500_00,
                "Top-up GPay / UPI Wallet", clamped_date(y, m, 2).isoformat(),
                to_account_id=upi_id, tags="transfer",
            )
        if max_day >= 15:
            repo.create_transaction(
                user_id, hdfc_id, "transfer", 20_000_00,
                "Transfer to Groww Savings", clamped_date(y, m, 15).isoformat(),
                to_account_id=groww_id, tags="investment",
            )
        if max_day >= 20:
            repo.create_transaction(
                user_id, hdfc_id, "transfer", 18_500_00,
                "ICICI Credit Card Bill Payment", clamped_date(y, m, 20).isoformat(),
                to_account_id=icici_cc_id, tags="cc-payment",
            )
        if max_day >= 11:
            repo.create_transaction(
                user_id, hdfc_id, "transfer", 6_500_00,
                "ATM Cash Withdrawal", clamped_date(y, m, 11).isoformat(),
                to_account_id=cash_id, tags="atm",
            )

    # 3. Budgets for current & previous month
    curr_ym = today.strftime("%Y-%m")
    prev_ym = (date(today.year, today.month, 1) - relativedelta(months=1)).strftime("%Y-%m")
    budget_plan = [
        (None, 82_000_00),
        ("Food & Dining", 8_500_00),
        ("Groceries", 10_000_00),
        ("Rent & Housing", 22_000_00),
        ("Shopping", 10_000_00),
        ("Transport & Fuel", 5_500_00),
        ("Bills & Utilities", 3_500_00),
        ("Entertainment", 3_000_00),
        ("Subscriptions", 1_500_00),
    ]
    for ym in (prev_ym, curr_ym):
        for cname, lim in budget_plan:
            cid = None if cname is None else exp_cat[cname]
            repo.upsert_budget(user_id, cid, ym, lim)

    # 4. Savings Goals
    goals_spec = [
        ("Emergency Fund (6M)", 4_50_000_00, 3_12_000_00, (today + timedelta(days=210)).isoformat(), "#10B981", "shield", "6 months of essential living expenses."),
        ("MacBook Pro M4", 1_75_000_00, 1_18_000_00, (today + timedelta(days=120)).isoformat(), "#6366F1", "laptop", "Workstation upgrade for development."),
        ("Europe Summer Trip", 2_50_000_00, 92_000_00, (today + timedelta(days=340)).isoformat(), "#06B6D4", "plane", "Flights, stays & sightseeing fund."),
        ("Home Down Payment", 15_00_000_00, 6_40_000_00, (today + timedelta(days=900)).isoformat(), "#F59E0B", "home", "Long-term dream apartment corpus."),
    ]
    for title, tgt, curr, dl, color, icon, desc in goals_spec:
        repo.create_goal(
            user_id, title, tgt, current_paise=curr, deadline=dl,
            color=color, icon=icon, description=desc,
            initial_account_id=sbi_id,
            initial_note="Accumulated savings deposit",
            initial_date=(today - timedelta(days=15)).isoformat(),
        )

    # 5. Recurring Bills & Subscriptions (include 1 overdue & 2 due soon to demonstrate alerts!)
    bills_spec = [
        ("House Rent — Satellite", 22_000_00, "monthly", (today + relativedelta(months=1)).replace(day=3), "Rent & Housing", hdfc_id, 5),
        ("Torrent Power Electricity", 2_450_00, "monthly", today + timedelta(days=3), "Bills & Utilities", upi_id, 7),
        ("ICICI Car Insurance", 18_500_00, "yearly", today + timedelta(days=4), "Transport & Fuel", hdfc_id, 14),
        ("JioFiber Broadband", 999_00, "monthly", today - timedelta(days=2), "Mobile & Internet", upi_id, 5),
        ("Nifty 50 Index SIP", 15_000_00, "monthly", today + timedelta(days=12), "SIP & Savings", hdfc_id, 3),
        ("Netflix Standard Plan", 649_00, "monthly", today + timedelta(days=16), "Subscriptions", icici_cc_id, 3),
        ("Spotify Premium", 119_00, "monthly", today + timedelta(days=18), "Subscriptions", icici_cc_id, 3),
        ("Cult.fit Gym Membership", 1_800_00, "monthly", today + timedelta(days=20), "Fitness & Gym", upi_id, 5),
    ]
    for title, amt, freq, due_dt, cname, acc_id, remind in bills_spec:
        repo.create_bill(
            user_id, title, amt, freq, due_dt.isoformat(),
            category_id=exp_cat[cname], account_id=acc_id, auto_remind_days=remind,
        )

    # 6. Refresh smart alerts
    repo.refresh_alerts(user_id, month_year=curr_ym, today=today)
