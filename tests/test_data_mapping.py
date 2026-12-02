from __future__ import annotations

import re

import pandas as pd
import pyarrow.parquet as pq
import pytest

from retail_pipeline.config import PROJECT_ROOT

MAPPINGS = PROJECT_ROOT / "config" / "mappings"


@pytest.mark.unit
def test_country_mapping_has_unique_sources_and_complete_targets():
    m = pd.read_csv(MAPPINGS / "country_mapping.csv", keep_default_na=False)
    assert m.source_country.is_unique
    assert (m[["country_name", "region", "market"]] != "").all().all()
    assert set(m.market) <= {"Domestic", "International", "Unknown"}


@pytest.mark.unit
@pytest.mark.parametrize("name", ["stock_code_classes.csv", "product_category_rules.csv"])
def test_rule_tables_have_unique_priorities_and_valid_regex(name):
    rules = pd.read_csv(MAPPINGS / name)
    assert rules.priority.is_unique
    regexes = rules.pattern if "match_type" not in rules else rules.loc[rules.match_type == "regex", "pattern"]
    for pattern in regexes:
        re.compile(pattern)


@pytest.mark.unit
@pytest.mark.parametrize("description,expected", [
    ("WHITE HANGING HEART T-LIGHT HOLDER", "Lighting & Candles"),
    ("REGENCY CAKESTAND 3 TIER", "Kitchen & Dining"),
    ("JUMBO BAG RED RETROSPOT", "Bags & Storage"),
    ("PAPER CHAIN KIT 50'S CHRISTMAS", "Seasonal & Christmas"),
    ("HOT WATER BOTTLE KEEP CALM", "Home Textiles & Comfort"),
])
def test_category_rules_first_match(description, expected):
    rules = pd.read_csv(MAPPINGS / "product_category_rules.csv").sort_values("priority")
    match = next(r.product_category for r in rules.itertuples() if re.search(r.pattern, description))
    assert match == expected


@pytest.mark.unit
def test_source_to_target_mapping_covers_every_source_column(settings):
    stm = pd.read_csv(MAPPINGS / "source_to_target.csv")
    sourced = set(stm.loc[stm.source_column.notna(), "source_column"])
    assert set(settings.source["expected_columns"]) <= sourced


@pytest.mark.integration
def test_source_to_target_targets_exist_in_built_tables():
    from conftest import built_layers_exist
    if not built_layers_exist():
        pytest.skip("data layers not built")
    stm = pd.read_csv(MAPPINGS / "source_to_target.csv")
    files = {"Silver": PROJECT_ROOT / "data/silver/sales_lines.parquet"}
    missing = []
    for row in stm.itertuples():
        path = files.get(row.target_layer) or PROJECT_ROOT / f"data/gold/{row.target_table}.parquet"
        cols = pq.read_schema(path).names if path.exists() else []
        if row.target_column not in cols:
            missing.append(f"{row.target_layer}.{row.target_table}.{row.target_column}")
    assert not missing, missing
