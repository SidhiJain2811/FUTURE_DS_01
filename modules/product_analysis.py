from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from modules.data_cleaner import ensure_effective_mapping, parse_numeric_series


def analyze_products(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    top_n: int = 10,
) -> Dict[str, object]:
    """Compute product-level rankings, revenue contribution, and optional profitability."""
    eff = ensure_effective_mapping(df, mapping)
    prod_col = eff.get("product_name")
    sales_col = eff.get("sales")

    if not prod_col or prod_col not in df.columns:
        return {"available": False, "reason": "No Product Name column mapped."}
    if not sales_col or sales_col not in df.columns:
        return {"available": False, "reason": "No Sales/Revenue column mapped."}
    if df.empty:
        return {"available": False, "reason": "No rows available under the current filters."}

    work = df.copy()
    work["_product"] = work[prod_col].fillna("Unspecified").astype(str)
    work["_sales"] = parse_numeric_series(work[sales_col]).fillna(0.0)

    has_qty = bool(eff.get("quantity") and eff["quantity"] in work.columns)
    has_profit = bool(eff.get("profit") and eff["profit"] in work.columns)
    has_order_id = bool(eff.get("order_id") and eff["order_id"] in work.columns)
    has_cat = bool(eff.get("category") and eff["category"] in work.columns)

    if has_qty:
        work["_qty"] = parse_numeric_series(work[eff["quantity"]]).fillna(0.0)
    if has_profit:
        profit_raw = parse_numeric_series(work[eff["profit"]])
        has_profit = bool(profit_raw.notna().any())
        work["_profit"] = profit_raw.fillna(0.0)

    grouped = work.groupby("_product", as_index=False).agg(Revenue=("_sales", "sum"))

    if has_order_id:
        orders = work.groupby("_product")[eff["order_id"]].nunique().rename("Orders")
    else:
        orders = work.groupby("_product").size().rename("Orders")
    grouped = grouped.merge(orders, on="_product", how="left")

    if has_qty:
        qty_agg = work.groupby("_product")["_qty"].sum().rename("Units Sold")
        grouped = grouped.merge(qty_agg, on="_product", how="left")
        grouped["Avg Selling Price"] = np.where(
            grouped["Units Sold"] != 0,
            grouped["Revenue"] / grouped["Units Sold"],
            np.nan,
        )

    if has_profit:
        prof_agg = work.groupby("_product")["_profit"].sum().rename("Profit")
        grouped = grouped.merge(prof_agg, on="_product", how="left")
        grouped["Profit Margin %"] = np.where(
            grouped["Revenue"] != 0,
            (grouped["Profit"] / grouped["Revenue"]) * 100.0,
            np.nan,
        )

    if has_cat:
        # Pick the most common category for each product
        cat_mode = (
            work.groupby("_product")[eff["category"]]
            .agg(lambda s: s.dropna().astype(str).mode().iloc[0] if not s.dropna().empty else "Unspecified")
            .rename("Category")
        )
        grouped = grouped.merge(cat_mode, on="_product", how="left")

    grouped = grouped.rename(columns={"_product": "Product"})
    grouped = grouped.sort_values("Revenue", ascending=False).reset_index(drop=True)

    total_rev = float(grouped["Revenue"].sum())
    if total_rev != 0:
        grouped["Revenue Share %"] = (grouped["Revenue"] / total_rev) * 100.0
    else:
        grouped["Revenue Share %"] = 0.0
    grouped["Cumulative Share %"] = grouped["Revenue Share %"].cumsum()

    top_revenue = grouped.head(top_n).copy()
    bottom_revenue = grouped.sort_values("Revenue", ascending=True).head(top_n).copy()
    top_units = (
        grouped.sort_values("Units Sold", ascending=False).head(top_n).copy()
        if has_qty
        else pd.DataFrame()
    )
    unprofitable = (
        grouped[grouped["Profit"] < 0].sort_values("Profit", ascending=True).copy()
        if has_profit
        else pd.DataFrame()
    )

    pareto_80_count = int((grouped["Cumulative Share %"] <= 80.0).sum())
    if pareto_80_count == 0 and len(grouped) > 0:
        pareto_80_count = 1
    elif pareto_80_count < len(grouped) and grouped["Cumulative Share %"].iloc[pareto_80_count - 1] < 80.0:
        pareto_80_count += 1

    return {
        "available": True,
        "has_qty": has_qty,
        "has_profit": has_profit,
        "has_category": has_cat,
        "product_count": int(len(grouped)),
        "total_revenue": total_rev,
        "table": grouped,
        "top_revenue": top_revenue,
        "top_units": top_units,
        "bottom_revenue": bottom_revenue,
        "unprofitable": unprofitable,
        "pareto_80_count": pareto_80_count,
    }
