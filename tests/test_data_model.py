from __future__ import annotations

import pytest

from retail_pipeline.gold import build_tables
from retail_pipeline.silver import transform_silver

pytestmark = pytest.mark.unit


@pytest.fixture
def tables(sample_bronze, mappings):
    silver = transform_silver(sample_bronze, mappings)
    return build_tables(silver[silver.exclusion_reason.isna()].copy())


def test_fact_grain_is_one_row_per_kept_line(tables, sample_bronze, mappings):
    silver = transform_silver(sample_bronze, mappings)
    assert len(tables["fact_sales"]) == silver.exclusion_reason.isna().sum()
    assert tables["fact_sales"].sales_line_id.is_unique


@pytest.mark.parametrize("dim,key", [("dim_date", "date_key"), ("dim_product", "product_key"),
                                     ("dim_customer", "customer_key"), ("dim_country", "country_key")])
def test_dimension_keys_unique_and_referenced(tables, dim, key):
    assert tables[dim][key].is_unique
    assert tables["fact_sales"][key].isin(tables[dim][key]).all()


def test_guest_lines_map_to_unknown_customer(tables):
    guests = tables["dim_customer"].query("customer_key == -1")
    assert len(guests) == 1
    assert (tables["fact_sales"].customer_key == -1).sum() == 1


def test_returns_are_positive_and_separate_from_gross(tables):
    fact = tables["fact_sales"]
    cancel = fact[fact.transaction_type == "Cancellation"]
    assert (cancel.returns_amount > 0).all()
    assert (cancel.gross_sales_amount == 0).all()


def test_shipping_is_not_counted_as_sales(tables):
    fact, prod = tables["fact_sales"], tables["dim_product"]
    post_key = prod.loc[prod.stock_code == "POST", "product_key"].iloc[0]
    assert fact.loc[fact.product_key == post_key, "gross_sales_amount"].sum() == 0
