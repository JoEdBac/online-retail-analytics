"""Generate the six pipeline notebooks. Execute them afterwards with nbconvert.

The notebooks are thin: logic lives in src/retail_pipeline so it is tested once
and reused; notebooks show the evidence (profiles, coverage, reconciliations).
"""
from __future__ import annotations

from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks"

SETUP = """\
import sys, subprocess
from pathlib import Path

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:
    REPO = "https://github.com/JoEdBac/online-retail-analytics.git"
    if not Path("online-retail-analytics").exists():
        subprocess.run(["git", "clone", "--depth", "1", REPO], check=True)
    %cd online-retail-analytics
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", "-e", "."], check=True)
else:
    %cd ..

import duckdb
import pandas as pd
from retail_pipeline.config import load_settings
settings = load_settings()
pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 30)"""


def md(text: str):
    return nbf.v4.new_markdown_cell(text)


def code(text: str):
    return nbf.v4.new_code_cell(text)


NOTEBOOKS = {
    "01_data_extraction.ipynb": [
        md("# 01 · Data extraction\n\nLands the UCI Online Retail II workbook (CC BY 4.0, DOI 10.24432/C5CG6D) "
           "in a dated, read-only raw folder, then builds Bronze with a schema contract."),
        code(SETUP),
        code("from retail_pipeline.extract import extract\n\nmeta = extract(settings)\npd.Series(meta)"),
        code("landing = sorted(settings.path('raw').iterdir())[-1]\n"
             "pd.DataFrame([(p.name, p.stat().st_size, oct(p.stat().st_mode)[-3:]) for p in landing.iterdir()],\n"
             "             columns=['file', 'bytes', 'mode'])"),
        md("## Bronze\n\nEvery value is kept as text. The contract check fails the run if a sheet or column "
           "changes (the column names already differ from the UCI documentation; see ISSUE-001)."),
        code("from retail_pipeline.bronze import build_bronze\n\nbronze = build_bronze(settings)\n"
             "bronze.groupby('_source_sheet').size().rename('rows').to_frame()"),
        code("bronze.head()"),
    ],
    "02_data_profiling.ipynb": [
        md("# 02 · Data profiling\n\nProfiles Bronze before any rule is written. Findings here drive the "
           "mapping tables and exclusion rules in notebooks 03 and 04."),
        code(SETUP),
        code("con = duckdb.connect()\n"
             "con.execute(f\"create view b as select * from '{settings.path('bronze').as_posix()}/online_retail_lines.parquet'\")\n"
             "q = lambda sql: con.sql(sql).df()"),
        code("q('summarize select Invoice, StockCode, Description, Quantity, InvoiceDate, Price, \"Customer ID\", Country from b')"),
        md("## Sheet overlap\n\nThe two yearly sheets share a date window. Are the shared rows identical?"),
        code("q(\"select _source_sheet, min(InvoiceDate) first, max(InvoiceDate) last, count(*) rows from b group by 1 order by 1\")"),
        code("q('''\n"
             "with a as (select * exclude (_source_sheet, _source_row, _source_file_sha256, _extracted_at_utc, _ingested_at_utc)\n"
             "           from b where _source_sheet = 'Year 2009-2010' and InvoiceDate >= '2010-12-01'),\n"
             "     z as (select * exclude (_source_sheet, _source_row, _source_file_sha256, _extracted_at_utc, _ingested_at_utc)\n"
             "           from b where _source_sheet = 'Year 2010-2011' and InvoiceDate < '2010-12-10')\n"
             "select (select count(*) from a) sheet1_rows, (select count(*) from z) sheet2_rows,\n"
             "       (select count(*) from (select * from a except all select * from z)) sheet1_only,\n"
             "       (select count(*) from (select * from z except all select * from a)) sheet2_only\n"
             "''')"),
        md("## Duplicates, signs and special codes"),
        code("q('''\n"
             "select count(*) - count(distinct (_source_sheet, Invoice, StockCode, Description, Quantity, InvoiceDate, Price, \"Customer ID\", Country)) within_sheet_duplicates,\n"
             "       count(*) filter (where Invoice like 'C%') cancellation_lines,\n"
             "       count(*) filter (where Invoice like 'A%') bad_debt_lines,\n"
             "       count(*) filter (where Quantity::int < 0 and Invoice not like 'C%') negative_qty_non_cancel,\n"
             "       count(*) filter (where Price::double = 0) zero_price,\n"
             "       count(*) filter (where StockCode <> upper(StockCode)) lowercase_codes\n"
             "from b''')"),
        code("q(r'''select upper(trim(StockCode)) code, any_value(Description) example, count(*) lines,\n"
             "          round(sum(Quantity::int * Price::double)) amount\n"
             "   from b where not regexp_matches(upper(trim(StockCode)), '^\\d{5}[A-Z]{0,2}$')\n"
             "   group by 1 order by lines desc limit 20''')"),
        code("q(\"select Description, count(*) lines from b where Quantity::int < 0 and Invoice not like 'C%' group by 1 order by 2 desc limit 10\")"),
        code("monthly = q(\"select date_trunc('month', InvoiceDate::timestamp) month_start, _source_sheet, count(*) lines from b group by all order by 1\")\n"
             "ax = monthly.pivot(index='month_start', columns='_source_sheet', values='lines').plot(figsize=(10, 3.5), title='Lines per month by source sheet')\n"
             "ax.set_xlabel(''); ax.set_ylabel('lines');"),
        code("q('select Country, count(*) lines from b group by 1 order by 2 desc')"),
    ],
    "03_data_mapping.ipynb": [
        md("# 03 · Data mapping\n\nThe mapping tables under `config/mappings` are the single source of truth: "
           "the Silver SQL reads them, the tests validate them, and the Excel deliverables are generated from them."),
        code(SETUP),
        code("from retail_pipeline.silver import load_mappings\n\nmaps = load_mappings(settings)\n"
             "stm = pd.read_csv('config/mappings/source_to_target.csv')\n"
             "stm[['mapping_id', 'source_column', 'target_layer', 'target_table', 'target_column', 'transformation']]"),
        md("## Source coverage\n\nEvery source column must have at least one mapping."),
        code("expected = settings.source['expected_columns']\n"
             "coverage = stm.groupby('source_column').mapping_id.count().reindex(expected)\n"
             "assert coverage.notna().all(), coverage[coverage.isna()]\ncoverage.rename('mappings').to_frame()"),
        md("## Classification coverage against Bronze values"),
        code("bronze = pd.read_parquet(settings.path('bronze') / 'online_retail_lines.parquet', columns=['StockCode', 'Country'])\n"
             "countries = set(bronze.Country.str.strip())\n"
             "unmapped = countries - set(maps['country_map'].source_country)\n"
             "print(f'{len(countries)} source countries, unmapped: {sorted(unmapped) or \"none\"}')\n"
             "maps['country_map']"),
        code("import re\ncodes = pd.Series(sorted(bronze.StockCode.str.strip().str.upper().unique()))\n"
             "rules = maps['code_rules'].sort_values('priority')\n"
             "def classify(code):\n"
             "    for r in rules.itertuples():\n"
             "        if (r.match_type == 'exact' and code == r.pattern) or (r.match_type == 'regex' and re.match(r.pattern, code)):\n"
             "            return r.line_type\n"
             "classes = codes.map(classify)\n"
             "print('unmapped codes:', list(codes[classes.isna()]) or 'none')\nclasses.value_counts().rename('distinct codes').to_frame()"),
        md("## Product category coverage (by merchandise revenue)\n\nRun after notebook 04 has built Silver."),
        code("silver = pd.read_parquet(settings.path('silver') / 'sales_lines.parquet')\n"
             "merch = silver[silver.exclusion_reason.isna() & silver.is_merchandise & (silver.transaction_type == 'Sale')]\n"
             "cov = merch.groupby('product_category').line_amount.sum().sort_values(ascending=False)\n"
             "(cov / cov.sum()).round(3).rename('revenue_share').to_frame()"),
        code("merch[merch.product_category == 'Other / Unclassified'].groupby('product_description').line_amount.sum().nlargest(15)"),
    ],
    "04_data_transformation.ipynb": [
        md("# 04 · Silver transformation\n\nTyped, standardized and classified lines. Nothing is dropped: rows that "
           "must not reach Gold carry an `exclusion_reason`."),
        code(SETUP),
        code("from retail_pipeline.silver import build_silver\n\nsilver = build_silver(settings)\nsilver.dtypes.to_frame('dtype').T"),
        code("silver.exclusion_reason.fillna('(kept)').value_counts().to_frame('lines')"),
        code("silver.groupby(['transaction_type', 'line_type'], dropna=False).agg(lines=('sales_line_id', 'size'),\n"
             "    amount=('line_amount', 'sum')).round(2)"),
        md("## Reconciliation"),
        code("bronze_rows = len(pd.read_parquet(settings.path('bronze') / 'online_retail_lines.parquet', columns=['Invoice']))\n"
             "assert bronze_rows == len(silver)\n"
             "excluded = silver.exclusion_reason.notna().sum()\n"
             "pd.Series({'bronze rows': bronze_rows, 'silver rows': len(silver), 'excluded': excluded, 'kept for gold': len(silver) - excluded})"),
        code("bronze_codes = pd.read_parquet(settings.path('bronze') / 'online_retail_lines.parquet', columns=['StockCode']).StockCode\n"
             "pd.Series({'distinct codes before': bronze_codes.nunique(), 'after trim+upper': silver.stock_code.nunique()})"),
    ],
    "05_data_modeling.ipynb": [
        md("# 05 · Dimensional model\n\nStar schema: `fact_sales` at invoice-line grain, with date, product, "
           "customer and country dimensions. Guest lines point to customer_key -1."),
        code(SETUP),
        code("from retail_pipeline.gold import build_gold\n\ntables = build_gold(settings)\n"
             "pd.DataFrame({n: {'rows': len(t), 'columns': t.shape[1]} for n, t in tables.items()}).T"),
        code("from retail_pipeline.validate import GOLD_KEYS, FACT_FOREIGN_KEYS\n"
             "fact = tables['fact_sales']\n"
             "rows = []\nfor t, k in GOLD_KEYS.items():\n"
             "    rows.append({'check': f'{t}.{k} unique', 'violations': int(tables[t][k].duplicated().sum())})\n"
             "for fk, dim in FACT_FOREIGN_KEYS.items():\n"
             "    rows.append({'check': f'fact.{fk} -> {dim}', 'violations': int((~fact[fk].isin(tables[dim][GOLD_KEYS[dim]])).sum())})\n"
             "pd.DataFrame(rows)"),
        code("tables['dim_customer'].rfm_segment.value_counts().to_frame('customers')"),
        code("tables['dim_product'].groupby(['line_type', 'product_category']).size().rename('products').to_frame()"),
    ],
    "06_gold_layer.ipynb": [
        md("# 06 · Gold layer and KPI reference\n\nRuns the quality gate, exports Power BI inputs and computes the "
           "reference KPI values that the DAX measures are checked against."),
        code(SETUP),
        code("from retail_pipeline.validate import run_checks\n\nresults = run_checks(settings)\n"
             "pd.DataFrame([r.__dict__ for r in results])[['check', 'passed', 'blocking', 'observed', 'expected']]"),
        code("from retail_pipeline.export import export_for_powerbi\nexport_for_powerbi(settings)"),
        code("from retail_pipeline.kpis import kpi_reference\n\nref = kpi_reference(settings)\npd.DataFrame(ref['by_year']).T"),
        code("pd.DataFrame(ref['top_countries_2011'])"),
        code("g = settings.path('gold')\nfact = pd.read_parquet(g / 'fact_sales.parquet')\ndates = pd.read_parquet(g / 'dim_date.parquet')\n"
             "m = fact.merge(dates[['date_key', 'month_start']], on='date_key').groupby('month_start')[['gross_sales_amount', 'returns_amount']].sum()\n"
             "ax = (m.gross_sales_amount - m.returns_amount).div(1e6).plot(figsize=(10, 3.5), title='Net merchandise sales, GBP millions')\n"
             "ax.set_xlabel('');"),
    ],
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, cells in NOTEBOOKS.items():
        nb = nbf.v4.new_notebook()
        nb.cells = cells
        nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
        nbf.write(nb, OUT / name)


if __name__ == "__main__":
    main()
