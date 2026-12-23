"""Expense forecasting service using scikit-learn Ridge regression + weighted average."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
from sklearn.linear_model import Ridge

from app.money import safe_pct
from app.repository import FinanceRepository
from app.services.analytics import get_category_breakdown, get_month_bounds, get_monthly_cashflow, month_label, shift_month


def forecast_next_month_expense(
    repo: FinanceRepository,
    user_id: int,
    reference_month: str | None = None,
    *,
    lookback_months: int = 12,
) -> dict[str, Any]:
    """Forecast upcoming month's expenses using completed historical months."""
    ref_ym = reference_month or date.today().strftime("%Y-%m")
    # Use completed months strictly before current month if ref_ym is the live month
    today_ym = date.today().strftime("%Y-%m")
    if ref_ym >= today_ym:
        end_complete_ym = shift_month(today_ym, -1)
        target_ym = today_ym
    else:
        end_complete_ym = ref_ym
        target_ym = shift_month(ref_ym, 1)

    series = get_monthly_cashflow(repo, user_id, end_complete_ym, months=lookback_months)
    # Keep only months that actually have recorded expenses
    valid = [m for m in series if m["expense_paise"] > 0]

    if len(valid) < 3:
        avg = int(round(sum(m["expense_paise"] for m in valid) / len(valid))) if valid else 0
        return {
            "ready": False,
            "target_month": target_ym,
            "target_label": month_label(target_ym, short=True),
            "predicted_paise": avg,
            "low_paise": int(round(avg * 0.85)),
            "high_paise": int(round(avg * 1.15)),
            "trend_direction": "insufficient",
            "trend_pct": 0.0,
            "confidence": "Low (need 3+ months)",
            "method": "Historical Average (Insufficient data for ML)",
            "history": valid,
            "category_forecasts": [],
        }

    y = np.array([m["expense_paise"] for m in valid], dtype=np.float64)
    x = np.arange(len(y), dtype=np.float64).reshape(-1, 1)

    # Ridge linear regression prevents wild slope spikes on noisy small series
    model = Ridge(alpha=2.0)
    model.fit(x, y)
    ridge_pred = float(model.predict(np.array([[len(y)]]))[0])

    # Recency-weighted moving average (last up to 4 months)
    tail = y[-min(4, len(y)) :]
    weights = np.arange(1, len(tail) + 1, dtype=np.float64)
    wma_pred = float(np.sum(tail * weights) / np.sum(weights))

    # Blend 55% weighted moving average + 45% Ridge trend for stability + trend capture
    blended = max(0.0, 0.55 * wma_pred + 0.45 * max(0.0, ridge_pred))
    residuals = y - model.predict(x)
    std_err = float(np.std(residuals)) if len(y) > 2 else blended * 0.12
    band = max(blended * 0.08, min(blended * 0.35, std_err * 0.95))

    pred_paise = int(round(blended))
    low_paise = max(0, int(round(blended - band)))
    high_paise = int(round(blended + band))

    recent_avg = float(np.mean(y[-min(3, len(y)) :]))
    tr_pct = safe_pct(pred_paise - int(round(recent_avg)), max(1, int(round(recent_avg))))
    if tr_pct >= 4.0:
        direction = "rising"
    elif tr_pct <= -4.0:
        direction = "falling"
    else:
        direction = "stable"

    confidence = "High" if len(valid) >= 9 else ("Medium" if len(valid) >= 6 else "Moderate")

    # Top-5 category forecast (recency-weighted average over last 3–6 completed months)
    cat_colors: dict[str, str] = {}
    recent_months = valid[-min(6, len(valid)) :]
    cat_matrix: dict[str, list[int]] = {}
    for idx, m in enumerate(recent_months):
        s_iso, e_iso, _ = get_month_bounds(m["month_year"])
        for c in get_category_breakdown(repo, user_id, s_iso, e_iso, "expense"):
            if c["name"] not in cat_matrix:
                cat_matrix[c["name"]] = [0] * len(recent_months)
                cat_colors[c["name"]] = c["color"]
            cat_matrix[c["name"]][idx] = int(c["amount_paise"])

    cw = np.arange(1, len(recent_months) + 1, dtype=np.float64)
    cat_forecasts = []
    for name, vals in cat_matrix.items():
        arr = np.array(vals, dtype=np.float64)
        est = int(round(float(np.sum(arr * cw) / np.sum(cw))))
        if est > 0:
            cat_forecasts.append(
                {
                    "name": name,
                    "color": cat_colors.get(name, "#6366F1"),
                    "predicted_paise": est,
                    "last_month_paise": vals[-1],
                }
            )
    cat_forecasts.sort(key=lambda r: r["predicted_paise"], reverse=True)

    return {
        "ready": True,
        "target_month": target_ym,
        "target_label": month_label(target_ym, short=True),
        "predicted_paise": pred_paise,
        "low_paise": low_paise,
        "high_paise": high_paise,
        "trend_direction": direction,
        "trend_pct": tr_pct,
        "confidence": confidence,
        "method": "Ridge Regression + Weighted Moving Avg",
        "months_used": len(valid),
        "history": valid,
        "category_forecasts": cat_forecasts[:5],
    }
