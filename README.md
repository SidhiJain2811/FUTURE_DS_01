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
python -m pytest -v
```

The 10 tests in `tests/test_analysis.py` cover a standard dataset, missing values and duplicates, completely renamed columns, datasets without profit, invalid and DD/MM/YYYY dates, currency strings and derived sales, division-by-zero and empty filters, bad/empty/unsupported files, multi-sheet Excel + negative quantities, period comparisons, and PDF/Excel/CSV exports.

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
