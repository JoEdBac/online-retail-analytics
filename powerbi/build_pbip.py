"""Generate the Power BI project (PBIP): TMDL semantic model + PBIR report.

    python powerbi/build_pbip.py [--gold-folder PATH]

The generated folder opens directly in Power BI Desktop (RetailAnalytics.pbip).
Measures, relationships and page layouts live here so they are reviewable in git.
"""
from __future__ import annotations

import argparse
import json
import shutil
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "RetailAnalytics"
SM = HERE / f"{NAME}.SemanticModel"
RPT = HERE / f"{NAME}.Report"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"

INK, TEAL, AMBER, GREY, LIGHT = "#1F2A44", "#0F7C8C", "#C8781A", "#6B7280", "#F4F5F7"


def tag(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "retail-analytics/" + "/".join(parts)))


# --------------------------------------------------------------------------- model

COLUMNS = {
    "fact_sales": [
        ("sales_line_id", "int64", None, True), ("invoice_no", "string", None, False),
        ("transaction_type", "string", None, False), ("date_key", "int64", None, True),
        ("invoice_datetime", "dateTime", "General Date", False), ("customer_key", "int64", None, True),
        ("product_key", "int64", None, True), ("country_key", "int64", None, True),
        ("quantity", "int64", "#,0", True), ("unit_price", "double", "\\£#,0.00", True),
        ("line_amount", "double", "\\£#,0.00", True), ("gross_sales_amount", "double", "\\£#,0.00", True),
        ("returns_amount", "double", "\\£#,0.00", True), ("units_sold", "int64", "#,0", True),
    ],
    "dim_date": [
        ("date_key", "int64", None, True), ("date", "dateTime", "mmm d, yyyy", False),
        ("year", "int64", "0", False), ("quarter", "int64", "0", True), ("year_quarter", "string", None, False),
        ("month_number", "int64", "0", True), ("month_short", "string", None, False),
        ("year_month", "string", None, False), ("year_month_key", "int64", "0", True),
        ("month_start", "dateTime", "mmm yyyy", False), ("day_of_week_number", "int64", "0", True),
        ("day_of_week", "string", None, False), ("is_weekend", "boolean", None, False),
    ],
    "dim_product": [
        ("product_key", "int64", None, True), ("stock_code", "string", None, False),
        ("product_description", "string", None, False), ("product_category", "string", None, False),
        ("line_type", "string", None, False), ("is_merchandise", "boolean", None, False),
        ("description_variants", "int64", "0", True),
    ],
    "dim_customer": [
        ("customer_key", "int64", None, True), ("customer_id", "int64", "0", True),
        ("customer_label", "string", None, False), ("home_country", "string", None, False),
        ("first_order_date", "dateTime", "mmm d, yyyy", False), ("cohort_month", "dateTime", "mmm yyyy", False),
        ("last_order_date", "dateTime", "mmm d, yyyy", False), ("lifetime_orders", "int64", "#,0", True),
        ("lifetime_gross_sales", "double", "\\£#,0", True), ("recency_days", "int64", "0", True),
        ("r_score", "int64", "0", True), ("f_score", "int64", "0", True), ("m_score", "int64", "0", True),
        ("rfm_segment", "string", None, False),
    ],
    "dim_country": [
        ("country_key", "int64", None, True), ("country_name", "string", None, False),
        ("region", "string", None, False), ("market", "string", None, False),
    ],
}
SORT_BY = {("dim_date", "year_month"): "year_month_key", ("dim_date", "month_short"): "month_number",
           ("dim_date", "day_of_week"): "day_of_week_number"}
M_TYPES = {"int64": "Int64.Type", "double": "type number", "string": "type text",
           "dateTime": "type datetime", "boolean": "type logical"}

GBP, GBP0, PCT, INT = "\\£#,0.00", "\\£#,0", "0.0%", "#,0"

PRIOR_YEAR_LOGIC = """IF (
    [Prior Year Available] = 1,
    VAR _from = EDATE ( MIN ( dim_date[date] ), -12 )
    VAR _to = EDATE ( MAX ( dim_date[date] ), -12 )
    RETURN CALCULATE ( SELECTEDMEASURE (), DATESBETWEEN ( dim_date[date], _from, _to ) )
)"""


def prior_year(expr: str) -> str:
    """Delegate to the 'Prior year' item of the Time Comparison calculation group."""
    return f"CALCULATE ( {expr}, 'Time Comparison'[Comparison] = \"Prior year\" )"


# Calculation group items: (name, ordinal, expression, format string expression or None).
# 'Prior year' shifts dates explicitly instead of SAMEPERIODLASTYEAR: dim_date ends on 9 Dec 2011,
# so DAX would treat 1-9 Dec 2011 as a complete month and compare it with all of Dec 2010.
TIME_ITEMS = [
    ("Current", 0, "SELECTEDMEASURE ()", None),
    ("Prior year", 1, PRIOR_YEAR_LOGIC, None),
    ("YoY change", 2, """VAR _current = SELECTEDMEASURE ()
VAR _prior = CALCULATE ( SELECTEDMEASURE (), 'Time Comparison'[Comparison] = "Prior year" )
RETURN IF ( NOT ISBLANK ( _prior ), _current - _prior )""", None),
    ("YoY %", 3, """VAR _current = SELECTEDMEASURE ()
VAR _prior = CALCULATE ( SELECTEDMEASURE (), 'Time Comparison'[Comparison] = "Prior year" )
RETURN DIVIDE ( _current - _prior, _prior )""", '"+0.0%;-0.0%;0.0%"'),
]




# Field parameter rows: (label shown to the viewer, measure)
METRICS = [("Net sales", "Net Sales"), ("Orders", "Orders"), ("Average order value", "Avg Order Value"),
           ("Active customers", "Active Customers"), ("Return rate", "Return Rate")]


# (name, folder, format, expression, description)
MEASURES = [
    ("Gross Sales", "1 Sales", GBP0, "SUM ( fact_sales[gross_sales_amount] )",
     "Merchandise value on sale invoices. Excludes postage, fees, adjustments and gift vouchers."),
    ("Returns", "1 Sales", GBP0, "SUM ( fact_sales[returns_amount] )",
     "Merchandise value on cancellation invoices (prefix C), shown as a positive amount."),
    ("Net Sales", "1 Sales", GBP0,
     """VAR _gross = [Gross Sales]
VAR _returns = [Returns]
RETURN IF ( _gross = 0 && _returns = 0, BLANK (), _gross - _returns )""",
     "Gross Sales minus Returns. Blank when there is no merchandise activity, so empty rows drop out."),
    ("Orders", "1 Sales", INT,
     "CALCULATE ( DISTINCTCOUNT ( fact_sales[invoice_no] ), fact_sales[gross_sales_amount] <> 0 )",
     "Distinct sale invoices containing at least one merchandise line."),
    ("Avg Order Value", "1 Sales", GBP, "DIVIDE ( [Gross Sales], [Orders] )", "Gross Sales / Orders."),
    ("Units Sold", "1 Sales", INT, "SUM ( fact_sales[units_sold] )", "Merchandise units on sale invoices."),
    ("Avg Units per Order", "1 Sales", "#,0.0", "DIVIDE ( [Units Sold], [Orders] )", "Units Sold / Orders."),
    ("Return Rate", "1 Sales", "0.00%", "DIVIDE ( [Returns], [Gross Sales] )", "Returns / Gross Sales."),
    ("Net Sales % of Selection", "1 Sales", PCT,
     "DIVIDE ( [Net Sales], CALCULATE ( [Net Sales], ALLSELECTED () ) )",
     "Share of the net sales visible under the current slicers."),
    ("Active Customers", "2 Customers", INT,
     "CALCULATE ( DISTINCTCOUNT ( fact_sales[customer_key] ), fact_sales[gross_sales_amount] <> 0, "
     "fact_sales[customer_key] <> -1 )",
     "Identified customers with at least one merchandise sale. Guest lines are excluded."),
    ("New Customers", "2 Customers", INT,
     """VAR _from = MIN ( dim_date[date] )
VAR _to = MAX ( dim_date[date] )
VAR _buyers =
    CALCULATETABLE (
        VALUES ( fact_sales[customer_key] ),
        fact_sales[gross_sales_amount] <> 0,
        fact_sales[customer_key] <> -1
    )
RETURN
    COUNTROWS (
        FILTER (
            _buyers,
            VAR _first = LOOKUPVALUE ( dim_customer[first_order_date], dim_customer[customer_key], fact_sales[customer_key] )
            RETURN _first >= _from && _first <= _to
        )
    )""",
     "Active customers whose first-ever order falls in the selected period. Dec 2009 is the first "
     "month of data, so every customer is new then."),
    ("Returning Customers", "2 Customers", INT, "[Active Customers] - [New Customers]",
     "Active customers whose first order was before the selected period."),
    ("Returning Customer Rate", "2 Customers", PCT, "DIVIDE ( [Returning Customers], [Active Customers] )",
     "Returning Customers / Active Customers."),
    ("Identified Sales", "2 Customers", GBP0, "CALCULATE ( [Gross Sales], fact_sales[customer_key] <> -1 )",
     "Gross Sales on lines with a customer id."),
    ("Identified Sales Share", "2 Customers", PCT, "DIVIDE ( [Identified Sales], [Gross Sales] )",
     "Share of gross sales that can be attributed to a known customer."),
    ("Sales per Customer", "2 Customers", GBP0, "DIVIDE ( [Identified Sales], [Active Customers] )",
     "Identified Sales / Active Customers."),
    ("Orders per Customer", "2 Customers", "#,0.00",
     "DIVIDE ( CALCULATE ( [Orders], fact_sales[customer_key] <> -1 ), [Active Customers] )",
     "Orders by identified customers / Active Customers."),
    ("Prior Year Available", "3 Prior year", "0",
     """VAR _dataStart = CALCULATE ( MIN ( dim_date[date] ), ALL ( dim_date ) )
RETURN IF ( EDATE ( MIN ( dim_date[date] ), -12 ) >= _dataStart, 1, 0 )""",
     "1 when the whole prior-year period lies inside the data range (starts 1 Dec 2009)."),
    ("Net Sales PY", "3 Prior year", GBP0,
     prior_year("[Net Sales]"),
     "Net Sales for the same dates one year earlier. Blank when that period is not fully covered."),
    ("Net Sales YoY %", "3 Prior year", "+0.0%;-0.0%;0.0%",
     "DIVIDE ( [Net Sales] - [Net Sales PY], [Net Sales PY] )", "Relative change vs prior year."),
    ("Orders PY", "3 Prior year", INT,
     prior_year("[Orders]"), ""),
    ("Orders YoY %", "3 Prior year", "+0.0%;-0.0%;0.0%", "DIVIDE ( [Orders] - [Orders PY], [Orders PY] )", ""),
    ("Avg Order Value PY", "3 Prior year", GBP,
     prior_year("[Avg Order Value]"), ""),
    ("Avg Order Value YoY %", "3 Prior year", "+0.0%;-0.0%;0.0%",
     "DIVIDE ( [Avg Order Value] - [Avg Order Value PY], [Avg Order Value PY] )", ""),
    ("Return Rate PY", "3 Prior year", "0.00%",
     prior_year("[Return Rate]"), ""),
    ("Return Rate Change (pp)", "3 Prior year", "+0.00\" pp\";-0.00\" pp\";0.00\" pp\"",
     "IF ( NOT ISBLANK ( [Return Rate PY] ), ( [Return Rate] - [Return Rate PY] ) * 100 )",
     "Percentage-point change in Return Rate vs prior year."),
    ("Active Customers PY", "3 Prior year", INT,
     prior_year("[Active Customers]"), ""),
    ("Active Customers YoY %", "3 Prior year", "+0.0%;-0.0%;0.0%",
     "DIVIDE ( [Active Customers] - [Active Customers PY], [Active Customers PY] )", ""),
    ("Country Rank", "4 Ranking", "0",
     "IF ( HASONEVALUE ( dim_country[country_name] ), RANKX ( ALLSELECTED ( dim_country[country_name] ), ROUND ( [Net Sales], 2 ) ) )",
     "Rank of the country by Net Sales among the countries in the current selection."),
    ("Category Rank", "4 Ranking", None,
     """VAR _current = ROUND ( [Net Sales], 2 )
VAR _ranked = FILTER ( ALL ( dim_product[product_category] ), NOT ISBLANK ( [Net Sales] ) )
VAR _ahead = COUNTROWS ( FILTER ( _ranked, ROUND ( [Net Sales], 2 ) > _current ) )
RETURN
    IF (
        HASONEVALUE ( dim_product[product_category] ),
        "#" & ( _ahead + 1 ) & " of " & COUNTROWS ( _ranked ),
        "All categories"
    )""",
     "Rank by Net Sales among all categories under the other filters. ALL, not ALLSELECTED: on the "
     "drill-through page the drill filter leaves one category, so ALLSELECTED would always return #1. "
     "Values are compared rounded to the penny: the same sum evaluated in two filter contexts can differ in "
     "the last floating-point digits, which made a category rank behind itself."),
    ("Leader Highlight Color", "6 Formatting", None,
     """VAR _rank =
    SWITCH (
        TRUE (),
        ISINSCOPE ( dim_product[product_category] ), RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Net Sales], 2 ) ),
        ISINSCOPE ( dim_country[country_name] ), RANKX ( ALLSELECTED ( dim_country[country_name] ), ROUND ( [Net Sales], 2 ) ),
        ISINSCOPE ( dim_country[region] ), RANKX ( ALLSELECTED ( dim_country[region] ), ROUND ( [Net Sales], 2 ) ),
        ISINSCOPE ( dim_customer[rfm_segment] ), RANKX ( ALLSELECTED ( dim_customer[rfm_segment] ), ROUND ( [Net Sales], 2 ) )
    )
RETURN IF ( _rank = 1, "#0F7C8C", "#B9CDD1" )""",
     "Bar colour: the leading item on the axis in strong teal, the rest muted."),
    ("Return Rate Highlight Color", "6 Formatting", None,
     """VAR _rank = RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Return Rate], 6 ) )
RETURN IF ( _rank = 1, "#C8781A", "#EBD3B0" )""",
     "Bar colour: the category with the highest return rate in strong amber."),
    ("Return Rate Text Color", "6 Formatting", None,
     """VAR _rank = RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Return Rate], 6 ) )
RETURN IF ( HASONEVALUE ( dim_product[product_category] ) && _rank = 1, "#C8781A", "#1F2A44" )""",
     "Table text colour: amber for the category with the highest return rate."),
    ("Returns Top 5", "4 Ranking", GBP0,
     """VAR _rank =
    IF (
        HASONEVALUE ( dim_product[product_category] ),
        RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Returns], 2 ) )
    )
RETURN IF ( _rank <= 5 && [Returns] > 0, [Returns] )""",
     "Returns value for the five categories with the most returned; blank for the rest."),
    ("Returns Highlight Color", "6 Formatting", None,
     """VAR _rank = RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Returns], 2 ) )
RETURN IF ( _rank = 1, "#C8781A", "#EBD3B0" )""",
     "Bar colour: the category with the most value returned in strong amber."),
    ("Intl Net Sales Top 8", "4 Ranking", GBP0, "IF ( [Country Rank] <= 8, [Net Sales] )",
     "Net Sales for the eight largest countries in the current selection; blank for the rest."),
    ("Return Rate Top 8", "4 Ranking", "0.0%",
     """VAR _rank =
    IF (
        HASONEVALUE ( dim_product[product_category] ),
        RANKX ( ALLSELECTED ( dim_product[product_category] ), ROUND ( [Return Rate], 6 ) )
    )
RETURN IF ( _rank <= 8, [Return Rate] )""",
     "Return Rate for the eight categories with the highest rate; blank for the rest."),
    ("Story Overview 1", "7 Narrative", None,
     """VAR _yoy = [Net Sales YoY %]
VAR _money = FORMAT ( [Net Sales] / 1000000, "£#,0.0" ) & "M"
RETURN
    IF ( ISBLANK ( _yoy ), "Net sales of " & _money & " in this selection.",
         "Net sales " & IF ( _yoy >= 0, "grew ", "fell " ) & FORMAT ( ABS ( _yoy ), "0.0%" ) & " to " & _money & "." )""", ""),
    ("Story Overview 2", "7 Narrative", None,
     """VAR _orders = [Orders YoY %]
VAR _aov = [Avg Order Value YoY %]
RETURN
    IF ( ISBLANK ( _orders ), "Pick one year to compare it with the year before.",
         "Orders " & IF ( _orders >= 0, "rose ", "fell " ) & FORMAT ( ABS ( _orders ), "0.0%" )
             & "; the average order " & IF ( _aov >= 0, "grew ", "shrank " ) & FORMAT ( ABS ( _aov ), "0.0%" ) & "." )""", ""),
    ("Story Overview 3", "7 Narrative", None,
     """VAR _topCat = MAXX ( TOPN ( 1, VALUES ( dim_product[product_category] ), [Net Sales] ), dim_product[product_category] )
VAR _rr = [Return Rate Change (pp)]
RETURN
    "Largest category: " & _topCat & ". Returns took " & FORMAT ( [Return Rate], "0.0%" ) & " of sales"
        & IF ( ISBLANK ( _rr ), ".", " (" & FORMAT ( _rr, "+0.0;-0.0" ) & " pp)." )""", ""),
    ("Story Performance 1", "7 Narrative", None,
     """VAR _orders = [Orders YoY %]
VAR _aov = [Avg Order Value YoY %]
RETURN
    IF ( ISBLANK ( _orders ), "Pick one year to compare order volume and basket size.",
         IF ( _orders < 0 && _aov > 0, "Fewer but bigger orders: ",
              IF ( _orders > 0 && _aov < 0, "More but smaller orders: ", "" ) )
             & "orders " & FORMAT ( _orders, "+0.0%;-0.0%" ) & ", average order " & FORMAT ( _aov, "+0.0%;-0.0%" ) & "." )""", ""),
    ("Story Performance 2", "7 Narrative", None,
     """VAR _growth =
    FILTER (
        ADDCOLUMNS ( VALUES ( dim_product[product_category] ), "@g", [Net Sales YoY %] ),
        NOT ISBLANK ( [@g] )
    )
VAR _best = TOPN ( 1, _growth, [@g], DESC )
VAR _worst = TOPN ( 1, _growth, [@g], ASC )
RETURN
    IF ( COUNTROWS ( _growth ) = 0, "Category growth appears once one year is selected.",
         MAXX ( _best, dim_product[product_category] ) & " grew fastest (" & FORMAT ( MAXX ( _best, [@g] ), "+0.0%;-0.0%" )
             & "); " & MAXX ( _worst, dim_product[product_category] ) & " fell most ("
             & FORMAT ( MAXX ( _worst, [@g] ), "+0.0%;-0.0%" ) & ")." )""", ""),
    ("Story Performance 3", "7 Narrative", None,
     """VAR _top = TOPN ( 1, VALUES ( dim_product[product_category] ), [Return Rate] )
RETURN
    MAXX ( _top, dim_product[product_category] ) & " has the highest return rate ("
        & FORMAT ( MAXX ( _top, [Return Rate] ), "0.0%" ) & ")." """, ""),
    ("Story Customers 1", "7 Narrative", None,
     """FORMAT ( [Active Customers], "#,0" ) & " customers bought; " & FORMAT ( [Returning Customer Rate], "0%" )
    & " of them had bought before." """, ""),
    ("Story Customers 2", "7 Narrative", None,
     """FORMAT ( CALCULATE ( [Active Customers], dim_customer[rfm_segment] = "Champions" ), "#,0" )
        & " Champions produced "
        & FORMAT ( DIVIDE ( CALCULATE ( [Net Sales], dim_customer[rfm_segment] = "Champions" ), [Net Sales] ), "0%" )
        & " of net sales." """, ""),
    ("Story Customers 3", "7 Narrative", None,
     """VAR _topIntl =
    MAXX (
        TOPN ( 1, CALCULATETABLE ( VALUES ( dim_country[country_name] ), dim_country[market] = "International" ),
               CALCULATE ( [Net Sales] ) ),
        dim_country[country_name]
    )
RETURN
    FORMAT ( 1 - [Identified Sales Share], "0%" ) & " of sales have no customer ID. Largest market abroad: "
        & _topIntl & "." """, ""),
    ("Trend Title", "5 Labels", None,
     "\"When: \" & SWITCH ( SELECTEDVALUE ( Metric[Metric Order], 0 ), "
     + ", ".join(f'{i}, "{label.lower()}"' for i, (label, _) in enumerate(METRICS))
     + ' ) & " by month"',
     "Title for the overview trend chart. Reads the hidden order column: the parameter's display column is "
     "part of a composite key with its fields column, so SELECTEDVALUE on it fails."),
    ("Selection Label", "5 Labels", None,
     """VAR _years = CONCATENATEX ( VALUES ( dim_date[year] ), dim_date[year], ", ", dim_date[year], ASC )
VAR _from = FORMAT ( MIN ( dim_date[date] ), "mmm d, yyyy" )
VAR _to = FORMAT ( MAX ( dim_date[date] ), "mmm d, yyyy" )
RETURN _from & " to " & _to""", "Date range in the current filter context."),
    ("Drillthrough Category Label", "5 Labels", None,
     "\"Category detail: \" & SELECTEDVALUE ( dim_product[product_category], \"all categories\" )", ""),
]


TREND_KPIS = [
    # (prefix, change measure, number format, unit suffix, higher is better)
    ("Net Sales", "[Net Sales YoY %]", "0.0%", "", True),
    ("Orders", "[Orders YoY %]", "0.0%", "", True),
    ("AOV", "[Avg Order Value YoY %]", "0.0%", "", True),
    ("Customers", "[Active Customers YoY %]", "0.0%", "", True),
    ("Return Rate", "[Return Rate Change (pp)]", "0.00", " pp", False),
]
GOOD, BAD = "#2E7D4F", "#B54A3C"
for prefix, change, fmt, suffix, higher_is_better in TREND_KPIS:
    MEASURES.append((f"{prefix} vs PY Label", "5 Labels", None, f"""VAR _d = {change}
RETURN
    IF (
        ISBLANK ( _d ),
        "Pick one year to compare with the year before",
        IF ( _d >= 0, "▲ ", "▼ " ) & FORMAT ( ABS ( _d ), "{fmt}" ) & "{suffix} vs same period last year"
    )""", ""))
    up, down = (GOOD, BAD) if higher_is_better else (BAD, GOOD)
    MEASURES.append((f"{prefix} Trend Color", "6 Formatting", None, f"""VAR _d = {change}
RETURN SWITCH ( TRUE (), ISBLANK ( _d ), "{GREY}", _d >= 0, "{up}", "{down}" )""",
                     "Green when the change is good news, red when it is bad."))


def tmdl_columns(table: str) -> str:
    out = []
    for name, dtype, fmt, hidden_or_numeric in COLUMNS[table]:
        is_key = name.endswith("_key") or name == "sales_line_id"
        lines = [f"\tcolumn {name}", f"\t\tdataType: {dtype}"]
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        if is_key:
            lines.append("\t\tisHidden")
        if table == "dim_date" and name == "date":
            lines.append("\t\tisKey")
        lines.append(f"\t\tlineageTag: {tag(table, name)}")
        numeric = dtype in ("int64", "double")
        lines.append("\t\tsummarizeBy: " + ("sum" if numeric and hidden_or_numeric and not is_key and table == "fact_sales" else "none"))
        lines.append(f"\t\tsourceColumn: {name}")
        if (table, name) in SORT_BY:
            lines.append(f"\t\tsortByColumn: {SORT_BY[(table, name)]}")
        lines.append("")
        lines.append("\t\tannotation SummarizationSetBy = Automatic")
        out.append("\n".join(lines))
    return "\n\n".join(out)


def tmdl_partition(table: str) -> str:
    types = ", ".join(f'{{"{n}", {M_TYPES[d]}}}' for n, d, *_ in COLUMNS[table])
    keep = ", ".join(f'"{n}"' for n, *_ in COLUMNS[table])
    return f"""\tpartition {table} = m
		mode: import
		source =
				let
				    Source = Parquet.Document(File.Contents(GoldFolder & "\\{table}.parquet")),
				    Kept = Table.SelectColumns(Source, {{{keep}}}),
				    Typed = Table.TransformColumnTypes(Kept, {{{types}}})
				in
				    Typed"""


def write_model(gold_folder: str) -> None:
    d = SM / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (SM / "definition.pbism").write_text(json.dumps({"version": "4.2", "settings": {}}, indent=2), encoding="utf-8")
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1600\n", encoding="utf-8")
    tables = list(COLUMNS) + ["_Measures", "Time Comparison", "Metric"]
    (d / "model.tmdl").write_text(
        "model Model\n\tculture: en-GB\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tdiscourageImplicitMeasures\n"
        "\tsourceQueryCulture: en-GB\n\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
        "annotation PBI_QueryOrder = " + json.dumps(["GoldFolder"] + tables) + "\n\n"
        + "\n".join(f"ref table '{t}'" if " " in t else f"ref table {t}" for t in tables) + "\n", encoding="utf-8")
    gold = gold_folder  # M string literals have no backslash escapes
    (d / "expressions.tmdl").write_text(
        f'expression GoldFolder = "{gold}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {tag('param', 'GoldFolder')}\n\n\tannotation PBI_ResultType = Text\n", encoding="utf-8")

    for table in COLUMNS:
        header = f"table {table}\n\tlineageTag: {tag(table)}\n"
        if table == "dim_date":
            header += "\tdataCategory: Time\n"
        body = header + "\n" + tmdl_columns(table) + "\n\n" + tmdl_partition(table) + "\n\n\tannotation PBI_ResultType = Table\n"
        (d / "tables" / f"{table}.tmdl").write_text(body, encoding="utf-8")

    parts = [f"table _Measures\n\tlineageTag: {tag('_Measures')}\n"]
    for name, folder, fmt, expr, desc in MEASURES:
        lines = []
        for line in (desc.splitlines() if desc else []):
            lines.append(f"\t/// {line}")
        if "\n" in expr:
            body = "\n".join("\t\t\t" + ln for ln in expr.splitlines())
            lines.append(f"\tmeasure '{name}' =\n{body}")
        else:
            lines.append(f"\tmeasure '{name}' = {expr}")
        if fmt:
            lines.append(f"\t\tformatString: {fmt}")
        lines.append(f"\t\tdisplayFolder: {folder}")
        lines.append(f"\t\tlineageTag: {tag('measure', name)}")
        parts.append("\n".join(lines) + "\n")
    parts.append(f"""\tcolumn Placeholder
		dataType: string
		isHidden
		lineageTag: {tag("_Measures", "Placeholder")}
		summarizeBy: none
		sourceColumn: Placeholder

		annotation SummarizationSetBy = Automatic

	partition _Measures = m
		mode: import
		source = #table(type table [Placeholder = text], {{}})

	annotation PBI_ResultType = Table
""")
    (d / "tables" / "_Measures.tmdl").write_text("\n".join(parts), encoding="utf-8")

    write_time_comparison(d)
    write_metric_parameter(d)

    rels = []
    for fk, dim in [("date_key", "dim_date"), ("product_key", "dim_product"),
                    ("customer_key", "dim_customer"), ("country_key", "dim_country")]:
        rels.append(f"relationship {tag('rel', fk)}\n\tfromColumn: fact_sales.{fk}\n\ttoColumn: {dim}.{fk}\n")
    (d / "relationships.tmdl").write_text("\n".join(rels), encoding="utf-8")


def indent(expr: str, tabs: int) -> str:
    return "\n".join("\t" * tabs + ln for ln in expr.splitlines())


def write_time_comparison(d: Path) -> None:
    items = []
    for name, ordinal, expr, fmt in TIME_ITEMS:
        block = f"\t\tcalculationItem '{name}' =\n{indent(expr, 4)}\n\t\t\tordinal: {ordinal}\n"
        if fmt:
            block += f"\t\t\tformatStringDefinition = {fmt}\n"
        items.append(block)
    body = (f"table 'Time Comparison'\n\tlineageTag: {tag('Time Comparison')}\n\n"
            "\tcalculationGroup\n\t\tprecedence: 10\n\n" + "\n".join(items) + "\n"
            f"\tcolumn Comparison\n\t\tdataType: string\n\t\tlineageTag: {tag('Time Comparison', 'Comparison')}\n"
            "\t\tsummarizeBy: none\n\t\tsourceColumn: Name\n\t\tsortByColumn: Ordinal\n\n"
            "\t\tannotation SummarizationSetBy = Automatic\n\n"
            f"\tcolumn Ordinal\n\t\tdataType: int64\n\t\tisHidden\n\t\tlineageTag: {tag('Time Comparison', 'Ordinal')}\n"
            "\t\tsummarizeBy: sum\n\t\tsourceColumn: Ordinal\n\n\t\tannotation SummarizationSetBy = Automatic\n")
    (d / "tables" / "Time Comparison.tmdl").write_text(body, encoding="utf-8")


def write_metric_parameter(d: Path) -> None:
    rows = ",\n".join(f"(\"{label}\", NAMEOF ( '_Measures'[{m}] ), {i})" for i, (label, m) in enumerate(METRICS))
    body = (f"table Metric\n\tlineageTag: {tag('Metric')}\n\n"
            f"\tcolumn Metric\n\t\tdataType: string\n\t\tlineageTag: {tag('Metric', 'Metric')}\n"
            "\t\tsummarizeBy: none\n\t\tsourceColumn: [Value1]\n\t\tsortByColumn: 'Metric Order'\n\n"
            "\t\trelatedColumnDetails\n\t\t\tgroupByColumn: 'Metric Fields'\n\n"
            "\t\tannotation SummarizationSetBy = Automatic\n\n"
            f"\tcolumn 'Metric Fields'\n\t\tdataType: string\n\t\tisHidden\n\t\tlineageTag: {tag('Metric', 'Fields')}\n"
            "\t\tsummarizeBy: none\n\t\tsourceColumn: [Value2]\n\t\tsortByColumn: 'Metric Order'\n\n"
            "\t\textendedProperty ParameterMetadata =\n\t\t\t\t{\n\t\t\t\t  \"version\": 3,\n\t\t\t\t  \"kind\": 2\n\t\t\t\t}\n\n"
            "\t\tannotation SummarizationSetBy = Automatic\n\n"
            f"\tcolumn 'Metric Order'\n\t\tdataType: int64\n\t\tisHidden\n\t\tlineageTag: {tag('Metric', 'Order')}\n"
            "\t\tsummarizeBy: sum\n\t\tsourceColumn: [Value3]\n\n\t\tannotation SummarizationSetBy = Automatic\n\n"
            "\tpartition Metric = calculated\n\t\tmode: import\n\t\tsource =\n\t\t\t\t{\n"
            + indent(rows, 5) + "\n\t\t\t\t}\n\n"
            "\tannotation PBI_Id = " + tag("Metric", "param").replace("-", "") + "\n")
    (d / "tables" / "Metric.tmdl").write_text(body, encoding="utf-8")


# -------------------------------------------------------------------------- report

def lit(value) -> dict:
    if isinstance(value, bool):
        v = "true" if value else "false"
    elif isinstance(value, (int, float)):
        v = f"{value}D"
    else:
        v = "'" + str(value).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": v}}}


def color(hex_code: str) -> dict:
    return {"solid": {"color": lit(hex_code)}}


def measure(name: str) -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": name}}


def column(table: str, name: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def proj(field: dict, display: str | None = None) -> dict:
    inner = next(iter(field.values()))
    entity, prop = inner["Expression"]["SourceRef"]["Entity"], inner["Property"]
    p = {"field": field, "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


MUTED = "#B9CDD1"
NO = {"properties": {"show": lit(False)}}


def measure_color(name: str) -> dict:
    return {"solid": {"color": {"expr": measure(name)}}}


ALL_POINTS = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}


def top_n_filter(table: str, col: str, by_measure: str, n: int) -> dict:
    """Visual-level Top N filter: keep the n values of table[col] with the highest by_measure."""
    target = {"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": col}}
    return {
        "name": f"top{n}_{col}", "field": column(table, col), "type": "TopN",
        "filter": {
            "Version": 2,
            "From": [
                {"Name": "subquery", "Type": 2, "Expression": {"Subquery": {"Query": {
                    "Version": 2,
                    "From": [{"Name": "d", "Entity": table, "Type": 0}, {"Name": "m", "Entity": "_Measures", "Type": 0}],
                    "Select": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": col}, "Name": "field"}],
                    "OrderBy": [{"Direction": 2, "Expression": {"Measure": {"Expression": {"SourceRef": {"Source": "m"}},
                                                                            "Property": by_measure}}}],
                    "Top": n}}}},
                {"Name": "d", "Entity": table, "Type": 0},
            ],
            "Where": [{"Condition": {"In": {"Expressions": [target], "Table": {"SourceRef": {"Source": "subquery"}}}}}],
        },
    }


class Page:
    def __init__(self, name: str, display: str, width: int = 1280, height: int = 720, **extra):
        self.name, self.display, self.width, self.height, self.extra = name, display, width, height, extra
        self.visuals: list[dict] = []

    def add(self, vtype: str, x, y, w, h, roles: dict | None = None, title: str | None = None,
            subtitle: str | None = None, objects: dict | None = None, tooltip_page: str | None = None,
            sort: tuple | None = None, container: dict | None = None) -> dict:
        idx = len(self.visuals)
        visual: dict = {"visualType": vtype}
        if roles:
            visual["query"] = {"queryState": {
                role: {"projections": [proj(f) if isinstance(f, dict) else proj(*f) for f in fields]}
                for role, fields in roles.items()}}
            if sort:
                visual["query"]["sortDefinition"] = {
                    "sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        vco = dict(container or {})
        if title:
            vco["title"] = [{"properties": {"show": lit(True), "text": lit(title), "fontSize": lit(11),
                                            "fontColor": color(INK), "bold": lit(True)}}]
        if subtitle:
            vco["subTitle"] = [{"properties": {"show": lit(True), "text": lit(subtitle), "fontSize": lit(9),
                                               "fontColor": color(GREY)}}]
        if tooltip_page:
            vco["visualTooltip"] = [{"properties": {"show": lit(True), "type": lit("ReportPage"),
                                                    "section": lit(tooltip_page),
                                                    "showChartSpecificTooltips": lit(False)}}]
        if vco:
            visual["visualContainerObjects"] = vco
        if vtype not in ("textbox", "pageNavigator"):
            visual["drillFilterOtherVisuals"] = True
        container_json = {
            "$schema": f"{SCHEMA}/visualContainer/2.13.0/schema.json",
            "name": f"{self.name}_{idx:02d}",
            "position": {"x": x, "y": y, "z": idx * 100, "height": h, "width": w, "tabOrder": idx * 100},
            "visual": visual,
        }
        self.visuals.append(container_json)
        return container_json

    # ---- building blocks
    def text(self, x, y, w, h, runs: list[tuple[str, dict]], panel: bool = False):
        paragraphs = [{"textRuns": [{"value": t, "textStyle": s}]} for t, s in runs]
        container = {"padding": [{"properties": {"top": lit(0), "bottom": lit(0), "left": lit(0), "right": lit(0)}}]}
        if not panel:
            container.update(background=[NO], border=[NO])
        return self.add("textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": paragraphs}}]},
                        container=container)

    def panel(self, x, y, w, h):
        """Empty white rounded tile used to group a KPI value with its comparison line."""
        return self.text(x, y, w, h, [], panel=True)

    def card(self, x, y, w, h, m: str, label: str, size: int = 22, tooltip_page: str | None = None,
             transparent: bool = False):
        container = {"title": [NO], "padding": [{"properties": {"top": lit(4), "bottom": lit(0)}}]}
        if transparent:
            container.update(background=[NO], border=[NO])
        v = self.add("card", x, y, w, h, roles={"Values": [(measure(m), label)]}, tooltip_page=tooltip_page,
                     objects={"labels": [{"properties": {"fontSize": lit(size), "color": color(INK),
                                                         "labelDisplayUnits": lit(0)}}],
                              "categoryLabels": [{"properties": {"show": lit(True), "fontSize": lit(9),
                                                                 "color": color(GREY)}}]},
                     container=container)
        return v

    def trend_line(self, x, y, w, h, label_measure: str, color_measure: str):
        return self.add("card", x, y, w, h, roles={"Values": [measure(label_measure)]}, objects={
            "labels": [{"properties": {"fontSize": lit(9), "color": measure_color(color_measure)}}],
            "categoryLabels": [NO],
        }, container={"title": [NO], "background": [NO], "border": [NO],
                      "padding": [{"properties": {"top": lit(0), "bottom": lit(0)}}]})

    def kpi_tile(self, x, y, w, m, label, tooltip_page, trend=None):
        h = 104 if trend else 84
        self.panel(x, y, w, h)
        self.card(x + 2, y + 4, w - 4, 70, m, label, tooltip_page=tooltip_page, transparent=True)
        if trend:
            self.trend_line(x + 2, y + 74, w - 4, 26, *trend)

    def slicer(self, x, y, w, h, table: str, col: str, title: str, default=None):
        objects = {
            "data": [{"properties": {"mode": lit("Dropdown")}}],
            "header": [{"properties": {"show": lit(True), "text": lit(title), "fontColor": color(GREY),
                                       "fontSize": lit(9)}}],
            "items": [{"properties": {"fontSize": lit(10)}}],
        }
        if default is not None:
            value = f"{default}L" if isinstance(default, int) else f"'{default}'"
            objects["general"] = [{"properties": {"filter": {"filter": {
                "Version": 2, "From": [{"Name": "s", "Entity": table, "Type": 0}],
                "Where": [{"Condition": {"In": {
                    "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": col}}],
                    "Values": [[{"Literal": {"Value": value}}]]}}}]}}}}]
        self.add("slicer", x, y, w, h, roles={"Values": [column(table, col)]}, objects=objects,
                 container={"title": [NO], "padding": [{"properties": {
                     "top": lit(6), "bottom": lit(6), "left": lit(10), "right": lit(10)}}]})

    def ranked_bars(self, x, y, w, h, title, subtitle, category, value, value_label,
                    color_measure="Leader Highlight Color", units=1000, precision=0, tooltip_page=None):
        """Horizontal bars sorted descending, leader highlighted, values labelled instead of an axis."""
        return self.add("clusteredBarChart", x, y, w, h, title=title, subtitle=subtitle,
                        roles={"Category": [category], "Y": [(measure(value), value_label)]},
                        sort=(measure(value), "Descending"), tooltip_page=tooltip_page or TT_SALES,
                        objects={
                            "dataPoint": [{"properties": {"fill": measure_color(color_measure)}, "selector": ALL_POINTS}],
                            "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(units),
                                                       "labelPrecision": lit(precision), "fontSize": lit(9),
                                                       "color": color(INK)}}],
                            "valueAxis": [NO],
                            "categoryAxis": [{"properties": {"showAxisTitle": lit(False), "fontSize": lit(9),
                                                             "maxMarginFactor": lit(45)}}],
                        })

    def table(self, x, y, w, h, title, subtitle, columns: list[tuple[dict, str, int]], sort=None,
              tooltip_page=None, colored: dict | None = None, top_n: tuple | None = None):
        """Table whose column widths are set to add up to the visual width."""
        inner = w - 44
        total = sum(weight for *_, weight in columns)
        widths = [int(inner * weight / total) for *_, weight in columns]
        widths[0] += inner - sum(widths)
        roles = {"Values": [(f, label) for f, label, _ in columns]}
        objects = {
            "columnWidth": [
                {"properties": {"value": lit(float(wd))}, "selector": {"metadata": proj(f)["queryRef"]}}
                for (f, _, _), wd in zip(columns, widths)],
            "columnHeaders": [{"properties": {"fontSize": lit(9), "fontColor": color(GREY), "bold": lit(True),
                                              "wordWrap": lit(False)}}],
            "values": [{"properties": {"fontSize": lit(9)}}] + [
                {"properties": {"fontColor": measure_color(color_m)}, "selector": {**ALL_POINTS, "metadata": proj(measure(m))["queryRef"]}}
                for m, color_m in (colored or {}).items()],
            "total": [{"properties": {"fontSize": lit(9), "bold": lit(True)}}],
            "grid": [{"properties": {"rowPadding": lit(2), "gridHorizontal": lit(True),
                                     "gridHorizontalColor": color("#EEF0F3")}}],
        }
        v = self.add("tableEx", x, y, w, h, title=title, subtitle=subtitle, roles=roles, objects=objects,
                     sort=sort, tooltip_page=tooltip_page)
        if top_n:
            v["filterConfig"] = {"filters": [top_n_filter(*top_n)]}
        return v

    def files(self) -> dict[str, dict]:
        page = {"$schema": f"{SCHEMA}/page/2.1.0/schema.json", "name": self.name,
                "displayName": self.display, "displayOption": "FitToPage",
                "height": self.height, "width": self.width, **self.extra}
        out = {f"pages/{self.name}/page.json": page}
        for v in self.visuals:
            out[f"pages/{self.name}/visuals/{v['name']}/visual.json"] = v
        return out


def header(page: Page, title: str, subtitle: str) -> None:
    page.text(24, 10, 640, 52, [(title, {"fontSize": "16pt", "fontWeight": "bold", "color": INK}),
                                (subtitle, {"fontSize": "9pt", "color": GREY})])
    page.add("pageNavigator", 700, 18, 556, 36,
             objects={"pages": [{"properties": {"showHiddenPages": lit(False), "showTooltipPages": lit(False)}}]})


def slicers(page: Page, story: str) -> None:
    page.slicer(24, 70, 136, 64, "dim_date", "year", "Year", default=2011)
    page.slicer(168, 70, 150, 64, "dim_country", "market", "Market")
    page.slicer(326, 70, 170, 64, "dim_country", "region", "Region")
    page.slicer(504, 70, 210, 64, "dim_product", "product_category", "Product category")
    tile = page.panel(722, 70, 534, 64)
    tile["visual"]["visualContainerObjects"].update(
        background=[{"properties": {"show": lit(True), "color": color("#E6F1F2")}}],
        border=[{"properties": {"show": lit(True), "color": color("#9FC9CF")}}])
    for i in range(3):
        page.add("card", 726, 73 + i * 19, 526, 19, roles={"Values": [measure(f"{story} {i + 1}")]}, objects={
            "labels": [{"properties": {"fontSize": lit(9), "color": color(INK if i else TEAL), "bold": lit(i == 0)}}],
            "categoryLabels": [NO]},
            container={"title": [NO], "background": [NO], "border": [NO],
                       "padding": [{"properties": {"top": lit(0), "bottom": lit(0), "left": lit(0), "right": lit(0)}}]})


TT_SALES, TT_CUST, DT_CATEGORY = "tt_sales", "tt_customers", "category_detail"
CATEGORY = (column("dim_product", "product_category"), "Category")
MONTH = column("dim_date", "month_start")


def build_pages() -> list[Page]:
    pages = []
    kpi_y, body_y = 142, 254

    # 1 Executive overview
    p = Page("overview", "Executive Overview")
    header(p, "Online Retail Performance",
           "How did the business do, and where did sales come from? UK online gift-ware wholesaler. Values in GBP.")
    slicers(p, "Story Overview")
    kpis = [("Net Sales", "Net sales", "Net Sales"), ("Orders", "Orders", "Orders"),
            ("Avg Order Value", "Average order value", "AOV"),
            ("Active Customers", "Active customers", "Customers"),
            ("Return Rate", "Return rate", "Return Rate")]
    for i, (m, label, prefix) in enumerate(kpis):
        p.kpi_tile(24 + i * 248, kpi_y, 240, m, label, TT_CUST if prefix == "Customers" else TT_SALES,
                   trend=(f"{prefix} vs PY Label", f"{prefix} Trend Color"))
    trend = p.add("lineChart", 24, body_y + 40, 760, 170,
                  subtitle="Grey line is the same month a year earlier. December 2011 only runs to the 9th.",
                  roles={"Category": [MONTH], "Series": [(column("Time Comparison", "Comparison"), "Period")]},
                  tooltip_page=TT_SALES,
                  objects={"lineStyles": [{"properties": {"strokeWidth": lit(3)}}],
                           "legend": [{"properties": {"show": lit(False)}}],
                           "categoryAxis": [{"properties": {"showAxisTitle": lit(False)}}],
                           "valueAxis": [{"properties": {"showAxisTitle": lit(False), "gridlineShow": lit(False)}}]})
    # Field parameter on the value axis: the Metric slicer decides which measure is plotted, and the
    # Time Comparison calculation group splits it into this year and the same dates a year earlier.
    trend["visual"]["query"]["queryState"]["Y"] = {
        "projections": [proj(measure("Net Sales"), "Net sales")],
        "fieldParameters": [{"parameterExpr": column("Metric", "Metric"), "index": 0, "length": 1}]}
    trend["visual"]["visualContainerObjects"]["title"] = [{"properties": {
        "show": lit(True), "text": {"expr": measure("Trend Title")}, "fontSize": lit(11),
        "fontColor": color(INK), "bold": lit(True)}}]
    trend["filterConfig"] = {"filters": [{
        "name": "current_and_prior", "field": column("Time Comparison", "Comparison"), "type": "Categorical",
        "filter": {"Version": 2, "From": [{"Name": "t", "Entity": "Time Comparison", "Type": 0}],
                   "Where": [{"Condition": {"In": {
                       "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": "Comparison"}}],
                       "Values": [[{"Literal": {"Value": "'Current'"}}], [{"Literal": {"Value": "'Prior year'"}}]]}}}]}}]}
    metric = p.add("slicer", 24, body_y, 760, 34, roles={"Values": [(column("Metric", "Metric"), "Metric")]}, objects={
        "data": [{"properties": {"mode": lit("Basic")}}],
        "header": [NO],
        "selection": [{"properties": {"singleSelect": lit(True), "strictSingleSelect": lit(True)}}],
        "items": [{"properties": {"fontSize": lit(10), "fontColor": color(INK)}}],
        "general": [{"properties": {"orientation": lit(1), "filter": {"filter": {
            "Version": 2, "From": [{"Name": "m", "Entity": "Metric", "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "m"}}, "Property": "Metric"}}],
                "Values": [[{"Literal": {"Value": "'Net sales'"}}]]}}}]}}}}],
    }, container={"title": [NO],
                  "padding": [{"properties": {"top": lit(4), "bottom": lit(4), "left": lit(10), "right": lit(10)}}]})
    p.ranked_bars(792, body_y, 464, 446, "What: net sales by product category",
                  "Leader highlighted. Right-click a bar to open the category's products.",
                  CATEGORY, "Net Sales", "Net sales")
    p.ranked_bars(24, 472, 372, 228, "Where: net sales by region", None,
                  (column("dim_country", "region"), "Region"), "Net Sales", "Net sales")
    intl = p.ranked_bars(404, 472, 380, 228, "Where abroad: top 8 countries", None,
                         (column("dim_country", "country_name"), "Country"), "Intl Net Sales Top 8", "Net sales")
    intl["filterConfig"] = {"filters": [{
        "name": "intl_only", "field": column("dim_country", "market"), "type": "Categorical",
        "filter": {"Version": 2, "From": [{"Name": "c", "Entity": "dim_country", "Type": 0}],
                   "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "c"}}, "Property": "market"}}],
                                                   "Values": [[{"Literal": {"Value": "'International'"}}]]}}}]}}]}
    pages.append(p)

    # 2 Sales performance
    p = Page("performance", "Sales Performance")
    header(p, "Sales Performance", "Is growth coming from more orders or from bigger orders?")
    slicers(p, "Story Performance")
    p.add("lineClusteredColumnComboChart", 24, kpi_y, 760, 236, title="Volume vs basket size: orders and average order value by month",
          subtitle="Columns show orders (left axis); the line shows average order value (right axis).",
          roles={"Category": [MONTH], "Y": [(measure("Orders"), "Orders")],
                 "Y2": [(measure("Avg Order Value"), "Average order value")]},
          tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color("#9FC9CF")}, "selector": {"metadata": "_Measures.Orders"}},
                                 {"properties": {"fill": color(INK)}, "selector": {"metadata": "_Measures.Avg Order Value"}}],
                   "lineStyles": [{"properties": {"strokeWidth": lit(3)}}],
                   "legend": [{"properties": {"show": lit(False)}}],
                   "valueAxis": [{"properties": {"gridlineShow": lit(False), "showAxisTitle": lit(False)}}]})
    p.table(792, kpi_y, 464, 384, "Which categories grew, and which have a returns problem?",
            "Amber marks the highest return rate.", [
        (CATEGORY[0], "Category", 38), (measure("Net Sales"), "Net sales", 21),
        (measure("Net Sales YoY %"), "vs last year", 21), (measure("Return Rate"), "Return rate", 20)], sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
        colored={"Net Sales YoY %": "Net Sales Trend Color", "Return Rate": "Return Rate Text Color"})
    p.ranked_bars(792, 534, 464, 166, "Where do the returns come from? Value returned", None,
                  CATEGORY, "Returns Top 5", "Returned", color_measure="Returns Highlight Color")
    p.table(24, 386, 760, 314, "Which products carry the business? Top 10 by net sales", None, [
        ((column("dim_product", "product_description")), "Product", 37), (CATEGORY[0], "Category", 22),
        (measure("Net Sales"), "Net sales", 12), (measure("Orders"), "Orders", 9),
        (measure("Units Sold"), "Units", 8), (measure("Return Rate"), "Return rate", 12)],
        sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
        top_n=("dim_product", "product_description", "Net Sales", 10))
    pages.append(p)

    # 3 Customers & markets
    p = Page("customers", "Customers & Markets")
    header(p, "Customers & Markets", "Who is buying, are they coming back, and where are they?")
    slicers(p, "Story Customers")
    ckpis = [("Active Customers", "Active customers"), ("New Customers", "New customers"),
             ("Returning Customer Rate", "Returning customer rate"), ("Sales per Customer", "Sales per customer"),
             ("Identified Sales Share", "Sales from known customers")]
    for i, (m, label) in enumerate(ckpis):
        p.kpi_tile(24 + i * 248, kpi_y, 240, m, label, TT_CUST)
    cust_y = kpi_y + 84 + 8
    p.add("clusteredColumnChart", 24, cust_y, 616, 230, title="Are they coming back? New and returning customers by month",
          subtitle="Teal: first purchase that month. Navy: bought before.",
          roles={"Category": [MONTH],
                 "Y": [(measure("New Customers"), "New"), (measure("Returning Customers"), "Returning")]},
          tooltip_page=TT_CUST,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}, "selector": {"metadata": "_Measures.New Customers"}},
                                 {"properties": {"fill": color(INK)}, "selector": {"metadata": "_Measures.Returning Customers"}}],
                   "legend": [{"properties": {"show": lit(False)}}],
                   "valueAxis": [{"properties": {"gridlineShow": lit(False), "showAxisTitle": lit(False)}}]})
    p.ranked_bars(648, cust_y, 608, 230, "Which customers matter most? Net sales by segment",
                  "RFM segments as of Dec 9, 2011; guests are orders without a customer ID",
                  (column("dim_customer", "rfm_segment"), "Segment"), "Net Sales", "Net sales", tooltip_page=TT_CUST)
    widths = [("Region / country", 26), ("Net sales", 13), ("vs last year", 12), ("Orders", 10),
              ("Avg order value", 13), ("Customers", 11), ("Return rate", 11)]
    inner = 1232 - 60
    total = sum(wt for _, wt in widths)
    mv = [(measure("Net Sales"), "Net sales"), (measure("Net Sales YoY %"), "vs last year"),
          (measure("Orders"), "Orders"), (measure("Avg Order Value"), "Avg order value"),
          (measure("Active Customers"), "Customers"), (measure("Return Rate"), "Return rate")]
    p.add("pivotTable", 24, 470, 1232, 230, title="Where are they? Expand a region for countries, a country for its customers",
          roles={"Rows": [(column("dim_country", "region"), "Region / country / customer"),
                          (column("dim_country", "country_name"), "Country"),
                          (column("dim_customer", "customer_label"), "Customer")],
                 "Values": mv},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
          objects={"columnWidth": [{"properties": {"value": lit(float(int(inner * wt / total)))},
                                    "selector": {"metadata": proj(f)["queryRef"]}}
                                   for (f, _), (_, wt) in zip([(column("dim_country", "region"), "")] + mv, widths)],
                   "columnHeaders": [{"properties": {"fontSize": lit(9), "fontColor": color(GREY), "bold": lit(True)}}],
                   "values": [{"properties": {"fontSize": lit(9)}},
                              {"properties": {"fontColor": measure_color("Net Sales Trend Color")},
                               "selector": {**ALL_POINTS, "metadata": "_Measures.Net Sales YoY %"}}],
                   "rowHeaders": [{"properties": {"fontSize": lit(9)}}],
                   "grid": [{"properties": {"rowPadding": lit(2)}}]})
    pages.append(p)

    # 4 Drill-through: category detail
    cat_field = column("dim_product", "product_category")
    p = Page(DT_CATEGORY, "Category Detail", visibility="HiddenInViewMode",
             pageBinding={"name": "dt_category_binding", "type": "Drillthrough", "referenceScope": "Default",
                          "parameters": [{"name": "dt_category_param", "boundFilter": "dt_category_filter",
                                          "fieldExpr": cat_field}]},
             filterConfig={"filters": [{"name": "dt_category_filter", "field": cat_field,
                                        "type": "Categorical", "howCreated": "Drillthrough"}]})
    p.add("card", 24, 10, 640, 52, roles={"Values": [measure("Drillthrough Category Label")]}, objects={
        "labels": [{"properties": {"fontSize": lit(16), "color": color(INK), "bold": lit(True)}}],
        "categoryLabels": [NO]},
        container={"title": [NO], "background": [NO], "border": [NO]})
    p.add("pageNavigator", 700, 18, 556, 36,
          objects={"pages": [{"properties": {"showHiddenPages": lit(False), "showTooltipPages": lit(False)}}]})
    for i, (m, label) in enumerate([("Net Sales", "Net sales"), ("Orders", "Orders"), ("Units Sold", "Units sold"),
                                    ("Return Rate", "Return rate"), ("Category Rank", "Rank among categories")]):
        p.kpi_tile(24 + i * 248, 70, 240, m, label, TT_SALES)
    p.add("lineChart", 24, 162, 1232, 190, title="Net sales by month",
          roles={"Category": [MONTH], "Y": [(measure("Net Sales"), "Net sales")]}, tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}}],
                   "lineStyles": [{"properties": {"strokeWidth": lit(3)}}],
                   "valueAxis": [{"properties": {"gridlineShow": lit(False), "showAxisTitle": lit(False)}}]})
    p.table(24, 360, 1232, 340, "Products in this category", "Sorted by net sales", [
        (column("dim_product", "stock_code"), "Stock code", 8), (column("dim_product", "product_description"), "Product", 30),
        (measure("Net Sales"), "Net sales", 10), (measure("Gross Sales"), "Gross sales", 10),
        (measure("Returns"), "Returns", 9), (measure("Return Rate"), "Return rate", 8),
        (measure("Orders"), "Orders", 8), (measure("Units Sold"), "Units", 8), (measure("Avg Order Value"), "Avg order value", 9)],
        sort=(measure("Net Sales"), "Descending"))
    pages.append(p)

    # Tooltip pages
    def tooltip(name, display, heading, rows):
        t = Page(name, display, width=340, height=290, displayOption="ActualSize",
                 pageBinding={"name": f"tt_binding_{name}", "type": "Tooltip", "referenceScope": "Default"},
                 type="Tooltip", visibility="HiddenInViewMode")
        t.text(12, 8, 316, 24, [(heading, {"fontSize": "10pt", "fontWeight": "bold", "color": TEAL})])
        t.add("multiRowCard", 8, 34, 324, 248, roles={"Values": [(measure(m), label) for m, label in rows]},
              objects={"dataLabels": [{"properties": {"fontSize": lit(12), "color": color(INK)}}],
                       "categoryLabels": [{"properties": {"fontSize": lit(9), "color": color(GREY)}}],
                       "card": [{"properties": {"barShow": lit(False), "outlineStyle": lit(0)}}]},
              container={"title": [NO], "border": [NO]})
        return t

    pages.append(tooltip(TT_SALES, "Tooltip Sales", "Sales in this selection", [
        ("Net Sales", "Net sales"), ("Net Sales % of Selection", "Share of sales in view"),
        ("Gross Sales", "Gross sales"), ("Returns", "Returns"), ("Return Rate", "Return rate"),
        ("Orders", "Orders"), ("Avg Order Value", "Average order value"),
        ("Net Sales PY", "Net sales, same period last year"), ("Net Sales YoY %", "Change vs last year"),
        ("Return Rate Change (pp)", "Return rate change vs last year")]))
    pages.append(tooltip(TT_CUST, "Tooltip Customers", "Customers in this selection", [
        ("Active Customers", "Active customers"), ("New Customers", "New customers"),
        ("Returning Customers", "Returning customers"), ("Returning Customer Rate", "Returning customer rate"),
        ("Sales per Customer", "Sales per customer"), ("Orders per Customer", "Orders per customer"),
        ("Active Customers PY", "Active customers, same period last year"),
        ("Active Customers YoY %", "Change vs last year"), ("Net Sales", "Net sales")]))
    return pages


THEME = {
    "name": "RetailAnalytics",
    "dataColors": [TEAL, "#B8BFCC", AMBER, INK, "#7A9E7E", "#9FC9CF", "#B8BFCC", "#8C5E58", "#4B6584"],
    "foreground": INK, "background": "#FFFFFF", "tableAccent": TEAL,
    "textClasses": {
        "label": {"fontFace": "Segoe UI", "fontSize": 9, "color": GREY},
        "callout": {"fontFace": "Segoe UI Semibold", "fontSize": 24, "color": INK},
        "title": {"fontFace": "Segoe UI Semibold", "fontSize": 11, "color": INK},
        "header": {"fontFace": "Segoe UI Semibold", "fontSize": 12, "color": INK},
    },
    "visualStyles": {
        "*": {"*": {
            "background": [{"show": True, "color": {"solid": {"color": "#FFFFFF"}}, "transparency": 0}],
            "border": [{"show": True, "color": {"solid": {"color": "#E3E6EB"}}, "radius": 6}],
            "padding": [{"top": 8, "bottom": 8, "left": 10, "right": 10}],
            "title": [{"fontColor": {"solid": {"color": INK}}, "fontSize": 11}],
        }},
        "page": {"*": {"background": [{"color": {"solid": {"color": LIGHT}}, "transparency": 0}]}},
        "pageNavigator": {"*": {"fill": [{"show": True, "fillColor": {"solid": {"color": "#FFFFFF"}}}]}},
    },
}


def write_report() -> None:
    d = RPT / "definition"
    d.mkdir(parents=True, exist_ok=True)
    (RPT / "definition.pbir").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}, indent=2), encoding="utf-8")
    theme_dir = RPT / "StaticResources" / "RegisteredResources"
    theme_dir.mkdir(parents=True, exist_ok=True)
    (theme_dir / "RetailAnalyticsTheme.json").write_text(json.dumps(THEME, indent=2), encoding="utf-8")

    files = {
        "version.json": {"$schema": f"{SCHEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"},
        "report.json": {
            "$schema": f"{SCHEMA}/report/3.3.0/schema.json",
            "themeCollection": {"customTheme": {"name": "RetailAnalyticsTheme.json", "reportVersionAtImport": {
                "visual": "2.4.0", "report": "3.0.0", "page": "2.1.0"}, "type": "RegisteredResources"}},
            "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                {"name": "RetailAnalyticsTheme.json", "path": "RetailAnalyticsTheme.json", "type": "CustomTheme"}]}],
            "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                         "allowChangeFilterTypes": True},
        },
    }
    pages = build_pages()
    files["pages/pages.json"] = {"$schema": f"{SCHEMA}/pagesMetadata/1.1.0/schema.json",
                                 "pageOrder": [p.name for p in pages], "activePageName": pages[0].name}
    for p in pages:
        files.update(p.files())
    for rel, content in files.items():
        path = d / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")


def write_measure_reference() -> None:
    """powerbi/dax_measures.md, generated from MEASURES and TIME_ITEMS so it always matches the model."""
    out = ["# DAX reference", "",
           "Generated by `powerbi/build_pbip.py` from the same definitions that build the model. Do not edit by hand.", "",
           "## Time Comparison calculation group", "",
           "Applies to any measure. `Net Sales PY` and the other prior-year measures are "
           "`CALCULATE ( [X], 'Time Comparison'[Comparison] = \"Prior year\" )`.", ""]
    for name, _, expr, fmt in TIME_ITEMS:
        out += [f"### {name}", "", "```dax", expr, "```", ""] + ([f"Format: `{fmt}`", ""] if fmt else [])
    out += ["## Measures", ""]
    folder = None
    for name, fld, fmt, expr, desc in MEASURES:
        if fld != folder:
            folder = fld
            out += [f"### {fld.split(' ', 1)[1]}", ""]
        out += [f"#### {name}", ""]
        if desc:
            out += [desc, ""]
        out += ["```dax", f"{name} =", expr, "```", ""]
        if fmt:
            out += [f"Format: `{fmt}`", ""]
    (HERE / "dax_measures.md").write_text(chr(10).join(out), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    # The committed default is a neutral clone location; pass --gold-folder to point at your own copy.
    ap.add_argument("--gold-folder", default=r"C:\online-retail-analytics\data\gold")
    args = ap.parse_args()
    for folder in (SM / "definition", RPT / "definition"):
        if folder.exists():
            shutil.rmtree(folder)
    write_model(args.gold_folder)
    write_report()
    write_measure_reference()
    (HERE / f"{NAME}.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
