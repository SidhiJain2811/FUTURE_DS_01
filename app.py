from pathlib import Path

import streamlit as st

from utils.ui import init_session_state, render_sidebar_footer

st.set_page_config(
    page_title="FUTURE_DS_01 | SmartSales AI",
    page_icon=":material/analytics:",
    layout="wide",
    initial_sidebar_state="expanded",
)

css_path = Path(__file__).parent / "assets" / "styles.css"
if css_path.exists():
    st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

init_session_state()

logo_path = Path(__file__).parent / "assets" / "logo.svg"
if logo_path.exists():
    st.logo(str(logo_path), size="large")

pages = {
    "Workspace": [
        st.Page("pages/overview.py", title="Overview", icon=":material/home:", default=True),
        st.Page("pages/upload.py", title="Upload Dataset", icon=":material/upload_file:"),
        st.Page("pages/data_quality.py", title="Data Quality & Cleaning", icon=":material/fact_check:"),
    ],
    "Analytics": [
        st.Page("pages/dashboard.py", title="Sales Dashboard", icon=":material/dashboard:"),
        st.Page("pages/product_analysis.py", title="Product Analysis", icon=":material/inventory_2:"),
        st.Page("pages/category_analysis.py", title="Category Analysis", icon=":material/category:"),
        st.Page("pages/regional_analysis.py", title="Regional Analysis", icon=":material/public:"),
        st.Page("pages/revenue_trends.py", title="Revenue Trends", icon=":material/show_chart:"),
    ],
    "Reporting": [
        st.Page("pages/insights.py", title="AI Business Insights", icon=":material/lightbulb:"),
        st.Page("pages/reports.py", title="Download Reports", icon=":material/description:"),
    ],
}

nav = st.navigation(pages)
render_sidebar_footer()
nav.run()
