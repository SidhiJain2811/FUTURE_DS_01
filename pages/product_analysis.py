import plotly.express as px
import streamlit as st

from modules.product_analysis import analyze_products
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
    "Product Analysis",
    "Identify revenue leaders, volume drivers, Pareto concentration, and lowest-performing SKUs.",
    eyebrow="SKU & Assortment",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="prod")

top_n = st.slider("Number of products in ranking views", min_value=5, max_value=25, value=10)
res = analyze_products(filtered_df, mapping, top_n=top_n)

if not res.get("available"):
    render_empty_state("Product analysis unavailable", res.get("reason", "Required columns are missing."))
    st.stop()

table = res["table"]
top_rev = res["top_revenue"]
bottom_rev = res["bottom_revenue"]

m1, m2, m3, m4 = st.columns(4)
with m1:
    render_metric_card("Unique Products", f"{res['product_count']:,}", "Under current filters")
with m2:
    leader = table.iloc[0]
    render_metric_card("Top Product Revenue", fmt_currency(leader["Revenue"], symbol, compact=True), str(leader["Product"])[:34])
with m3:
    render_metric_card("Top Product Share", f"{leader['Revenue Share %']:.1f}%", "Share of total revenue")
with m4:
    render_metric_card("80% Revenue Drivers", f"{res['pareto_80_count']:,} SKUs", f"of {res['product_count']:,} products")

if not res["has_profit"]:
    st.info("No Profit column is mapped. Products are ranked by revenue and volume only — profitability cannot be determined.")

t_rev, t_units, t_low, t_all = st.tabs(
    ["Top by Revenue", "Top by Units Sold", "Lowest Revenue", "Full Table"]
)

with t_rev:
    plot_df = top_rev.iloc[::-1]
    fig = px.bar(
        plot_df,
        x="Revenue",
        y="Product",
        orientation="h",
        color="Profit Margin %" if res["has_profit"] else None,
        color_continuous_scale="Teal" if res["has_profit"] else None,
        labels={"Revenue": f"Revenue ({symbol})", "Product": ""},
    )
    if not res["has_profit"]:
        fig.update_traces(marker_color=PALETTE[0])
    fig = style_plotly(fig, height=max(360, 28 * len(plot_df) + 90), title=f"Top {len(top_rev)} Products by Revenue")
    fig.update_xaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")

    st.dataframe(top_rev.round(2), width="stretch", hide_index=True)

with t_units:
    if res["has_qty"] and not res["top_units"].empty:
        u_df = res["top_units"].iloc[::-1]
        fig = px.bar(u_df, x="Units Sold", y="Product", orientation="h", labels={"Product": ""})
        fig.update_traces(marker_color=PALETTE[1])
        fig = style_plotly(fig, height=max(360, 28 * len(u_df) + 90), title=f"Top {len(res['top_units'])} Products by Units Sold")
        st.plotly_chart(fig, width="stretch")
        st.dataframe(res["top_units"].round(2), width="stretch", hide_index=True)
    else:
        st.info("No Quantity column mapped. Map Quantity on the Upload Dataset page to rank products by units sold.")

with t_low:
    l_df = bottom_rev.iloc[::-1]
    fig = px.bar(l_df, x="Revenue", y="Product", orientation="h", labels={"Revenue": f"Revenue ({symbol})", "Product": ""})
    fig.update_traces(marker_color=PALETTE[5])
    fig = style_plotly(fig, height=max(340, 26 * len(l_df) + 90), title=f"Lowest {len(bottom_rev)} Products by Revenue")
    fig.update_xaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")
    st.dataframe(bottom_rev.round(2), width="stretch", hide_index=True)

    if res["has_profit"] and not res["unprofitable"].empty:
        st.warning(f"{len(res['unprofitable'])} product(s) generated negative total profit:")
        st.dataframe(res["unprofitable"].round(2), width="stretch", hide_index=True)

with t_all:
    st.dataframe(table.round(2), width="stretch", hide_index=True)
    st.download_button(
        "Export product ranking CSV",
        data=dataframe_to_csv_bytes(table.round(2)),
        file_name="product_performance.csv",
        mime="text/csv",
    )
