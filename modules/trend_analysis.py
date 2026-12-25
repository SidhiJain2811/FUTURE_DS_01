from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from modules.data_cleaner import ensure_effective_mapping, parse_date_series, parse_numeric_series

FREQUENCY_OPTIONS = {
    "Daily": "D",
    "Weekly": "W",
    "Monthly": "ME",
    "Quarterly": "QE",
    "Yearly": "YE",
}


def analyze_trends(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> Dict[str, object]:
    """
    Analyze sales across daily, weekly, monthly, quarterly, and yearly frequencies
    with honest date-coverage guardrails for growth and seasonality claims.
    """
    eff = ensure_effective_mapping(df, mapping)
    date_col = eff.get("order_date")
    sales_col = eff.get("sales")

    if not date_col or date_col not in df.columns:
        return {"available": False, "reason": "No Order Date column mapped."}
    if not sales_col or sales_col not in df.columns:
        return {"available": False, "reason": "No Sales/Revenue column mapped."}
    if df.empty:
        return {"available": False, "reason": "No rows available under the current filters."}

    work = df.copy()
    work["_date"] = parse_date_series(work[date_col])
    work["_sales"] = parse_numeric_series(work[sales_col]).fillna(0.0)
    work = work[work["_date"].notna()].copy()

    if work.empty:
        return {"available": False, "reason": "No valid dates could be parsed from the Order Date column."}

    has_qty = bool(eff.get("quantity") and eff["quantity"] in work.columns)
    has_profit = bool(eff.get("profit") and eff["profit"] in work.columns)
    has_order_id = bool(eff.get("order_id") and eff["order_id"] in work.columns)

    if has_qty:
        work["_qty"] = parse_numeric_series(work[eff["quantity"]]).fillna(0.0)
    if has_profit:
        prof = parse_numeric_series(work[eff["profit"]])
        has_profit = bool(prof.notna().any())
        work["_profit"] = prof.fillna(0.0)

    min_date = work["_date"].min().normalize()
    max_date = work["_date"].max().normalize()
    span_days = int((max_date - min_date).days) + 1
    distinct_months = int(work["_date"].dt.to_period("M").nunique())
    distinct_quarters = int(work["_date"].dt.to_period("Q").nunique())
    distinct_years = int(work["_date"].dt.year.nunique())

    def _resample(freq: str) -> pd.DataFrame:
        indexed = work.set_index("_date").sort_index()
        agg = indexed.resample(freq)["_sales"].sum().to_frame(name="Revenue")
        if has_order_id:
            agg["Orders"] = indexed.resample(freq)[eff["order_id"]].nunique()
        else:
            agg["Orders"] = indexed.resample(freq)["_sales"].count()
        if has_qty:
            agg["Units Sold"] = indexed.resample(freq)["_qty"].sum()
        if has_profit:
            agg["Profit"] = indexed.resample(freq)["_profit"].sum()

        # Period-over-period growth % with div-by-zero protection
        prev = agg["Revenue"].shift(1)
        agg["Growth %"] = np.where((prev.notna()) & (prev != 0), ((agg["Revenue"] - prev) / prev.abs()) * 100.0, np.nan)
        agg = agg.reset_index().rename(columns={"_date": "Period"})

        if freq == "ME":
            agg["Label"] = agg["Period"].dt.strftime("%Y-%m")
        elif freq == "QE":
            agg["Label"] = agg["Period"].dt.to_period("Q").astype(str)
        elif freq == "YE":
            agg["Label"] = agg["Period"].dt.strftime("%Y")
        elif freq == "W":
            agg["Label"] = agg["Period"].dt.strftime("%Y-%m-%d")
        else:
            agg["Label"] = agg["Period"].dt.strftime("%Y-%m-%d")
        return agg

    daily = _resample("D")
    weekly = _resample("W")
    monthly = _resample("ME")
    quarterly = _resample("QE") if distinct_quarters >= 2 else pd.DataFrame()
    yearly = _resample("YE") if (distinct_years >= 2 or span_days >= 365) else pd.DataFrame()

    # Seasonality profile only when >= 12 distinct months exist
    has_seasonality = distinct_months >= 12
    seasonality = pd.DataFrame()
    if has_seasonality:
        work["_month_num"] = work["_date"].dt.month
        work["_month_name"] = work["_date"].dt.strftime("%b")
        seasonality = (
            work.groupby(["_month_num", "_month_name"], as_index=False)
            .agg(Total_Revenue=("_sales", "sum"), Months_Observed=("_date", lambda s: s.dt.to_period("M").nunique()))
            .sort_values("_month_num")
        )
        seasonality["Avg Monthly Revenue"] = np.where(
            seasonality["Months_Observed"] > 0,
            seasonality["Total_Revenue"] / seasonality["Months_Observed"],
            0.0,
        )
        seasonality = seasonality.rename(columns={"_month_name": "Month", "_month_num": "Month #", "Total_Revenue": "Total Revenue"})

    # Headline monthly growth summary (only when >= 2 active months)
    best_month = None
    worst_month = None
    overall_monthly_growth = None
    if len(monthly) >= 2:
        active_m = monthly[monthly["Revenue"] != 0]
        if not active_m.empty:
            best_month = active_m.loc[active_m["Revenue"].idxmax()].to_dict()
            worst_month = active_m.loc[active_m["Revenue"].idxmin()].to_dict()
        first_rev = float(monthly["Revenue"].iloc[0])
        last_rev = float(monthly["Revenue"].iloc[-1])
        if first_rev != 0:
            overall_monthly_growth = ((last_rev - first_rev) / abs(first_rev)) * 100.0

    # Day-of-week distribution when span >= 21 days
    dow_table = pd.DataFrame()
    if span_days >= 21:
        dow_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        work["_dow"] = work["_date"].dt.day_name()
        dow_table = (
            work.groupby("_dow", as_index=False)["_sales"]
            .sum()
            .rename(columns={"_dow": "Day", "_sales": "Revenue"})
        )
        dow_table["Day"] = pd.Categorical(dow_table["Day"], categories=dow_order, ordered=True)
        dow_table = dow_table.sort_values("Day").reset_index(drop=True)

    return {
        "available": True,
        "has_qty": has_qty,
        "has_profit": has_profit,
        "min_date": min_date,
        "max_date": max_date,
        "span_days": span_days,
        "distinct_months": distinct_months,
        "distinct_quarters": distinct_quarters,
        "distinct_years": distinct_years,
        "has_quarterly": not quarterly.empty,
        "has_yearly": not yearly.empty,
        "has_seasonality": has_seasonality,
        "has_yoy_seasonality": distinct_months >= 24,
        "daily": daily,
        "weekly": weekly,
        "monthly": monthly,
        "quarterly": quarterly,
        "yearly": yearly,
        "seasonality": seasonality,
        "dow_table": dow_table,
        "best_month": best_month,
        "worst_month": worst_month,
        "overall_monthly_growth": overall_monthly_growth,
    }
