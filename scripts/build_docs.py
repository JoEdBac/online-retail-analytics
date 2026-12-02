"""Generate the Excel documentation deliverables from the configs and the built layers.

    python scripts/build_docs.py

Outputs (docs/):
  source_to_target_mapping.xlsx  - config/mappings/source_to_target.csv
  classification_mapping.xlsx    - country, stock-code and product-category rules
  data_dictionary.xlsx           - every Silver and Gold column with type, nulls and description
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
MAPS = ROOT / "config" / "mappings"
DOCS = ROOT / "docs"

DESCRIPTIONS = {
    "sales_line_id": "Surrogate key; position of the line in the source workbook (sheet, row)",
    "source_sheet": "Workbook sheet the line came from",
    "source_row": "Excel row number in that sheet",
    "source_file_sha256": "SHA-256 of the landed workbook",
    "invoice_no": "Invoice number; prefix C = cancellation, A = bad-debt adjustment",
    "transaction_type": "Sale, Cancellation or Bad-debt adjustment (from invoice prefix)",
    "stock_code": "Product code, trimmed and upper-cased",
    "product_description": "Product name, whitespace normalised",
    "quantity": "Units on the line; negative on cancellations",
    "unit_price": "Price per unit in GBP",
    "invoice_datetime": "Invoice timestamp",
    "customer_id": "Customer number; null for guest or unrecorded orders",
    "source_country": "Country as written in the source",
    "line_type": "Merchandise, Shipping, Discount, Fees & commissions, etc. (stock_code_classes.csv)",
    "is_merchandise": "True when the line is a product sale rather than a charge or adjustment",
    "line_amount": "quantity x unit_price, GBP, signed",
    "country_name": "Standardised country name (country_mapping.csv)",
    "region": "Reporting region (country_mapping.csv)",
    "market": "Domestic (UK, Channel Islands) or International",
    "is_exact_duplicate": "True for the second and later copies of an identical line in the same sheet",
    "exclusion_reason": "Why the line is kept out of Gold; null means it flows to Gold",
    "product_category": "Keyword-rule category (product_category_rules.csv)",
    "date_key": "Date as yyyymmdd integer",
    "customer_key": "Surrogate key; -1 = guest / not recorded",
    "product_key": "Surrogate key for stock_code",
    "country_key": "Surrogate key for country_name",
    "gross_sales_amount": "line_amount for merchandise sale lines, else 0",
    "returns_amount": "Positive value of merchandise cancellation lines, else 0",
    "units_sold": "quantity for merchandise sale lines, else 0",
    "rfm_segment": "Customer segment from recency, frequency and monetary quintiles at 9 Dec 2011",
    "first_order_date": "Date of the customer's first merchandise order",
    "cohort_month": "Month of first order",
    "lifetime_orders": "Distinct merchandise orders over the whole dataset",
    "lifetime_gross_sales": "Gross merchandise sales over the whole dataset",
    "description_variants": "Number of distinct descriptions seen for the stock code",
    "customer_label": "Display label, C + customer_id",
    "home_country": "Country the customer ordered from most often",
    "last_order_date": "Date of the customer's most recent merchandise order",
    "recency_days": "Days between last order and 9 Dec 2011",
    "r_score": "Recency quintile, 5 = most recent",
    "f_score": "Frequency quintile, 5 = most orders",
    "m_score": "Monetary quintile, 5 = highest gross sales",
    "date": "Calendar date (one row per day, 1 Dec 2009 to 9 Dec 2011)",
    "year": "Calendar year",
    "quarter": "Calendar quarter number",
    "year_quarter": "Label such as Q1 2011",
    "month_number": "Month 1-12",
    "month_short": "Month abbreviation",
    "year_month": "Label such as Jan 2011",
    "year_month_key": "yyyymm integer, sort key for year_month",
    "month_start": "First day of the month",
    "day_of_week_number": "ISO day of week, Monday = 1",
    "day_of_week": "Day abbreviation",
    "is_weekend": "Saturday or Sunday",
    "orders": "Distinct merchandise sale invoices",
    "gross_sales": "Sum of gross_sales_amount",
    "returns": "Sum of returns_amount",
    "net_sales": "gross_sales - returns",
}


def dictionary() -> pd.DataFrame:
    rows = []
    layers = [("Silver", ROOT / "data/silver/sales_lines.parquet")] + [
        ("Gold", p) for p in sorted((ROOT / "data/gold").glob("*.parquet"))]
    for layer, path in layers:
        schema = pq.read_schema(path)
        df = pd.read_parquet(path)
        for field in schema:
            rows.append({
                "layer": layer, "table": path.stem, "column": field.name, "type": str(field.type),
                "rows": len(df), "nulls": int(df[field.name].isna().sum()),
                "distinct": int(df[field.name].nunique(dropna=True)),
                "description": DESCRIPTIONS.get(field.name, ""),
            })
    return pd.DataFrame(rows)


def write(path: Path, sheets: dict[str, pd.DataFrame]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes = "A2"
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 70)


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    write(DOCS / "source_to_target_mapping.xlsx", {"mapping": pd.read_csv(MAPS / "source_to_target.csv")})
    write(DOCS / "classification_mapping.xlsx", {
        "country": pd.read_csv(MAPS / "country_mapping.csv", keep_default_na=False),
        "stock_code_class": pd.read_csv(MAPS / "stock_code_classes.csv"),
        "product_category": pd.read_csv(MAPS / "product_category_rules.csv"),
    })
    dd = dictionary()
    missing = dd.loc[dd.description == "", ["table", "column"]]
    write(DOCS / "data_dictionary.xlsx", {"columns": dd})
    print(f"wrote 3 workbooks; {len(dd)} dictionary rows; columns without description: {len(missing)}")
    if len(missing):
        print(missing.to_string(index=False))


if __name__ == "__main__":
    main()
