from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from modules.data_cleaner import ensure_effective_mapping, parse_numeric_series

US_STATE_TO_CODE = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI",
    "wyoming": "WY", "district of columbia": "DC",
}
US_STATE_CODES = set(US_STATE_TO_CODE.values())


def _aggregate_geo(
    df: pd.DataFrame,
    geo_col: str,
    label_name: str,
    eff: Dict[str, Optional[str]],
) -> tuple[pd.DataFrame, bool, bool]:
    work = df.copy()
    work["_geo"] = work[geo_col].fillna("Unspecified").astype(str)
    work["_sales"] = parse_numeric_series(work[eff["sales"]]).fillna(0.0)

    has_qty = bool(eff.get("quantity") and eff["quantity"] in work.columns)
    has_profit = bool(eff.get("profit") and eff["profit"] in work.columns)
    has_order_id = bool(eff.get("order_id") and eff["order_id"] in work.columns)

    if has_qty:
        work["_qty"] = parse_numeric_series(work[eff["quantity"]]).fillna(0.0)
    if has_profit:
        prof = parse_numeric_series(work[eff["profit"]])
        has_profit = bool(prof.notna().any())
        work["_profit"] = prof.fillna(0.0)

    grouped = work.groupby("_geo", as_index=False).agg(Revenue=("_sales", "sum"))
    if has_order_id:
        grouped = grouped.merge(
            work.groupby("_geo")[eff["order_id"]].nunique().rename("Orders"),
            on="_geo",
            how="left",
        )
    else:
        grouped = grouped.merge(
            work.groupby("_geo").size().rename("Orders"),
            on="_geo",
            how="left",
        )

    if has_qty:
        grouped = grouped.merge(
            work.groupby("_geo")["_qty"].sum().rename("Units Sold"),
            on="_geo",
            how="left",
        )

    if has_profit:
        grouped = grouped.merge(
            work.groupby("_geo")["_profit"].sum().rename("Profit"),
            on="_geo",
            how="left",
        )
        grouped["Profit Margin %"] = np.where(
            grouped["Revenue"] != 0,
            (grouped["Profit"] / grouped["Revenue"]) * 100.0,
            np.nan,
        )

    grouped = grouped.rename(columns={"_geo": label_name})
    grouped["Avg Order Value"] = np.where(
        grouped["Orders"] > 0,
        grouped["Revenue"] / grouped["Orders"],
        np.nan,
    )
    total_rev = float(grouped["Revenue"].sum())
    grouped["Share %"] = (grouped["Revenue"] / total_rev * 100.0) if total_rev != 0 else 0.0
    grouped = grouped.sort_values("Revenue", ascending=False).reset_index(drop=True)
    return grouped, has_qty, has_profit


def _detect_us_state_codes(state_table: pd.DataFrame) -> Optional[pd.DataFrame]:
    """Return a copy with ISO US state codes if >=60% of rows match valid US states."""
    if state_table.empty or "State" not in state_table.columns:
        return None
    codes = []
    matched = 0
    for val in state_table["State"].astype(str):
        s = val.strip()
        upper = s.upper()
        lower = s.lower()
        if upper in US_STATE_CODES:
            codes.append(upper)
            matched += 1
        elif lower in US_STATE_TO_CODE:
            codes.append(US_STATE_TO_CODE[lower])
            matched += 1
        else:
            codes.append(None)
    if matched >= 2 and (matched / len(state_table)) >= 0.60:
        out = state_table.copy()
        out["state_code"] = codes
        return out[out["state_code"].notna()].copy()
    return None


def analyze_regions(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> Dict[str, object]:
    """Analyze geographic performance across Region, Country, State, and City when available."""
    eff = ensure_effective_mapping(df, mapping)
    if not eff.get("sales") or eff["sales"] not in df.columns:
        return {"available": False, "reason": "No Sales/Revenue column mapped."}
    if not any(eff.get(k) and eff[k] in df.columns for k in ("region", "country", "state", "city")):
        return {"available": False, "reason": "No Region, Country, State, or City column mapped."}
    if df.empty:
        return {"available": False, "reason": "No rows available under the current filters."}

    primary_key = next(
        (k for k in ("region", "country", "state", "city") if eff.get(k) and eff[k] in df.columns),
        None,
    )
    primary_label = {"region": "Region", "country": "Country", "state": "State", "city": "City"}[primary_key]
    primary_table, has_qty, has_profit = _aggregate_geo(df, eff[primary_key], primary_label, eff)

    state_table = None
    us_map_data = None
    if eff.get("state") and eff["state"] in df.columns:
        state_table, _, _ = _aggregate_geo(df, eff["state"], "State", eff)
        us_map_data = _detect_us_state_codes(state_table)

    country_table = None
    if eff.get("country") and eff["country"] in df.columns:
        country_table, _, _ = _aggregate_geo(df, eff["country"], "Country", eff)

    city_table = None
    if eff.get("city") and eff["city"] in df.columns:
        city_table, _, _ = _aggregate_geo(df, eff["city"], "City", eff)

    best = primary_table.iloc[0].to_dict() if not primary_table.empty else None
    lowest = primary_table.iloc[-1].to_dict() if not primary_table.empty else None

    map_type = "none"
    if us_map_data is not None and len(us_map_data) >= 2:
        map_type = "usa_states"
    elif country_table is not None and len(country_table) >= 2:
        map_type = "world_countries"

    return {
        "available": True,
        "primary_dimension": primary_label,
        "has_qty": has_qty,
        "has_profit": has_profit,
        "table": primary_table,
        "state_table": state_table,
        "country_table": country_table,
        "city_table": city_table,
        "us_map_data": us_map_data,
        "map_type": map_type,
        "best_region": best,
        "lowest_region": lowest,
        "total_revenue": float(primary_table["Revenue"].sum()),
    }
