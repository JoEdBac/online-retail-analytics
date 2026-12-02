"""Reference KPI values computed in pandas, used to check the Power BI DAX measures."""
from __future__ import annotations

import json

import pandas as pd

from .config import Settings


def _kpis(f: pd.DataFrame) -> dict:
    sold = f[f.gross_sales_amount != 0]
    gross = f.gross_sales_amount.sum()
    returns = f.returns_amount.sum()
    orders = sold.invoice_no.nunique()
    known = sold[sold.customer_key != -1]
    return {
        "gross_sales": round(gross, 2),
        "returns": round(returns, 2),
        "net_sales": round(gross - returns, 2),
        "orders": int(orders),
        "avg_order_value": round(gross / orders, 2) if orders else None,
        "active_customers": int(known.customer_key.nunique()),
        "return_rate": round(returns / gross, 4) if gross else None,
        "units_sold": int(f.units_sold.sum()),
        "identified_customer_sales_share": round(known.gross_sales_amount.sum() / gross, 4) if gross else None,
    }


def kpi_reference(settings: Settings) -> dict:
    g = settings.path("gold")
    fact = pd.read_parquet(g / "fact_sales.parquet")
    dates = pd.read_parquet(g / "dim_date.parquet", columns=["date_key", "year"])
    countries = pd.read_parquet(g / "dim_country.parquet")
    fact = fact.merge(dates, on="date_key")

    by_year = {int(y): _kpis(f) for y, f in fact.groupby("year")}
    f11 = fact[fact.year == 2011].merge(countries, on="country_key")
    top = (f11.groupby("country_name")[["gross_sales_amount", "returns_amount"]].sum()
           .assign(net_sales=lambda d: d.gross_sales_amount - d.returns_amount)
           .sort_values("net_sales", ascending=False).head(10).round(2).reset_index())
    last = fact.invoice_datetime.max()
    same_period_prior = fact[(fact.invoice_datetime >= "2010-01-01")
                             & (fact.invoice_datetime < last.normalize() - pd.DateOffset(years=1) + pd.Timedelta(days=1))]
    ref = {"all_time": _kpis(fact), "by_year": by_year,
           "data_end": str(last.date()),
           "year_2010_to_same_day_as_data_end": _kpis(same_period_prior),
           "top_countries_2011": top.to_dict(orient="records")}
    (settings.path("reports") / "kpi_reference.json").write_text(json.dumps(ref, indent=2), encoding="utf-8")
    return ref
