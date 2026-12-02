# QA report

Run on 2 December 2026 on Windows 11, Python 3.12, DuckDB 2.0.1, Power BI Desktop 2.160.

## Automated

| Suite | What it checks | Result |
|---|---|---|
| `tests/test_transformations.py` (12) | Silver rules on a synthetic workbook: no dropped rows, deterministic IDs, overlap and duplicate handling, prefixes, code casing and classes, write-offs, trimming, amounts, null customers, unmapped values raise | pass |
| `tests/test_data_mapping.py` (10) | Mapping tables: unique keys, valid regexes, category rules on known products, every source column mapped, every mapped target exists in the built data | pass |
| `tests/test_data_model.py` (8) | Star schema on synthetic data: fact grain, PK uniqueness, FK coverage, guest handling, returns vs gross, shipping excluded | pass |
| `tests/test_data_quality.py` (4) | Schema contract catches renamed columns and missing sheets; all blocking checks pass on the real data; RFM scores keep tied customers together | pass |
| `tests/test_powerbi_dax.py` (8) | Queries the open Power BI model: all-time and yearly KPIs, like-for-like prior year, blank prior year without history, category rank, leader highlight | pass |
| `reports/data_quality_report.json` (32) | Pipeline quality gate on the real data | 31 pass, 1 warning (ISSUE-006) |

Total: `pytest` 42 passed. The DAX suite skips itself when Power BI Desktop isn't running.

## Notebook execution

All six notebooks run top to bottom locally with `jupyter nbconvert --execute` (kernel `retail-pipeline`); the committed outputs are from that run, with no error cells. Run order: 01, 02, 04, 03, 05, 06 (03 reads the Silver layer built by 04).

## Power BI checks (manual, in Desktop)

| Check | Result |
|---|---|
| Project opens with no errors; refresh from Parquet succeeds | pass |
| PBIR files validate against Microsoft's published schemas (`powerbi/validate_pbir.py`) | 0 errors |
| Year slicer defaults to 2011; all KPI comparisons equal the pandas reference | pass |
| Trend colours: green for good news, red for bad (return-rate increase shows red) | pass |
| Metric picker switches the trend chart and its title (net sales, orders, AOV, customers, return rate) | pass |
| Drill-through from a category bar opens Category Detail filtered to it (Kitchen & Dining #1 of 13, Lighting & Candles #4 of 13) | pass |
| No scroll bars or clipped text on the three story pages at 1280×720 | pass |
| Report-page tooltips render on hover | **not confirmed** (ISSUE-015) |
| `.pbix` saved and reopened with data | pass |
| `.pbit` template saved | pass; prompts for `GoldFolder` |

## Code review

A review of the pipeline and model code found two issues, both fixed: RFM scoring split tied customers across scores (ISSUE-018), and notebook logs exposed absolute local paths (ISSUE-019).
