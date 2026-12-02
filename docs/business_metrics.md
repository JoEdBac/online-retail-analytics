# Business metrics

All money is GBP. "Merchandise" means lines whose stock code is classified `Merchandise` in `config/mappings/stock_code_classes.csv`; postage, fees, discounts, manual adjustments, samples, bad-debt write-offs and gift vouchers are excluded from every sales measure. Full DAX is in [../powerbi/dax_measures.md](../powerbi/dax_measures.md).

| KPI | Formula | Numerator | Denominator | Source fields | Notes |
|---|---|---|---|---|---|
| Gross sales | Σ line amount on merchandise sale lines | `fact_sales.gross_sales_amount` | | Quantity × Price | Before returns |
| Returns | Σ value of merchandise cancellation lines, as a positive number | `fact_sales.returns_amount` | | Invoice prefix C | A cancellation can refer to an earlier period's sale |
| Net sales | Gross sales − Returns | | | | Blank when nothing was sold or returned |
| Orders | Distinct invoices with at least one merchandise sale line | `invoice_no` | | Invoice | Cancellation invoices are not orders |
| Average order value | Gross sales ÷ Orders | Gross sales | Orders | | Gross, not net, so it reflects what customers put in the basket |
| Units sold | Σ quantity on merchandise sale lines | | | Quantity | |
| Return rate | Returns ÷ Gross sales | Returns | Gross sales | | Value-based, not count-based |
| Active customers | Distinct identified customers with a merchandise sale | `customer_key ≠ -1` | | Customer ID | 22% of lines have no customer ID and are excluded |
| New customers | Active customers whose first-ever order is inside the selected period | | | `dim_customer.first_order_date` | Every customer is "new" in Dec 2009, the first month of data |
| Returning customer rate | (Active − New) ÷ Active | | | | |
| Sales per customer | Identified gross sales ÷ Active customers | | | | Guest sales excluded from both sides |
| Sales from known customers | Identified gross sales ÷ Gross sales | | | | Shows how much of the business can be analysed by customer |
| Share of sales in view | Net sales ÷ Net sales under the current slicers | | | | Used in tooltips |

## Comparisons

| Comparison | Definition |
|---|---|
| Prior year | The same calendar dates one year earlier. Blank when that period is not fully inside the data (it starts on 1 Dec 2009). |
| YoY % | (Current − Prior year) ÷ Prior year. Relative change. |
| YoY change | Current − Prior year, in the measure's own unit. |
| Return rate change | Difference in percentage points (pp), not a percent change. |

## Segments

**RFM** (customer health on 9 Dec 2011, the last day of data): recency, frequency and monetary quintiles (1-5). Champions: R ≥ 4 and F ≥ 4. Loyal: R ≥ 3 and F ≥ 3. New / Promising: R ≥ 4 and F ≤ 2. At Risk: R ≤ 2 and F ≥ 3. Lapsed: R ≤ 2 and F ≤ 2. Needs Attention: everything else. Returns only: no merchandise orders.

## Reference values (pandas, `reports/kpi_reference.json`)

| | 2010 | 2011 (to 9 Dec) | 2010 to 9 Dec |
|---|---|---|---|
| Net sales | £9,135,828 | £9,013,228 | £8,778,880 |
| Orders | 19,627 | 18,223 | 18,907 |
| Average order value | £477.63 | £519.76 | £476.37 |
| Active customers | 4,205 | 4,214 | 4,173 |
| Return rate | 2.54% | 4.84% | 2.53% |

The report's 2011 comparisons (+2.7% net sales, -3.6% orders, +9.1% AOV, +1.0% customers, +2.31 pp return rate) use the last column. They are checked automatically by `tests/test_powerbi_dax.py`.

## Known limitations

- Two bulk orders were placed and cancelled the same day: 80,995 units of "PAPER CRAFT, LITTLE BIRDIE" (Dec 2011, about £168k) and 74,215 units of "MEDIUM CERAMIC TOP STORAGE JAR" (Jan 2011, about £77k). They are real transactions and stay in the data, so they inflate gross sales and return rate in those months.
- Product categories come from keyword rules on descriptions; 4.6% of merchandise revenue (all years) stays "Other / Unclassified".
- Location is country only; the source has no city or UK region.
