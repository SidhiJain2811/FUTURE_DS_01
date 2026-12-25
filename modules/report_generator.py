from __future__ import annotations

import io
from datetime import datetime
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from modules.category_analysis import analyze_categories
from modules.data_cleaner import CleaningSummary, ensure_effective_mapping, inspect_data_quality
from modules.insights_engine import InsightItem, generate_insights
from modules.kpi_calculator import calculate_kpis
from modules.product_analysis import analyze_products
from modules.regional_analysis import analyze_regions
from modules.trend_analysis import analyze_trends

PRIMARY_HEX = "#0F766E"
SLATE_HEX = "#334155"
MUTED_HEX = "#64748B"
LIGHT_BG_HEX = "#F8FAFC"


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def _fmt_value(val: Optional[float], kind: str, symbol: str) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    if kind == "currency":
        return f"{symbol}{val:,.2f}"
    if kind == "integer":
        return f"{val:,.0f}"
    if kind == "percent":
        return f"{val:.1f}%"
    return f"{val:,.2f}"


def _format_money_axis(symbol: str):
    def _tick(x, _pos):
        ax = abs(x)
        sign = "-" if x < 0 else ""
        if ax >= 1_000_000:
            return f"{sign}{symbol}{ax / 1_000_000:.1f}M"
        if ax >= 1_000:
            return f"{sign}{symbol}{ax / 1_000:.0f}K"
        return f"{sign}{symbol}{ax:.0f}"
    return mticker.FuncFormatter(_tick)


def _chart_to_png_buf(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf


def _make_trend_chart(monthly_df: pd.DataFrame, symbol: str) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(6.8, 2.5))
    ax.plot(monthly_df["Label"], monthly_df["Revenue"], color=PRIMARY_HEX, linewidth=2.0, marker="o", markersize=3.5)
    ax.fill_between(monthly_df["Label"], monthly_df["Revenue"], color=PRIMARY_HEX, alpha=0.08)
    ax.set_title("Monthly Revenue Trend", fontsize=10, fontweight="bold", color="#111827", loc="left", pad=8)
    ax.yaxis.set_major_formatter(_format_money_axis(symbol))
    step = max(1, len(monthly_df) // 10)
    ticks = list(range(0, len(monthly_df), step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([monthly_df["Label"].iloc[i] for i in ticks], rotation=30, ha="right", fontsize=7.5)
    ax.tick_params(axis="y", labelsize=7.5)
    ax.grid(axis="y", color="#E5E7EB", linewidth=0.6)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    return _chart_to_png_buf(fig)


def _make_hbar_chart(df: pd.DataFrame, label_col: str, val_col: str, title: str, symbol: str) -> io.BytesIO:
    sub = df.head(10).iloc[::-1]
    labels = [str(x)[:32] + ("…" if len(str(x)) > 32 else "") for x in sub[label_col]]
    fig, ax = plt.subplots(figsize=(6.6, max(2.2, 0.28 * len(sub) + 0.8)))
    ax.barh(labels, sub[val_col], color=PRIMARY_HEX, height=0.65)
    ax.set_title(title, fontsize=10, fontweight="bold", color="#111827", loc="left", pad=8)
    ax.xaxis.set_major_formatter(_format_money_axis(symbol))
    ax.tick_params(axis="both", labelsize=7.5)
    ax.grid(axis="x", color="#E5E7EB", linewidth=0.6)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    return _chart_to_png_buf(fig)


def build_excel_report(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    dataset_name: str,
    cleaning_summary: Optional[CleaningSummary] = None,
    currency_symbol: str = "$",
    max_raw_rows: int = 25000,
) -> bytes:
    """Export analytical results and cleaned data into a clean multi-sheet Excel workbook."""
    eff = ensure_effective_mapping(df, mapping)
    kpis = calculate_kpis(df, eff)
    quality = inspect_data_quality(df, eff)
    prod = analyze_products(df, eff, top_n=25)
    cat = analyze_categories(df, eff)
    reg = analyze_regions(df, eff)
    trends = analyze_trends(df, eff)
    insights = generate_insights(df, eff, currency_symbol=currency_symbol)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        # Overview & KPIs
        kpi_rows = [
            {
                "KPI": k.label,
                "Value": round(k.value, 2) if (k.available and k.value is not None) else "Unavailable",
                "Formula": k.formula,
                "Notes": k.note or k.unavailable_reason,
            }
            for k in kpis.values()
        ]
        pd.DataFrame(kpi_rows).to_excel(writer, sheet_name="Overview_KPIs", index=False, startrow=4)
        ws = writer.sheets["Overview_KPIs"]
        ws["A1"] = "SmartSales AI — Business Sales Performance Report"
        ws["A1"].font = Font(size=14, bold=True, color="0F766E")
        ws["A2"] = f"Dataset: {dataset_name}"
        ws["A3"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Active rows: {len(df):,} | Data quality score: {quality['quality_score']}/100"

        # Data Quality sheet
        quality["column_summary"].to_excel(writer, sheet_name="Data_Quality", index=False, startrow=5)
        qws = writer.sheets["Data_Quality"]
        qws["A1"] = "Data Quality & Cleaning Summary"
        qws["A1"].font = Font(size=12, bold=True, color="0F766E")
        if cleaning_summary:
            qws["A2"] = f"Original rows: {cleaning_summary.original_rows:,} | Cleaned rows: {cleaning_summary.cleaned_rows:,} | Rows removed: {cleaning_summary.rows_removed:,}"
            qws["A3"] = f"Quality score before/after: {cleaning_summary.quality_before:.1f} -> {cleaning_summary.quality_after:.1f}"
            qws["A4"] = "Operations: " + "; ".join(cleaning_summary.operations[:5])
        else:
            qws["A2"] = f"Rows: {quality['total_rows']:,} | Missing cells: {quality['missing_total']:,} | Duplicate rows: {quality['duplicate_rows']:,}"

        if prod.get("available"):
            prod["table"].round(2).to_excel(writer, sheet_name="Products", index=False)
        if cat.get("available"):
            cat["table"].round(2).to_excel(writer, sheet_name="Categories", index=False)
        if reg.get("available"):
            reg["table"].round(2).to_excel(writer, sheet_name="Regions", index=False)
        if trends.get("available") and not trends["monthly"].empty:
            m_export = trends["monthly"].copy()
            num_cols = m_export.select_dtypes(include="number").columns
            m_export[num_cols] = m_export[num_cols].round(2)
            m_export.to_excel(writer, sheet_name="Monthly_Trends", index=False)

        insight_rows = [
            {
                "Topic": i.topic,
                "Severity": i.severity.capitalize(),
                "Title": i.title,
                "Observation": i.observation,
                "Recommendation": i.recommendation,
            }
            for i in insights
        ]
        pd.DataFrame(insight_rows).to_excel(writer, sheet_name="Insights", index=False)

        # Cleaned data snapshot
        df.head(max_raw_rows).to_excel(writer, sheet_name="Cleaned_Data", index=False)
        if len(df) > max_raw_rows:
            cws = writer.sheets["Cleaned_Data"]
            cws.cell(row=max_raw_rows + 2, column=1, value=f"Truncated to first {max_raw_rows:,} rows of {len(df):,}. Download CSV for full dataset.")

        # Apply clean header styling across all sheets
        header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        for name, sheet in writer.sheets.items():
            hdr_row = 5 if name == "Overview_KPIs" else (6 if name == "Data_Quality" else 1)
            for cell in sheet[hdr_row]:
                if cell.value is not None:
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="left", vertical="center")
            for col_cells in sheet.columns:
                max_len = 0
                col_letter = col_cells[0].column_letter
                for c in col_cells[:80]:
                    if c.value is not None:
                        max_len = max(max_len, min(len(str(c.value)), 42))
                sheet.column_dimensions[col_letter].width = max(12, max_len + 3)

    out.seek(0)
    return out.getvalue()


def _styled_table(data: List[List[object]], col_widths: List[float]) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PRIMARY_HEX)),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.2),
                ("FONTSIZE", (0, 1), (-1, -1), 7.8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(LIGHT_BG_HEX)]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def build_pdf_report(
    df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    dataset_name: str,
    cleaning_summary: Optional[CleaningSummary] = None,
    currency_symbol: str = "$",
    custom_insights: Optional[List[InsightItem]] = None,
) -> bytes:
    """Generate a client-ready PDF business analytics report with charts and tables."""
    eff = ensure_effective_mapping(df, mapping)
    kpis = calculate_kpis(df, eff)
    quality = inspect_data_quality(df, eff)
    prod = analyze_products(df, eff, top_n=10)
    cat = analyze_categories(df, eff)
    reg = analyze_regions(df, eff)
    trends = analyze_trends(df, eff)
    insights = custom_insights if custom_insights is not None else generate_insights(df, eff, currency_symbol=currency_symbol)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title=f"SmartSales AI Report - {dataset_name}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        textColor=colors.white,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#CCFBF1"),
    )
    h2 = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=12,
        spaceAfter=5,
    )
    body = ParagraphStyle(
        "BodyTextClean",
        parent=styles["Normal"],
        fontSize=8.6,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )
    small_note = ParagraphStyle(
        "SmallNote",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#64748B"),
    )

    usable_w = doc.width
    story = []

    # Header banner
    banner_tbl = Table(
        [
            [
                Paragraph("SmartSales AI — Sales Performance Report", title_style),
            ],
            [
                Paragraph(
                    f"Dataset: {dataset_name} &nbsp;|&nbsp; Generated: {datetime.now().strftime('%B %d, %Y %H:%M')} &nbsp;|&nbsp; Rows Analyzed: {len(df):,}",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[usable_w],
    )
    banner_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PRIMARY_HEX)),
                ("TOPPADDING", (0, 0), (-1, 0), 14),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 12),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
            ]
        )
    )
    story.append(banner_tbl)
    story.append(Spacer(1, 10))

    # 1. Dataset Overview & Cleaning Summary
    story.append(Paragraph("1. Dataset Overview & Data Cleaning", h2))
    breakdown = quality["score_breakdown"]
    overview_rows = [
        ["Metric", "Value", "Metric", "Value"],
        ["Rows analyzed", f"{len(df):,}", "Columns", f"{len(df.columns)}"],
        ["Missing cells", f"{quality['missing_total']:,}", "Duplicate rows", f"{quality['duplicate_rows']:,}"],
        ["Quality score", f"{quality['quality_score']:.1f} / 100", "Completeness", f"{breakdown['completeness']:.1f}%"],
        ["Uniqueness", f"{breakdown['uniqueness']:.1f}%", "Validity / Consistency", f"{breakdown['validity']:.1f}% / {breakdown['consistency']:.1f}%"],
    ]
    story.append(_styled_table(overview_rows, [usable_w * 0.22, usable_w * 0.28, usable_w * 0.22, usable_w * 0.28]))
    if cleaning_summary:
        story.append(Spacer(1, 5))
        ops_text = "; ".join(cleaning_summary.operations[:6])
        story.append(
            Paragraph(
                f"<b>Cleaning log:</b> {cleaning_summary.original_rows:,} original rows → "
                f"{cleaning_summary.cleaned_rows:,} cleaned rows "
                f"(quality score {cleaning_summary.quality_before:.1f} → {cleaning_summary.quality_after:.1f}). "
                f"Steps: {ops_text}",
                small_note,
            )
        )

    # 2. KPI Summary
    story.append(Paragraph("2. Key Performance Indicators", h2))
    kpi_rows = [["KPI", "Value", "Formula / Basis"]]
    for k in kpis.values():
        val_str = _fmt_value(k.value, k.kind, currency_symbol) if k.available else "Unavailable"
        note = k.formula if k.available else k.unavailable_reason
        if k.available and k.note:
            note = f"{k.formula} ({k.note})"
        kpi_rows.append([k.label, val_str, Paragraph(note, small_note)])
    story.append(_styled_table(kpi_rows, [usable_w * 0.28, usable_w * 0.22, usable_w * 0.50]))

    # 3. Revenue Trends
    story.append(Paragraph("3. Revenue Trends", h2))
    if trends.get("available") and len(trends["monthly"]) >= 2:
        story.append(
            Paragraph(
                f"Date coverage: {trends['min_date'].strftime('%Y-%m-%d')} to {trends['max_date'].strftime('%Y-%m-%d')} "
                f"({trends['span_days']:,} days across {trends['distinct_months']} month(s)).",
                body,
            )
        )
        story.append(Spacer(1, 4))
        trend_buf = _make_trend_chart(trends["monthly"], currency_symbol)
        story.append(Image(trend_buf, width=usable_w, height=usable_w * 0.36))
    else:
        reason = trends.get("reason", "Insufficient date coverage for a monthly trend chart.")
        story.append(Paragraph(reason, body))

    # 4. Product Performance
    story.append(Paragraph("4. Top 10 Products by Revenue", h2))
    if prod.get("available"):
        top_p = prod["top_revenue"]
        p_buf = _make_hbar_chart(top_p, "Product", "Revenue", "Top Products by Revenue", currency_symbol)
        story.append(Image(p_buf, width=usable_w * 0.96, height=usable_w * 0.38))
        story.append(Spacer(1, 4))
        p_rows = [["Product", "Revenue", "Share %", "Orders"] + (["Profit"] if prod["has_profit"] else [])]
        for _, r in top_p.iterrows():
            row = [
                str(r["Product"])[:34],
                f"{currency_symbol}{r['Revenue']:,.2f}",
                f"{r['Revenue Share %']:.1f}%",
                f"{int(r['Orders']):,}",
            ]
            if prod["has_profit"]:
                row.append(f"{currency_symbol}{r['Profit']:,.2f}")
            p_rows.append(row)
        widths = [usable_w * 0.38, usable_w * 0.18, usable_w * 0.12, usable_w * 0.12, usable_w * 0.20] if prod["has_profit"] else [usable_w * 0.48, usable_w * 0.22, usable_w * 0.15, usable_w * 0.15]
        story.append(_styled_table(p_rows, widths))
    else:
        story.append(Paragraph(prod.get("reason", "Product analysis unavailable."), body))

    # 5. Category Performance
    story.append(Paragraph("5. Category Performance", h2))
    if cat.get("available"):
        c_tbl = cat["table"]
        c_rows = [["Category", "Revenue", "Share %", "Orders"] + (["Margin %"] if cat["has_profit"] else [])]
        for _, r in c_tbl.iterrows():
            row = [
                str(r["Category"])[:30],
                f"{currency_symbol}{r['Revenue']:,.2f}",
                f"{r['Share %']:.1f}%",
                f"{int(r['Orders']):,}",
            ]
            if cat["has_profit"]:
                row.append(f"{r['Profit Margin %']:.1f}%" if pd.notna(r["Profit Margin %"]) else "N/A")
            c_rows.append(row)
        widths = [usable_w * 0.36, usable_w * 0.22, usable_w * 0.14, usable_w * 0.14, usable_w * 0.14] if cat["has_profit"] else [usable_w * 0.44, usable_w * 0.26, usable_w * 0.15, usable_w * 0.15]
        story.append(_styled_table(c_rows, widths))
    else:
        story.append(Paragraph(cat.get("reason", "Category analysis unavailable."), body))

    # 6. Regional Performance
    story.append(Paragraph("6. Regional Performance", h2))
    if reg.get("available"):
        r_tbl = reg["table"].head(12)
        dim = reg["primary_dimension"]
        r_buf = _make_hbar_chart(r_tbl, dim, "Revenue", f"Revenue by {dim}", currency_symbol)
        story.append(Image(r_buf, width=usable_w * 0.94, height=usable_w * 0.32))
        story.append(Spacer(1, 4))
        r_rows = [[dim, "Revenue", "Share %", "Orders"] + (["Profit"] if reg["has_profit"] else [])]
        for _, r in r_tbl.iterrows():
            row = [
                str(r[dim])[:28],
                f"{currency_symbol}{r['Revenue']:,.2f}",
                f"{r['Share %']:.1f}%",
                f"{int(r['Orders']):,}",
            ]
            if reg["has_profit"]:
                row.append(f"{currency_symbol}{r['Profit']:,.2f}")
            r_rows.append(row)
        widths = [usable_w * 0.32, usable_w * 0.20, usable_w * 0.14, usable_w * 0.14, usable_w * 0.20] if reg["has_profit"] else [usable_w * 0.42, usable_w * 0.26, usable_w * 0.16, usable_w * 0.16]
        story.append(_styled_table(r_rows, widths))
    else:
        story.append(Paragraph(reg.get("reason", "Regional analysis unavailable."), body))

    # 7. Business Insights & Recommendations
    story.append(Paragraph("7. Key Observations & Actionable Recommendations", h2))
    insight_rows = [["Topic", "Observation", "Recommended Action"]]
    for item in insights:
        insight_rows.append(
            [
                Paragraph(f"<b>{item.topic}</b><br/>{item.title}", small_note),
                Paragraph(item.observation, small_note),
                Paragraph(item.recommendation, small_note),
            ]
        )
    story.append(_styled_table(insight_rows, [usable_w * 0.22, usable_w * 0.40, usable_w * 0.38]))

    def _footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.drawString(0.55 * inch, 0.32 * inch, "SmartSales AI  |  FUTURE_DS_01 Business Sales Performance Analytics")
        canvas.drawRightString(letter[0] - 0.55 * inch, 0.32 * inch, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    buf.seek(0)
    return buf.getvalue()
