# Challenges and resolutions

Every entry below happened while building this project. Commit references point at the change that fixed it. The short list is in the README; [issue_log.md](issue_log.md) has the one-line tracker.

---

## 1. The two yearly sheets overlap by nine days

**Context:** profiling Bronze (notebook 02).
**Problem:** the workbook has one sheet per year, but "Year 2009-2010" runs to 9 Dec 2010 while "Year 2010-2011" starts on 1 Dec 2010. Stacking the sheets would have counted 1-9 Dec 2010 twice.
**Investigation:** compared the date ranges per sheet, then ran an `EXCEPT ALL` both ways on the overlapping window. 22,523 rows in each sheet, 0 rows unique to either side: the overlap is a byte-for-byte copy.
**Resolution:** Silver labels the first sheet's copy `exclusion_reason = 'Sheet overlap duplicate'`. Nothing is deleted, so Bronze and Silver still reconcile row for row.
**Verification:** `test_sheet_overlap_is_excluded_from_first_sheet_only`; the quality gate checks Bronze rows = Silver rows (1,067,371).
**Lesson:** check how a multi-part extract is split before appending the parts. Date ranges per file is a ten-second query.
**Commit:** 0327231

## 2. Column names differ from the published documentation

**Context:** first Bronze build.
**Problem:** the UCI page documents `InvoiceNo`, `UnitPrice` and `CustomerID`; the file has `Invoice`, `Price` and `Customer ID`.
**Resolution:** the Bronze contract (`config/pipeline.yaml: expected_columns`) uses the real names and fails loudly on any change (`SchemaDriftError`). The source-to-target mapping records both spellings.
**Verification:** `test_contract_detects_renamed_column`, `test_contract_detects_missing_sheet`.
**Lesson:** trust the file, document the difference, and turn the assumption into a check so the next source change stops the run instead of corrupting the dashboard.
**Commit:** 5fbf5c3

## 3. Non-product lines mixed in with merchandise

**Context:** profiling stock codes.
**Problem:** 54 stock codes are postage (`POST`, `DOT`), marketplace fees (`AMAZONFEE`, about -£261k), bank charges, manual adjustments, a bad-debt write-off (`B`, -£148k), test products and gift vouchers. Summed with merchandise, these would distort revenue and every average built on it.
**Resolution:** `config/mappings/stock_code_classes.csv` classifies every code (exact matches first, then patterns). Only `Merchandise` lines count toward sales measures. An unmapped code raises `UnmappedValueError` instead of slipping through.
**Verification:** `test_unmapped_stock_code_raises`, `test_shipping_is_not_counted_as_sales`; the quality gate checks no Silver line lacks a `line_type`.
**Commit:** 0327231

## 4. Within-sheet exact duplicates

**Problem:** after removing the overlap, 11,812 lines are exact copies of another line in the same sheet (same invoice, product, quantity, price and timestamp).
**Decision:** treat them as double-scans and keep the first occurrence. This is a judgement call; the alternative (two genuine identical lines) cannot be ruled out from the data. The lines stay in Silver with `Exact duplicate line` so the decision can be reversed in one place.
**Sensitivity:** the excluded lines are worth £57,093 of gross merchandise sales (0.29% of the total) and £3,230 of returns, so the choice cannot change any conclusion in the report.
**Verification:** `test_exact_duplicate_keeps_first_occurrence`.

## 5. A regex with a comma broke the mapping CSV

**Context:** first Silver run.
**Error:** `pandas.errors.ParserError: Expected 6 fields in line 18, saw 7`
**Root cause:** the pattern `^\d{5}[A-Z]{0,2}$` contains a comma, so the CSV row had an extra field.
**Resolution:** quoted the regex fields. `test_rule_tables_have_unique_priorities_and_valid_regex` now compiles every pattern.
**Commit:** 0327231

## 6. Surrogate keys changed between runs

**Context:** writing the transformation tests.
**Problem:** `sales_line_id` was assigned with `range()` over DuckDB's output order. DuckDB runs in parallel and does not guarantee row order, so the same line could get a different ID on the next run, which breaks lineage and any incremental load.
**Resolution:** sort by `(source_sheet, source_row)` before assigning IDs.
**Verification:** `test_sales_line_id_is_deterministic` shuffles the input and expects identical IDs.
**Commit:** 2273fac

## 7. Customers with only returns fell into "Guest"

**Context:** reviewing the Gold build.
**Problem:** `dim_customer` was built only from customers with a merchandise sale. A customer whose only lines were cancellations had no row, so their lines silently became customer -1 (guest).
**Resolution:** build the dimension from every customer ID in Gold; customers without orders get the segment `Returns only` (87 customers).
**Verification:** 0 fact lines with a customer ID mapped to -1; `test_guest_lines_map_to_unknown_customer`.
**Commit:** 0d6468c

## 8. Prior-year comparison was not like-for-like

**Context:** first Power BI render.
**Problem:** Power BI showed 2011 net sales at -1.3% against 2010. The pandas reference, comparing 1 Jan-9 Dec in both years, gives +2.7%.
**Root cause:** the data stops on 9 Dec 2011, and `SAMEPERIODLASTYEAR` treats a selection that covers every date of a month in the date table as the whole month. Because `dim_date` ends on 9 Dec 2011, "1-9 Dec 2011" looked like all of December and was compared with all of December 2010.
**Resolution:** `dim_date` is bounded to the data range (cbf52bf). Prior year is computed by shifting the selected dates explicitly (`EDATE(..., -12)` with `DATESBETWEEN`), and returns blank when the prior period isn't fully covered (2010 vs Dec 2009 only). That logic now lives in one place: the `Prior year` item of the `Time Comparison` calculation group (653795a).
**Verification:** DAX test `test_prior_year_is_like_for_like` queries the model and matches pandas to the penny; all five KPI comparisons in the report match.
**Lesson:** time-intelligence functions assume complete periods. With a partial final month, write the shift yourself and test it against an independent number.

## 9. "Measures" is a reserved table name

**Context:** first open of the generated project.
**Error:** `Unsupported Table name "Measures" has been found in data model schema.`
**Resolution:** renamed the measure table to `_Measures`.
**Commit:** 0de166a

## 10. A category ranked behind itself

**Context:** drill-through page, rank card.
**Problem:** Lighting & Candles is the 4th-largest category in 2011, but the card said "#5 of 13".
**Investigation:** a temporary debug measure printed every category counted as "ahead". Lighting & Candles was in its own list. Printing the values showed the same £813,307 on both sides.
**Root cause:** floating point. The same sum evaluated in two filter contexts (the card's and inside the ranking iterator) differed in the last digits, so the category appeared larger than itself. `RANKX` had the same problem.
**Resolution:** compare values rounded to the penny, in the rank and in every `RANKX` used for highlighting and top-N.
**Verification:** DAX test `test_category_rank_matches_pandas_ranking` checks all 13 categories.
**Lesson:** never compare floating-point aggregates for equality or ordering without rounding to the business precision.
**Commit:** 7eaafd6

## 11. Field parameter display column can't be read alone

**Context:** adding the metric picker.
**Error:** `Column [Metric] is part of composite key, but not all columns of the composite key are included in the expression.`
**Root cause:** in a field parameter, the visible column is grouped by the hidden fields column. `SELECTEDVALUE(Metric[Metric])` in the dynamic chart title isn't allowed.
**Resolution:** read the hidden order column instead and map it to a label.
**Commit:** 653795a

## 12. Customer segments were not reproducible

**Context:** code review.
**Problem:** RFM scores used `ntile(5)`, which splits tied values across buckets by row order. The 1,618 customers with exactly one order were split between frequency scores 1 and 2, so segment sizes could change between runs.
**Resolution:** score with percentile bands (`1 + floor(5 * percent_rank())`), which keep tied customers together.
**Verification:** `test_rfm_scores_do_not_split_tied_customers`; all one-order customers now score F=1.

## 13. Report-page tooltips not confirmed visually

**Status: open.** The tooltip pages exist, are bound to the visuals, and Power BI Desktop saves the binding exactly as the generator writes it. In testing, hovering a chart still showed the default tooltip, even with a tooltip page created in the Power BI UI, so the cause is not yet isolated. See the issue log.
