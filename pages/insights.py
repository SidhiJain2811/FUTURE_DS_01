import html
import os

import streamlit as st

from modules.insights_engine import (
    build_aggregated_summary_payload,
    generate_insights,
    generate_optional_llm_summary,
)
from utils.ui import (
    get_currency_symbol,
    render_filter_bar,
    render_page_header,
    require_dataset,
)

render_page_header(
    "AI Business Insights",
    "Observations and actionable recommendations computed strictly from your active dataset. Observations cite verified metrics; recommendations suggest next steps.",
    eyebrow="Findings & Actions",
)

df, mapping = require_dataset()
if df is None:
    st.stop()

symbol = get_currency_symbol()
filtered_df = render_filter_bar(df, mapping, key_prefix="ins")

insights = generate_insights(filtered_df, mapping, currency_symbol=symbol)

topics = ["All"] + sorted({item.topic for item in insights})
selected_topic = st.selectbox("Filter by topic", topics, index=0)

visible = insights if selected_topic == "All" else [i for i in insights if i.topic == selected_topic]

for item in visible:
    sev_cls = {
        "positive": "ss-insight-positive",
        "warning": "ss-insight-warning",
        "info": "ss-insight-info",
    }.get(item.severity, "ss-insight-info")
    badge_cls = "ss-badge ss-badge-warning" if item.severity == "warning" else ("ss-badge" if item.severity == "positive" else "ss-badge ss-badge-neutral")
    st.markdown(
        f"""
        <div class="ss-insight-card {sev_cls}">
            <div class="ss-insight-meta">
                <span class="{badge_cls}">{html.escape(item.topic)}</span>
            </div>
            <div class="ss-insight-title">{html.escape(item.title)}</div>
            <p class="ss-insight-row"><strong>Observation:</strong> {html.escape(item.observation)}</p>
            <p class="ss-insight-row"><strong>Recommendation:</strong> {html.escape(item.recommendation)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown("---")
st.markdown("### Optional AI executive narrative")
st.caption(
    "Rule-based insights above work completely offline with zero external data sharing. "
    "If you want an additional prose summary from OpenAI, provide your own API key and grant explicit consent below. "
    "Only compact aggregated metrics are sent — never raw rows or customer identifiers."
)

env_key_present = bool(os.environ.get("OPENAI_API_KEY", "").strip())
with st.expander("Configure optional LLM summary", expanded=False):
    api_key_input = st.text_input(
        "OpenAI API Key (optional, session-only)",
        type="password",
        placeholder="sk-..." if not env_key_present else "Using OPENAI_API_KEY from environment",
    )
    model_name = st.text_input("Model", value="gpt-4o-mini")
    consent = st.checkbox(
        "I consent to sending aggregated summary metrics (no raw rows) to the configured OpenAI API endpoint.",
        value=False,
    )

    if st.button("Generate AI narrative", disabled=not consent):
        key_to_use = api_key_input.strip() or os.environ.get("OPENAI_API_KEY", "").strip()
        if not key_to_use:
            st.warning("No API key provided. Continuing with the rule-based insights above.")
        else:
            currency_code = st.session_state.get("currency_label", "USD ($)").split(" ")[0]
            payload = build_aggregated_summary_payload(filtered_df, mapping, currency_code=currency_code)
            with st.spinner("Generating executive summary from aggregated metrics..."):
                ok, text = generate_optional_llm_summary(payload, api_key=key_to_use, model=model_name.strip() or "gpt-4o-mini")
            if ok:
                st.markdown(text)
            else:
                st.warning(text)
