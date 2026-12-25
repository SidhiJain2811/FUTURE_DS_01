from datetime import timedelta

import plotly.express as px
import streamlit as st

from modules.category_analysis import analyze_categories
from modules.data_cleaner import inspect_data_quality
from modules.kpi_calculator import calculate_kpis, compare_periods, get_dataset_date_bounds
from modules.product_analysis import analyze_products
from modules.regional_analysis import analyze_regions
from modules.trend_analysis import analyze_trends
from utils.formatting import PALETTE, fmt_currency, fmt_integer, fmt_percent, style_plotly
from utils.ui import (
    get_currency_symbol,
    render_filter_bar,
    render_kpi_card,
    render_page_header,
    require_dataset,
)

render_page_header(
    "Sales Dashboard",
    "Core revenue, order, volume, and margin metrics with interactive filters. Every figure updates dynamically from the active dataset.",
    eyebrow="Analytics Overview",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="dash")

kpis = calculate_kpis(filtered_df, mapping)

if not st.session_state.get("cleaning_applied"):
    _q = inspect_data_quality(df, mapping, dayfirst=st.session_state.get("dayfirst_dates", False))
    _n_issues = len(_q["issues"])
    if _n_issues > 0:
        st.markdown(
            f'<div class="ss-nudge">Viewing raw upload ({_n_issues} data quality item(s) detected, such as duplicates, missing values, invalid dates, or inconsistent casing). Open <strong>Data Quality &amp; Cleaning</strong> to review before final reporting.</div>',
            unsafe_allow_html=True,
        )

r1 = st.columns(4)
for col, key in zip(r1, ("total_revenue", "total_orders", "total_units", "total_profit")):
    with col:
        render_kpi_card(kpis[key], symbol, primary=(key == "total_revenue"))

r2 = st.columns(3)
for col, key in zip(r2, ("aov", "asp", "profit_margin")):
    with col:
        render_kpi_card(kpis[key], symbol)

# Charts row 1: Revenue trend + Category share
c_left, c_right = st.columns([1.45, 1])
with c_left:
    trends = analyze_trends(filtered_df, mapping)
    if trends.get("available") and not trends["monthly"].empty:
        m_df = trends["monthly"]
        fig = px.area(
            m_df,
            x="Label",
            y="Revenue",
            labels={"Label": "Month", "Revenue": f"Revenue ({symbol})"},
        )
        fig.update_traces(line_color=PALETTE[0], line_width=2.2, fillcolor="rgba(15, 118, 110, 0.10)")
        fig = style_plotly(fig, height=340, title="Monthly Revenue")
        fig.update_yaxes(tickprefix=symbol)
        st.plotly_chart(fig, width="stretch")
    else:
        st.info(trends.get("reason", "Map Order Date and Sales to display revenue trends."))

with c_right:
    cats = analyze_categories(filtered_df, mapping)
    if cats.get("available"):
        c_df = cats["table"]
        fig = px.pie(
            c_df,
            values="Revenue",
            names="Category",
            hole=0.56,
            color_discrete_sequence=PALETTE,
        )
        fig.update_traces(
            textposition="inside",
            textinfo="percent",
            insidetextorientation="horizontal",
            hovertemplate="%{label}: " + symbol + "%{value:,.2f} (%{percent})<extra></extra>",
        )
        fig = style_plotly(fig, height=340, title="Revenue by Category")
        fig.update_layout(
            showlegend=True,
            legend=dict(orientation="h", yanchor="top", y=-0.04, xanchor="center", x=0.5, font=dict(size=11)),
            annotations=[
                dict(
                    text=f"<b>{fmt_currency(cats['total_revenue'], symbol, compact=True)}</b><br><span style='font-size:10px;color:#6B7280'>Total</span>",
                    x=0.5,
                    y=0.5,
                    showarrow=False,
                    font=dict(size=15, color="#111827"),
                )
            ],
        )
        st.plotly_chart(fig, width="stretch")
    else:
        st.info(cats.get("reason", "Map Category and Sales to display category share."))

# Charts row 2: Top products + Regional bar
c3, c4 = st.columns(2)
with c3:
    prods = analyze_products(filtered_df, mapping, top_n=8)
    if prods.get("available"):
        tp = prods["top_revenue"].iloc[::-1]
        fig = px.bar(
            tp,
            x="Revenue",
            y="Product",
            orientation="h",
            labels={"Revenue": f"Revenue ({symbol})", "Product": ""},
        )
        fig.update_traces(marker_color=PALETTE[0])
        fig = style_plotly(fig, height=340, title="Top Products by Revenue")
        fig.update_xaxes(tickprefix=symbol)
        st.plotly_chart(fig, width="stretch")
    else:
        st.info(prods.get("reason", "Map Product Name and Sales to display top products."))

with c4:
    regs = analyze_regions(filtered_df, mapping)
    if regs.get("available"):
        dim = regs["primary_dimension"]
        r_df = regs["table"]
        fig = px.bar(
            r_df,
            x=dim,
            y="Revenue",
            labels={dim: dim, "Revenue": f"Revenue ({symbol})"},
        )
        fig.update_traces(marker_color=PALETTE[1])
        fig = style_plotly(fig, height=340, title=f"Revenue by {dim}")
        fig.update_yaxes(tickprefix=symbol)
        st.plotly_chart(fig, width="stretch")
    else:
        st.info(regs.get("reason", "Map Region/State/City and Sales to display regional comparisons."))

# Period comparison
date_bounds = get_dataset_date_bounds(df, mapping)
if date_bounds is not None and (date_bounds[1] - date_bounds[0]).days >= 14:
    st.markdown("### Period-over-period comparison")
    min_d, max_d = date_bounds[0].date(), date_bounds[1].date()
    mid_d = min_d + (max_d - min_d) // 2

    with st.expander("Compare two custom date windows", expanded=False):
        pc1, pc2 = st.columns(2)
        with pc1:
            pa = st.date_input("Period A (baseline)", value=(min_d, mid_d), min_value=min_d, max_value=max_d, key="comp_a")
        with pc2:
            pb_start = min(max_d, mid_d + timedelta(days=1))
            pb = st.date_input("Period B (comparison)", value=(pb_start, max_d), min_value=min_d, max_value=max_d, key="comp_b")

        if (
            isinstance(pa, (tuple, list)) and len(pa) == 2
            and isinstance(pb, (tuple, list)) and len(pb) == 2
        ):
            comp = compare_periods(df, mapping, (pa[0], pa[1]), (pb[0], pb[1]))
            if comp is not None and not comp.empty:
                display_rows = []
                for _, row in comp.iterrows():
                    kind = row["kind"]
                    if kind == "currency":
                        fa = fmt_currency(row["Period A"], symbol)
                        fb = fmt_currency(row["Period B"], symbol)
                        fc = fmt_currency(row["Change"], symbol)
                        fp = fmt_percent(row["Change %"], signed=True)
                    elif kind == "integer":
                        fa = fmt_integer(row["Period A"])
                        fb = fmt_integer(row["Period B"])
                        fc = fmt_integer(row["Change"])
                        fp = fmt_percent(row["Change %"], signed=True)
                    else:
                        fa = fmt_percent(row["Period A"])
                        fb = fmt_percent(row["Period B"])
                        fc = f"{row['Change']:+.1f} pp" if row["Change"] is not None else "—"
                        fp = "—"
                    display_rows.append(
                        {"Metric": row["Metric"], "Period A": fa, "Period B": fb, "Change": fc, "Delta %": fp}
                    )
                st.dataframe(display_rows, width="stretch", hide_index=True)

with st.expander("KPI formula reference", expanded=False):
    st.markdown(
        """
        - **Total Revenue** = `SUM(Sales)`
        - **Total Orders** = `COUNT_DISTINCT(Order ID)` (falls back to row count with a note if Order ID is unmapped)
        - **Total Units Sold** = `SUM(Quantity)`
        - **Total Profit** = `SUM(Profit)` *(only when Profit is provided)*
        - **Average Order Value (AOV)** = `Total Revenue / Total Orders`
        - **Average Selling Price (ASP)** = `Total Revenue / Total Units Sold` *(or `MEAN(Unit Price)` if Quantity/Sales missing)*
        - **Profit Margin (%)** = `(Total Profit / Total Revenue) × 100` *(only when valid Profit and non-zero Revenue exist)*
        """
    )
