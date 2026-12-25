from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from modules.column_mapper import DATE_FIELDS, FIELD_SPEC_MAP, NUMERIC_FIELDS, TEXT_FIELDS


@dataclass
class CleaningOptions:
    drop_empty_rows: bool = True
    drop_duplicates: bool = False
    trim_whitespace: bool = True
    standardize_case: bool = False
    coerce_numeric: bool = True
    parse_dates: bool = True
    dayfirst: bool = False
    invalid_date_action: str = "keep_null"  # "keep_null" | "drop_rows"
    missing_numeric_action: str = "keep"  # "keep" | "drop_rows" | "fill_median" | "fill_zero"
    missing_category_action: str = "keep"  # "keep" | "fill_unknown" | "drop_rows"
    negative_qty_action: str = "flag_keep"  # "flag_keep" | "drop_rows" | "abs_value"
    derive_sales_if_missing: bool = False


@dataclass
class CleaningSummary:
    original_rows: int
    cleaned_rows: int
    original_cols: int
    cleaned_cols: int
    missing_before: int
    missing_after: int
    duplicates_before: int
    duplicates_after: int
    rows_removed: int
    operations: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    quality_before: float = 0.0
    quality_after: float = 0.0


def parse_numeric_series(series: pd.Series) -> pd.Series:
    """Parse messy currency/number strings like '$1,240.50' or '(35.00)' into floats."""
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return pd.to_numeric(series, errors="coerce").astype(float)

    cleaned = (
        series.astype(str)
        .str.strip()
        .replace({"": np.nan, "nan": np.nan, "None": np.nan, "N/A": np.nan, "n/a": np.nan, "NA": np.nan, "-": np.nan})
    )
    # Handle accounting negatives such as (125.00)
    cleaned = cleaned.str.replace(r"^\((.+)\)$", r"-\1", regex=True)
    # Strip common currency symbols, commas, and internal spaces
    cleaned = cleaned.str.replace(r"[$€£₹¥,\s]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce").astype(float)


def parse_date_series(series: pd.Series, dayfirst: bool = False) -> pd.Series:
    """Parse date columns tolerantly while keeping truly invalid strings as NaT."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    if pd.api.types.is_numeric_dtype(series):
        # Excel serial dates typically fall around 20,000-60,000; avoid mis-parsing IDs.
        valid = series.dropna()
        if not valid.empty and valid.between(20000, 65000).mean() > 0.8:
            return pd.to_datetime(series, unit="D", origin="1899-12-30", errors="coerce")
        return pd.Series(pd.NaT, index=series.index)

    cleaned = (
        series.astype(str)
        .str.strip()
        .replace({"": np.nan, "nan": np.nan, "None": np.nan, "NaT": np.nan, "N/A": np.nan, "-": np.nan})
    )
    try:
        return pd.to_datetime(cleaned, errors="coerce", format="mixed", dayfirst=dayfirst)
    except Exception:
        return pd.to_datetime(cleaned, errors="coerce", dayfirst=dayfirst)


def _count_casing_inconsistencies(series: pd.Series) -> int:
    """Count distinct stripped strings that collapse when lowercased."""
    non_null = series.dropna().astype(str).str.strip()
    non_null = non_null[non_null != ""]
    if non_null.empty:
        return 0
    unique_raw = non_null.nunique()
    unique_lower = non_null.str.lower().nunique()
    return max(0, int(unique_raw - unique_lower))


def inspect_data_quality(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    dayfirst: bool = False,
) -> Dict[str, object]:
    """
    Audit a DataFrame without modifying it and compute a transparent 0-100 quality score.
    """
    total_rows = int(len(df))
    total_cols = int(len(df.columns))
    if total_rows == 0 or total_cols == 0:
        return {
            "total_rows": total_rows,
            "total_cols": total_cols,
            "empty_rows": 0,
            "duplicate_rows": 0,
            "missing_total": 0,
            "missing_pct": 0.0,
            "column_summary": pd.DataFrame(),
            "issues": [],
            "quality_score": 0.0,
            "score_breakdown": {
                "completeness": 0.0,
                "uniqueness": 0.0,
                "validity": 0.0,
                "consistency": 0.0,
            },
        }

    empty_rows = int(df.isna().all(axis=1).sum())
    duplicate_rows = int(df.duplicated().sum())
    missing_total = int(df.isna().sum().sum())
    missing_pct = float(missing_total / (total_rows * total_cols) * 100.0)

    mapped_cols = [col for col in mapping.values() if col and col in df.columns]
    audit_cols = mapped_cols if mapped_cols else list(df.columns)

    # Column-level table
    col_rows = []
    for col in df.columns:
        s = df[col]
        miss = int(s.isna().sum())
        mapped_to = next((k for k, v in mapping.items() if v == col), None)
        col_rows.append(
            {
                "Column": col,
                "Mapped Field": FIELD_SPEC_MAP[mapped_to].label if mapped_to else "—",
                "Data Type": str(s.dtype),
                "Non-Null": int(s.notna().sum()),
                "Missing": miss,
                "Missing %": round(miss / total_rows * 100.0, 2),
                "Unique Values": int(s.nunique(dropna=True)),
            }
        )
    column_summary = pd.DataFrame(col_rows)

    issues: List[Dict[str, object]] = []
    if empty_rows > 0:
        issues.append(
            {
                "severity": "warning",
                "check": "Empty rows",
                "column": "All columns",
                "count": empty_rows,
                "detail": f"{empty_rows} completely blank row(s) found.",
            }
        )
    if duplicate_rows > 0:
        issues.append(
            {
                "severity": "warning",
                "check": "Duplicate rows",
                "column": "All columns",
                "count": duplicate_rows,
                "detail": f"{duplicate_rows} exact duplicate row(s) detected.",
            }
        )

    # Validity & consistency counters across mapped fields
    checked_cells = 0
    invalid_cells = 0
    text_checked_cells = 0
    inconsistent_cells = 0

    for field_key, col in mapping.items():
        if not col or col not in df.columns:
            continue
        series = df[col]
        non_null_count = int(series.notna().sum())

        if field_key in DATE_FIELDS and non_null_count > 0:
            parsed = parse_date_series(series, dayfirst=dayfirst)
            bad_dates = int((series.notna() & parsed.isna()).sum())
            checked_cells += non_null_count
            invalid_cells += bad_dates
            if bad_dates > 0:
                issues.append(
                    {
                        "severity": "error",
                        "check": "Invalid dates",
                        "column": col,
                        "count": bad_dates,
                        "detail": f"{bad_dates} value(s) could not be parsed as valid dates.",
                    }
                )
            future_dates = int((parsed > pd.Timestamp(datetime.now().date()) + pd.Timedelta(days=1)).sum())
            if future_dates > 0:
                issues.append(
                    {
                        "severity": "info",
                        "check": "Future dates",
                        "column": col,
                        "count": future_dates,
                        "detail": f"{future_dates} row(s) have dates in the future (verify if forecast or typo).",
                    }
                )

        elif field_key in NUMERIC_FIELDS and non_null_count > 0:
            parsed_num = parse_numeric_series(series)
            bad_num = int((series.notna() & parsed_num.isna()).sum())
            checked_cells += non_null_count
            invalid_cells += bad_num
            if bad_num > 0:
                issues.append(
                    {
                        "severity": "error",
                        "check": "Non-numeric values",
                        "column": col,
                        "count": bad_num,
                        "detail": f"{bad_num} value(s) in '{col}' could not be converted to numbers.",
                    }
                )

            if field_key == "quantity":
                neg_qty = int((parsed_num < 0).sum())
                zero_qty = int((parsed_num == 0).sum())
                if neg_qty > 0:
                    invalid_cells += neg_qty
                    issues.append(
                        {
                            "severity": "warning",
                            "check": "Negative quantity",
                            "column": col,
                            "count": neg_qty,
                            "detail": f"{neg_qty} row(s) have negative quantity (may be returns/refunds).",
                        }
                    )
                if zero_qty > 0:
                    issues.append(
                        {
                            "severity": "info",
                            "check": "Zero quantity",
                            "column": col,
                            "count": zero_qty,
                            "detail": f"{zero_qty} row(s) have quantity equal to 0.",
                        }
                    )
            elif field_key == "unit_price":
                neg_price = int((parsed_num < 0).sum())
                if neg_price > 0:
                    invalid_cells += neg_price
                    issues.append(
                        {
                            "severity": "warning",
                            "check": "Negative unit price",
                            "column": col,
                            "count": neg_price,
                            "detail": f"{neg_price} row(s) have negative unit price.",
                        }
                    )
            elif field_key == "sales":
                neg_sales = int((parsed_num < 0).sum())
                if neg_sales > 0:
                    issues.append(
                        {
                            "severity": "info",
                            "check": "Negative sales",
                            "column": col,
                            "count": neg_sales,
                            "detail": f"{neg_sales} row(s) have negative sales (often refunds or credit notes).",
                        }
                    )

        elif field_key in TEXT_FIELDS and non_null_count > 0:
            non_null_str = series.dropna().astype(str)
            ws_issues = int((non_null_str != non_null_str.str.strip()).sum())
            case_dupes = _count_casing_inconsistencies(series)
            text_checked_cells += non_null_count
            inconsistent_cells += ws_issues
            if ws_issues > 0:
                issues.append(
                    {
                        "severity": "info",
                        "check": "Leading/trailing spaces",
                        "column": col,
                        "count": ws_issues,
                        "detail": f"{ws_issues} value(s) have extra surrounding whitespace.",
                    }
                )
            if case_dupes > 0:
                # Penalize lightly proportional to affected variants
                inconsistent_cells += min(non_null_count, case_dupes)
                issues.append(
                    {
                        "severity": "info",
                        "check": "Inconsistent casing",
                        "column": col,
                        "count": case_dupes,
                        "detail": f"{case_dupes} label variant(s) differ only by capitalization.",
                    }
                )

    # Check missing values specifically in mapped fields
    for col in audit_cols:
        miss = int(df[col].isna().sum())
        if miss > 0:
            mapped_to = next((k for k, v in mapping.items() if v == col), None)
            label = FIELD_SPEC_MAP[mapped_to].label if mapped_to else col
            issues.append(
                {
                    "severity": "warning" if miss / total_rows >= 0.05 else "info",
                    "check": "Missing values",
                    "column": col,
                    "count": miss,
                    "detail": f"{miss} missing value(s) ({miss / total_rows * 100:.1f}%) in {label}.",
                }
            )

    # Transparent weighted quality score (0-100)
    audit_total_cells = total_rows * len(audit_cols)
    audit_missing = int(df[audit_cols].isna().sum().sum())
    completeness = max(0.0, 1.0 - (audit_missing / max(audit_total_cells, 1))) * 100.0
    uniqueness = max(0.0, 1.0 - (duplicate_rows / max(total_rows, 1))) * 100.0
    validity = (
        max(0.0, 1.0 - (invalid_cells / max(checked_cells, 1))) * 100.0
        if checked_cells > 0
        else 100.0
    )
    consistency = (
        max(0.0, 1.0 - (inconsistent_cells / max(text_checked_cells, 1))) * 100.0
        if text_checked_cells > 0
        else 100.0
    )

    quality_score = round(
        0.35 * completeness + 0.20 * uniqueness + 0.30 * validity + 0.15 * consistency,
        1,
    )

    return {
        "total_rows": total_rows,
        "total_cols": total_cols,
        "empty_rows": empty_rows,
        "duplicate_rows": duplicate_rows,
        "missing_total": missing_total,
        "missing_pct": round(missing_pct, 2),
        "column_summary": column_summary,
        "issues": issues,
        "quality_score": quality_score,
        "score_breakdown": {
            "completeness": round(completeness, 1),
            "uniqueness": round(uniqueness, 1),
            "validity": round(validity, 1),
            "consistency": round(consistency, 1),
        },
        "audit_columns": audit_cols,
    }


def apply_cleaning(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    options: CleaningOptions,
) -> Tuple[pd.DataFrame, CleaningSummary]:
    """
    Apply user-approved cleaning operations to a copy of df and record every change.
    """
    before_audit = inspect_data_quality(df, mapping, dayfirst=options.dayfirst)
    out = df.copy()
    ops: List[str] = []
    notes: List[str] = []

    original_rows = int(len(df))
    original_cols = int(len(df.columns))

    # 1. Remove completely blank rows
    if options.drop_empty_rows:
        before_n = len(out)
        out = out.dropna(how="all")
        removed = before_n - len(out)
        if removed > 0:
            ops.append(f"Removed {removed} completely empty row(s).")

    # 2. Trim whitespace in text columns before duplicate checking
    if options.trim_whitespace:
        trimmed_cells = 0
        for col in out.columns:
            if out[col].dtype == object or pd.api.types.is_string_dtype(out[col]):
                mask = out[col].notna()
                orig = out.loc[mask, col].astype(str)
                stripped = orig.str.strip()
                changed = int((orig != stripped).sum())
                if changed > 0:
                    out.loc[mask, col] = stripped
                    trimmed_cells += changed
        if trimmed_cells > 0:
            ops.append(f"Trimmed surrounding whitespace across {trimmed_cells} text cell(s).")

    # 3. Standardize casing on low-level geographic/category dimensions if requested
    if options.standardize_case:
        changed_cols = []
        for key in ("category", "region", "state", "city", "country"):
            col = mapping.get(key)
            if col and col in out.columns:
                mask = out[col].notna()
                orig = out.loc[mask, col].astype(str)
                titled = orig.str.title()
                if (orig != titled).any():
                    out.loc[mask, col] = titled
                    changed_cols.append(col)
        if changed_cols:
            ops.append(f"Standardized capitalization to Title Case in: {', '.join(changed_cols)}.")

    # 4. Drop exact duplicate rows
    if options.drop_duplicates:
        before_n = len(out)
        out = out.drop_duplicates(keep="first")
        removed = before_n - len(out)
        if removed > 0:
            ops.append(f"Removed {removed} exact duplicate row(s), keeping the first occurrence.")

    # 5. Parse dates
    date_col = mapping.get("order_date")
    if options.parse_dates and date_col and date_col in out.columns:
        orig_non_null = int(out[date_col].notna().sum())
        parsed = parse_date_series(out[date_col], dayfirst=options.dayfirst)
        coerced_bad = int((out[date_col].notna() & parsed.isna()).sum())
        out[date_col] = parsed
        if coerced_bad > 0:
            ops.append(f"Parsed '{date_col}' as datetime ({coerced_bad} unparseable value(s) set to NaT).")
        else:
            ops.append(f"Parsed '{date_col}' as datetime ({orig_non_null} valid date(s)).")

        if options.invalid_date_action == "drop_rows":
            before_n = len(out)
            out = out[out[date_col].notna()]
            removed = before_n - len(out)
            if removed > 0:
                ops.append(f"Dropped {removed} row(s) with missing or invalid dates.")

    # 6. Coerce mapped numeric fields
    if options.coerce_numeric:
        for key in NUMERIC_FIELDS:
            col = mapping.get(key)
            if col and col in out.columns:
                orig_non_null = out[col].notna()
                parsed_num = parse_numeric_series(out[col])
                bad_cnt = int((orig_non_null & parsed_num.isna()).sum())
                out[col] = parsed_num
                if bad_cnt > 0:
                    ops.append(f"Converted '{col}' to numeric ({bad_cnt} invalid value(s) coerced to missing).")
                else:
                    ops.append(f"Standardized numeric type for '{col}'.")

    # 7. Handle negative quantities explicitly
    qty_col = mapping.get("quantity")
    if qty_col and qty_col in out.columns and pd.api.types.is_numeric_dtype(out[qty_col]):
        neg_mask = out[qty_col] < 0
        neg_count = int(neg_mask.sum())
        if neg_count > 0:
            if options.negative_qty_action == "drop_rows":
                out = out[~neg_mask]
                ops.append(f"Removed {neg_count} row(s) with negative quantity in '{qty_col}'.")
            elif options.negative_qty_action == "abs_value":
                out.loc[neg_mask, qty_col] = out.loc[neg_mask, qty_col].abs()
                ops.append(f"Converted {neg_count} negative quantity value(s) in '{qty_col}' to absolute values.")
            else:
                notes.append(f"Kept {neg_count} negative quantity row(s) in '{qty_col}' (flagged as potential returns).")

    # 8. Optional derived sales column when user approves and both qty & unit_price exist
    sales_col = mapping.get("sales")
    price_col = mapping.get("unit_price")
    if options.derive_sales_if_missing and qty_col and price_col:
        if qty_col in out.columns and price_col in out.columns:
            qty_num = parse_numeric_series(out[qty_col])
            price_num = parse_numeric_series(out[price_col])
            if not sales_col or sales_col not in out.columns:
                out["Derived_Sales"] = (qty_num * price_num).round(2)
                ops.append("Created 'Derived_Sales' = Quantity × Unit Price because no Sales column was mapped.")
                notes.append("Note: Sales figures in 'Derived_Sales' are calculated, not directly provided.")
            else:
                fill_mask = out[sales_col].isna() & qty_num.notna() & price_num.notna()
                filled = int(fill_mask.sum())
                if filled > 0:
                    out.loc[fill_mask, sales_col] = (qty_num[fill_mask] * price_num[fill_mask]).round(2)
                    ops.append(f"Filled {filled} missing value(s) in '{sales_col}' using Quantity × Unit Price.")

    # 9. Missing numeric handling
    mapped_num_cols = [mapping[k] for k in NUMERIC_FIELDS if mapping.get(k) and mapping[k] in out.columns]
    if mapped_num_cols and options.missing_numeric_action != "keep":
        if options.missing_numeric_action == "drop_rows":
            before_n = len(out)
            out = out.dropna(subset=mapped_num_cols)
            removed = before_n - len(out)
            if removed > 0:
                ops.append(f"Dropped {removed} row(s) with missing numeric values in mapped columns.")
        elif options.missing_numeric_action == "fill_median":
            for col in mapped_num_cols:
                miss = int(out[col].isna().sum())
                if miss > 0 and out[col].notna().any():
                    med = float(out[col].median())
                    out[col] = out[col].fillna(med)
                    ops.append(f"Filled {miss} missing value(s) in '{col}' with median ({med:,.2f}).")
        elif options.missing_numeric_action == "fill_zero":
            for col in mapped_num_cols:
                miss = int(out[col].isna().sum())
                if miss > 0:
                    out[col] = out[col].fillna(0.0)
                    ops.append(f"Filled {miss} missing value(s) in '{col}' with 0.")

    # 10. Missing category/text dimension handling
    mapped_text_cols = [mapping[k] for k in TEXT_FIELDS if mapping.get(k) and mapping[k] in out.columns]
    if mapped_text_cols and options.missing_category_action != "keep":
        if options.missing_category_action == "fill_unknown":
            for col in mapped_text_cols:
                miss = int(out[col].isna().sum())
                if miss > 0:
                    out[col] = out[col].fillna("Unspecified")
                    ops.append(f"Filled {miss} missing value(s) in '{col}' with 'Unspecified'.")
        elif options.missing_category_action == "drop_rows":
            before_n = len(out)
            out = out.dropna(subset=mapped_text_cols)
            removed = before_n - len(out)
            if removed > 0:
                ops.append(f"Dropped {removed} row(s) with missing text dimensions in mapped columns.")

    if not ops:
        ops.append("No cleaning modifications were applied; dataset kept as uploaded.")

    out = out.reset_index(drop=True)
    after_audit = inspect_data_quality(out, mapping, dayfirst=options.dayfirst)

    summary = CleaningSummary(
        original_rows=original_rows,
        cleaned_rows=int(len(out)),
        original_cols=original_cols,
        cleaned_cols=int(len(out.columns)),
        missing_before=int(before_audit["missing_total"]),
        missing_after=int(after_audit["missing_total"]),
        duplicates_before=int(before_audit["duplicate_rows"]),
        duplicates_after=int(after_audit["duplicate_rows"]),
        rows_removed=original_rows - int(len(out)),
        operations=ops,
        notes=notes,
        quality_before=float(before_audit["quality_score"]),
        quality_after=float(after_audit["quality_score"]),
    )
    return out, summary


def ensure_effective_mapping(df: pd.DataFrame, mapping: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    """Attach Derived_Sales automatically when cleaning created it and sales wasn't mapped."""
    eff = dict(mapping)
    if (not eff.get("sales") or eff["sales"] not in df.columns) and "Derived_Sales" in df.columns:
        eff["sales"] = "Derived_Sales"
    return eff
