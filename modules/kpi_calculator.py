from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd

from modules.data_cleaner import ensure_effective_mapping, parse_date_series, parse_numeric_series


@dataclass
class KPIResult:
    key: str
    label: str
    value: Optional[float]
    available: bool
    formula: str
    kind: str  # "currency" | "integer" | "percent"
    note: str = ""
    unavailable_reason: str = ""


def _safe_div(numerator: float, denominator: float) -> Optional[float]:
    if denominator == 0 or pd.isna(denominator) or pd.isna(numerator):
        return None
    return float(numerator / denominator)


def _get_numeric(df: pd.DataFrame, col: Optional[str]) -> Optional[pd.Series]:
    if not col or col not in df.columns:
        return None
    return parse_numeric_series(df[col])


def apply_filters(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    date_range: Optional[Tuple[pd.Timestamp, pd.Timestamp]] = None,
    products: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    regions: Optional[List[str]] = None,
) -> pd.DataFrame:
    """Filter dataset by active sidebar/page selections without mutating the source."""
    eff = ensure_effective_mapping(df, mapping)
    out = df.copy()

    date_col = eff.get("order_date")
    if date_range and date_col and date_col in out.columns:
        start_dt, end_dt = date_range
        parsed = parse_date_series(out[date_col])
        mask = parsed.between(pd.Timestamp(start_dt), pd.Timestamp(end_dt) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))
        out = out[mask]

    if products:
        prod_col = eff.get("product_name")
        if prod_col and prod_col in out.columns:
            out = out[out[prod_col].astype(str).isin(products)]

    if categories:
        cat_col = eff.get("category")
        if cat_col and cat_col in out.columns:
            out = out[out[cat_col].astype(str).isin(categories)]

    if regions:
        reg_col = eff.get("region")
        if reg_col and reg_col in out.columns:
            out = out[out[reg_col].astype(str).isin(regions)]

    return out


def calculate_kpis(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> Dict[str, KPIResult]:
    """Calculate core sales KPIs purely from actual data, with explicit formulas and guards."""
    eff = ensure_effective_mapping(df, mapping)
    sales_s = _get_numeric(df, eff.get("sales"))
    qty_s = _get_numeric(df, eff.get("quantity"))
    price_s = _get_numeric(df, eff.get("unit_price"))
    profit_s = _get_numeric(df, eff.get("profit"))
    order_col = eff.get("order_id") if eff.get("order_id") in df.columns else None

    kpis: Dict[str, KPIResult] = {}

    # Total Revenue
    if sales_s is not None and sales_s.notna().any():
        total_revenue = float(sales_s.sum(skipna=True))
        note = "Derived from Quantity × Unit Price." if eff.get("sales") == "Derived_Sales" else ""
        kpis["total_revenue"] = KPIResult(
            key="total_revenue",
            label="Total Revenue",
            value=total_revenue,
            available=True,
            formula="SUM(Sales)",
            kind="currency",
            note=note,
        )
    else:
        total_revenue = None
        kpis["total_revenue"] = KPIResult(
            key="total_revenue",
            label="Total Revenue",
            value=None,
            available=False,
            formula="SUM(Sales)",
            kind="currency",
            unavailable_reason="No Sales/Revenue column mapped.",
        )

    # Total Orders
    if len(df) == 0:
        total_orders = 0
        kpis["total_orders"] = KPIResult(
            key="total_orders",
            label="Total Orders",
            value=0.0,
            available=True,
            formula="COUNT_DISTINCT(Order ID)" if order_col else "COUNT(Rows)",
            kind="integer",
            note="No rows match current filters.",
        )
    elif order_col:
        non_null_ids = df[order_col].dropna()
        total_orders = int(non_null_ids.nunique())
        kpis["total_orders"] = KPIResult(
            key="total_orders",
            label="Total Orders",
            value=float(total_orders),
            available=True,
            formula="COUNT_DISTINCT(Order ID)",
            kind="integer",
            note="" if int(df[order_col].isna().sum()) == 0 else f"{int(df[order_col].isna().sum())} row(s) missing Order ID.",
        )
    else:
        total_orders = int(len(df))
        kpis["total_orders"] = KPIResult(
            key="total_orders",
            label="Total Orders",
            value=float(total_orders),
            available=True,
            formula="COUNT(Rows)",
            kind="integer",
            note="No Order ID mapped; each row is counted as one order line.",
        )

    # Total Units Sold
    if qty_s is not None and qty_s.notna().any():
        total_units = float(qty_s.sum(skipna=True))
        kpis["total_units"] = KPIResult(
            key="total_units",
            label="Total Units Sold",
            value=total_units,
            available=True,
            formula="SUM(Quantity)",
            kind="integer",
        )
    else:
        total_units = None
        kpis["total_units"] = KPIResult(
            key="total_units",
            label="Total Units Sold",
            value=None,
            available=False,
            formula="SUM(Quantity)",
            kind="integer",
            unavailable_reason="No Quantity column mapped.",
        )

    # Total Profit (only when mapped and has numeric data)
    if profit_s is not None and profit_s.notna().any():
        total_profit = float(profit_s.sum(skipna=True))
        kpis["total_profit"] = KPIResult(
            key="total_profit",
            label="Total Profit",
            value=total_profit,
            available=True,
            formula="SUM(Profit)",
            kind="currency",
        )
    else:
        total_profit = None
        kpis["total_profit"] = KPIResult(
            key="total_profit",
            label="Total Profit",
            value=None,
            available=False,
            formula="SUM(Profit)",
            kind="currency",
            unavailable_reason="No Profit column provided in dataset.",
        )

    # Average Order Value
    if total_revenue is not None and total_orders > 0:
        aov = _safe_div(total_revenue, float(total_orders))
        kpis["aov"] = KPIResult(
            key="aov",
            label="Average Order Value",
            value=aov,
            available=aov is not None,
            formula="Total Revenue / Total Orders",
            kind="currency",
        )
    else:
        kpis["aov"] = KPIResult(
            key="aov",
            label="Average Order Value",
            value=None,
            available=False,
            formula="Total Revenue / Total Orders",
            kind="currency",
            unavailable_reason="Requires Revenue data and at least one order.",
        )

    # Average Selling Price
    if total_revenue is not None and total_units is not None and total_units != 0:
        asp = _safe_div(total_revenue, total_units)
        kpis["asp"] = KPIResult(
            key="asp",
            label="Average Selling Price",
            value=asp,
            available=asp is not None,
            formula="Total Revenue / Total Units Sold",
            kind="currency",
        )
    elif price_s is not None and price_s.notna().any():
        kpis["asp"] = KPIResult(
            key="asp",
            label="Average Selling Price",
            value=float(price_s.mean(skipna=True)),
            available=True,
            formula="MEAN(Unit Price)",
            kind="currency",
            note="Simple mean of Unit Price (Quantity or Sales missing).",
        )
    else:
        kpis["asp"] = KPIResult(
            key="asp",
            label="Average Selling Price",
            value=None,
            available=False,
            formula="Total Revenue / Total Units Sold",
            kind="currency",
            unavailable_reason="Requires Revenue and Quantity (or Unit Price).",
        )

    # Profit Margin
    if total_profit is not None and total_revenue is not None and total_revenue != 0:
        margin = _safe_div(total_profit * 100.0, total_revenue)
        kpis["profit_margin"] = KPIResult(
            key="profit_margin",
            label="Profit Margin",
            value=margin,
            available=margin is not None,
            formula="(Total Profit / Total Revenue) × 100",
            kind="percent",
        )
    else:
        reason = (
            "No Profit column provided in dataset."
            if total_profit is None
            else "Requires non-zero Total Revenue."
        )
        kpis["profit_margin"] = KPIResult(
            key="profit_margin",
            label="Profit Margin",
            value=None,
            available=False,
            formula="(Total Profit / Total Revenue) × 100",
            kind="percent",
            unavailable_reason=reason,
        )

    return kpis


def compare_periods(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    period_a: Tuple[pd.Timestamp, pd.Timestamp],
    period_b: Tuple[pd.Timestamp, pd.Timestamp],
) -> Optional[pd.DataFrame]:
    """Compare KPIs between Period A (baseline) and Period B (comparison)."""
    eff = ensure_effective_mapping(df, mapping)
    if not eff.get("order_date") or eff["order_date"] not in df.columns:
        return None

    df_a = apply_filters(df, eff, date_range=period_a)
    df_b = apply_filters(df, eff, date_range=period_b)
    kpis_a = calculate_kpis(df_a, eff)
    kpis_b = calculate_kpis(df_b, eff)

    rows = []
    for key in ("total_revenue", "total_orders", "total_units", "total_profit", "aov", "asp", "profit_margin"):
        ka, kb = kpis_a[key], kpis_b[key]
        if not (ka.available or kb.available):
            continue
        va = ka.value if ka.available else None
        vb = kb.value if kb.available else None
        diff = (vb - va) if (va is not None and vb is not None) else None
        pct = None
        if diff is not None and va not in (None, 0):
            if ka.kind == "percent":
                pct = diff  # percentage point delta handled cleanly in display
            else:
                pct = (diff / abs(va)) * 100.0
        rows.append(
            {
                "key": key,
                "Metric": ka.label,
                "kind": ka.kind,
                "Period A": va,
                "Period B": vb,
                "Change": diff,
                "Change %": pct,
            }
        )
    return pd.DataFrame(rows) if rows else None


def get_dataset_date_bounds(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
) -> Optional[Tuple[pd.Timestamp, pd.Timestamp]]:
    date_col = mapping.get("order_date")
    if not date_col or date_col not in df.columns:
        return None
    parsed = parse_date_series(df[date_col]).dropna()
    if parsed.empty:
        return None
    return parsed.min().normalize(), parsed.max().normalize()
