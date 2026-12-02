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
        ("date_key", "int64", None, True), ("date", "dateTime", "dd mmm yyyy", False),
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
        ("first_order_date", "dateTime", "dd mmm yyyy", False), ("cohort_month", "dateTime", "mmm yyyy", False),
        ("last_order_date", "dateTime", "dd mmm yyyy", False), ("lifetime_orders", "int64", "#,0", True),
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

def prior_year(expr: str) -> str:
    """Same calendar dates one year earlier.

    SAMEPERIODLASTYEAR is not used: dim_date ends on 9 Dec 2011, so DAX treats
    1-9 Dec 2011 as a complete month and compares it with all of Dec 2010.
    """
    return f"""IF (
    [Prior Year Available] = 1,
    VAR _from = EDATE ( MIN ( dim_date[date] ), -12 )
    VAR _to = EDATE ( MAX ( dim_date[date] ), -12 )
    RETURN CALCULATE ( {expr}, DATESBETWEEN ( dim_date[date], _from, _to ) )
)"""


# (name, folder, format, expression, description)
MEASURES = [
    ("Gross Sales", "1 Sales", GBP0, "SUM ( fact_sales[gross_sales_amount] )",
     "Merchandise value on sale invoices. Excludes postage, fees, adjustments and gift vouchers."),
    ("Returns", "1 Sales", GBP0, "SUM ( fact_sales[returns_amount] )",
     "Merchandise value on cancellation invoices (prefix C), shown as a positive amount."),
    ("Net Sales", "1 Sales", GBP0, "[Gross Sales] - [Returns]", "Gross Sales minus Returns."),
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
     "IF ( HASONEVALUE ( dim_country[country_name] ), RANKX ( ALLSELECTED ( dim_country[country_name] ), [Net Sales] ) )",
     "Rank of the country by Net Sales among the countries in the current selection."),
    ("Category Rank", "4 Ranking", "0",
     "IF ( HASONEVALUE ( dim_product[product_category] ), RANKX ( ALLSELECTED ( dim_product[product_category] ), [Net Sales] ) )",
     "Rank of the category by Net Sales among the categories in the current selection."),
    ("Net Sales vs PY Label", "5 Labels", None,
     """VAR _d = [Net Sales YoY %]
RETURN IF ( ISBLANK ( _d ), "Select one year to compare with the prior year", FORMAT ( _d, "+0.0%;-0.0%" ) & " vs same period last year" )""", ""),
    ("Orders vs PY Label", "5 Labels", None,
     """VAR _d = [Orders YoY %]
RETURN IF ( ISBLANK ( _d ), "Select one year to compare with the prior year", FORMAT ( _d, "+0.0%;-0.0%" ) & " vs same period last year" )""", ""),
    ("AOV vs PY Label", "5 Labels", None,
     """VAR _d = [Avg Order Value YoY %]
RETURN IF ( ISBLANK ( _d ), "Select one year to compare with the prior year", FORMAT ( _d, "+0.0%;-0.0%" ) & " vs same period last year" )""", ""),
    ("Customers vs PY Label", "5 Labels", None,
     """VAR _d = [Active Customers YoY %]
RETURN IF ( ISBLANK ( _d ), "Select one year to compare with the prior year", FORMAT ( _d, "+0.0%;-0.0%" ) & " vs same period last year" )""", ""),
    ("Return Rate vs PY Label", "5 Labels", None,
     """VAR _d = [Return Rate Change (pp)]
RETURN IF ( ISBLANK ( _d ), "Select one year to compare with the prior year", FORMAT ( _d, "+0.00;-0.00" ) & " pp vs same period last year" )""", ""),
    ("Selection Label", "5 Labels", None,
     """VAR _years = CONCATENATEX ( VALUES ( dim_date[year] ), dim_date[year], ", ", dim_date[year], ASC )
VAR _from = FORMAT ( MIN ( dim_date[date] ), "d mmm yyyy" )
VAR _to = FORMAT ( MAX ( dim_date[date] ), "d mmm yyyy" )
RETURN _from & " – " & _to""", "Date range in the current filter context."),
    ("Drillthrough Category Label", "5 Labels", None,
     "\"Category detail: \" & SELECTEDVALUE ( dim_product[product_category], \"all categories\" )", ""),
]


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
    tables = list(COLUMNS) + ["_Measures"]
    (d / "model.tmdl").write_text(
        "model Model\n\tculture: en-GB\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
        "\tsourceQueryCulture: en-GB\n\tdataAccessOptions\n\t\tlegacyRedirects\n\t\treturnErrorValuesAsNull\n\n"
        "annotation PBI_QueryOrder = " + json.dumps(["GoldFolder"] + tables) + "\n\n"
        + "\n".join(f"ref table {t}" for t in tables) + "\n", encoding="utf-8")
    gold = gold_folder.replace("\\", "\\\\")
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

    rels = []
    for fk, dim in [("date_key", "dim_date"), ("product_key", "dim_product"),
                    ("customer_key", "dim_customer"), ("country_key", "dim_country")]:
        rels.append(f"relationship {tag('rel', fk)}\n\tfromColumn: fact_sales.{fk}\n\ttoColumn: {dim}.{fk}\n")
    (d / "relationships.tmdl").write_text("\n".join(rels), encoding="utf-8")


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


class Page:
    def __init__(self, name: str, display: str, width: int = 1280, height: int = 720, **extra):
        self.name, self.display, self.width, self.height, self.extra = name, display, width, height, extra
        self.visuals: list[dict] = []

    def add(self, vtype: str, x, y, w, h, roles: dict | None = None, title: str | None = None,
            objects: dict | None = None, tooltip_page: str | None = None, sort: tuple | None = None,
            container: dict | None = None) -> None:
        idx = len(self.visuals)
        vname = f"{self.name}_{idx:02d}"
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
        if tooltip_page:
            vco["visualTooltip"] = [{"properties": {"show": lit(True), "type": lit("ReportPage"),
                                                    "section": lit(tooltip_page),
                                                    "showChartSpecificTooltips": lit(False)}}]
        if vco:
            visual["visualContainerObjects"] = vco
        if vtype not in ("textbox", "pageNavigator", "shape"):
            visual["drillFilterOtherVisuals"] = True
        self.visuals.append({
            "$schema": f"{SCHEMA}/visualContainer/2.13.0/schema.json",
            "name": vname,
            "position": {"x": x, "y": y, "z": idx * 100, "height": h, "width": w, "tabOrder": idx * 100},
            "visual": visual,
        })

    # ---- convenience builders
    def text(self, x, y, w, h, runs: list[tuple[str, dict]]):
        paragraphs = [{"textRuns": [{"value": t, "textStyle": s}]} for t, s in runs]
        self.add("textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": paragraphs}}]},
                 container={"background": [{"properties": {"show": lit(False)}}]})

    def card(self, x, y, w, h, m: str, label: str, size: int = 24, tooltip_page: str | None = None,
             value_color: str = INK):
        self.add("card", x, y, w, h, roles={"Values": [measure(m)]}, tooltip_page=tooltip_page, objects={
            "labels": [{"properties": {"fontSize": lit(size), "color": color(value_color), "labelDisplayUnits": lit(0)}}],
            "categoryLabels": [{"properties": {"show": lit(True), "fontSize": lit(10), "color": color(GREY)}}],
        }, container={"title": [{"properties": {"show": lit(False)}}]})
        # The card's category label shows the measure name; override it with a business label.
        self.visuals[-1]["visual"]["query"]["queryState"]["Values"]["projections"][0]["displayName"] = label

    def delta(self, x, y, w, h, m: str):
        self.add("card", x, y, w, h, roles={"Values": [measure(m)]}, objects={
            "labels": [{"properties": {"fontSize": lit(9), "color": color(GREY)}}],
            "categoryLabels": [{"properties": {"show": lit(False)}}],
        }, container={"title": [{"properties": {"show": lit(False)}}],
                      "background": [{"properties": {"show": lit(False)}}],
                      "border": [{"properties": {"show": lit(False)}}],
                      "padding": [{"properties": {"top": lit(0), "bottom": lit(0)}}]})

    def slicer(self, x, y, w, h, table: str, col: str, title: str, default=None):
        objects = {
            "data": [{"properties": {"mode": lit("Dropdown")}}],
            "header": [{"properties": {"show": lit(True), "text": lit(title), "fontColor": color(GREY)}}],
        }
        if default is not None:
            value = f"{default}L" if isinstance(default, int) else f"'{default}'"
            objects["general"] = [{"properties": {"filter": {"filter": {
                "Version": 2, "From": [{"Name": "s", "Entity": table, "Type": 0}],
                "Where": [{"Condition": {"In": {
                    "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": col}}],
                    "Values": [[{"Literal": {"Value": value}}]]}}}]}}}}]
        self.add("slicer", x, y, w, h, roles={"Values": [column(table, col)]}, objects=objects,
                 container={"title": [{"properties": {"show": lit(False)}}]})

    def files(self) -> dict[str, dict]:
        page = {"$schema": f"{SCHEMA}/page/2.1.0/schema.json", "name": self.name,
                "displayName": self.display, "displayOption": "FitToPage",
                "height": self.height, "width": self.width, **self.extra}
        out = {f"pages/{self.name}/page.json": page}
        for v in self.visuals:
            out[f"pages/{self.name}/visuals/{v['name']}/visual.json"] = v
        return out


def header(page: Page, title: str, subtitle: str) -> None:
    page.text(24, 6, 660, 60, [(title, {"fontSize": "16pt", "fontWeight": "bold", "color": INK}),
                               (subtitle, {"fontSize": "9pt", "color": GREY})])
    page.add("pageNavigator", 700, 18, 556, 36)


def slicers(page: Page) -> None:
    page.slicer(24, 70, 180, 56, "dim_date", "year", "Year", default=2011)
    page.slicer(212, 70, 180, 56, "dim_country", "market", "Market")
    page.slicer(400, 70, 200, 56, "dim_country", "region", "Region")
    page.slicer(608, 70, 220, 56, "dim_product", "product_category", "Product category")
    page.add("card", 836, 70, 420, 56, roles={"Values": [measure("Selection Label")]}, objects={
        "labels": [{"properties": {"fontSize": lit(11), "color": color(INK)}}],
        "categoryLabels": [{"properties": {"show": lit(True), "fontSize": lit(9), "color": color(GREY)}}],
    }, container={"title": [{"properties": {"show": lit(False)}}]})
    page.visuals[-1]["visual"]["query"]["queryState"]["Values"]["projections"][0]["displayName"] = "Dates in view"


TT_SALES, TT_CUST, DT_CATEGORY = "tt_sales", "tt_customers", "category_detail"


def build_pages() -> list[Page]:
    pages = []

    # 1 Executive overview
    p = Page("overview", "Executive Overview")
    header(p, "Online Retail Performance", "UK gift-ware wholesaler · Dec 2009 – Dec 2011 · GBP")
    slicers(p)
    kpis = [("Net Sales", "Net sales", "Net Sales vs PY Label"), ("Orders", "Orders", "Orders vs PY Label"),
            ("Avg Order Value", "Average order value", "AOV vs PY Label"),
            ("Active Customers", "Active customers", "Customers vs PY Label"),
            ("Return Rate", "Return rate", "Return Rate vs PY Label")]
    for i, (m, label, d) in enumerate(kpis):
        x = 24 + i * 248
        p.card(x, 134, 240, 70, m, label, tooltip_page=TT_CUST if m == "Active Customers" else TT_SALES)
        p.delta(x, 204, 240, 34, d)
    p.add("lineChart", 24, 244, 800, 226, title="Net sales by month vs same month last year (Dec 2011 covers 1–9 Dec only)",
          roles={"Category": [column("dim_date", "month_start")],
                 "Y": [(measure("Net Sales"), "Net sales"), (measure("Net Sales PY"), "Net sales, prior year")]},
          tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}, "selector": {"metadata": "_Measures.Net Sales"}},
                                 {"properties": {"fill": color("#B8BFCC")}, "selector": {"metadata": "_Measures.Net Sales PY"}}],
                   "categoryAxis": [{"properties": {"showAxisTitle": lit(False)}}],
                   "valueAxis": [{"properties": {"showAxisTitle": lit(False)}}]})
    p.add("clusteredBarChart", 832, 244, 424, 226, title="Net sales by region",
          roles={"Category": [column("dim_country", "region")], "Y": [(measure("Net Sales"), "Net sales")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(INK)}}],
                   "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(1000000),
                                              "labelPrecision": lit(2)}}]})
    p.add("clusteredBarChart", 24, 478, 616, 222, title="Net sales by product category (right-click a bar to drill through)",
          roles={"Category": [column("dim_product", "product_category")], "Y": [(measure("Net Sales"), "Net sales")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}}],
                   "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(1000)}}]})
    p.add("clusteredBarChart", 648, 478, 608, 222, title="International markets: net sales by country",
          roles={"Category": [column("dim_country", "country_name")], "Y": [(measure("Net Sales"), "Net sales")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(INK)}}],
                   "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(1000)}}]})
    p.visuals[-1]["filterConfig"] = {"filters": [{
        "name": "intl_only", "field": column("dim_country", "market"), "type": "Categorical",
        "filter": {"Version": 2, "From": [{"Name": "c", "Entity": "dim_country", "Type": 0}],
                   "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "c"}}, "Property": "market"}}],
                                                   "Values": [[{"Literal": {"Value": "'International'"}}]]}}}]}}]}
    pages.append(p)

    # 2 Sales performance
    p = Page("performance", "Sales Performance")
    header(p, "Sales Performance", "Order volume, basket value, returns and product mix")
    slicers(p)
    p.add("lineClusteredColumnComboChart", 24, 136, 800, 270, title="Orders (columns) and average order value (line) by month",
          roles={"Category": [column("dim_date", "month_start")], "Y": [(measure("Orders"), "Orders")],
                 "Y2": [(measure("Avg Order Value"), "Average order value")]},
          tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color("#9FC9CF")}, "selector": {"metadata": "_Measures.Orders"}},
                                 {"properties": {"fill": color(INK)}, "selector": {"metadata": "_Measures.Avg Order Value"}}]})
    p.add("pivotTable", 832, 136, 424, 270, title="Net sales by category and year",
          roles={"Rows": [(column("dim_product", "product_category"), "Category")], "Columns": [(column("dim_date", "year"), "Year")],
                 "Values": [(measure("Net Sales"), "Net sales")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES)
    p.add("clusteredBarChart", 24, 414, 400, 286, title="Return rate by product category",
          roles={"Category": [column("dim_product", "product_category")], "Y": [(measure("Return Rate"), "Return rate")]},
          sort=(measure("Return Rate"), "Descending"), tooltip_page=TT_SALES,
          objects={"dataPoint": [{"properties": {"fill": color(AMBER)}}],
                   "labels": [{"properties": {"show": lit(True)}}]})
    p.add("tableEx", 432, 414, 824, 286, title="Products ranked by net sales (scroll for all products)",
          roles={"Values": [(column("dim_product", "product_description"), "Product"),
                            (column("dim_product", "product_category"), "Category"),
                            (measure("Net Sales"), "Net sales"), (measure("Orders"), "Orders"),
                            (measure("Units Sold"), "Units"), (measure("Return Rate"), "Return rate")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES)
    pages.append(p)

    # 3 Customers & markets
    p = Page("customers", "Customers & Markets")
    header(p, "Customers & Markets", "Who buys, how often, and where")
    slicers(p)
    ckpis = [("Active Customers", "Active customers"), ("New Customers", "New customers"),
             ("Returning Customer Rate", "Returning customer rate"), ("Sales per Customer", "Sales per customer"),
             ("Identified Sales Share", "Sales from identified customers")]
    for i, (m, label) in enumerate(ckpis):
        p.card(24 + i * 248, 136, 240, 80, m, label, tooltip_page=TT_CUST)
    p.add("clusteredColumnChart", 24, 224, 616, 240, title="New vs returning customers by month",
          roles={"Category": [column("dim_date", "month_start")],
                 "Y": [(measure("New Customers"), "New"), (measure("Returning Customers"), "Returning")]},
          tooltip_page=TT_CUST,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}, "selector": {"metadata": "_Measures.New Customers"}},
                                 {"properties": {"fill": color(INK)}, "selector": {"metadata": "_Measures.Returning Customers"}}]})
    p.add("clusteredBarChart", 648, 224, 608, 240, title="Net sales by RFM segment (customer health at 9 Dec 2011)",
          roles={"Category": [column("dim_customer", "rfm_segment")], "Y": [(measure("Net Sales"), "Net sales")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_CUST,
          objects={"dataPoint": [{"properties": {"fill": color(TEAL)}}],
                   "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(1000)}}]})
    p.add("pivotTable", 24, 472, 1232, 228, title="Market scorecard (expand a region to see countries)",
          roles={"Rows": [(column("dim_country", "region"), "Region / country"), (column("dim_country", "country_name"), "Country")],
                 "Values": [(measure("Net Sales"), "Net sales"), (measure("Net Sales YoY %"), "YoY"),
                            (measure("Orders"), "Orders"), (measure("Avg Order Value"), "AOV"),
                            (measure("Active Customers"), "Customers"), (measure("Return Rate"), "Return rate")]},
          sort=(measure("Net Sales"), "Descending"), tooltip_page=TT_SALES)
    pages.append(p)

    # 4 Drill-through: category detail
    cat_field = column("dim_product", "product_category")
    p = Page(DT_CATEGORY, "Category Detail", visibility="HiddenInViewMode",
             pageBinding={"name": "dt_category_binding", "type": "Drillthrough", "referenceScope": "Default",
                          "parameters": [{"name": "dt_category_param", "boundFilter": "dt_category_filter",
                                          "fieldExpr": cat_field}]},
             filterConfig={"filters": [{"name": "dt_category_filter", "field": cat_field,
                                        "type": "Categorical", "howCreated": "Drillthrough"}]})
    p.add("card", 24, 14, 640, 48, roles={"Values": [measure("Drillthrough Category Label")]}, objects={
        "labels": [{"properties": {"fontSize": lit(18), "color": color(INK), "bold": lit(True)}}],
        "categoryLabels": [{"properties": {"show": lit(False)}}]},
        container={"title": [{"properties": {"show": lit(False)}}], "background": [{"properties": {"show": lit(False)}}]})
    p.add("pageNavigator", 700, 18, 556, 36)
    for i, (m, label) in enumerate([("Net Sales", "Net sales"), ("Orders", "Orders"), ("Units Sold", "Units sold"),
                                    ("Return Rate", "Return rate"), ("Category Rank", "Rank among categories")]):
        p.card(24 + i * 248, 70, 240, 72, m, label, tooltip_page=TT_SALES)
    p.add("lineChart", 24, 150, 1232, 200, title="Net sales by month",
          roles={"Category": [column("dim_date", "month_start")], "Y": [(measure("Net Sales"), "Net sales")]},
          tooltip_page=TT_SALES, objects={"dataPoint": [{"properties": {"fill": color(TEAL)}}]})
    p.add("tableEx", 24, 358, 1232, 342, title="All products in this category (sorted by net sales; scroll to page through)",
          roles={"Values": [(column("dim_product", "stock_code"), "Stock code"),
                            (column("dim_product", "product_description"), "Product"),
                            (measure("Net Sales"), "Net sales"), (measure("Gross Sales"), "Gross sales"),
                            (measure("Returns"), "Returns"), (measure("Return Rate"), "Return rate"),
                            (measure("Orders"), "Orders"), (measure("Units Sold"), "Units"),
                            (measure("Avg Order Value"), "AOV")]},
          sort=(measure("Net Sales"), "Descending"))
    pages.append(p)

    # Tooltip pages
    tt_common = {"pageBinding": {"name": "tt_binding_%s", "type": "Tooltip", "referenceScope": "Default"},
                 "type": "Tooltip", "visibility": "HiddenInViewMode"}

    def tooltip(name, display, heading, rows):
        extra = json.loads(json.dumps(tt_common).replace("%s", name))
        t = Page(name, display, width=340, height=300, **extra)
        t.text(8, 4, 324, 30, [(heading, {"fontSize": "11pt", "fontWeight": "bold", "color": TEAL})])
        t.add("multiRowCard", 8, 36, 324, 258, roles={"Values": [(measure(m), label) for m, label in rows]},
              objects={"dataLabels": [{"properties": {"fontSize": lit(12), "color": color(INK)}}],
                       "categoryLabels": [{"properties": {"fontSize": lit(9), "color": color(GREY)}}],
                       "card": [{"properties": {"barShow": lit(False), "outlineStyle": lit(0)}}]},
              container={"title": [{"properties": {"show": lit(False)}}]})
        t.extra["displayOption"] = "ActualSize"
        return t

    pages.append(tooltip(TT_SALES, "Tooltip · Sales", "SALES CONTEXT", [
        ("Net Sales", "Net sales"), ("Net Sales % of Selection", "Share of sales in view"),
        ("Gross Sales", "Gross sales"), ("Returns", "Returns"), ("Return Rate", "Return rate"),
        ("Orders", "Orders"), ("Avg Order Value", "Average order value"),
        ("Net Sales PY", "Net sales, same period last year"), ("Net Sales YoY %", "Change vs last year"),
        ("Return Rate Change (pp)", "Return rate change vs last year")]))
    pages.append(tooltip(TT_CUST, "Tooltip · Customers", "CUSTOMER CONTEXT", [
        ("Active Customers", "Active customers"), ("New Customers", "New customers"),
        ("Returning Customers", "Returning customers"), ("Returning Customer Rate", "Returning customer rate"),
        ("Sales per Customer", "Sales per customer"), ("Orders per Customer", "Orders per customer"),
        ("Active Customers PY", "Active customers, same period last year"),
        ("Active Customers YoY %", "Change vs last year"), ("Net Sales", "Net sales")]))
    return pages


THEME = {
    "name": "RetailAnalytics",
    "dataColors": [TEAL, INK, AMBER, "#7A9E7E", "#9FC9CF", "#B8BFCC", "#8C5E58", "#4B6584"],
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold-folder", default=str(ROOT / "data" / "gold"))
    args = ap.parse_args()
    for folder in (SM / "definition", RPT / "definition"):
        if folder.exists():
            shutil.rmtree(folder)
    write_model(args.gold_folder)
    write_report()
    (HERE / f"{NAME}.pbip").write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True}}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
