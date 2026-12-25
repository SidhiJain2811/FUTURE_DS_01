from pathlib import Path

import pandas as pd
import streamlit as st

from modules.column_mapper import (
    FIELD_SPECS,
    check_duplicate_assignments,
    detect_columns,
    get_missing_capabilities,
)
from modules.data_cleaner import inspect_data_quality
from modules.data_loader import (
    MAX_FILE_SIZE_MB,
    DatasetLoadError,
    list_excel_sheets,
    load_dataset,
    validate_extension,
)
from utils.ui import render_page_header

render_page_header(
    "Upload Dataset",
    f"Import a CSV or Excel workbook (.xlsx, .xls) up to {MAX_FILE_SIZE_MB} MB, inspect the schema, and confirm column mappings.",
    eyebrow="Step 1 · Ingestion & Mapping",
)

upload_col, sample_col = st.columns([2.2, 1])
with upload_col:
    uploaded = st.file_uploader(
        "Drag and drop a sales dataset",
        type=["csv", "xlsx", "xls"],
        help="Supported formats: CSV (UTF-8 / Latin-1 / CP1252, auto delimiter), Excel .xlsx, and legacy .xls.",
    )
with sample_col:
    st.markdown("<div style='height: 1.65rem;'></div>", unsafe_allow_html=True)
    sample_path = Path(__file__).resolve().parent.parent / "sample_data" / "sample_sales.csv"
    if sample_path.exists() and st.button("Use sample_sales.csv", width="stretch"):
        try:
            df, meta = load_dataset(sample_path)
            mapping, details = detect_columns(df)
            st.session_state["raw_df"] = df
            st.session_state["cleaned_df"] = None
            st.session_state["dataset_meta"] = meta
            st.session_state["column_mapping"] = mapping
            st.session_state["mapping_details"] = details
            st.session_state["cleaning_summary"] = None
            st.session_state["cleaning_applied"] = False
            st.session_state["uploaded_bytes_cache"] = None
            st.session_state["uploaded_name_cache"] = None
            st.session_state["uploaded_ext_cache"] = None
            st.success("Sample dataset loaded. Scroll down to review preview and column mapping.")
        except DatasetLoadError as exc:
            st.error(str(exc))

if uploaded is not None:
    try:
        file_bytes = uploaded.getvalue()
        ext = validate_extension(uploaded.name)
        selected_sheet = None

        if ext in (".xlsx", ".xls"):
            sheets = list_excel_sheets(file_bytes, ext)
            if len(sheets) > 1:
                selected_sheet = st.selectbox(
                    f"Select worksheet from {uploaded.name}",
                    sheets,
                    index=0,
                    key="excel_sheet_picker",
                )
            elif sheets:
                selected_sheet = sheets[0]

        current_meta = st.session_state.get("dataset_meta")
        # Reload only when the file/sheet actually changes so manual mapping edits survive reruns.
        df_candidate, meta_candidate = load_dataset(uploaded, sheet_name=selected_sheet)
        if not current_meta or current_meta.get("fingerprint") != meta_candidate["fingerprint"]:
            mapping, details = detect_columns(df_candidate)
            st.session_state["raw_df"] = df_candidate
            st.session_state["cleaned_df"] = None
            st.session_state["dataset_meta"] = meta_candidate
            st.session_state["column_mapping"] = mapping
            st.session_state["mapping_details"] = details
            st.session_state["cleaning_summary"] = None
            st.session_state["cleaning_applied"] = False
            st.success(f"Loaded **{meta_candidate['file_name']}** ({meta_candidate['raw_rows']:,} rows × {meta_candidate['raw_cols']} columns).")
    except DatasetLoadError as exc:
        st.error(str(exc))
    except Exception as exc:
        st.error(f"Unexpected error while reading file: {exc}")

raw_df = st.session_state.get("raw_df")
if raw_df is not None:
    meta = st.session_state["dataset_meta"]
    mapping = st.session_state["column_mapping"]
    details = st.session_state.get("mapping_details", {})
    quality = inspect_data_quality(raw_df, mapping, dayfirst=st.session_state.get("dayfirst_dates", False))

    st.markdown("### Dataset summary")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Rows", f"{meta['raw_rows']:,}")
    m2.metric("Columns", f"{meta['raw_cols']}")
    m3.metric("Missing Cells", f"{quality['missing_total']:,}")
    m4.metric("Duplicate Rows", f"{quality['duplicate_rows']:,}")
    m5.metric("Quality Score", f"{quality['quality_score']:.1f} / 100")

    tab_preview, tab_schema, tab_map = st.tabs(["Preview", "Column Types & Missing Values", "Column Mapping"])

    with tab_preview:
        preview_rows = st.slider("Rows to preview", min_value=5, max_value=min(100, len(raw_df)), value=min(15, len(raw_df)))
        st.dataframe(raw_df.head(preview_rows), width="stretch")

    with tab_schema:
        st.dataframe(quality["column_summary"], width="stretch", hide_index=True)

    with tab_map:
        st.caption(
            "Verify automatic detections below. Set any field to **— Not mapped —** if your dataset does not contain it. "
            "SmartSales AI will never invent missing metrics."
        )
        col_options = ["— Not mapped —"] + list(raw_df.columns)
        updated_mapping = {}

        grid_cols = st.columns(2)
        for idx, spec in enumerate(FIELD_SPECS):
            target = grid_cols[idx % 2]
            current_val = mapping.get(spec.key)
            default_index = col_options.index(current_val) if current_val in col_options else 0
            info = details.get(spec.key, {})
            conf = float(info.get("confidence", 0.0))
            badge = f"auto · {int(conf * 100)}%" if (current_val and conf >= 0.5) else "optional"

            with target:
                chosen = st.selectbox(
                    f"{spec.label}  ({badge})",
                    options=col_options,
                    index=default_index,
                    key=f"map_{spec.key}_{meta['fingerprint']}",
                    help=f"{spec.description}. Used for: {spec.required_for}.",
                )
                updated_mapping[spec.key] = None if chosen == "— Not mapped —" else chosen

        dup_warnings = check_duplicate_assignments(updated_mapping)
        for warn in dup_warnings:
            st.warning(warn)

        dayfirst = st.checkbox(
            "Dates use DD/MM/YYYY format (day-first)",
            value=bool(st.session_state.get("dayfirst_dates", False)),
            help="Enable for European/Indian date exports where 04/07/2025 means July 4th.",
        )

        if st.button("Save column mapping", type="primary"):
            st.session_state["column_mapping"] = updated_mapping
            st.session_state["dayfirst_dates"] = dayfirst
            # Clear previously cleaned DataFrame because mapping changed
            st.session_state["cleaned_df"] = None
            st.session_state["cleaning_applied"] = False
            st.session_state["cleaning_summary"] = None
            st.success("Column mapping saved. Proceed to Data Quality & Cleaning.")
            st.rerun()

        missing_caps = get_missing_capabilities(updated_mapping)
        if missing_caps:
            with st.expander("Analyses unavailable with current mapping", expanded=False):
                for name, reason in missing_caps.items():
                    st.markdown(f"- **{name}:** {reason}")

    st.markdown("---")
    nav_c1, nav_c2 = st.columns([1, 1])
    with nav_c1:
        if st.button("Continue to Data Quality & Cleaning", type="primary", width="stretch"):
            st.switch_page("pages/data_quality.py")
    with nav_c2:
        if st.button("Skip straight to Sales Dashboard", width="stretch"):
            st.switch_page("pages/dashboard.py")
