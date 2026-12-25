from __future__ import annotations

import html
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st

from modules.data_cleaner import ensure_effective_mapping
from modules.kpi_calculator import KPIResult, apply_filters, get_dataset_date_bounds
from utils.formatting import CURRENCY_SYMBOLS, fmt_currency, fmt_integer, fmt_percent


def init_session_state() -> None:
    defaults = {
        "raw_df": None,
        "cleaned_df": None,
        "dataset_meta": None,
        "column_mapping": {},
        "mapping_details": {},
        "cleaning_summary": None,
        "cleaning_applied": False,
        "currency_label": "USD ($)",
        "dayfirst_dates": False,
        "uploaded_bytes_cache": None,
        "uploaded_name_cache": None,
        "uploaded_ext_cache": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def reset_workspace_state() -> None:
    for key in (
        "raw_df",
        "cleaned_df",
        "dataset_meta",
        "column_mapping",
        "mapping_details",
        "cleaning_summary",
        "cleaning_applied",
        "uploaded_bytes_cache",
        "uploaded_name_cache",
        "uploaded_ext_cache",
        "_pdf_cache",
        "_xlsx_cache",
    ):
        st.session_state[key] = {} if key in ("column_mapping", "mapping_details") else (False if key == "cleaning_applied" else None)


def get_currency_symbol() -> str:
    return CURRENCY_SYMBOLS.get(st.session_state.get("currency_label", "USD ($)"), "$")


def get_active_df() -> Optional[pd.DataFrame]:
    if st.session_state.get("cleaned_df") is not None:
        return st.session_state["cleaned_df"]
    return st.session_state.get("raw_df")


def get_effective_mapping() -> Dict[str, Optional[str]]:
    df = get_active_df()
    raw_map = st.session_state.get("column_mapping") or {}
    if df is None:
        return raw_map
    return ensure_effective_mapping(df, raw_map)


def render_page_header(title: str, subtitle: str, eyebrow: str = "") -> None:
    eyebrow_html = f'<div class="ss-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
    st.markdown(
        f"""
        <div class="ss-page-header">
            {eyebrow_html}
            <h1 class="ss-page-title">{html.escape(title)}</h1>
            <p class="ss-page-subtitle">{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(kpi: KPIResult, symbol: str, compact: bool = True, primary: bool = False) -> None:
    if not kpi.available or kpi.value is None:
        value_text = "N/A"
        cls = "ss-kpi-value ss-kpi-muted"
        foot = kpi.unavailable_reason or "Column not mapped"
    else:
        cls = "ss-kpi-value"
        if kpi.kind == "currency":
            value_text = fmt_currency(kpi.value, symbol, compact=compact)
        elif kpi.kind == "integer":
            value_text = fmt_integer(kpi.value)
        else:
            value_text = fmt_percent(kpi.value, decimals=1)
        foot = kpi.formula + (f" · {kpi.note}" if kpi.note else "")

    card_cls = "ss-kpi-card ss-kpi-primary" if primary else "ss-kpi-card"
    st.markdown(
        f"""
        <div class="{card_cls}">
            <div class="ss-kpi-label">{html.escape(kpi.label)}</div>
            <div class="{cls}">{html.escape(value_text)}</div>
            <div class="ss-kpi-foot">{html.escape(foot)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_metric_card(label: str, value: str, footnote: str = "") -> None:
    st.markdown(
        f"""
        <div class="ss-kpi-card">
            <div class="ss-kpi-label">{html.escape(label)}</div>
            <div class="ss-kpi-value">{html.escape(value)}</div>
            <div class="ss-kpi-foot">{html.escape(footnote)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, message: str, hint: str = "") -> None:
    hint_html = f'<p class="ss-empty-hint">{html.escape(hint)}</p>' if hint else ""
    st.markdown(
        f"""
        <div class="ss-empty-state">
            <div class="ss-empty-title">{html.escape(title)}</div>
            <p class="ss-empty-body">{html.escape(message)}</p>
            {hint_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def require_dataset() -> Tuple[Optional[pd.DataFrame], Dict[str, Optional[str]]]:
    df = get_active_df()
    if df is None:
        render_empty_state(
            "No dataset loaded yet",
            "Upload a CSV or Excel sales file on the Upload Dataset page, or load the included sample dataset to explore the platform.",
            "All charts, KPIs, and insights are computed strictly from the active dataset in your session.",
        )
        return None, {}
    return df, get_effective_mapping()


def render_filter_bar(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    key_prefix: str = "flt",
) -> pd.DataFrame:
    """Render compact inline filters for date, category, region, and product where mapped."""
    eff = ensure_effective_mapping(df, mapping)
    date_bounds = get_dataset_date_bounds(df, eff)
    has_cat = bool(eff.get("category") and eff["category"] in df.columns)
    has_reg = bool(eff.get("region") and eff["region"] in df.columns)
    has_prod = bool(eff.get("product_name") and eff["product_name"] in df.columns)

    if not any([date_bounds is not None, has_cat, has_reg, has_prod]):
        return df

    with st.expander("Filter active view", expanded=False):
        cols = st.columns(4)
        selected_dates = None
        selected_cats: List[str] = []
        selected_regs: List[str] = []
        selected_prods: List[str] = []

        with cols[0]:
            if date_bounds is not None:
                min_d, max_d = date_bounds[0].date(), date_bounds[1].date()
                picked = st.date_input(
                    "Date range",
                    value=(min_d, max_d),
                    min_value=min_d,
                    max_value=max_d,
                    key=f"{key_prefix}_dates",
                )
                if isinstance(picked, (tuple, list)) and len(picked) == 2:
                    # Only apply date filter when user narrows the range so raw rows with NaT dates aren't silently dropped.
                    if picked[0] != min_d or picked[1] != max_d:
                        selected_dates = (pd.Timestamp(picked[0]), pd.Timestamp(picked[1]))
            else:
                st.caption("No Order Date mapped")

        with cols[1]:
            if has_cat:
                options = sorted(df[eff["category"]].dropna().astype(str).unique().tolist())
                selected_cats = st.multiselect("Category", options, key=f"{key_prefix}_cat")
            else:
                st.caption("No Category mapped")

        with cols[2]:
            if has_reg:
                options = sorted(df[eff["region"]].dropna().astype(str).unique().tolist())
                selected_regs = st.multiselect("Region", options, key=f"{key_prefix}_reg")
            else:
                st.caption("No Region mapped")

        with cols[3]:
            if has_prod:
                options = sorted(df[eff["product_name"]].dropna().astype(str).unique().tolist())
                selected_prods = st.multiselect("Product", options, key=f"{key_prefix}_prod")
            else:
                st.caption("No Product mapped")

    filtered = apply_filters(
        df,
        eff,
        date_range=selected_dates,
        products=selected_prods or None,
        categories=selected_cats or None,
        regions=selected_regs or None,
    )
    if len(filtered) != len(df):
        st.caption(f"Showing **{len(filtered):,}** of **{len(df):,}** rows matching current filters.")
    return filtered


def render_sidebar_footer() -> None:
    with st.sidebar:
        st.markdown("---")
        meta = st.session_state.get("dataset_meta")
        active_df = get_active_df()
        if meta and active_df is not None:
            status = "Cleaned" if st.session_state.get("cleaning_applied") else "Raw upload"
            st.markdown(
                f"""
                <div class="ss-sidebar-card">
                    <div class="ss-sidebar-label">Active Dataset</div>
                    <div class="ss-sidebar-name">{html.escape(meta['file_name'])}</div>
                    <div class="ss-sidebar-meta">{len(active_df):,} rows · {len(active_df.columns)} cols · {status}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Clear & start fresh", width="stretch"):
                reset_workspace_state()
                st.rerun()
        else:
            st.caption("No dataset loaded yet.")

        st.selectbox(
            "Display currency",
            list(CURRENCY_SYMBOLS.keys()),
            key="currency_label",
        )
        st.markdown(
            '<div class="ss-sidebar-foot">Session-only storage. Uploaded files are not written to disk.</div>',
            unsafe_allow_html=True,
        )
