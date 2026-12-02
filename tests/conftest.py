from __future__ import annotations

import pandas as pd
import pytest

from retail_pipeline.config import PROJECT_ROOT, load_settings
from retail_pipeline.silver import load_mappings

BRONZE_COLUMNS = ["_source_sheet", "_source_row", "Invoice", "StockCode", "Description", "Quantity",
                  "InvoiceDate", "Price", "Customer ID", "Country", "_source_file_sha256"]


def bronze_rows(rows: list[tuple]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=BRONZE_COLUMNS[:-1]).astype({"_source_row": "int64"})
    for col in BRONZE_COLUMNS[2:-1]:
        df[col] = df[col].astype("string")
    df["_source_file_sha256"] = "test"
    return df


@pytest.fixture(scope="session")
def settings():
    return load_settings()


@pytest.fixture(scope="session")
def mappings(settings):
    return load_mappings(settings)


@pytest.fixture
def sample_bronze() -> pd.DataFrame:
    s1, s2 = "Year 2009-2010", "Year 2010-2011"
    return bronze_rows([
        (s1, 2, "489434", "85048", "15CM CHRISTMAS GLASS BALL 20 LIGHTS ", "12", "2009-12-01 07:45:00", "6.95", "13085", "United Kingdom"),
        (s1, 3, "489434", "85048", "15CM CHRISTMAS GLASS BALL 20 LIGHTS ", "12", "2009-12-01 07:45:00", "6.95", "13085", "United Kingdom"),
        (s1, 4, "C489449", "22087", "PAPER BUNTING WHITE LACE", "-12", "2009-12-01 10:33:00", "2.95", "16321", "Australia"),
        (s1, 5, "489500", "84970s", "HANGING HEART ZINC T-LIGHT HOLDER", "6", "2009-12-02 11:00:00", "0.85", None, "EIRE"),
        (s1, 6, "489501", "POST", "POSTAGE", "1", "2009-12-02 12:00:00", "18.00", "12345", "Germany"),
        (s1, 7, "489502", "21000", None, "-20", "2009-12-02 13:00:00", "0", None, "United Kingdom"),
        (s1, 8, "489503", "TEST001", "This is a test product.", "1", "2009-12-02 14:00:00", "4.50", "12345", "Germany"),
        (s1, 9, "536365", "85123A", "WHITE HANGING HEART T-LIGHT HOLDER", "6", "2010-12-01 08:26:00", "2.55", "17850", "United Kingdom"),
        (s2, 2, "536365", "85123A", "WHITE HANGING HEART T-LIGHT HOLDER", "6", "2010-12-01 08:26:00", "2.55", "17850", "United Kingdom"),
        (s2, 3, "536366", "22633", "HAND WARMER UNION JACK", "6", "2010-12-01 08:28:00", "1.85", "17850", "Unspecified"),
    ])


def built_layers_exist() -> bool:
    return (PROJECT_ROOT / "data" / "gold" / "fact_sales.parquet").exists()
