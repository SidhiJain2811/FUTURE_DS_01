import html

import streamlit as st

from modules.insights_engine import generate_insights
from modules.report_generator import (
    build_excel_report,
    build_pdf_report,
    dataframe_to_csv_bytes,
)
from utils.ui import (
    get_currency_symbol,
    render_filter_bar,
    render_page_header,
    require_dataset,
)

render_page_header(
    "Download Reports",
    "Export a formatted PDF executive report, a multi-sheet Excel analytics workbook, or the cleaned dataset as CSV.",
    eyebrow="Deliverables & Exports",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

meta = st.session_state["dataset_meta"]
stem = meta["file_name"].rsplit(".", 1)[0]
symbol = get_currency_symbol()
cleaning_summary = st.session_state.get("cleaning_summary")

filtered_df = render_filter_bar(df, mapping, key_prefix="rep")
insights = generate_insights(filtered_df, mapping, currency_symbol=symbol)
cache_tag = f"{meta.get('fingerprint')}:{len(filtered_df)}:{symbol}:{bool(st.session_state.get('cleaning_applied'))}"

st.markdown(
    f"""
    <div class="ss-panel">
        <div class="ss-panel-title">Export scope</div>
        <p class="ss-panel-body">
            Source file: <strong>{html.escape(meta['file_name'])}</strong> ·
            Rows included: <strong>{len(filtered_df):,}</strong> ·
            Currency symbol: <strong>{html.escape(symbol or 'None')}</strong> ·
            Insights generated: <strong>{len(insights)}</strong>
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

c1, c2, c3 = st.columns(3)

with c1:
    st.markdown("#### PDF Analytics Report")
    st.caption(
        "Includes header summary, data quality score, cleaning log, KPI table with formulas, "
        "trend/product/regional charts, category breakdown, and recommendations."
    )
    if st.button("Build PDF report", type="primary", width="stretch"):
        with st.spinner("Rendering PDF report and charts..."):
            pdf_bytes = build_pdf_report(
                filtered_df,
                mapping,
                dataset_name=meta["file_name"],
                cleaning_summary=cleaning_summary,
                currency_symbol=symbol,
                custom_insights=insights,
            )
            st.session_state["_pdf_cache"] = (cache_tag, f"FUTURE_DS_01_{stem}_report.pdf", pdf_bytes)
    cached_pdf = st.session_state.get("_pdf_cache")
    if cached_pdf and cached_pdf[0] == cache_tag:
        _, fname, data = cached_pdf
        st.download_button(
            "Download PDF report",
            data=data,
            file_name=fname,
            mime="application/pdf",
            width="stretch",
        )

with c2:
    st.markdown("#### Excel Workbook (.xlsx)")
    st.caption(
        "Multi-sheet report with Overview KPIs, Data Quality, Products, Categories, Regions, "
        "Monthly Trends, Insights, and Cleaned Data."
    )
    if st.button("Build Excel workbook", width="stretch"):
        with st.spinner("Building Excel workbook..."):
            xlsx_bytes = build_excel_report(
                filtered_df,
                mapping,
                dataset_name=meta["file_name"],
                cleaning_summary=cleaning_summary,
                currency_symbol=symbol,
            )
            st.session_state["_xlsx_cache"] = (cache_tag, f"FUTURE_DS_01_{stem}_analysis.xlsx", xlsx_bytes)
    cached_xlsx = st.session_state.get("_xlsx_cache")
    if cached_xlsx and cached_xlsx[0] == cache_tag:
        _, fname, data = cached_xlsx
        st.download_button(
            "Download Excel workbook",
            data=data,
            file_name=fname,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )

with c3:
    st.markdown("#### Active Dataset (CSV)")
    st.caption(
        "Raw CSV export of the currently active (cleaned and/or filtered) table for use in Power BI, "
        "Tableau, Excel, or Python."
    )
    st.download_button(
        "Download CSV dataset",
        data=dataframe_to_csv_bytes(filtered_df),
        file_name=f"{stem}_active.csv",
        mime="text/csv",
        width="stretch",
    )

st.markdown("---")
st.caption("Tip: To save individual interactive charts as PNGs, hover any chart in the dashboard pages and click the camera icon in Plotly's toolbar.")
