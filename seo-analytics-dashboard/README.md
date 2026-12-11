# SEO Analytics and Search Performance Dashboard

A Streamlit dashboard that imports Google Search Console CSV data into SQLite, analyses it with SQL and Pandas, and highlights pages and queries where organic search performance can be improved.

> **Not a live Search Console integration.** The app works only with CSV files you upload. It does not use the Google Search Console API or any Google login.
> **Sample data is fictional.** `sample_data/` contains simulated numbers for a made-up site (`sample-site.example`). The dashboard shows a "SAMPLE DATA" warning whenever it is displayed, and exported files get a `SAMPLE_` prefix.

## Problem statement
Website owners can see clicks and impressions in Search Console, but it is hard to spot *which* pages and queries deserve attention: pages shown often but rarely clicked, pages that are losing traffic, or queries stuck just outside the top results. This project turns an export into answers to those questions.

## Objectives
- Import and validate Search Console CSV files, cleaning missing and duplicate data.
- Store the data in SQLite without creating duplicates on re-import.
- Calculate clicks, impressions, CTR and average position at site, page, query, day and month level.
- Present interactive charts and filters.
- Produce rule-based business insights, and export filtered data and a summary report.

## Technologies
Python 3.9+, Pandas, NumPy, SQLite (`sqlite3`), SQL, Streamlit, Plotly, `unittest`.

## Architecture
```
CSV upload ──> data_processor.py ──> database.py ──> analytics.py ──> app.py (Streamlit UI)
(or sample)    validate + clean       SQLite tables    SQL reports      KPI cards, charts,
               (Pandas)               + upsert         + insight rules  filters, downloads
```
| File | Role |
|---|---|
| `data_processor.py` | Reads CSVs, standardises column names, validates, cleans, merges duplicates, builds a data-quality report |
| `database.py` | Creates tables, inserts with upsert (no duplicates), lists/deletes datasets |
| `analytics.py` | SQL queries (KPIs, daily, monthly, by query, by page), previous-period comparison, insight rules, report text |
| `app.py` | Streamlit interface |
| `sample_data/` | Fictional demo CSV and the script that generated it |
| `tests/` | 36 tests plus a deliberately messy CSV (`messy_input.csv`) |

**Database tables:** `datasets` (id, name, source `sample`/`gsc`, imported_at) and `search_performance` (dataset_id, date, query, page, clicks, impressions, position) with `UNIQUE(dataset_id, date, query, page)`. Sample and real data live in separate datasets and a name cannot be switched between the two.

## Features
- **Import:** upload a CSV; column names such as `Top queries`, `Top pages`, `Average position` are recognised; thousands separators and `%` values are handled.
- **Cleaning:** invalid dates, non-numeric or negative numbers and rows with clicks > impressions are dropped; empty query/page become `(not provided)`; duplicate Date+Query+Page rows are merged (clicks and impressions added, position weighted by impressions); missing positions are kept as empty. A data-quality report is shown after each import.
- **CTR check:** CTR is always recalculated as clicks ÷ impressions. If your file has a CTR column that disagrees, the mismatch count is reported.
- **Dashboard:** KPI cards (clicks, impressions, CTR, average position) with change vs the previous period of equal length, daily trend (metric selector, 7-day average), monthly chart, top queries and pages, position-vs-CTR and impressions-vs-CTR comparison charts, and explanations of every metric.
- **Filters:** date range, pages (multi-select) and "query contains" text.
- **Insights:** (1) pages with high impressions but low CTR, (2) top-10 queries with low CTR, (3) pages whose clicks fell between the first and second half of the selected dates, (4) pages and queries at position 8-20. Thresholds are adjustable.
- **Export:** filtered rows as CSV; a Markdown summary report.

**How metrics are calculated:** CTR = total clicks ÷ total impressions. Average position is weighted by impressions. The "possible extra clicks" figure is a rough estimate (impressions × site CTR − clicks), not a forecast.

## Dataset format
One row per day, query and page:

| Date | Query | Page | Clicks | Impressions | CTR | Position |
|---|---|---|---|---|---|---|
| 2026-07-01 | seo basics | https://example.com/blog/seo-basics | 12 | 140 | 8.57% | 4.6 |

Required: `Date`, `Clicks`, `Impressions`, and `Query` and/or `Page`. Optional: `CTR`, `Position`.

**Important:** the Performance report's *Export* button in the Search Console website produces separate files per dimension (Dates, Queries, Pages) and does not combine Date + Query + Page. To get a file in the format above you need data with those dimensions together, for example from the Search Console API, a Looker Studio export, or a spreadsheet add-on. Rows can be exported with fewer dimensions only if they still contain a `Date` column. Note that Google may anonymise rare queries, so totals can be lower than in the Search Console interface.

## Installation
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Running
```bash
streamlit run app.py
```
Open the address shown (normally http://localhost:8501). Click **Load SAMPLE demo data** in the sidebar to explore, or upload your own CSV. The database is created at `data/seo_analytics.db` (git-ignored); set the `SEO_DB_PATH` environment variable to use another file. To regenerate the sample data: `python sample_data/generate_sample_data.py`.

## Testing
```bash
python -m unittest discover -s tests -t . -v
```
36 tests cover CTR calculation, column aliases, validation errors, missing values, invalid rows, duplicate merging with weighted position, database insert/retrieve, repeated imports, sample-vs-real separation, SQL KPIs and filters (including an injection attempt), monthly grouping, each insight rule, and a headless run of the Streamlit app. The last run is saved in `tests/sample_results.txt`. Tested with Streamlit 1.68, Pandas 3.0, Plotly 7.2.


## Sample analysis
Loading the fictional demo data (90 days, 2,610 rows, 10 pages, 29 queries) and using the full period gives: **9,242 clicks, 186,379 impressions, 4.96% CTR, average position 7.8**. With the minimum-impressions slider at 200:

- **High impressions, low CTR:** `/blog/link-building-strategies` has 21,727 impressions but only 123 clicks (0.57% CTR, position 13.7). `/blog/meta-description-tips` ranks well (position 4.9) with 24,165 impressions yet a CTR of 3.6%, a snippet-rewrite candidate.
- **Declining pages:** `/blog/core-web-vitals` (-39% clicks, second half vs first) and `/tools/seo-checker` (-35%) both also slipped in ranking.
- **Optimisation opportunities:** `/blog/keyword-research-guide` and `/blog/link-building-strategies` sit around positions 9-14 with substantial impressions.

These patterns were built into the simulated data on purpose, so this section shows how the tool reads results, not how any real site performs.

## Limitations and future improvements
- CSV import only; no Search Console API, OAuth or scheduled refresh (a natural next step).
- Insight rules use simple thresholds and the site-average CTR as a benchmark. They do not account for seasonality, brand vs non-brand queries, search features, or position-specific CTR curves.
- "Declining" compares two halves of the selected range only, with no statistical significance test.
- Re-importing a dataset name overwrites matching rows but never deletes rows missing from the new file.
- Page-level numbers are summed from query-level rows, so results can differ slightly from Search Console's page report.
- No user accounts or authentication; run it locally with data you are allowed to use.
- Ideas: brand/non-brand query grouping, device and country dimensions, CTR benchmarks by position, anomaly detection, PDF reports.
