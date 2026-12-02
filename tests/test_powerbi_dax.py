"""DAX regression tests: query the model open in Power BI Desktop and compare with
values computed independently in pandas (reports/kpi_reference.json and the Gold layer).

Runs only when Power BI Desktop has RetailAnalytics open (it hosts a local
Analysis Services engine, msmdsrv). Otherwise the module is skipped.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

import pandas as pd
import pytest

from retail_pipeline.config import PROJECT_ROOT

pytestmark = pytest.mark.powerbi

ADOMD = (r"C:\Program Files\WindowsApps\Microsoft.MicrosoftPowerBIDesktop_2.160.1151.0_x64__8wekyb3d8bbwe"
         r"\bin\Microsoft.PowerBI.AdomdClient.dll")

# Reads the DAX text from an environment variable so no quoting reaches the shell.
PS_QUERY = r"""
$ErrorActionPreference = 'Stop'
try { Add-Type -Path $env:ADOMD_DLL } catch [System.Reflection.ReflectionTypeLoadException] { }
$engine = Get-Process msmdsrv -ErrorAction Stop | Select-Object -First 1
$port = (Get-NetTCPConnection -State Listen -OwningProcess $engine.Id | Select-Object -First 1).LocalPort
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$port")
$conn.Open()
$cmd = $conn.CreateCommand()
$cmd.CommandText = $env:DAX_QUERY
$reader = $cmd.ExecuteReader()
$rows = @()
while ($reader.Read()) {
    $row = [ordered]@{}
    for ($i = 0; $i -lt $reader.FieldCount; $i++) { $row[$reader.GetName($i)] = $reader.GetValue($i) }
    $rows += [pscustomobject]$row
}
$conn.Close()
ConvertTo-Json -InputObject @($rows) -Depth 3 -Compress
"""


def engine_available() -> bool:
    if not shutil.which("powershell") or not os.path.exists(ADOMD):
        return False
    probe = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process msmdsrv -ErrorAction SilentlyContinue"],
                           capture_output=True, text=True)
    return bool(probe.stdout.strip())


if not engine_available():
    pytest.skip("Power BI Desktop with the model open is required", allow_module_level=True)


def dax(query: str) -> list[dict]:
    env = {**os.environ, "DAX_QUERY": query, "ADOMD_DLL": ADOMD}
    out = subprocess.run(["powershell", "-NoProfile", "-Command", PS_QUERY], capture_output=True,
                         text=True, env=env, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-2000:])
    rows = json.loads(out.stdout)
    # Column names come back as [Name] or Table[Name]; keep the bracketed part.
    return [{k.split("[")[-1].rstrip("]"): v for k, v in r.items()} for r in rows]


@pytest.fixture(scope="module")
def ref() -> dict:
    return json.loads((PROJECT_ROOT / "reports" / "kpi_reference.json").read_text(encoding="utf-8"))


KPI_DAX = """[Gross Sales], "returns", [Returns], "net_sales", [Net Sales], "orders", [Orders],
"avg_order_value", [Avg Order Value], "active_customers", [Active Customers], "units_sold", [Units Sold]"""


def kpi_row(filter_expr: str | None = None) -> dict:
    body = f'ROW ( "gross_sales", {KPI_DAX} )'
    if filter_expr:
        body = f"CALCULATETABLE ( {body}, {filter_expr} )"
    return dax(f"EVALUATE {body}")[0]


def assert_kpis(actual: dict, expected: dict) -> None:
    for key in ["gross_sales", "returns", "net_sales", "avg_order_value"]:
        assert actual[key] == pytest.approx(expected[key], abs=0.01), key
    for key in ["orders", "active_customers", "units_sold"]:
        assert int(actual[key]) == expected[key], key


def test_all_time_kpis_match_python(ref):
    assert_kpis(kpi_row(), ref["all_time"])


@pytest.mark.parametrize("year", [2009, 2010, 2011])
def test_yearly_kpis_match_python(ref, year):
    assert_kpis(kpi_row(f"dim_date[year] = {year}"), ref["by_year"][str(year)])


def test_prior_year_is_like_for_like(ref):
    """2011 data stops on 9 Dec, so 'last year' must stop on 9 Dec 2010 too."""
    row = dax('EVALUATE CALCULATETABLE ( ROW ( "py", [Net Sales PY], "yoy", [Net Sales YoY %] ), dim_date[year] = 2011 )')[0]
    expected_py = ref["year_2010_to_same_day_as_data_end"]["net_sales"]
    assert row["py"] == pytest.approx(expected_py, abs=0.01)
    assert row["yoy"] == pytest.approx(ref["by_year"]["2011"]["net_sales"] / expected_py - 1, abs=1e-6)


def test_prior_year_blank_without_full_history():
    row = dax('EVALUATE CALCULATETABLE ( ROW ( "py", [Net Sales PY] ), dim_date[year] = 2010 )')[0]
    assert row["py"] is None


def test_category_rank_matches_pandas_ranking():
    rows = dax("""
        EVALUATE
        CALCULATETABLE (
            ADDCOLUMNS ( VALUES ( dim_product[product_category] ), "rank", [Category Rank], "net", [Net Sales] ),
            dim_date[year] = 2011
        )""")
    got = {r["product_category"]: r["rank"] for r in rows if r["net"] is not None}

    g = PROJECT_ROOT / "data" / "gold"
    fact = pd.read_parquet(g / "fact_sales.parquet").merge(pd.read_parquet(g / "dim_date.parquet"), on="date_key")
    fact = fact[fact.year == 2011].merge(pd.read_parquet(g / "dim_product.parquet"), on="product_key")
    net = (fact.groupby("product_category").gross_sales_amount.sum()
           - fact.groupby("product_category").returns_amount.sum())
    net = net[net != 0].sort_values(ascending=False)
    expected = {cat: f"#{i} of {len(net)}" for i, cat in enumerate(net.index, start=1)}
    assert got == expected


def test_leader_highlight_marks_exactly_one_category():
    rows = dax("""
        EVALUATE
        CALCULATETABLE (
            SUMMARIZECOLUMNS ( dim_product[product_category], "colour", [Leader Highlight Color], "net", [Net Sales] ),
            dim_date[year] = 2011
        )""")
    leaders = [r["product_category"] for r in rows if r["colour"] == "#0F7C8C"]
    assert leaders == ["Kitchen & Dining"]
