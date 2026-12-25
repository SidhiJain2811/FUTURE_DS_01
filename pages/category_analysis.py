import plotly.express as px
import streamlit as st

from modules.category_analysis import analyze_categories
from modules.report_generator import dataframe_to_csv_bytes
from utils.formatting import PALETTE, fmt_currency, style_plotly
from utils.ui import (
    get_currency_symbol,
    render_empty_state,
    render_filter_bar,
    render_metric_card,
    render_page_header,
    require_dataset,
)

render_page_header(
    "Category Analysis",
    "Compare revenue contribution, order counts, volume, and profit margins across product categories.",
    eyebrow="Mix & Contribution",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="cat")

res = analyze_categories(filtered_df, mapping)
if not res.get("available"):
    render_empty_state("Category analysis unavailable", res.get("reason", "Required columns are missing."))
    st.stop()

table = res["table"]
best = res["best_category"]
lowest = res["lowest_category"]

m1, m2, m3, m4 = st.columns(4)
with m1:
    render_metric_card("Categories", f"{res['category_count']:,}", "Active categories")
with m2:
    render_metric_card("Top Category", str(best["Category"]), f"{fmt_currency(best['Revenue'], symbol, compact=True)} · {best['Share %']:.1f}%")
with m3:
    render_metric_card("Lowest Category", str(lowest["Category"]), f"{fmt_currency(lowest['Revenue'], symbol, compact=True)} · {lowest['Share %']:.1f}%")
with m4:
    if res["has_profit"]:
        top_margin_row = table.dropna(subset=["Profit Margin %"]).sort_values("Profit Margin %", ascending=False)
        if not top_margin_row.empty:
            tm = top_margin_row.iloc[0]
            render_metric_card("Highest Margin", f"{tm['Profit Margin %']:.1f}%", str(tm["Category"]))
        else:
            render_metric_card("Highest Margin", "—", "No non-zero revenue")
    else:
        render_metric_card("Highest Margin", "N/A", "No Profit column mapped")

c1, c2 = st.columns([1.25, 1])
with c1:
    fig = px.bar(
        table,
        x="Category",
        y="Revenue",
        color="Profit Margin %" if res["has_profit"] else None,
        color_continuous_scale="Teal" if res["has_profit"] else None,
        labels={"Revenue": f"Revenue ({symbol})"},
    )
    if not res["has_profit"]:
        fig.update_traces(marker_color=PALETTE[0])
    fig = style_plotly(fig, height=360, title="Revenue by Category")
    fig.update_yaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")

with c2:
    fig = px.pie(
        table,
        values="Revenue",
        names="Category",
        hole=0.52,
        color_discrete_sequence=PALETTE,
    )
    fig.update_traces(textposition="inside", textinfo="percent", insidetextorientation="horizontal")
    fig = style_plotly(fig, height=360, title="Share of Total Revenue")
    fig.update_layout(
        showlegend=True,
        legend=dict(orientation="h", yanchor="top", y=-0.04, xanchor="center", x=0.5, font=dict(size=11)),
        annotations=[
            dict(
                text=f"<b>{fmt_currency(res['total_revenue'], symbol, compact=True)}</b><br><span style='font-size:10px;color:#6B7280'>Total</span>",
                x=0.5,
                y=0.5,
                showarrow=False,
                font=dict(size=15, color="#111827"),
            )
        ],
    )
    st.plotly_chart(fig, width="stretch")

if res["has_profit"]:
    comp = table.melt(id_vars=["Category"], value_vars=["Revenue", "Profit"], var_name="Metric", value_name="Amount")
    fig = px.bar(comp, x="Category", y="Amount", color="Metric", barmode="group", color_discrete_sequence=[PALETTE[0], PALETTE[1]])
    fig = style_plotly(fig, height=340, title="Revenue vs Profit by Category")
    fig.update_yaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")
elif res["has_qty"]:
    fig = px.bar(table, x="Category", y="Units Sold")
    fig.update_traces(marker_color=PALETTE[1])
    fig = style_plotly(fig, height=320, title="Units Sold by Category")
    st.plotly_chart(fig, width="stretch")

st.markdown("### Category breakdown table")
st.dataframe(table.round(2), width="stretch", hide_index=True)
st.download_button(
    "Export category summary CSV",
    data=dataframe_to_csv_bytes(table.round(2)),
    file_name="category_performance.csv",
    mime="text/csv",
)
