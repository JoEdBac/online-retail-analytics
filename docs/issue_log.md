# Issue log

| ID | Stage | Problem | Severity | Resolution | Status | Commit |
|---|---|---|---|---|---|---|
| ISSUE-001 | Bronze | Column names differ from UCI documentation (`Invoice`, `Price`, `Customer ID`) | Low | Contract uses real names; mapping records both | Resolved | 5fbf5c3 |
| ISSUE-002 | Profiling | Yearly sheets overlap 1-9 Dec 2010 (22,523 identical rows) | High | Overlap rows excluded from first sheet with a reason | Resolved | 0327231 |
| ISSUE-003 | Profiling | 11,812 exact duplicate lines within sheets | Medium | First occurrence kept; decision documented | Resolved | 0327231 |
| ISSUE-004 | Profiling | 54 non-product stock codes (postage, fees, bad debt, tests) | High | `stock_code_classes.csv`; only merchandise counts as sales | Resolved | 0327231 |
| ISSUE-005 | Mapping | Regex containing a comma broke CSV parsing | Low | Quoted patterns; regex compile test | Resolved | 0327231 |
| ISSUE-006 | Validation | One cancellation line (C496350, stock code M) has positive quantity | Low | Blocking rule scoped to merchandise; non-blocking warning kept for all lines | Accepted | 0d6468c |
| ISSUE-007 | Silver | `sales_line_id` depended on DuckDB output order | High | Sort by sheet and row before assigning | Resolved | 2273fac |
| ISSUE-008 | Gold | Customers with only returns mapped to guest | Medium | Dimension built from all customer IDs; `Returns only` segment | Resolved | 0d6468c |
| ISSUE-009 | Notebooks | `month` used as a column alias failed to parse in DuckDB 2.0 | Low | Renamed alias to `month_start` | Resolved | 04036c4 |
| ISSUE-010 | Environment | `ipykernel install --user --name python3` replaced the user's default kernel name | Medium | Removed; project kernel `retail-pipeline` instead | Resolved | n/a |
| ISSUE-011 | Power BI | `Measures` is a reserved table name | Medium | Renamed to `_Measures` | Resolved | 0de166a |
| ISSUE-012 | Power BI | `SAMEPERIODLASTYEAR` compared 1-9 Dec 2011 with all of Dec 2010 (YoY -1.3% instead of +2.7%) | High | Explicit date shift in a calculation group; date table bounded to data | Resolved | cbf52bf, 653795a |
| ISSUE-013 | Power BI | Category rank off by one (floating-point comparison) | Medium | Penny rounding in all ranking measures; DAX test | Resolved | 7eaafd6 |
| ISSUE-014 | Power BI | Field parameter display column used alone in a measure | Low | Read the hidden order column | Resolved | 653795a |
| ISSUE-015 | Power BI | Report-page tooltips not confirmed on hover | Medium | Binding verified in saved files; needs a manual hover check | Open | n/a |
| ISSUE-016 | Power BI | `.pbix` and `.pbit` store the builder's local Gold path as the `GoldFolder` default | Low | `.pbit` prompts for the path on open; committed TMDL uses a neutral path | Accepted | n/a |
| ISSUE-017 | Data | Two single cancelled bulk orders (80,995 and 74,215 units) inflate gross sales and return rate in Jan and Dec 2011 | Info | Left in the data (they are real transactions); explained in docs | Accepted | n/a |
| ISSUE-018 | Gold | RFM `ntile` split tied customers across scores by row order | Medium | Percentile bands; tie test | Resolved | 59646de |
| ISSUE-019 | Notebooks | Committed outputs contained the local Windows path | Low | Logs print project-relative paths; no `%cd` echo | Resolved | 59646de |
