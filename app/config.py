"""Central configuration, paths, environment settings, and default seed definitions."""

from __future__ import annotations

import os
from pathlib import Path

from app import APP_NAME, APP_TAGLINE, APP_VERSION  # noqa: F401

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("SQLITE_PATH", str(DATA_DIR / "finvault.db")))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SESSION_SECRET = os.environ.get("SESSION_SECRET", "").strip() or "finvault-local-dev-secret-change-in-prod"
COOKIE_NAME = "finvault_session"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "").lower() in ("1", "true", "yes") or bool(os.environ.get("RENDER"))
SESSION_MAX_AGE = 60 * 60 * 24 * 14  # 14 days

CURRENCY_SYMBOL = "₹"
CURRENCY_CODE = "INR"

ACCOUNT_TYPES = [
    ("bank", "Bank Account"),
    ("upi", "UPI Wallet"),
    ("cash", "Cash Wallet"),
    ("credit_card", "Credit Card"),
    ("investment", "Investment / FD"),
    ("savings", "Savings Account"),
]

ACCOUNT_TYPE_LABELS = dict(ACCOUNT_TYPES)

FREQUENCIES = [
    ("weekly", "Weekly"),
    ("monthly", "Monthly"),
    ("quarterly", "Quarterly"),
    ("yearly", "Yearly"),
]

FREQUENCY_LABELS = dict(FREQUENCIES)

COLOR_PALETTE = [
    "#6366F1", "#8B5CF6", "#EC4899", "#F43F5E",
    "#F97316", "#F59E0B", "#EAB308", "#84CC16",
    "#10B981", "#14B8A6", "#06B6D4", "#3B82F6",
    "#64748B", "#0EA5E9", "#D946EF", "#EF4444",
]

CATEGORY_ICONS = [
    "briefcase", "laptop", "trending_up", "gift", "wallet",
    "utensils", "shopping_bag", "car", "home", "zap",
    "heart", "film", "graduation_cap", "plane", "repeat",
    "shield", "smartphone", "coffee", "dumbbell", "tag",
]

DEFAULT_CATEGORIES = [
    # Income categories
    ("Salary", "income", "briefcase", "#10B981"),
    ("Freelance", "income", "laptop", "#06B6D4"),
    ("Investments & Dividends", "income", "trending_up", "#6366F1"),
    ("Bonus & Gifts", "income", "gift", "#F59E0B"),
    ("Other Income", "income", "wallet", "#14B8A6"),
    # Expense categories
    ("Food & Dining", "expense", "utensils", "#F43F5E"),
    ("Groceries", "expense", "shopping_bag", "#F97316"),
    ("Rent & Housing", "expense", "home", "#8B5CF6"),
    ("Transport & Fuel", "expense", "car", "#3B82F6"),
    ("Bills & Utilities", "expense", "zap", "#EAB308"),
    ("Shopping", "expense", "shopping_bag", "#EC4899"),
    ("Entertainment", "expense", "film", "#D946EF"),
    ("Health & Medical", "expense", "heart", "#EF4444"),
    ("Education", "expense", "graduation_cap", "#0EA5E9"),
    ("Travel", "expense", "plane", "#14B8A6"),
    ("Subscriptions", "expense", "repeat", "#6366F1"),
    ("SIP & Savings", "expense", "shield", "#10B981"),
    ("Mobile & Internet", "expense", "smartphone", "#64748B"),
    ("Fitness & Gym", "expense", "dumbbell", "#84CC16"),
    ("Other Expense", "expense", "tag", "#94A3B8"),
]

DEMO_EMAIL = "demo@finvault.in"
DEMO_PASSWORD = "Demo@2026"
DEMO_NAME = "Bhargav Patel"
