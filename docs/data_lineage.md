# Data lineage and transformation rules

Field-level mappings are in [source_to_target_mapping.xlsx](source_to_target_mapping.xlsx), generated from `config/mappings/source_to_target.csv`. A test (`test_source_to_target_targets_exist_in_built_tables`) fails if a mapped target column disappears from the built tables.

## Layer by layer

| Step | Input | Output | Code | Row reconciliation |
|---|---|---|---|---|
| Extract | UCI zip (URL in `config/pipeline.yaml`) | `data/raw/<date>/online_retail_II.xlsx`, `extraction_metadata.json` (sha256, size, timestamp, licence) | `extract.py` | Files are made read-only; re-running the same day reuses them |
| Bronze | workbook, 2 sheets | `bronze/online_retail_lines.parquet` | `bronze.py` | 525,461 + 541,910 = 1,067,371 |
| Silver | Bronze + mapping CSVs | `silver/sales_lines.parquet` | `silver.py` | 1,067,371 in, 1,067,371 out; 40,363 flagged with `exclusion_reason` |
| Gold | Silver rows with no exclusion | 5 star-schema tables + 1 aggregate | `gold.py` | 1,027,008 fact rows = Silver kept rows; amounts reconcile to the penny |
| Power BI | Gold Parquet via `GoldFolder` | Import model | `powerbi/build_pbip.py` | KPIs match pandas (`tests/test_powerbi_dax.py`) |

Every Silver and Gold fact row carries `source_sheet` and `source_row` (through `sales_line_id`), so any number on the dashboard can be traced back to a cell in the original workbook.

## Silver rules, applied in order

| # | Rule | Rows affected | Why |
|---|---|---|---|
| 1 | Cast all fields from text to typed columns; trim codes and descriptions; upper-case stock codes; collapse whitespace | all | 183 lower-case codes, 173 of them duplicates of an upper-case code; 213k descriptions with trailing spaces |
| 2 | `transaction_type` from invoice prefix: C = Cancellation, A = Bad-debt adjustment, otherwise Sale | 19,494 C, 6 A | Cancellations are returns and must not count as sales |
| 3 | `line_type` and `is_merchandise` from `stock_code_classes.csv` (exact codes first, then patterns) | 5,913 non-merchandise lines | Separates postage, fees and adjustments from product sales |
| 4 | Country to name, region and market via `country_mapping.csv` | all | e.g. EIRE → Ireland, RSA → South Africa, Unspecified → Unknown |
| 5 | `product_category` from `product_category_rules.csv` (first keyword match wins) | merchandise lines | Executive-level grouping; 4.6% of revenue unclassified |
| 6 | Exclusion reasons, first match wins: sheet overlap → exact duplicate → test record → inventory write-off (sale, negative quantity, zero price) → zero-price line | 22,523 / 11,812 / 17 / 3,393 / 2,618 | See challenges 1, 4 |

Unmapped stock codes or countries stop the run (`UnmappedValueError`) rather than producing nulls.

## Gold model

| Table | Grain | Key | Notes |
|---|---|---|---|
| fact_sales | one kept invoice line | `sales_line_id` | FKs to all dimensions; `gross_sales_amount`, `returns_amount`, `units_sold` pre-split for simple measures |
| dim_date | day, 1 Dec 2009 to 9 Dec 2011 | `date_key` (yyyymmdd) | Bounded to the data so time intelligence sees the partial final month |
| dim_product | stock code | `product_key` | Most frequent description; category and line type |
| dim_customer | customer | `customer_key` | -1 = guest; RFM scores and segment as of 9 Dec 2011 |
| dim_country | mapped country | `country_key` | Region and market |
| agg_monthly_category_country | month × category × country | composite | Used only to reconcile the fact table |

Relationships are many-to-one, single direction, from the fact to each dimension.

## Quality gate

`validate.py` writes `reports/data_quality_report.json` and stops the pipeline on any blocking failure. It checks:

- row and amount reconciliation between layers;
- not-null rules on key Silver columns;
- primary-key uniqueness and foreign-key integrity in Gold;
- the share of lines without a customer (≤ 30%) and of unclassified revenue (≤ 35%);
- that the aggregate table reconciles to the fact.

Current run: 31 pass, 1 non-blocking warning (ISSUE-006).
