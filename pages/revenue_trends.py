import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from modules.report_generator import dataframe_to_csv_bytes
from modules.trend_analysis import analyze_trends
from utils.formatting import PALETTE, fmt_currency, fmt_percent, style_plotly
from utils.ui import (
    get_currency_symbol,
    render_empty_state,
    render_filter_bar,
    render_metric_card,
    render_page_header,
    require_dataset,
)

render_page_header(
    "Revenue Trends",
    "Track daily, weekly, monthly, quarterly, and yearly sales momentum. Seasonality and annual growth are only shown when date coverage supports them.",
    eyebrow="Time Series & Growth",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="trend")

res = analyze_trends(filtered_df, mapping)
if not res.get("available"):
    render_empty_state("Trend analysis unavailable", res.get("reason", "Map an Order Date and Sales column."))
    st.stop()

m1, m2, m3, m4 = st.columns(4)
with m1:
    render_metric_card(
        "Date Span",
        f"{res['span_days']:,} days",
        f"{res['min_date'].strftime('%Y-%m-%d')} → {res['max_date'].strftime('%Y-%m-%d')}",
    )
with m2:
    bm = res["best_month"]
    render_metric_card(
        "Peak Month",
        bm["Label"] if bm else "—",
        fmt_currency(bm["Revenue"], symbol, compact=True) if bm else "Need 2+ months",
    )
with m3:
    wm = res["worst_month"]
    render_metric_card(
        "Lowest Month",
        wm["Label"] if wm else "—",
        fmt_currency(wm["Revenue"], symbol, compact=True) if wm else "Need 2+ months",
    )
with m4:
    og = res["overall_monthly_growth"]
    render_metric_card(
        "First → Last Month",
        fmt_percent(og, signed=True) if og is not None else "—",
        "Raw change (check partial months)",
    )

granularity_options = ["Daily", "Weekly", "Monthly"]
if res["has_quarterly"]:
    granularity_options.append("Quarterly")
if res["has_yearly"]:
    granularity_options.append("Yearly")

selected = st.radio(
    "Aggregation period",
    options=granularity_options,
    index=min(2, len(granularity_options) - 1),
    horizontal=True,
)
series_map = {
    "Daily": res["daily"],
    "Weekly": res["weekly"],
    "Monthly": res["monthly"],
    "Quarterly": res["quarterly"],
    "Yearly": res["yearly"],
}
ts_df = series_map[selected]

if not res["has_quarterly"]:
    st.caption("Quarterly trend hidden: dataset spans fewer than 2 distinct quarters.")
if not res["has_yearly"]:
    st.caption("Yearly trend hidden: dataset spans less than 1 full year or fewer than 2 distinct years.")

# Primary revenue line chart
fig = go.Figure()
fig.add_trace(
    go.Scatter(
        x=ts_df["Label"],
        y=ts_df["Revenue"],
        mode="lines+markers" if len(ts_df) <= 40 else "lines",
        name="Revenue",
        line=dict(color=PALETTE[0], width=2.2),
        marker=dict(size=5),
        hovertemplate="%{x}<br>Revenue: " + symbol + "%{y:,.2f}<extra></extra>",
    )
)
if res["has_profit"]:
    fig.add_trace(
        go.Scatter(
            x=ts_df["Label"],
            y=ts_df["Profit"],
            mode="lines",
            name="Profit",
            line=dict(color=PALETTE[1], width=1.8, dash="dash"),
            hovertemplate="%{x}<br>Profit: " + symbol + "%{y:,.2f}<extra></extra>",
        )
    )
fig = style_plotly(fig, height=380, title=f"{selected} Revenue" + (" & Profit" if res["has_profit"] else ""))
fig.update_yaxes(tickprefix=symbol)
st.plotly_chart(fig, width="stretch")

# Growth rate bar chart
growth_df = ts_df.dropna(subset=["Growth %"])
if not growth_df.empty and len(growth_df) <= 60:
    bar_colors = [PALETTE[0] if v >= 0 else "#DC2626" for v in growth_df["Growth %"]]
    gfig = go.Figure(
        go.Bar(
            x=growth_df["Label"],
            y=growth_df["Growth %"],
            marker_color=bar_colors,
            hovertemplate="%{x}: %{y:+.1f}%<extra></extra>",
        )
    )
    gfig = style_plotly(gfig, height=280, title=f"{selected} Period-over-Period Growth (%)")
    gfig.update_yaxes(ticksuffix="%")
    st.plotly_chart(gfig, width="stretch")

# Seasonality & Day-of-week
c1, c2 = st.columns(2)
with c1:
    if res["has_seasonality"] and not res["seasonality"].empty:
        seas = res["seasonality"]
        sfig = px.bar(
            seas,
            x="Month",
            y="Avg Monthly Revenue",
            labels={"Avg Monthly Revenue": f"Avg Revenue ({symbol})"},
        )
        sfig.update_traces(marker_color=PALETTE[2])
        sfig = style_plotly(sfig, height=320, title="Average Revenue by Calendar Month")
        sfig.update_yaxes(tickprefix=symbol)
        st.plotly_chart(sfig, width="stretch")
        if not res["has_yoy_seasonality"]:
            st.caption("Dataset covers 12–23 months; treat seasonal spikes as directional until 24+ months are available.")
    else:
        st.info(
            f"Seasonality analysis requires at least 12 distinct months of history "
            f"(current dataset has {res['distinct_months']} month(s))."
        )

with c2:
    if not res["dow_table"].empty:
        dfig = px.bar(
            res["dow_table"],
            x="Day",
            y="Revenue",
            labels={"Revenue": f"Revenue ({symbol})"},
        )
        dfig.update_traces(marker_color=PALETTE[1])
        dfig = style_plotly(dfig, height=320, title="Revenue by Day of Week")
        dfig.update_yaxes(tickprefix=symbol)
        st.plotly_chart(dfig, width="stretch")
    else:
        st.caption("Day-of-week distribution appears when data spans at least 21 days.")

with st.expander(f"View {selected.lower()} data table", expanded=False):
    export_df = ts_df.copy()
    num_cols = export_df.select_dtypes(include="number").columns
    export_df[num_cols] = export_df[num_cols].round(2)
    st.dataframe(export_df, width="stretch", hide_index=True)
    st.download_button(
        f"Export {selected.lower()} trends CSV",
        data=dataframe_to_csv_bytes(export_df),
        file_name=f"revenue_trends_{selected.lower()}.csv",
        mime="text/csv",
    )
