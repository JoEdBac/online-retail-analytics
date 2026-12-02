from __future__ import annotations

import pandas as pd
import pytest

from retail_pipeline.silver import UnmappedValueError, transform_silver

pytestmark = pytest.mark.unit


@pytest.fixture
def silver(sample_bronze, mappings):
    return transform_silver(sample_bronze, mappings)


def by_row(silver, sheet, row):
    return silver[(silver.source_sheet == sheet) & (silver.source_row == row)].iloc[0]


def test_no_rows_are_dropped(silver, sample_bronze):
    assert len(silver) == len(sample_bronze)


def test_sales_line_id_is_deterministic(sample_bronze, mappings):
    a = transform_silver(sample_bronze, mappings)
    b = transform_silver(sample_bronze.sample(frac=1, random_state=7), mappings)
    assert a[["sales_line_id", "source_sheet", "source_row"]].equals(b[["sales_line_id", "source_sheet", "source_row"]])


def test_exact_duplicate_keeps_first_occurrence(silver):
    assert pd.isna(by_row(silver, "Year 2009-2010", 2).exclusion_reason)
    assert by_row(silver, "Year 2009-2010", 3).exclusion_reason == "Exact duplicate line"


def test_sheet_overlap_is_excluded_from_first_sheet_only(silver):
    assert by_row(silver, "Year 2009-2010", 9).exclusion_reason == "Sheet overlap duplicate"
    assert pd.isna(by_row(silver, "Year 2010-2011", 2).exclusion_reason)


def test_transaction_type_from_invoice_prefix(silver):
    assert by_row(silver, "Year 2009-2010", 4).transaction_type == "Cancellation"
    assert by_row(silver, "Year 2009-2010", 2).transaction_type == "Sale"


def test_stock_code_is_uppercased_and_classified(silver):
    row = by_row(silver, "Year 2009-2010", 5)
    assert row.stock_code == "84970S"
    assert row.line_type == "Merchandise"
    assert by_row(silver, "Year 2009-2010", 6).line_type == "Shipping"


def test_inventory_write_off_and_test_records_are_flagged(silver):
    assert by_row(silver, "Year 2009-2010", 7).exclusion_reason == "Inventory write-off"
    assert by_row(silver, "Year 2009-2010", 8).exclusion_reason == "Test record"


def test_description_is_trimmed(silver):
    assert by_row(silver, "Year 2009-2010", 2).product_description == "15CM CHRISTMAS GLASS BALL 20 LIGHTS"


def test_line_amount(silver):
    assert by_row(silver, "Year 2009-2010", 4).line_amount == pytest.approx(-35.40)


def test_missing_customer_stays_null(silver):
    assert pd.isna(by_row(silver, "Year 2009-2010", 5).customer_id)


def test_unmapped_country_raises(sample_bronze, mappings):
    bad = sample_bronze.copy()
    bad.loc[0, "Country"] = "Atlantis"
    with pytest.raises(UnmappedValueError, match="Atlantis"):
        transform_silver(bad, mappings)


def test_unmapped_stock_code_raises(sample_bronze, mappings):
    bad = sample_bronze.copy()
    bad.loc[0, "StockCode"] = "NEWFEE"
    with pytest.raises(UnmappedValueError, match="NEWFEE"):
        transform_silver(bad, mappings)
