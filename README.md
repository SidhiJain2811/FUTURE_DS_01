# SmartSales AI

This is my submission for the **Future Interns Data Science & Analytics Internship (Task 1: Business Sales Performance Analytics)**, repo name `FUTURE_DS_01`.

The idea was to build a Streamlit app that works with *any* company's CSV or Excel sales file instead of one hardcoded dataset. You upload a spreadsheet, double-check the detected columns, review what looks messy before cleaning anything, explore the numbers with filters, and export a PDF or Excel report at the end.

## Why I built it this way

Most small businesses keep sales logs in messy CSV or Excel exports. Columns rarely share the same names (`Invoice No` vs `Order ID`, `Turnover` vs `Sales`), dates come in different formats, profit is sometimes missing, and duplicates or blank cells sneak in. Usually you end up doing the same cleanup in Excel every month before making a single chart.

Main goals for the project:
- Handle CSV, `.xlsx`, and `.xls` files with different column names and optional sheets.
- Show data quality issues first and let the user decide what to clean (never silently drop rows).
- Calculate core sales KPIs clearly, with the formula visible and no made-up numbers when a column is missing.
- Keep insights grounded in the actual numbers, without forcing an API key.
- Export cleaned data plus shareable PDF and Excel reports.

## What's inside

The app has 10 pages grouped in the sidebar:

1. **Overview**: Landing page, sample dataset loader, quick summary once a file is loaded, and a list of which analyses are available for your columns.
2. **Upload Dataset**: Drag-and-drop uploader (50 MB cap), CSV encoding/delimiter detection, worksheet selector for multi-sheet Excel files, preview table, schema summary, and manual column mapping with a DD/MM/YYYY toggle.
3. **Data Quality & Cleaning**: Checks for empty rows, exact duplicates, missing values, invalid dates, non-numeric text inside number columns, negative quantities, trailing spaces, and inconsistent casing. Shows a 0-100 quality score (35% completeness, 30% validity, 20% uniqueness, 15% consistency), lets you pick which fixes to apply, logs every change, and gives you a cleaned CSV download.
4. **Sales Dashboard**: KPI cards, monthly revenue area chart, category share donut, top products, regional bar chart, inline filters, and a custom two-period comparison tool.
5. **Product Analysis**: Top/bottom products by revenue, top products by units sold, Pareto 80/20 count, and a loss-maker table (only shown when a Profit column exists).
6. **Category Analysis**: Revenue, order count, share %, and optional margin comparison across categories.
7. **Regional Analysis**: Territory comparison plus a US states or world country choropleth map when the names match standard regions. Falls back to bar charts and tables otherwise.
8. **Revenue Trends**: Daily, weekly, monthly, quarterly, and yearly views with period-over-period growth. Quarterly, yearly, and seasonality charts only appear when there is enough date history (for example, at least 12 distinct months for seasonality).
9. **AI Business Insights**: Rule-based findings that separate the factual observation from the suggested action. Works fully offline. There is also an optional OpenAI summary box if you want to paste your own key; it only sends compact aggregated stats and waits for you to tick a consent box first.
10. **Download Reports**: Generates a PDF report (with tables and embedded Matplotlib charts), a multi-sheet `.xlsx` workbook, or the active CSV dataset.

## Tech stack

- Python 3.10+ (tested on 3.13)
- Streamlit + custom CSS (`assets/styles.css`) for the UI
- Pandas and NumPy for data handling
- Plotly for interactive dashboard charts
- Matplotlib + ReportLab for PDF charts and report generation (I went with Matplotlib here so PDF export works reliably without needing a headless browser for Kaleido)
- OpenPyXL (`.xlsx`) and xlrd (`.xls`) for Excel files
- pytest for unit tests

## How the code fits together

All the real calculation logic lives in `modules/` with no Streamlit imports, which keeps it easy to test with pytest. Uploaded data stays inside Streamlit session state and isn't saved to disk.

Rough flow:

`CSV/Excel file` -> `data_loader.py` -> `column_mapper.py` -> `data_cleaner.py` -> session DataFrame -> analysis modules (`kpi_calculator`, `product_analysis`, `category_analysis`, `regional_analysis`, `trend_analysis`, `insights_engine`) -> UI pages and `report_generator.py`

Folder layout:

```text
FUTURE_DS_01/
├── app.py                   # Entrypoint, logo, and page navigation
├── requirements.txt
├── README.md
├── .streamlit/config.toml   # Light theme settings
├── assets/
│   ├── logo.svg
│   └── styles.css
├── modules/                 # Pure Python backend logic
│   ├── data_loader.py
│   ├── column_mapper.py
│   ├── data_cleaner.py
│   ├── kpi_calculator.py
│   ├── product_analysis.py
│   ├── category_analysis.py
│   ├── regional_analysis.py
│   ├── trend_analysis.py
│   ├── insights_engine.py
│   └── report_generator.py
├── pages/                   # One script per Streamlit page (10 total)
├── utils/
│   ├── formatting.py        # Number/currency helpers and Plotly layout
│   └── ui.py                # Shared cards, headers, filter bar, session helpers
├── sample_data/
│   └── sample_sales.csv     # Synthetic 2-year retail dataset (1,170 rows)
├── tests/
│   └── test_analysis.py     # pytest suite
└── reports/
```

## Setup and running locally

```bash
git clone https://github.com/SidhiJain2811/FUTURE_DS_01.git
cd FUTURE_DS_01

python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
python -m streamlit run app.py
```

Streamlit will open at `http://localhost:8501`.

### Trying it with your own file

1. Go to **Upload Dataset** and drop in a `.csv`, `.xlsx`, or `.xls` file (or click **Use sample_sales.csv** to poke around first).
2. If it's an Excel file with multiple sheets, pick the sheet with the transactions.
3. Open the **Column Mapping** tab and fix anything the auto-detector guessed wrong. Tick DD/MM/YYYY if your dates are day-first.
4. Head to **Data Quality & Cleaning** to inspect issues and run only the fixes you want.
5. Check the dashboard, analysis pages, and insights, then grab your PDF/Excel/CSV from **Download Reports**.

## Dataset description

The app works with any uploaded CSV, `.xlsx`, or `.xls` sales file. To make testing easy, it ships with `sample_data/sample_sales.csv`, a synthetic 2-year retail dataset (no real company or customer data):

- **Size:** 1,170 raw rows x 12 columns (2024-01-01 to 2025-12-31)
- **Columns:** `Order ID`, `Order Date`, `Product Name`, `Category`, `Quantity`, `Unit Price`, `Sales`, `Profit`, `Region`, `State`, `City`, `Customer ID`
- **Intentional test defects:** 8 exact duplicate rows, 15 missing cells (`City`, `Customer ID`), 3 unparseable dates, 4 whitespace/casing variants in `Region` (`' east '`, `' midwest '`), and 2 negative-quantity return rows so the cleaning workflow can be demonstrated directly.

## Data cleaning methodology

Nothing in the raw upload is modified or deleted automatically. On **Data Quality & Cleaning**, the app audits the dataset first and computes a weighted 0-100 Data Quality Score across mapped analytical columns:

- **Completeness (35%):** share of non-null cells
- **Validity (30%):** share of numeric/date values that parse cleanly with non-negative quantities and unit prices
- **Uniqueness (20%):** share of non-duplicate rows
- **Consistency (15%):** share of text values free of surrounding spaces or capitalization variants

Users then select only the rules they want (remove empty rows, drop duplicates, trim spaces, standardize casing, parse currency/dates including DD/MM/YYYY, handle missing values, keep or drop negative-quantity returns). Every operation is logged with before/after counts, and the original uploaded DataFrame stays untouched in session state.

## Analysis methodology

1. **Schema-agnostic mapping:** `column_mapper.py` normalizes headers and matches common synonyms plus datatype checks (dates, numbers, text) to 13 canonical sales fields, with manual overrides in the UI.
2. **KPI computation:** `kpi_calculator.py` calculates totals and ratios directly from active rows with division-by-zero protection and explicit formulas. Missing columns (such as `Profit`) disable only the affected metrics instead of inventing values.
3. **Dimensional breakdowns:** Products (rankings, revenue share %, Pareto 80/20 count, loss-maker filter only when profit exists), Categories (share %, volume, margins), and Regions (territory comparison plus US state or world country choropleth when names match).
4. **Time-series & guardrails:** Resampling across Daily, Weekly, Monthly, Quarterly, and Yearly frequencies with period-over-period growth %. Seasonality charts require at least 12 distinct months; yearly views require at least 2 distinct years or 365+ days.
5. **Grounded insights:** `insights_engine.py` turns those computed tables into separate **Observation** (factual metric) and **Recommendation** (suggested action) cards without needing an external AI API.

## KPI formulas

| KPI | Formula | Fallback / note |
| --- | --- | --- |
| Total Revenue | `SUM(Sales)` | Can be calculated from `Quantity * Unit Price` if you opt in during cleaning |
| Total Orders | `COUNT_DISTINCT(Order ID)` | Uses row count (with a note) when no Order ID is mapped |
| Total Units Sold | `SUM(Quantity)` | Marked N/A if Quantity is missing |
| Total Profit | `SUM(Profit)` | Only shown when a valid Profit column exists |
| Average Order Value | `Total Revenue / Total Orders` | Guarded against division by zero |
| Average Selling Price | `Total Revenue / Total Units Sold` | Falls back to `MEAN(Unit Price)` if Quantity or Sales is missing |
| Profit Margin | `(Total Profit / Total Revenue) * 100` | Only shown with Profit and non-zero Revenue |

## Running the tests

```bash
python -m pytest tests -q
```

The 10 tests in `tests/test_analysis.py` cover a standard dataset, missing values and duplicates, completely renamed columns, datasets without profit, invalid and DD/MM/YYYY dates, currency strings and derived sales, division-by-zero and empty filters, bad/empty/unsupported files, multi-sheet Excel + negative quantities, period comparisons, and PDF/Excel/CSV exports.

## Sample dataset findings and recommendations

*(Computed from `sample_data/sample_sales.csv` after removing 8 duplicate rows and 3 invalid dates and normalizing region casing: 1,159 rows, quality score 99.8 -> 100.0. Because this is synthetic demo data, these figures illustrate how the app analyzes a real file.)*

**Key findings**
- **Overall KPIs:** Total Revenue **$430,483.05**, Total Profit **$92,781.66** (21.6% margin), **834** unique orders, **2,770** units sold, AOV **$516.17**, ASP **$155.41**.
- **Top category:** `Electronics` leads with **$199.1K** (46.2% of revenue across 263 orders). `Accessories` has the lowest revenue (**$25.9K**, 6.0% share) but the highest profit margin (**33.3%** vs **16.7%** in `Furniture`).
- **Product concentration:** `ProBook 14 Laptop` is the top SKU (**$87.6K**, 20.4% share). **8 of 20 products** (40% of the catalog) generate roughly 80% of total revenue.
- **Negative-profit item:** `Conference Side Table` is the only SKU with negative total profit (**-$2.4K**).
- **Regional spread:** `West` leads (**$177.1K**, 41.2% share) vs `Midwest` (**$41.4K**, 9.6% share) — a **4.3x** gap.
- **Trend & peak period:** Monthly revenue peaked in **2024-10 ($40.5K)** and dipped lowest in **2024-02 ($6.5K)**. Comparing the two halves of the date span, 3 products fell over 20% (led by `ProBook 14 Laptop`, down 47.0% from $57.3K to $30.4K).

**Actionable recommendations**
- Keep strong stock coverage and fast replenishment on `Electronics` leaders and the 8 core Pareto SKUs.
- Audit discounting, cost of goods, and shipping costs on `Conference Side Table` and lower-margin `Furniture` items before repricing or discontinuing.
- Test cross-selling or bundles pairing high-margin `Accessories` (33.3% margin) with `Electronics` orders.
- Compare marketing coverage, delivery lead times, and assortment between `West` and `Midwest` to close the regional gap.
- Investigate why 3 products dipped in the second half (stockouts, seasonal shifts, or pricing) and prepare inventory ahead of peak Q4 months.

## Screenshots

Sample results generated using the included synthetic `sample_sales.csv` dataset (1,170 rows across 24 months):

### Overview (after loading sample data)
![Overview](assets/screenshots/overview.png)

### Sales Dashboard
![Sales Dashboard](assets/screenshots/sales_dashboard.png)

### Data Quality & Cleaning
![Data Quality & Cleaning](assets/screenshots/data_quality.png)

### Revenue Trends
![Revenue Trends](assets/screenshots/revenue_trends.png)

### AI Business Insights
![AI Business Insights](assets/screenshots/insights.png)

## Known limitations

- Map charts only kick in for standard US state names/codes or country names. Other regions fall back to bar charts and tables.
- `sample_sales.csv` is synthetic data I generated for testing and demos. It intentionally includes a few missing cells, duplicate rows, bad dates, casing quirks, and negative-quantity returns so the cleaning screen actually has something to catch.
- Upload size is capped at 50 MB to keep browser sessions snappy, and the `Cleaned_Data` tab in the Excel export stops at 25,000 rows (the CSV download always has all rows).
- The optional LLM narrative needs your own OpenAI API key and explicit consent in the UI. Everything else runs offline.
