from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from modules.data_cleaner import ensure_effective_mapping, parse_numeric_series


def analyze_categories(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> Dict[str, object]:
    """Compute category-level revenue, volume, share %, and optional profitability."""
    eff = ensure_effective_mapping(df, mapping)
    cat_col = eff.get("category")
    sales_col = eff.get("sales")

    if not cat_col or cat_col not in df.columns:
        return {"available": False, "reason": "No Category column mapped."}
    if not sales_col or sales_col not in df.columns:
        return {"available": False, "reason": "No Sales/Revenue column mapped."}
    if df.empty:
        return {"available": False, "reason": "No rows available under the current filters."}

    work = df.copy()
    work["_category"] = work[cat_col].fillna("Unspecified").astype(str)
    work["_sales"] = parse_numeric_series(work[sales_col]).fillna(0.0)

    has_qty = bool(eff.get("quantity") and eff["quantity"] in work.columns)
    has_profit = bool(eff.get("profit") and eff["profit"] in work.columns)
    has_order_id = bool(eff.get("order_id") and eff["order_id"] in work.columns)
    has_product = bool(eff.get("product_name") and eff["product_name"] in work.columns)

    if has_qty:
        work["_qty"] = parse_numeric_series(work[eff["quantity"]]).fillna(0.0)
    if has_profit:
        prof = parse_numeric_series(work[eff["profit"]])
        has_profit = bool(prof.notna().any())
        work["_profit"] = prof.fillna(0.0)

    grouped = work.groupby("_category", as_index=False).agg(Revenue=("_sales", "sum"))

    if has_order_id:
        grouped = grouped.merge(
            work.groupby("_category")[eff["order_id"]].nunique().rename("Orders"),
            on="_category",
            how="left",
        )
    else:
        grouped = grouped.merge(
            work.groupby("_category").size().rename("Orders"),
            on="_category",
            how="left",
        )

    if has_product:
        grouped = grouped.merge(
            work.groupby("_category")[eff["product_name"]].nunique().rename("Products"),
            on="_category",
            how="left",
        )

    if has_qty:
        grouped = grouped.merge(
            work.groupby("_category")["_qty"].sum().rename("Units Sold"),
            on="_category",
            how="left",
        )

    if has_profit:
        grouped = grouped.merge(
            work.groupby("_category")["_profit"].sum().rename("Profit"),
            on="_category",
            how="left",
        )
        grouped["Profit Margin %"] = np.where(
            grouped["Revenue"] != 0,
            (grouped["Profit"] / grouped["Revenue"]) * 100.0,
            np.nan,
        )

    grouped = grouped.rename(columns={"_category": "Category"})
    grouped["Avg Order Value"] = np.where(
        grouped["Orders"] > 0,
        grouped["Revenue"] / grouped["Orders"],
        np.nan,
    )
    grouped = grouped.sort_values("Revenue", ascending=False).reset_index(drop=True)

    total_rev = float(grouped["Revenue"].sum())
    grouped["Share %"] = (grouped["Revenue"] / total_rev * 100.0) if total_rev != 0 else 0.0

    best = grouped.iloc[0].to_dict() if not grouped.empty else None
    lowest = grouped.iloc[-1].to_dict() if not grouped.empty else None

    return {
        "available": True,
        "has_qty": has_qty,
        "has_profit": has_profit,
        "has_product": has_product,
        "category_count": int(len(grouped)),
        "total_revenue": total_rev,
        "table": grouped,
        "best_category": best,
        "lowest_category": lowest,
    }
