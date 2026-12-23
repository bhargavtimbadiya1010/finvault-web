"""End-to-end automated tests for FinVault Web (API, ledger, PG SQL translator, exports)."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

# Isolate test DB BEFORE importing app.main
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["SQLITE_PATH"] = str(Path(_TMP_DIR.name) / "test_finvault.db")
os.environ.pop("DATABASE_URL", None)
os.environ["COOKIE_SECURE"] = "false"

from app.database import _translate_sql_for_pg
from app.main import app
from app.money import format_inr, parse_amount_to_paise
from app.repository import advance_due_date


class TestMoneyAndTranslator(unittest.TestCase):
    def test_exact_inr_parsing_and_formatting(self):
        self.assertEqual(parse_amount_to_paise("1,54,827.55"), 15482755)
        self.assertEqual(parse_amount_to_paise("₹2,500"), 250000)
        self.assertEqual(format_inr(154827400, show_paise=True), "₹15,48,274.00")
        self.assertEqual(format_inr(-50025, show_paise=True), "-₹500.25")

    def test_pg_sql_translator(self):
        sql, ret = _translate_sql_for_pg(
            "INSERT INTO transactions (user_id, title) VALUES (?, 'LIKE test?')"
        )
        self.assertTrue(ret)
        self.assertIn("RETURNING id", sql)
        self.assertIn("VALUES (%s, 'LIKE test?')", sql)

        sql2, ret2 = _translate_sql_for_pg(
            "SELECT * FROM transactions WHERE title LIKE ? AND IFNULL(notes, '') != ''"
        )
        self.assertFalse(ret2)
        self.assertIn("ILIKE %s", sql2)
        self.assertIn("COALESCE(notes, '')", sql2)

        sql3, ret3 = _translate_sql_for_pg(
            "INSERT OR IGNORE INTO alerts (user_id, dedupe_key) VALUES (?, ?)"
        )
        self.assertFalse(ret3)
        self.assertIn("ON CONFLICT DO NOTHING", sql3)
        self.assertNotIn("OR IGNORE", sql3)

        sql4, ret4 = _translate_sql_for_pg(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES (?, ?)"
        )
        self.assertFalse(ret4)
        self.assertIn("ON CONFLICT (key) DO UPDATE", sql4)

    def test_month_end_bill_anchor(self):
        nxt = advance_due_date(date(2026, 1, 31), "monthly", 31)
        self.assertEqual(nxt, date(2026, 2, 28))
        nxt2 = advance_due_date(nxt, "monthly", 31)
        self.assertEqual(nxt2, date(2026, 3, 31))


class TestFinVaultWebAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cm = TestClient(app)
        cls.client = cls.cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.cm.__exit__(None, None, None)

    def test_health_and_static_shell(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")
        self.assertEqual(r.json()["backend"], "sqlite")

        for path in ("/", "/manifest.json", "/sw.js", "/static/finvault_logo.svg",
                     "/static/css/styles.css", "/static/js/icons.js",
                     "/static/js/datepicker.js", "/static/js/charts.js",
                     "/static/js/app.js"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Failed GET {path}")

        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta["demo_name"], "Bhargav Patel")
        self.assertEqual(meta["demo_email"], "demo@finvault.in")

    def test_auth_required_without_cookie(self):
        c = TestClient(app)
        self.assertEqual(c.get("/api/dashboard").status_code, 401)
        self.assertEqual(c.get("/api/transactions").status_code, 401)

    def test_full_user_lifecycle_isolation_and_features(self):
        c1 = TestClient(app)
        c2 = TestClient(app)

        # Register User 1
        r1 = c1.post("/api/auth/register", json={
            "full_name": "Test User One",
            "email": "user1@example.com",
            "password": "Password123",
            "monthly_income_target": "80000",
        })
        self.assertEqual(r1.status_code, 200)

        # Register User 2 (isolation check)
        r2 = c2.post("/api/auth/register", json={
            "full_name": "Test User Two",
            "email": "user2@example.com",
            "password": "Password123",
        })
        self.assertEqual(r2.status_code, 200)

        accs = c1.get("/api/accounts").json()["accounts"]
        bank = next(a for a in accs if a["name"] == "Primary Bank")
        upi = next(a for a in accs if a["name"] == "UPI Wallet")
        cats = c1.get("/api/categories").json()["categories"]
        salary_cat = next(c for c in cats if c["name"] == "Salary")
        food_cat = next(c for c in cats if c["name"] == "Food & Dining")

        today = date.today().isoformat()
        ym = today[:7]

        # Income + Expense + Transfer
        self.assertEqual(c1.post("/api/transactions", json={
            "account_id": bank["id"], "tx_type": "income", "amount": "50000.50",
            "title": "Salary", "tx_date": today, "category_id": salary_cat["id"],
        }).status_code, 200)
        exp_id = c1.post("/api/transactions", json={
            "account_id": bank["id"], "tx_type": "expense", "amount": "1250.25",
            "title": "Swiggy Dinner", "tx_date": today, "category_id": food_cat["id"],
        }).json()["id"]
        self.assertEqual(c1.post("/api/transactions", json={
            "account_id": bank["id"], "tx_type": "transfer", "amount": "5000",
            "title": "UPI Top-Up", "tx_date": today, "to_account_id": upi["id"],
        }).status_code, 200)

        # User 2 must NOT see User 1's transactions
        u2_tx = c2.get("/api/transactions").json()
        self.assertEqual(u2_tx["total"], 0)
        self.assertEqual(c2.get(f"/api/transactions/{exp_id}").status_code, 400)

        # Verify exact balances & transfer neutrality
        accs_after = {a["name"]: a["balance_paise"] for a in c1.get("/api/accounts").json()["accounts"]}
        self.assertEqual(accs_after["Primary Bank"], 5000050 - 125025 - 500000)
        self.assertEqual(accs_after["UPI Wallet"], 500000)

        dash = c1.get(f"/api/dashboard?month={ym}").json()
        self.assertEqual(dash["kpis"]["income_paise"], 5000050)
        self.assertEqual(dash["kpis"]["expense_paise"], 125025)

        # Delete & Undo restore
        deleted = c1.delete(f"/api/transactions/{exp_id}").json()["deleted"]
        restored = c1.post("/api/transactions/restore", json=deleted)
        self.assertEqual(restored.status_code, 200)

        # Budget + stale alert cleanup on delete
        self.assertEqual(c1.post("/api/budgets", json={
            "category_id": food_cat["id"], "month_year": ym, "limit": "1000",
        }).status_code, 200)
        alerts_before = c1.get(f"/api/alerts?month={ym}").json()["alerts"]
        self.assertTrue(any("Budget Exceeded" in a["title"] for a in alerts_before))
        b_id = c1.get(f"/api/budgets?month={ym}").json()["budgets"][0]["id"]
        c1.delete(f"/api/budgets/{b_id}")
        alerts_after = c1.get(f"/api/alerts?month={ym}").json()["alerts"]
        self.assertFalse(any(f"budget_100_{b_id}_" in a["dedupe_key"] for a in alerts_after))

        # Goal initial deposit tracking + contribute + withdraw
        gid = c1.post("/api/goals", json={
            "title": "Trip Fund", "target": "50000", "current": "10000",
        }).json()["id"]
        contribs = c1.get(f"/api/goals/{gid}/contributions").json()["contributions"]
        self.assertEqual(len(contribs), 1)
        self.assertEqual(contribs[0]["amount_paise"], 1000000)
        c1.post(f"/api/goals/{gid}/adjust", json={"mode": "deposit", "amount": "5000"})
        c1.post(f"/api/goals/{gid}/adjust", json={"mode": "withdraw", "amount": "2000"})
        goal_now = next(g for g in c1.get("/api/goals").json()["goals"] if g["id"] == gid)
        self.assertEqual(goal_now["current_paise"], 1300000)

        # Bill create & pay
        bid = c1.post("/api/bills", json={
            "title": "Internet", "amount": "999", "frequency": "monthly",
            "next_due_date": today, "category_id": food_cat["id"], "account_id": bank["id"],
        }).json()["id"]
        pay_res = c1.post(f"/api/bills/{bid}/pay")
        self.assertEqual(pay_res.status_code, 200)

        # CSV Import Preview + Commit + Duplicate Skip
        csv_bytes = b"Date,Description,Amount\n2026-11-05,Zomato Order,-450.50\n2026-11-06,Bonus Credit,2500\n"
        prev = c1.post(
            "/api/transactions/import/preview",
            files={"file": ("stmt.csv", csv_bytes, "text/csv")},
        )
        self.assertEqual(prev.status_code, 200)
        pv_data = prev.json()
        self.assertEqual(pv_data["row_count"], 2)
        cm = c1.post("/api/transactions/import/commit", json={
            "account_id": bank["id"], "rows": pv_data["raw_rows"], "mapping": pv_data["mapping"],
        }).json()
        self.assertEqual(cm["imported"], 2)
        cm2 = c1.post("/api/transactions/import/commit", json={
            "account_id": bank["id"], "rows": pv_data["raw_rows"], "mapping": pv_data["mapping"],
        }).json()
        self.assertEqual(cm2["imported"], 0)
        self.assertEqual(cm2["skipped"], 2)

        # Audit must pass with 0 drift
        aud = c1.post("/api/audit").json()
        self.assertTrue(aud["db_ok"])
        self.assertTrue(aud["ledger"]["ok"])

        # Reports: PDF, Excel (with live formula), CSV, Backup
        pdf = c1.get(f"/api/reports/pdf?month={ym}")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))

        xlsx = c1.get(f"/api/reports/excel?month={ym}")
        self.assertEqual(xlsx.status_code, 200)
        wb = load_workbook(io.BytesIO(xlsx.content), data_only=False)
        self.assertEqual(wb.sheetnames, ["Summary", "Transactions", "Budgets", "Goals", "Accounts"])
        self.assertEqual(wb["Summary"]["C13"].value, "=C11-C12")

        csv_out = c1.get(f"/api/reports/csv?month={ym}")
        self.assertEqual(csv_out.status_code, 200)
        self.assertIn("Swiggy Dinner", csv_out.content.decode("utf-8-sig"))

        bak = c1.get("/api/reports/backup")
        self.assertEqual(bak.status_code, 200)
        self.assertTrue(bak.content.startswith(b"SQLite format 3"))

    def test_demo_account_and_analytics_forecast(self):
        c = TestClient(app)
        res = c.post("/api/auth/demo")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["user"]["full_name"], "Bhargav Patel")
        ym = date.today().strftime("%Y-%m")
        an = c.get(f"/api/analytics?month={ym}&months=12").json()
        self.assertTrue(an["forecast"]["ready"])
        self.assertGreater(an["forecast"]["predicted_paise"], 0)
        self.assertGreaterEqual(len(an["insights"]), 1)
        self.assertEqual(len(an["health"]["pillars"]), 5)


if __name__ == "__main__":
    unittest.main()
