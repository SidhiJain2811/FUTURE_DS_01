from __future__ import annotations

from typing import Optional

import pandas as pd
import plotly.graph_objects as go

CURRENCY_SYMBOLS = {
    "USD ($)": "$",
    "INR (₹)": "₹",
    "EUR (€)": "€",
    "GBP (£)": "£",
    "None": "",
}

PALETTE = [
    "#0F766E",  # deep teal (primary)
    "#334155",  # slate
    "#2563EB",  # muted cobalt
    "#D97706",  # ochre
    "#0891B2",  # steel cyan
    "#64748B",  # cool grey
    "#4F46E5",  # restrained indigo
    "#059669",  # emerald
]


def fmt_currency(val: Optional[float], symbol: str = "$", compact: bool = False) -> str:
    if val is None or pd.isna(val):
        return "—"
    sign = "-" if val < 0 else ""
    av = abs(val)
    if compact:
        if av >= 1_000_000_000:
            return f"{sign}{symbol}{av / 1_000_000_000:,.2f}B"
        if av >= 1_000_000:
            return f"{sign}{symbol}{av / 1_000_000:,.2f}M"
        if av >= 10_000:
            return f"{sign}{symbol}{av / 1_000:,.1f}K"
    return f"{sign}{symbol}{av:,.2f}"


def fmt_integer(val: Optional[float]) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{val:,.0f}"


def fmt_percent(val: Optional[float], decimals: int = 1, signed: bool = False) -> str:
    if val is None or pd.isna(val):
        return "—"
    prefix = "+" if signed and val > 0 else ""
    return f"{prefix}{val:.{decimals}f}%"


def style_plotly(fig: go.Figure, height: int = 360, title: str = "") -> go.Figure:
    """Apply consistent, uncluttered light-mode styling to Plotly figures."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color="#111827", family="Inter, Segoe UI, sans-serif"), x=0, xanchor="left") if title else None,
        height=height,
        margin=dict(l=14, r=14, t=42 if title else 18, b=28),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family="Inter, Segoe UI, sans-serif", size=12, color="#374151"),
        colorway=PALETTE,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(size=11)),
        hoverlabel=dict(bgcolor="#111827", font_size=12, font_color="#FFFFFF", bordercolor="#111827"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#E5E7EB", tickfont=dict(size=11, color="#6B7280"))
    fig.update_yaxes(gridcolor="#F1F5F9", zerolinecolor="#CBD5E1", linecolor="#FFFFFF", tickfont=dict(size=11, color="#6B7280"))
    return fig
