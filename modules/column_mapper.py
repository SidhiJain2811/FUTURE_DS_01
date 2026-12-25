from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    description: str
    kind: str  # "id", "date", "text", "numeric", "geo"
    synonyms: Tuple[str, ...]
    required_for: str


FIELD_SPECS: List[FieldSpec] = [
    FieldSpec(
        key="order_id",
        label="Order ID",
        description="Unique order or transaction identifier",
        kind="id",
        synonyms=(
            "order id", "order_id", "orderid", "order no", "order number",
            "invoice id", "invoice no", "invoice number", "invoice", "transaction id",
            "txn id", "receipt no", "receipt id", "bill no", "po number",
        ),
        required_for="Accurate order counts & AOV",
    ),
    FieldSpec(
        key="order_date",
        label="Order Date",
        description="Date when the sale or order occurred",
        kind="date",
        synonyms=(
            "order date", "order_date", "orderdate", "sale date", "sales date",
            "transaction date", "invoice date", "purchase date", "date", "created at",
            "ship date", "billing date", "timestamp", "order dt",
        ),
        required_for="Revenue trends & date filtering",
    ),
    FieldSpec(
        key="product_name",
        label="Product Name",
        description="Product, SKU title, or item description",
        kind="text",
        synonyms=(
            "product name", "product_name", "product", "item name", "item",
            "sku name", "sku", "product title", "description", "merchandise",
            "goods", "service", "article",
        ),
        required_for="Product performance analysis",
    ),
    FieldSpec(
        key="category",
        label="Category",
        description="Product line, department, or category",
        kind="text",
        synonyms=(
            "category", "product category", "item category", "department",
            "segment", "product line", "line of business", "group", "type",
            "sub category", "class", "division",
        ),
        required_for="Category performance analysis",
    ),
    FieldSpec(
        key="quantity",
        label="Quantity",
        description="Number of units sold per line item",
        kind="numeric",
        synonyms=(
            "quantity", "qty", "units", "units sold", "unit count", "count",
            "volume", "order qty", "item qty", "amount sold", "pieces", "pcs",
        ),
        required_for="Units sold & ASP",
    ),
    FieldSpec(
        key="unit_price",
        label="Unit Price",
        description="Price per single unit before line totals",
        kind="numeric",
        synonyms=(
            "unit price", "unit_price", "price", "item price", "selling price",
            "rate", "price each", "unit cost price", "list price", "mrp",
            "price per unit", "avg price",
        ),
        required_for="ASP & derived revenue fallback",
    ),
    FieldSpec(
        key="sales",
        label="Sales / Revenue",
        description="Total line-item sales or net revenue",
        kind="numeric",
        synonyms=(
            "sales", "revenue", "total sales", "total revenue", "net sales",
            "gross sales", "amount", "line total", "total amount", "order total",
            "turnover", "sales amount", "value", "total price", "ext price",
        ),
        required_for="Core KPIs & all revenue views",
    ),
    FieldSpec(
        key="profit",
        label="Profit",
        description="Net or gross profit for the line item",
        kind="numeric",
        synonyms=(
            "profit", "net profit", "gross profit", "margin amount",
            "earnings", "net income", "profit amount", "line profit", "gain",
        ),
        required_for="Profit & margin analysis",
    ),
    FieldSpec(
        key="region",
        label="Region",
        description="Sales territory, zone, or geographic region",
        kind="geo",
        synonyms=(
            "region", "sales region", "territory", "zone", "area",
            "market", "geo region", "branch region", "cluster",
        ),
        required_for="Regional performance comparison",
    ),
    FieldSpec(
        key="country",
        label="Country",
        description="Country name or ISO code (optional for maps)",
        kind="geo",
        synonyms=("country", "nation", "country name", "country code", "iso country"),
        required_for="World map visualization",
    ),
    FieldSpec(
        key="state",
        label="State / Province",
        description="State, province, or administrative division",
        kind="geo",
        synonyms=(
            "state", "province", "state name", "state code", "county",
            "territory state", "prefecture", "emirate",
        ),
        required_for="State-level drilldown & maps",
    ),
    FieldSpec(
        key="city",
        label="City",
        description="City or metro market",
        kind="geo",
        synonyms=("city", "town", "location", "branch city", "metro", "municipality"),
        required_for="City-level breakdown",
    ),
    FieldSpec(
        key="customer_id",
        label="Customer ID",
        description="Customer identifier or account name",
        kind="id",
        synonyms=(
            "customer id", "customer_id", "cust id", "client id", "account id",
            "customer name", "client", "buyer id", "member id", "user id",
        ),
        required_for="Customer count summary",
    ),
]

FIELD_SPEC_MAP: Dict[str, FieldSpec] = {spec.key: spec for spec in FIELD_SPECS}
NUMERIC_FIELDS = [s.key for s in FIELD_SPECS if s.kind == "numeric"]
DATE_FIELDS = [s.key for s in FIELD_SPECS if s.kind == "date"]
TEXT_FIELDS = [s.key for s in FIELD_SPECS if s.kind in ("text", "geo")]


def _normalize_name(name: str) -> str:
    """Lowercase and collapse punctuation/underscores into single spaces."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", str(name).strip().lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _looks_numeric(series: pd.Series) -> bool:
    sample = series.dropna().head(120)
    if sample.empty:
        return False
    if pd.api.types.is_numeric_dtype(sample) and not pd.api.types.is_bool_dtype(sample):
        return True
    as_text = (
        sample.astype(str)
        .str.strip()
        .str.replace(r"[$,€£₹,\s]", "", regex=True)
        .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    )
    parsed = pd.to_numeric(as_text, errors="coerce")
    return float(parsed.notna().mean()) >= 0.75


def _looks_date(series: pd.Series) -> bool:
    sample = series.dropna().head(120)
    if sample.empty:
        return False
    if pd.api.types.is_datetime64_any_dtype(sample):
        return True
    if pd.api.types.is_numeric_dtype(sample):
        # Avoid flagging plain numeric columns like quantity or revenue as dates.
        return False
    # pandas 3 can infer weird timestamps from pure short codes, so require date separators or month names
    str_sample = sample.astype(str).str.strip()
    has_date_shape = str_sample.str.contains(
        r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2})",
        regex=True,
    )
    if float(has_date_shape.mean()) < 0.6:
        return False
    parsed = pd.to_datetime(str_sample, errors="coerce", format="mixed")
    return float(parsed.notna().mean()) >= 0.70


def _score_column(spec: FieldSpec, col_name: str, series: pd.Series) -> Tuple[float, str]:
    norm_col = _normalize_name(col_name)
    if not norm_col:
        return 0.0, ""

    col_tokens = set(norm_col.split())
    best_score = 0.0
    reason = ""

    # Exact synonym match
    for syn in spec.synonyms:
        norm_syn = _normalize_name(syn)
        if norm_col == norm_syn:
            best_score = 1.0
            reason = f"exact name match ('{col_name}')"
            break

        # Strong token overlap (avoid matching "sub category" over "category" with 1.0)
        syn_tokens = set(norm_syn.split())
        if syn_tokens and syn_tokens.issubset(col_tokens):
            ratio = len(syn_tokens) / max(len(col_tokens), 1)
            candidate = 0.68 + 0.22 * ratio
            if candidate > best_score:
                best_score = candidate
                reason = f"keyword match ('{syn}')"
        elif len(syn_tokens) > 0 and len(col_tokens & syn_tokens) > 0:
            # Penalize partial single-word overlaps like "order" matching "order_date" vs "order_id"
            overlap = col_tokens & syn_tokens
            if overlap == {"order"} and spec.key != "order_id":
                continue
            if overlap == {"name"} and spec.key not in ("product_name", "customer_id"):
                continue
            if overlap == {"id"}:
                continue
            if overlap == {"price"} and spec.key == "sales":
                continue
            if overlap == {"total"} and spec.key == "quantity":
                continue
            ratio = len(overlap) / len(col_tokens | syn_tokens)
            candidate = 0.45 * ratio + 0.25
            if candidate > best_score:
                best_score = candidate
                reason = f"partial match ({', '.join(sorted(overlap))})"

    # Special disambiguation guards
    if spec.key == "order_id" and any(k in col_tokens for k in ("date", "dt", "qty", "quantity", "price", "sales", "amount")):
        return 0.0, ""
    if spec.key == "product_name" and "category" in col_tokens:
        return 0.0, ""
    if spec.key == "category" and any(k in col_tokens for k in ("sub", "subcategory")) and norm_col != "sub category":
        # Prefer primary Category over Sub-Category when both exist
        best_score *= 0.80
    if spec.key == "sales" and "unit" in col_tokens:
        best_score *= 0.45
    if spec.key == "unit_price" and "total" in col_tokens:
        best_score *= 0.45
    if spec.key == "profit" and any(k in col_tokens for k in ("margin", "pct", "percent", "ratio", "rate")):
        # Avoid mistaking profit margin % for dollar profit amount
        best_score *= 0.40
    if spec.key == "order_date" and "ship" in col_tokens:
        best_score *= 0.82
    if spec.key == "country" and "region" in col_tokens:
        best_score *= 0.55

    # Data-type compatibility adjustments
    if best_score > 0:
        if spec.kind == "numeric":
            if _looks_numeric(series):
                best_score = min(1.0, best_score + 0.08)
            else:
                best_score *= 0.35
                reason += " (non-numeric values)"
        elif spec.kind == "date":
            if _looks_date(series):
                best_score = min(1.0, best_score + 0.08)
            else:
                best_score *= 0.25
                reason += " (non-date values)"
        elif spec.kind in ("text", "geo"):
            if _looks_numeric(series) and series.nunique(dropna=True) > 10:
                best_score *= 0.35

    return round(best_score, 3), reason


def detect_columns(df: pd.DataFrame) -> Tuple[Dict[str, Optional[str]], Dict[str, Dict[str, object]]]:
    """
    Auto-detect canonical sales fields from arbitrary column headers.

    Returns:
      mapping: {canonical_key: source_column_name or None}
      details: {canonical_key: {"confidence": float, "reason": str}}
    """
    mapping: Dict[str, Optional[str]] = {spec.key: None for spec in FIELD_SPECS}
    details: Dict[str, Dict[str, object]] = {
        spec.key: {"confidence": 0.0, "reason": "No matching column found"}
        for spec in FIELD_SPECS
    }

    # Gather candidate (score, field_key, col_name, reason) tuples and assign greedily
    candidates: List[Tuple[float, str, str, str]] = []
    for spec in FIELD_SPECS:
        for col in df.columns:
            score, reason = _score_column(spec, str(col), df[col])
            if score >= 0.50:
                candidates.append((score, spec.key, str(col), reason))

    candidates.sort(key=lambda item: item[0], reverse=True)
    used_fields = set()
    used_cols = set()

    for score, field_key, col_name, reason in candidates:
        if field_key in used_fields or col_name in used_cols:
            continue
        mapping[field_key] = col_name
        details[field_key] = {"confidence": score, "reason": reason}
        used_fields.add(field_key)
        used_cols.add(col_name)

    return mapping, details


def get_active_mapping(mapping: Dict[str, Optional[str]]) -> Dict[str, str]:
    """Return only mapped canonical fields."""
    return {k: v for k, v in mapping.items() if v}


def get_missing_capabilities(mapping: Dict[str, Optional[str]]) -> Dict[str, str]:
    """Explain which analyses are unavailable given the current column mapping."""
    has_sales = bool(mapping.get("sales")) or (
        bool(mapping.get("quantity")) and bool(mapping.get("unit_price"))
    )
    unavailable: Dict[str, str] = {}

    if not has_sales:
        unavailable["Revenue KPIs"] = "Map a Sales/Revenue column (or both Quantity and Unit Price)."
    if not mapping.get("order_date"):
        unavailable["Revenue Trends"] = "Map an Order Date column to analyze daily, weekly, monthly, or seasonal trends."
    if not mapping.get("product_name"):
        unavailable["Product Analysis"] = "Map a Product Name column to rank top and bottom products."
    if not mapping.get("category"):
        unavailable["Category Analysis"] = "Map a Category column to compare category revenue share."
    if not any(mapping.get(k) for k in ("region", "state", "city", "country")):
        unavailable["Regional Analysis"] = "Map a Region, Country, State, or City column to compare geographic performance."
    if not mapping.get("profit"):
        unavailable["Profit & Margin"] = "No Profit column mapped. Profit totals, margins, and profitability flags are disabled."
    if not mapping.get("quantity"):
        unavailable["Units Sold"] = "No Quantity column mapped. Unit volume rankings and quantity-based ASP are unavailable."

    return unavailable


def check_duplicate_assignments(mapping: Dict[str, Optional[str]]) -> List[str]:
    """Return warning strings if the same source column is assigned to multiple fields."""
    reverse: Dict[str, List[str]] = {}
    for field_key, col_name in mapping.items():
        if col_name:
            reverse.setdefault(col_name, []).append(FIELD_SPEC_MAP[field_key].label)
    return [
        f"'{col}' is mapped to multiple fields: {', '.join(labels)}."
        for col, labels in reverse.items()
        if len(labels) > 1
    ]
