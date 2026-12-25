from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional

import pandas as pd

from modules.category_analysis import analyze_categories
from modules.data_cleaner import ensure_effective_mapping, inspect_data_quality, parse_date_series, parse_numeric_series
from modules.kpi_calculator import calculate_kpis
from modules.product_analysis import analyze_products
from modules.regional_analysis import analyze_regions
from modules.trend_analysis import analyze_trends


@dataclass
class InsightItem:
    topic: str
    severity: str  # "positive" | "info" | "warning"
    title: str
    observation: str
    recommendation: str


def _fmt_money(val: float, symbol: str = "$") -> str:
    abs_val = abs(val)
    sign = "-" if val < 0 else ""
    if abs_val >= 1_000_000:
        return f"{sign}{symbol}{abs_val / 1_000_000:,.2f}M"
    if abs_val >= 1_000:
        return f"{sign}{symbol}{abs_val / 1_000:,.1f}K"
    return f"{sign}{symbol}{abs_val:,.2f}"


def generate_insights(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    currency_symbol: str = "$",
) -> List[InsightItem]:
    """
    Generate strictly grounded, rule-based observations and actionable recommendations
    computed directly from the uploaded dataset. Never fabricates metrics.
    """
    eff = ensure_effective_mapping(df, mapping)
    insights: List[InsightItem] = []

    if df.empty:
        return [
            InsightItem(
                topic="Dataset",
                severity="warning",
                title="No rows available for analysis",
                observation="The current filtered dataset contains 0 rows.",
                recommendation="Relax active filters or upload a dataset with valid records.",
            )
        ]

    kpis = calculate_kpis(df, eff)
    prod = analyze_products(df, eff, top_n=10)
    cat = analyze_categories(df, eff)
    reg = analyze_regions(df, eff)
    trends = analyze_trends(df, eff)
    quality = inspect_data_quality(df, eff)

    # 1. Category insights
    if cat.get("available") and cat["category_count"] >= 1:
        table = cat["table"]
        best = cat["best_category"]
        lowest = cat["lowest_category"]
        insights.append(
            InsightItem(
                topic="Category",
                severity="positive",
                title=f"Top revenue category: {best['Category']}",
                observation=(
                    f"{best['Category']} generated {_fmt_money(best['Revenue'], currency_symbol)} "
                    f"({best['Share %']:.1f}% of total revenue) across {int(best['Orders']):,} orders."
                ),
                recommendation=(
                    f"Prioritize stock availability, replenishment lead times, and targeted promotions "
                    f"for leading items inside {best['Category']}."
                ),
            )
        )
        if cat["category_count"] >= 2:
            if best["Share %"] >= 50.0:
                insights.append(
                    InsightItem(
                        topic="Category",
                        severity="warning",
                        title="High category concentration",
                        observation=(
                            f"A single category ({best['Category']}) accounts for {best['Share %']:.1f}% "
                            f"of revenue across {cat['category_count']} categories."
                        ),
                        recommendation=(
                            "Reduce concentration risk by cross-selling adjacent categories alongside "
                            f"{best['Category']} orders and testing bundles."
                        ),
                    )
                )
            insights.append(
                InsightItem(
                    topic="Category",
                    severity="info",
                    title=f"Lowest revenue category: {lowest['Category']}",
                    observation=(
                        f"{lowest['Category']} contributed {_fmt_money(lowest['Revenue'], currency_symbol)} "
                        f"({lowest['Share %']:.1f}% share) across {int(lowest['Orders']):,} orders."
                    ),
                    recommendation=(
                        f"Review assortment fit, visibility, and pricing for {lowest['Category']} before "
                        "deciding whether to expand or streamline it."
                    ),
                )
            )
        if cat.get("has_profit"):
            margin_sorted = table.dropna(subset=["Profit Margin %"]).sort_values("Profit Margin %", ascending=False)
            if len(margin_sorted) >= 2:
                top_m = margin_sorted.iloc[0]
                low_m = margin_sorted.iloc[-1]
                insights.append(
                    InsightItem(
                        topic="Profitability",
                        severity="info" if low_m["Profit Margin %"] >= 0 else "warning",
                        title="Profit margin spread across categories",
                        observation=(
                            f"Margin ranges from {low_m['Profit Margin %']:.1f}% ({low_m['Category']}) "
                            f"to {top_m['Profit Margin %']:.1f}% ({top_m['Category']})."
                        ),
                        recommendation=(
                            f"Investigate discounting, shipping, or unit cost drivers in {low_m['Category']}, "
                            f"and evaluate upsell opportunities in higher-margin {top_m['Category']}."
                        ),
                    )
                )

    # 2. Product insights
    if prod.get("available") and prod["product_count"] >= 1:
        ptable = prod["table"]
        top_p = ptable.iloc[0]
        insights.append(
            InsightItem(
                topic="Product",
                severity="positive",
                title=f"Leading product: {top_p['Product']}",
                observation=(
                    f"'{top_p['Product']}' drove {_fmt_money(top_p['Revenue'], currency_symbol)} "
                    f"({top_p['Revenue Share %']:.1f}% of total revenue)."
                ),
                recommendation=(
                    "Protect availability of this SKU during peak demand periods and monitor "
                    "attach rates for complementary products."
                ),
            )
        )
        if prod["product_count"] >= 5:
            p80 = prod["pareto_80_count"]
            share_of_catalog = p80 / prod["product_count"] * 100.0
            insights.append(
                InsightItem(
                    topic="Product",
                    severity="info",
                    title="Revenue concentration (80/20 view)",
                    observation=(
                        f"{p80} of {prod['product_count']} products ({share_of_catalog:.1f}% of catalog) "
                        "generate roughly 80% of total revenue."
                    ),
                    recommendation=(
                        "Assign tighter safety-stock tracking to the core revenue drivers while "
                        "auditing long-tail SKUs for slow turnover or bundling potential."
                    ),
                )
            )
        # Only flag unprofitable items when actual profit data confirms negative profit
        if prod.get("has_profit"):
            loss_df = prod["unprofitable"]
            if not loss_df.empty:
                worst = loss_df.iloc[0]
                total_loss = float(loss_df["Profit"].sum())
                insights.append(
                    InsightItem(
                        topic="Profitability",
                        severity="warning",
                        title=f"{len(loss_df)} product(s) recorded negative profit",
                        observation=(
                            f"Products with profit below zero totaled {_fmt_money(total_loss, currency_symbol)} "
                            f"in losses; the largest loss was '{worst['Product']}' "
                            f"({_fmt_money(worst['Profit'], currency_symbol)})."
                        ),
                        recommendation=(
                            "Audit discounting rules, cost of goods, and fulfillment expenses on "
                            "loss-making SKUs to determine whether repricing or discontinuation is needed."
                        ),
                    )
                )
        else:
            lowest_p = ptable.iloc[-1]
            insights.append(
                InsightItem(
                    topic="Product",
                    severity="info",
                    title=f"Lowest revenue product: {lowest_p['Product']}",
                    observation=(
                        f"'{lowest_p['Product']}' recorded {_fmt_money(lowest_p['Revenue'], currency_symbol)} "
                        f"({lowest_p['Revenue Share %']:.2f}% of revenue). Profitability cannot be evaluated "
                        "because no Profit column was provided."
                    ),
                    recommendation=(
                        "Add cost or profit data to confirm margin health before removing low-revenue SKUs."
                    ),
                )
            )

    # 3. Declining product trend check (split active date window in half)
    date_col = eff.get("order_date")
    prod_col = eff.get("product_name")
    sales_col = eff.get("sales")
    if date_col and prod_col and sales_col and all(c in df.columns for c in (date_col, prod_col, sales_col)):
        work = df[[date_col, prod_col, sales_col]].copy()
        work["_dt"] = parse_date_series(work[date_col])
        work["_sales"] = parse_numeric_series(work[sales_col]).fillna(0.0)
        work = work[work["_dt"].notna()]
        if not work.empty and (work["_dt"].max() - work["_dt"].min()).days >= 60:
            midpoint = work["_dt"].min() + (work["_dt"].max() - work["_dt"].min()) / 2
            first_half = work[work["_dt"] <= midpoint].groupby(prod_col)["_sales"].sum()
            second_half = work[work["_dt"] > midpoint].groupby(prod_col)["_sales"].sum()
            comp = pd.DataFrame({"first": first_half, "second": second_half}).fillna(0.0)
            # Focus only on meaningful revenue contributors so tiny noise doesn't dominate
            min_base = max(float(comp["first"].quantile(0.5)) if not comp.empty else 0.0, 100.0)
            comp = comp[comp["first"] >= min_base]
            if not comp.empty:
                comp["chg_pct"] = ((comp["second"] - comp["first"]) / comp["first"].abs()) * 100.0
                decliners = comp[comp["chg_pct"] <= -20.0].sort_values("chg_pct")
                if not decliners.empty:
                    worst_name = str(decliners.index[0])
                    w = decliners.iloc[0]
                    insights.append(
                        InsightItem(
                            topic="Trends",
                            severity="warning",
                            title=f"{len(decliners)} product(s) declined over 20% in the second half",
                            observation=(
                                f"Comparing the first and second halves of the uploaded date range, "
                                f"'{worst_name}' fell {abs(w['chg_pct']):.1f}% "
                                f"({_fmt_money(w['first'], currency_symbol)} to {_fmt_money(w['second'], currency_symbol)})."
                            ),
                            recommendation=(
                                "Check whether the drop reflects stockouts, seasonal timing, pricing changes, "
                                "or shifting customer demand before adjusting purchase orders."
                            ),
                        )
                    )

    # 4. Regional insights
    if reg.get("available") and len(reg["table"]) >= 2:
        best_r = reg["best_region"]
        low_r = reg["lowest_region"]
        dim = reg["primary_dimension"]
        name_key = dim
        ratio = (best_r["Revenue"] / low_r["Revenue"]) if low_r["Revenue"] > 0 else None
        ratio_text = f" ({ratio:.1f}× higher)" if ratio is not None and ratio >= 1.2 else ""
        insights.append(
            InsightItem(
                topic="Regional",
                severity="info",
                title=f"Regional gap: {best_r[name_key]} leads {low_r[name_key]}",
                observation=(
                    f"{best_r[name_key]} generated {_fmt_money(best_r['Revenue'], currency_symbol)} "
                    f"({best_r['Share %']:.1f}% share) compared with {_fmt_money(low_r['Revenue'], currency_symbol)} "
                    f"({low_r['Share %']:.1f}% share) in {low_r[name_key]}{ratio_text}."
                ),
                recommendation=(
                    f"Compare marketing spend, delivery speed, and product mix between {best_r[name_key]} "
                    f"and {low_r[name_key]} to identify replicable growth levers."
                ),
            )
        )

    # 5. Revenue trend & seasonality insights
    if trends.get("available"):
        monthly = trends["monthly"]
        if len(monthly) >= 2 and trends["best_month"] and trends["worst_month"]:
            bm = trends["best_month"]
            wm = trends["worst_month"]
            insights.append(
                InsightItem(
                    topic="Trends",
                    severity="info",
                    title=f"Peak month: {bm['Label']} vs lowest month: {wm['Label']}",
                    observation=(
                        f"Monthly revenue peaked at {_fmt_money(bm['Revenue'], currency_symbol)} in {bm['Label']} "
                        f"and dipped to {_fmt_money(wm['Revenue'], currency_symbol)} in {wm['Label']}."
                    ),
                    recommendation=(
                        "Align staffing, inventory build-up, and promotional calendars ahead of peak months, "
                        "and schedule retention campaigns during slower periods."
                    ),
                )
            )
            growth_vals = monthly.dropna(subset=["Growth %"])
            if not growth_vals.empty:
                last_row = growth_vals.iloc[-1]
                prev_row = monthly.iloc[-2]
                direction = "rose" if last_row["Growth %"] >= 0 else "fell"
                insights.append(
                    InsightItem(
                        topic="Trends",
                        severity="positive" if last_row["Growth %"] > 0 else ("warning" if last_row["Growth %"] < -10 else "info"),
                        title=f"Latest monthly momentum ({last_row['Label']})",
                        observation=(
                            f"Revenue {direction} {abs(last_row['Growth %']):.1f}% month-over-month "
                            f"from {_fmt_money(prev_row['Revenue'], currency_symbol)} ({prev_row['Label']}) "
                            f"to {_fmt_money(last_row['Revenue'], currency_symbol)} ({last_row['Label']})."
                        ),
                        recommendation=(
                            "Confirm whether the latest month is complete (partial months understate totals) "
                            "and review order volume vs. average order value to explain the shift."
                        ),
                    )
                )
        else:
            insights.append(
                InsightItem(
                    topic="Trends",
                    severity="info",
                    title="Limited date coverage for trend claims",
                    observation=(
                        f"The dataset spans {trends['span_days']} day(s) across {trends['distinct_months']} month(s), "
                        "which is not enough history to claim recurring seasonality or annual growth."
                    ),
                    recommendation=(
                        "Upload at least 12 months of historical transactions (ideally 24+) to measure seasonal patterns reliably."
                    ),
                )
            )

    # 6. Overall profitability snapshot
    pm = kpis["profit_margin"]
    if pm.available and pm.value is not None:
        severity = "positive" if pm.value >= 20 else ("warning" if pm.value < 5 else "info")
        insights.append(
            InsightItem(
                topic="Profitability",
                severity=severity,
                title=f"Overall profit margin: {pm.value:.1f}%",
                observation=(
                    f"Across {int(kpis['total_orders'].value or 0):,} orders, the business earned "
                    f"{_fmt_money(kpis['total_profit'].value or 0, currency_symbol)} in profit on "
                    f"{_fmt_money(kpis['total_revenue'].value or 0, currency_symbol)} of revenue."
                ),
                recommendation=(
                    "Track margin monthly alongside revenue growth to make sure promotional lifts "
                    "do not erode unit economics."
                ),
            )
        )

    # 7. Data quality caveat if score < 95
    if quality["quality_score"] < 95.0:
        insights.append(
            InsightItem(
                topic="Data Quality",
                severity="warning",
                title=f"Data quality score is {quality['quality_score']:.1f}/100",
                observation=(
                    f"Found {quality['missing_total']:,} missing cell(s) and {quality['duplicate_rows']:,} "
                    "duplicate row(s) in the active dataset."
                ),
                recommendation=(
                    "Review flagged issues in the Data Quality & Cleaning page before presenting "
                    "final numbers to stakeholders."
                ),
            )
        )

    return insights


def build_aggregated_summary_payload(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    currency_code: str = "USD",
) -> Dict[str, object]:
    """Build a compact, PII-free aggregated summary dict safe for optional LLM review."""
    eff = ensure_effective_mapping(df, mapping)
    kpis = calculate_kpis(df, eff)
    cat = analyze_categories(df, eff)
    prod = analyze_products(df, eff, top_n=5)
    reg = analyze_regions(df, eff)
    trends = analyze_trends(df, eff)

    payload: Dict[str, object] = {
        "currency": currency_code,
        "row_count": int(len(df)),
        "kpis": {
            k: round(v.value, 2) if (v.available and v.value is not None) else None
            for k, v in kpis.items()
        },
    }
    if cat.get("available"):
        payload["top_categories"] = cat["table"].head(5).round(2).to_dict(orient="records")
    if prod.get("available"):
        payload["top_products"] = prod["top_revenue"].head(5).round(2).to_dict(orient="records")
    if reg.get("available"):
        payload["regions"] = reg["table"].head(6).round(2).to_dict(orient="records")
    if trends.get("available") and not trends["monthly"].empty:
        payload["recent_monthly"] = trends["monthly"][["Label", "Revenue", "Growth %"]].tail(6).round(2).to_dict(orient="records")
    return payload


def generate_optional_llm_summary(
    payload: Dict[str, object],
    api_key: Optional[str] = None,
    model: str = "gpt-4o-mini",
) -> tuple[bool, str]:
    """
    Optionally ask an OpenAI-compatible Chat Completions endpoint for an executive brief
    using ONLY aggregated statistics (never raw rows). Returns (success, text_or_error).
    """
    resolved_key = (api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
    if not resolved_key:
        return False, "No API key configured. Using built-in rule-based analytics."

    prompt = (
        "You are a concise business analyst. Using ONLY the aggregated JSON metrics below, "
        "write a brief executive summary (3 short paragraphs: headline performance, key risks/gaps, "
        "and 3 prioritized next actions). Never invent numbers not present in the JSON.\n\n"
        f"{json.dumps(payload, default=str)}"
    )
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 450,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {resolved_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"].strip()
            return True, content
    except urllib.error.HTTPError as exc:
        return False, f"API request failed (HTTP {exc.code}). Falling back to rule-based insights."
    except Exception as exc:
        return False, f"Could not reach AI endpoint ({exc}). Falling back to rule-based insights."
