import plotly.express as px
import streamlit as st

from modules.regional_analysis import analyze_regions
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
    "Regional Analysis",
    "Compare sales territories, states, and cities. Geographic maps appear automatically when standard country or US state names are present.",
    eyebrow="Geography & Territories",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="reg")

res = analyze_regions(filtered_df, mapping)
if not res.get("available"):
    render_empty_state("Regional analysis unavailable", res.get("reason", "Map a Region, Country, State, or City column."))
    st.stop()

dim = res["primary_dimension"]
table = res["table"]
best = res["best_region"]
lowest = res["lowest_region"]

m1, m2, m3, m4 = st.columns(4)
with m1:
    render_metric_card(f"{dim}s", f"{len(table):,}", "Active markets")
with m2:
    render_metric_card(f"Top {dim}", str(best[dim]), f"{fmt_currency(best['Revenue'], symbol, compact=True)} · {best['Share %']:.1f}%")
with m3:
    render_metric_card(f"Lowest {dim}", str(lowest[dim]), f"{fmt_currency(lowest['Revenue'], symbol, compact=True)} · {lowest['Share %']:.1f}%")
with m4:
    ratio = (best["Revenue"] / lowest["Revenue"]) if lowest["Revenue"] > 0 else None
    render_metric_card("Leader / Lowest", f"{ratio:.1f}×" if ratio else "—", "Revenue spread")

c1, c2 = st.columns([1.2, 1])
with c1:
    fig = px.bar(
        table,
        x=dim,
        y="Revenue",
        labels={"Revenue": f"Revenue ({symbol})"},
    )
    fig.update_traces(marker_color=PALETTE[0])
    fig = style_plotly(fig, height=350, title=f"Revenue by {dim}")
    fig.update_yaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")

with c2:
    metric_choice = "Profit" if res["has_profit"] else ("Units Sold" if res["has_qty"] else "Orders")
    fig = px.bar(
        table,
        x=dim,
        y=metric_choice,
    )
    fig.update_traces(marker_color=PALETTE[1])
    fig = style_plotly(fig, height=350, title=f"{metric_choice} by {dim}")
    if metric_choice == "Profit":
        fig.update_yaxes(tickprefix=symbol)
    st.plotly_chart(fig, width="stretch")

# Map view when real geographic boundaries match
if res["map_type"] == "usa_states" and res["us_map_data"] is not None:
    st.markdown("### Geographic map (US states)")
    us_df = res["us_map_data"]
    fig = px.choropleth(
        us_df,
        locations="state_code",
        locationmode="USA-states",
        color="Revenue",
        scope="usa",
        hover_name="State",
        color_continuous_scale="Teal",
        labels={"Revenue": f"Revenue ({symbol})"},
    )
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=20, b=0), paper_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch")
elif res["map_type"] == "world_countries" and res["country_table"] is not None:
    st.markdown("### Geographic map (countries)")
    ct = res["country_table"]
    fig = px.choropleth(
        ct,
        locations="Country",
        locationmode="country names",
        color="Revenue",
        hover_name="Country",
        color_continuous_scale="Teal",
        labels={"Revenue": f"Revenue ({symbol})"},
    )
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=20, b=0), paper_bgcolor="#FFFFFF")
    st.plotly_chart(fig, width="stretch")
else:
    st.caption("No standard country or US state names detected for a map projection; showing comparative tables below.")

st.markdown(f"### {dim} summary table")
st.dataframe(table.round(2), width="stretch", hide_index=True)

if res["state_table"] is not None and dim != "State":
    with st.expander("State / province breakdown", expanded=False):
        st.dataframe(res["state_table"].round(2), width="stretch", hide_index=True)

if res["city_table"] is not None and dim != "City":
    with st.expander("Top cities breakdown", expanded=False):
        st.dataframe(res["city_table"].head(25).round(2), width="stretch", hide_index=True)

st.download_button(
    "Export regional summary CSV",
    data=dataframe_to_csv_bytes(table.round(2)),
    file_name="regional_performance.csv",
    mime="text/csv",
)
