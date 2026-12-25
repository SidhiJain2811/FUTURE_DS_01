from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest

from modules.category_analysis import analyze_categories
from modules.column_mapper import detect_columns, get_missing_capabilities
from modules.data_cleaner import (
    CleaningOptions,
    apply_cleaning,
    inspect_data_quality,
    parse_numeric_series,
)
from modules.data_loader import DatasetLoadError, load_dataset
from modules.insights_engine import generate_insights
from modules.kpi_calculator import apply_filters, calculate_kpis, compare_periods
from modules.product_analysis import analyze_products
from modules.regional_analysis import analyze_regions
from modules.report_generator import build_excel_report, build_pdf_report, dataframe_to_csv_bytes
from modules.trend_analysis import analyze_trends


SAMPLE_CSV = Path(__file__).resolve().parent.parent / "sample_data" / "sample_sales.csv"


def _make_standard_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Order ID": ["O1", "O1", "O2", "O3", "O4", "O5"],
            "Order Date": ["2025-01-10", "2025-01-10", "2025-02-12", "2025-03-05", "2025-03-19", "2025-04-02"],
            "Product Name": ["Laptop", "Mouse", "Laptop", "Desk", "Chair", "Mouse"],
            "Category": ["Electronics", "Accessories", "Electronics", "Furniture", "Furniture", "Accessories"],
            "Quantity": [1, 2, 1, 1, 2, 4],
            "Unit Price": [1000.0, 25.0, 1000.0, 400.0, 150.0, 25.0],
            "Sales": [1000.0, 50.0, 1000.0, 400.0, 300.0, 100.0],
            "Profit": [200.0, 20.0, 180.0, -30.0, 60.0, 40.0],
            "Region": ["West", "West", "East", "South", "East", "West"],
            "State": ["California", "California", "New York", "Texas", "New York", "California"],
            "Customer ID": ["C1", "C1", "C2", "C3", "C4", "C5"],
        }
    )


def test_normal_dataset_kpis_and_analytics():
    df = _make_standard_df()
    mapping, _ = detect_columns(df)
    assert mapping["order_id"] == "Order ID"
    assert mapping["sales"] == "Sales"
    assert mapping["profit"] == "Profit"

    kpis = calculate_kpis(df, mapping)
    assert kpis["total_revenue"].value == pytest.approx(2850.0)
    assert kpis["total_orders"].value == pytest.approx(5.0)  # O1 appears twice
    assert kpis["total_units"].value == pytest.approx(11.0)
    assert kpis["total_profit"].value == pytest.approx(470.0)
    assert kpis["aov"].value == pytest.approx(2850.0 / 5.0)
    assert kpis["asp"].value == pytest.approx(2850.0 / 11.0)
    assert kpis["profit_margin"].value == pytest.approx((470.0 / 2850.0) * 100.0)

    prod = analyze_products(df, mapping, top_n=3)
    assert prod["available"] is True
    assert prod["top_revenue"].iloc[0]["Product"] == "Laptop"
    assert prod["unprofitable"].iloc[0]["Product"] == "Desk"

    cat = analyze_categories(df, mapping)
    assert cat["best_category"]["Category"] == "Electronics"

    reg = analyze_regions(df, mapping)
    assert reg["best_region"]["Region"] == "East"  # 1000 + 300 = 1300 vs West 1150
    assert reg["map_type"] == "usa_states"

    trends = analyze_trends(df, mapping)
    assert trends["available"] is True
    assert trends["has_seasonality"] is False  # only 4 months
    assert trends["has_yearly"] is False


def test_missing_values_and_duplicates_cleaning():
    df = _make_standard_df()
    df.loc[len(df)] = df.iloc[0]  # exact duplicate
    df.loc[len(df)] = [None] * len(df.columns)  # empty row
    df.loc[2, "Region"] = None
    df.loc[3, "Sales"] = None

    mapping, _ = detect_columns(df)
    audit = inspect_data_quality(df, mapping)
    assert audit["empty_rows"] == 1
    assert audit["duplicate_rows"] == 1
    assert audit["missing_total"] >= 2
    assert audit["quality_score"] < 100.0

    opts = CleaningOptions(
        drop_empty_rows=True,
        drop_duplicates=True,
        missing_numeric_action="fill_median",
        missing_category_action="fill_unknown",
    )
    cleaned, summary = apply_cleaning(df, mapping, opts)
    assert summary.rows_removed == 2
    assert summary.duplicates_after == 0
    assert summary.missing_after == 0
    assert summary.quality_after >= summary.quality_before
    assert len(cleaned) == 6


def test_different_column_names_auto_detection():
    df = pd.DataFrame(
        {
            "Invoice No": ["INV-1", "INV-2", "INV-3"],
            "Txn Date": ["2025-01-01", "2025-01-15", "2025-02-01"],
            "Item Description": ["Widget A", "Widget B", "Widget A"],
            "Department": ["Hardware", "Software", "Hardware"],
            "Qty": [3, 1, 2],
            "Rate": [50.0, 200.0, 50.0],
            "Turnover": [150.0, 200.0, 100.0],
            "Zone": ["North", "South", "North"],
            "Buyer ID": ["B1", "B2", "B3"],
        }
    )
    mapping, _ = detect_columns(df)
    assert mapping["order_id"] == "Invoice No"
    assert mapping["order_date"] == "Txn Date"
    assert mapping["product_name"] == "Item Description"
    assert mapping["category"] == "Department"
    assert mapping["quantity"] == "Qty"
    assert mapping["unit_price"] == "Rate"
    assert mapping["sales"] == "Turnover"
    assert mapping["region"] == "Zone"
    assert mapping["profit"] is None

    kpis = calculate_kpis(df, mapping)
    assert kpis["total_revenue"].value == pytest.approx(450.0)
    assert kpis["total_profit"].available is False


def test_dataset_without_profit_never_claims_unprofitable():
    df = _make_standard_df().drop(columns=["Profit"])
    mapping, _ = detect_columns(df)
    assert mapping["profit"] is None

    kpis = calculate_kpis(df, mapping)
    assert kpis["total_profit"].available is False
    assert kpis["profit_margin"].available is False

    missing_caps = get_missing_capabilities(mapping)
    assert "Profit & Margin" in missing_caps

    prod = analyze_products(df, mapping)
    assert prod["has_profit"] is False
    assert prod["unprofitable"].empty

    insights = generate_insights(df, mapping)
    assert any("no profit column" in i.observation.lower() for i in insights)
    assert not any("negative profit" in i.title.lower() for i in insights)


def test_invalid_dates_and_dayfirst_parsing():
    df = pd.DataFrame(
        {
            "Order ID": ["1", "2", "3", "4"],
            "Order Date": ["04/07/2025", "15/07/2025", "not-a-date", "28/08/2025"],
            "Sales": [100, 200, 50, 150],
        }
    )
    mapping, _ = detect_columns(df)
    audit = inspect_data_quality(df, mapping, dayfirst=True)
    assert any(i["check"] == "Invalid dates" for i in audit["issues"])

    cleaned, summary = apply_cleaning(
        df,
        mapping,
        CleaningOptions(parse_dates=True, dayfirst=True, invalid_date_action="drop_rows"),
    )
    assert len(cleaned) == 3
    assert summary.rows_removed == 1
    assert pd.Timestamp(cleaned.iloc[0]["Order Date"]).month == 7
    assert pd.Timestamp(cleaned.iloc[0]["Order Date"]).day == 4


def test_currency_strings_and_derived_sales():
    parsed = parse_numeric_series(pd.Series(["$1,250.50", "(35.00)", "₹400", "bad"]))
    assert parsed.iloc[0] == pytest.approx(1250.50)
    assert parsed.iloc[1] == pytest.approx(-35.00)
    assert parsed.iloc[2] == pytest.approx(400.0)
    assert pd.isna(parsed.iloc[3])

    df = pd.DataFrame({"Quantity": [2, 5], "Unit Price": ["$10.00", "$20.00"]})
    mapping, _ = detect_columns(df)
    cleaned, _ = apply_cleaning(df, mapping, CleaningOptions(derive_sales_if_missing=True))
    assert "Derived_Sales" in cleaned.columns
    kpis = calculate_kpis(cleaned, mapping)
    assert kpis["total_revenue"].value == pytest.approx(120.0)


def test_division_by_zero_and_empty_filter():
    df = pd.DataFrame({"Order ID": ["1"], "Category": ["A"], "Quantity": [0], "Sales": [0.0], "Profit": [0.0]})
    mapping, _ = detect_columns(df)
    kpis = calculate_kpis(df, mapping)
    assert kpis["asp"].available is False
    assert kpis["profit_margin"].available is False

    empty = apply_filters(df, mapping, categories=["Nonexistent"])
    assert empty.empty
    empty_kpis = calculate_kpis(empty, mapping)
    assert empty_kpis["total_orders"].value == 0.0


def test_invalid_empty_and_unsupported_files():
    class FakeFile:
        def __init__(self, name: str, data: bytes):
            self.name = name
            self._data = data
        def getvalue(self):
            return self._data

    with pytest.raises(DatasetLoadError, match="empty"):
        load_dataset(FakeFile("empty.csv", b""))

    with pytest.raises(DatasetLoadError, match="Unsupported"):
        load_dataset(FakeFile("notes.txt", b"hello world"))

    with pytest.raises(DatasetLoadError, match="0 data rows"):
        load_dataset(FakeFile("headers_only.csv", b"Order ID,Sales\n"))


def test_period_comparison_and_sample_exports():
    assert SAMPLE_CSV.exists(), "sample_sales.csv should exist"
    df, meta = load_dataset(SAMPLE_CSV)
    assert meta["raw_rows"] > 500
    mapping, _ = detect_columns(df)
    cleaned, summary = apply_cleaning(
        df,
        mapping,
        CleaningOptions(drop_empty_rows=True, drop_duplicates=True, trim_whitespace=True, invalid_date_action="drop_rows"),
    )
    assert summary.duplicates_after == 0

    comp = compare_periods(
        cleaned,
        mapping,
        (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31")),
        (pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31")),
    )
    assert comp is not None and not comp.empty

    trends = analyze_trends(cleaned, mapping)
    assert trends["has_seasonality"] is True
    assert trends["has_yearly"] is True

    csv_bytes = dataframe_to_csv_bytes(cleaned)
    assert len(csv_bytes) > 1000

    xlsx_bytes = build_excel_report(cleaned, mapping, "sample_sales.csv", summary)
    assert xlsx_bytes[:2] == b"PK"  # valid zip/xlsx header
    xls = pd.ExcelFile(io.BytesIO(xlsx_bytes), engine="openpyxl")
    assert {"Overview_KPIs", "Data_Quality", "Products", "Categories", "Regions", "Monthly_Trends", "Insights"}.issubset(set(xls.sheet_names))

    pdf_bytes = build_pdf_report(cleaned, mapping, "sample_sales.csv", summary)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 15000


def test_excel_multisheet_and_negative_quantity():
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame({"Note": ["cover sheet"]}).to_excel(writer, sheet_name="Notes", index=False)
        pd.DataFrame(
            {
                "Order ID": ["X1", "X2"],
                "Quantity": [3, -1],
                "Sales": [300.0, -100.0],
            }
        ).to_excel(writer, sheet_name="SalesData", index=False)
    buf.seek(0)

    class FakeXlsx:
        name = "company_export.xlsx"
        def getvalue(self):
            return buf.getvalue()

    df, meta = load_dataset(FakeXlsx(), sheet_name="SalesData")
    assert meta["selected_sheet"] == "SalesData"
    assert set(meta["sheet_names"]) == {"Notes", "SalesData"}

    mapping, _ = detect_columns(df)
    audit = inspect_data_quality(df, mapping)
    assert any(i["check"] == "Negative quantity" for i in audit["issues"])

    kept, _ = apply_cleaning(df, mapping, CleaningOptions(negative_qty_action="flag_keep"))
    assert len(kept) == 2

    dropped, summary = apply_cleaning(df, mapping, CleaningOptions(negative_qty_action="drop_rows"))
    assert len(dropped) == 1
    assert summary.rows_removed == 1
