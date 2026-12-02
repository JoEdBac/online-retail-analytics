from __future__ import annotations

import pytest

from conftest import built_layers_exist
from retail_pipeline.bronze import SchemaDriftError, check_contract
from retail_pipeline.validate import check_layers, load_layers


@pytest.mark.unit
def test_contract_detects_renamed_column(sample_bronze, settings):
    src = settings.source
    sheet = sample_bronze[["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price",
                           "Customer ID", "Country"]].rename(columns={"Price": "UnitPrice"})
    with pytest.raises(SchemaDriftError, match="UnitPrice"):
        check_contract({n: sheet for n in src["expected_sheets"]}, src["expected_sheets"], src["expected_columns"])


@pytest.mark.unit
def test_contract_detects_missing_sheet(settings):
    src = settings.source
    with pytest.raises(SchemaDriftError, match="missing sheets"):
        check_contract({}, src["expected_sheets"], src["expected_columns"])


@pytest.mark.integration
def test_all_blocking_checks_pass_on_built_layers(settings):
    if not built_layers_exist():
        pytest.skip("data layers not built")
    results = check_layers(*load_layers(settings), settings.quality)
    failed = [r.check for r in results if r.blocking and not r.passed]
    assert not failed, failed
