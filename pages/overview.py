from pathlib import Path

import streamlit as st

from modules.column_mapper import FIELD_SPEC_MAP, detect_columns, get_active_mapping, get_missing_capabilities
from modules.data_cleaner import inspect_data_quality
from modules.data_loader import DatasetLoadError, load_dataset
from modules.kpi_calculator import calculate_kpis
from utils.ui import (
    get_active_df,
    get_currency_symbol,
    get_effective_mapping,
    render_kpi_card,
    render_page_header,
)

render_page_header(
    "SmartSales AI",
    "Upload any company's CSV or Excel sales file to check data quality, explore KPIs and trends, and download a formatted report.",
    eyebrow="FUTURE_DS_01 · Business Sales Performance Analytics",
)

active_df = get_active_df()
symbol = get_currency_symbol()

if active_df is None:
    col_main, col_side = st.columns([1.45, 1])
    with col_main:
        st.markdown(
            """
            <div class="ss-panel">
                <div class="ss-panel-title">Built for real, messy sales exports</div>
                <p class="ss-panel-body">
                    Different businesses name columns differently, skip profit figures, or export Excel files with
                    missing rows and duplicates. SmartSales AI detects likely columns automatically, lets you override
                    any mapping, shows every cleaning decision before changing your data, and computes KPIs strictly
                    from the records you upload.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        btn_cols = st.columns([1, 1])
        with btn_cols[0]:
            if st.button("Upload your dataset", type="primary", width="stretch"):
                st.switch_page("pages/upload.py")
        with btn_cols[1]:
            sample_path = Path(__file__).resolve().parent.parent / "sample_data" / "sample_sales.csv"
            if sample_path.exists() and st.button("Load sample dataset", width="stretch"):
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
                    st.toast("Loaded sample_sales.csv", icon=":material/check_circle:")
                    st.rerun()
                except DatasetLoadError as exc:
                    st.error(str(exc))

    with col_side:
        st.markdown(
            """
            <div class="ss-panel">
                <div class="ss-panel-title">Privacy & honesty defaults</div>
                <p class="ss-panel-body">
                    <strong>Session-only processing.</strong> Uploaded data stays in memory for your session.<br><br>
                    <strong>No invented numbers.</strong> If a column like Profit or Region is missing, related charts
                    and metrics stay clearly marked unavailable.<br><br>
                    <strong>Works offline without an API key.</strong> Business insights are generated via transparent
                    Python rules. External AI summaries are strictly opt-in.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("#### Analysis workflow")
    st.markdown(
        """
        <div class="ss-step-grid">
            <div class="ss-step"><div class="ss-step-num">01</div><div class="ss-step-name">Upload & Map</div><div class="ss-step-desc">Load CSV/XLSX/XLS and confirm detected columns.</div></div>
            <div class="ss-step"><div class="ss-step-num">02</div><div class="ss-step-name">Audit & Clean</div><div class="ss-step-desc">Review missing values, duplicates, and invalid dates before applying fixes.</div></div>
            <div class="ss-step"><div class="ss-step-num">03</div><div class="ss-step-name">Explore KPIs</div><div class="ss-step-desc">Filter dashboards, products, categories, regions, and trends.</div></div>
            <div class="ss-step"><div class="ss-step-num">04</div><div class="ss-step-name">Insights & Export</div><div class="ss-step-desc">Read factual observations and download PDF, Excel, or CSV reports.</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    meta = st.session_state["dataset_meta"]
    eff = get_effective_mapping()
    kpis = calculate_kpis(active_df, eff)
    quality = inspect_data_quality(active_df, eff, dayfirst=st.session_state.get("dayfirst_dates", False))
    unavailable = get_missing_capabilities(eff)

    status_label = "Cleaned" if st.session_state.get("cleaning_applied") else "Raw (not yet cleaned)"
    st.info(
        f"Active file: **{meta['file_name']}** ({meta['file_size_label']}) · "
        f"**{len(active_df):,}** rows × **{len(active_df.columns)}** columns · "
        f"Status: **{status_label}** · Data quality score: **{quality['quality_score']:.1f}/100**"
    )

    row1 = st.columns(4)
    for col, key in zip(row1, ("total_revenue", "total_orders", "total_units", "total_profit")):
        with col:
            render_kpi_card(kpis[key], symbol, primary=(key == "total_revenue"))

    c1, c2 = st.columns([1.2, 1])
    with c1:
        st.markdown("#### Quick actions")
        q1, q2, q3 = st.columns(3)
        with q1:
            if st.button("Data quality", width="stretch"):
                st.switch_page("pages/data_quality.py")
        with q2:
            if st.button("Sales dashboard", type="primary", width="stretch"):
                st.switch_page("pages/dashboard.py")
        with q3:
            if st.button("Export report", width="stretch"):
                st.switch_page("pages/reports.py")

        active_map = get_active_mapping(eff)
        st.markdown(f"#### Mapped fields ({len(active_map)})")
        if active_map:
            st.dataframe(
                [
                    {
                        "Analytical Field": FIELD_SPEC_MAP[k].label if k in FIELD_SPEC_MAP else k.replace("_", " ").title(),
                        "Source Column": v,
                    }
                    for k, v in active_map.items()
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.warning("No columns are mapped yet. Open Upload Dataset to map your columns.")

    with c2:
        st.markdown("#### Capability check")
        if unavailable:
            for cap, msg in unavailable.items():
                st.markdown(f"- **{cap}:** {msg}")
        else:
            st.success("All analytical modules have the required columns mapped.")
