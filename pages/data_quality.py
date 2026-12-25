import streamlit as st

from modules.data_cleaner import CleaningOptions, apply_cleaning, inspect_data_quality
from modules.report_generator import dataframe_to_csv_bytes
from utils.ui import get_active_df, render_empty_state, render_metric_card, render_page_header

render_page_header(
    "Data Quality & Cleaning",
    "Inspect data issues before modifying anything. Select the cleaning steps you want to apply, then download the cleaned dataset if needed.",
    eyebrow="Step 2 · Audit & Preparation",
)

raw_df = st.session_state.get("raw_df")
if raw_df is None:
    render_empty_state(
        "No dataset to inspect",
        "Upload a CSV or Excel file first to run automated data quality checks.",
    )
    st.stop()

mapping = st.session_state.get("column_mapping", {})
dayfirst = bool(st.session_state.get("dayfirst_dates", False))
active_df = get_active_df()

audit = inspect_data_quality(active_df, mapping, dayfirst=dayfirst)
breakdown = audit["score_breakdown"]

k1, k2, k3, k4 = st.columns(4)
with k1:
    render_metric_card(
        "Data Quality Score",
        f"{audit['quality_score']:.1f} / 100",
        "35% completeness · 30% validity · 20% uniqueness · 15% consistency",
    )
with k2:
    render_metric_card("Missing Cells", f"{audit['missing_total']:,}", f"{audit['missing_pct']:.2f}% of all cells")
with k3:
    render_metric_card("Duplicate Rows", f"{audit['duplicate_rows']:,}", "Exact row duplicates")
with k4:
    render_metric_card("Empty Rows", f"{audit['empty_rows']:,}", "Completely blank rows")

with st.expander("Score breakdown formula", expanded=False):
    sc1, sc2, sc3, sc4 = st.columns(4)
    sc1.metric("Completeness (35%)", f"{breakdown['completeness']:.1f}%")
    sc2.metric("Validity (30%)", f"{breakdown['validity']:.1f}%")
    sc3.metric("Uniqueness (20%)", f"{breakdown['uniqueness']:.1f}%")
    sc4.metric("Consistency (15%)", f"{breakdown['consistency']:.1f}%")
    st.caption(
        "Evaluated across mapped analytical columns (or all columns if unmapped). "
        "Validity penalizes unparseable dates, non-numeric entries in numeric fields, and negative quantities or unit prices. "
        "Consistency checks surrounding whitespace and capitalization variants."
    )

st.markdown("### Detected issues")
issues = audit["issues"]
if issues:
    display_issues = [
        {
            "Severity": str(row["severity"]).capitalize(),
            "Check": row["check"],
            "Column": row["column"],
            "Count": int(row["count"]),
            "Detail": row["detail"],
        }
        for row in issues
    ]
    st.dataframe(display_issues, width="stretch", hide_index=True)
else:
    st.success("No structural, duplicate, missing-value, or parsing issues were detected in mapped columns.")

st.markdown("### Configure cleaning rules")
st.caption("Nothing is deleted or altered automatically. Review and run only the steps that make sense for your data.")

with st.form("cleaning_form"):
    c1, c2 = st.columns(2)
    with c1:
        drop_empty = st.checkbox("Remove completely empty rows", value=True)
        drop_dupes = st.checkbox("Remove exact duplicate rows (keep first)", value=False)
        trim_ws = st.checkbox("Trim leading/trailing whitespace in text columns", value=True)
        std_case = st.checkbox("Standardize category/region/city names to Title Case", value=False)
        coerce_num = st.checkbox("Parse currency strings & commas to numeric", value=True)
        parse_dt = st.checkbox("Parse Order Date column as datetime", value=True)
    with c2:
        invalid_dt_action = st.selectbox(
            "Invalid dates handling",
            options=["keep_null", "drop_rows"],
            format_func=lambda x: "Keep row (mark date missing)" if x == "keep_null" else "Drop rows with invalid/missing date",
        )
        miss_num_action = st.selectbox(
            "Missing numeric values",
            options=["keep", "drop_rows", "fill_median", "fill_zero"],
            format_func=lambda x: {
                "keep": "Leave as missing (no imputation)",
                "drop_rows": "Drop rows missing mapped numeric values",
                "fill_median": "Impute with column median",
                "fill_zero": "Fill with 0",
            }[x],
        )
        miss_cat_action = st.selectbox(
            "Missing category / text dimensions",
            options=["keep", "fill_unknown", "drop_rows"],
            format_func=lambda x: {
                "keep": "Leave as missing",
                "fill_unknown": "Fill with 'Unspecified'",
                "drop_rows": "Drop rows missing mapped text dimensions",
            }[x],
        )
        neg_qty_action = st.selectbox(
            "Negative quantity rows (often returns)",
            options=["flag_keep", "drop_rows", "abs_value"],
            format_func=lambda x: {
                "flag_keep": "Keep and flag (recommended if returns exist)",
                "drop_rows": "Drop negative quantity rows",
                "abs_value": "Convert to positive (only if data-entry sign error)",
            }[x],
        )
        derive_sales = st.checkbox(
            "Calculate missing Sales from Quantity × Unit Price",
            value=not bool(mapping.get("sales")) and bool(mapping.get("quantity") and mapping.get("unit_price")),
            help="Only fills blank Sales cells or creates Derived_Sales if Sales wasn't mapped.",
        )

    dayfirst_form = st.checkbox("Interpret ambiguous dates as day-first (DD/MM/YYYY)", value=dayfirst)
    submitted = st.form_submit_button("Apply selected cleaning rules", type="primary")

if submitted:
    opts = CleaningOptions(
        drop_empty_rows=drop_empty,
        drop_duplicates=drop_dupes,
        trim_whitespace=trim_ws,
        standardize_case=std_case,
        coerce_numeric=coerce_num,
        parse_dates=parse_dt,
        dayfirst=dayfirst_form,
        invalid_date_action=invalid_dt_action,
        missing_numeric_action=miss_num_action,
        missing_category_action=miss_cat_action,
        negative_qty_action=neg_qty_action,
        derive_sales_if_missing=derive_sales,
    )
    cleaned_df, summary = apply_cleaning(raw_df, mapping, opts)
    st.session_state["cleaned_df"] = cleaned_df
    st.session_state["cleaning_summary"] = summary
    st.session_state["cleaning_applied"] = True
    st.session_state["dayfirst_dates"] = dayfirst_form
    st.success("Cleaning completed. Review the before/after summary below.")
    st.rerun()

summary = st.session_state.get("cleaning_summary")
if summary is not None:
    st.markdown("### Cleaning summary")
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Original Rows", f"{summary.original_rows:,}")
    s2.metric("Cleaned Rows", f"{summary.cleaned_rows:,}", delta=f"-{summary.rows_removed:,}" if summary.rows_removed else "0", delta_color="off")
    s3.metric("Missing Cells", f"{summary.missing_after:,}", delta=f"{summary.missing_after - summary.missing_before:,}", delta_color="inverse")
    s4.metric("Quality Score", f"{summary.quality_after:.1f}", delta=f"{summary.quality_after - summary.quality_before:+.1f}")

    st.markdown("**Operations performed:**")
    for op in summary.operations:
        st.markdown(f"- {op}")
    for note in summary.notes:
        st.info(note)

    btn1, btn2 = st.columns([1, 1])
    with btn1:
        meta = st.session_state["dataset_meta"]
        stem = meta["file_name"].rsplit(".", 1)[0]
        st.download_button(
            "Download cleaned CSV",
            data=dataframe_to_csv_bytes(st.session_state["cleaned_df"]),
            file_name=f"{stem}_cleaned.csv",
            mime="text/csv",
            width="stretch",
        )
    with btn2:
        if st.button("Revert to raw uploaded data", width="stretch"):
            st.session_state["cleaned_df"] = None
            st.session_state["cleaning_summary"] = None
            st.session_state["cleaning_applied"] = False
            st.rerun()
