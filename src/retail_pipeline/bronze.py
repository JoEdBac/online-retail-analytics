"""Bronze: the landed workbook as-is (all values as text) plus lineage columns."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from .config import Settings, get_logger, rel
from .extract import latest_landing

log = get_logger(__name__)


class SchemaDriftError(ValueError):
    """Raised when the source workbook no longer matches the expected contract."""


def check_contract(sheets: dict[str, pd.DataFrame], expected_sheets: list[str], expected_columns: list[str]) -> None:
    missing_sheets = sorted(set(expected_sheets) - set(sheets))
    if missing_sheets:
        raise SchemaDriftError(f"missing sheets {missing_sheets}; found {sorted(sheets)}")
    for name in expected_sheets:
        cols = list(sheets[name].columns)
        if cols != expected_columns:
            raise SchemaDriftError(f"sheet {name!r} columns {cols} != expected {expected_columns}")


def build_bronze(settings: Settings) -> pd.DataFrame:
    src = settings.source
    landing = latest_landing(settings)
    meta = json.loads((landing / "extraction_metadata.json").read_text(encoding="utf-8"))
    workbook = landing / src["workbook_name"]

    log.info("reading %s", rel(workbook))
    sheets = pd.read_excel(workbook, sheet_name=None, dtype=str, engine="calamine")
    check_contract(sheets, src["expected_sheets"], src["expected_columns"])

    frames = []
    for name in src["expected_sheets"]:
        df = sheets[name]
        # Row 1 of each sheet is the header, so the first data row is Excel row 2.
        df.insert(0, "_source_row", range(2, len(df) + 2))
        df.insert(0, "_source_sheet", name)
        frames.append(df)
        log.info("sheet %s: %d rows", name, len(df))

    bronze = pd.concat(frames, ignore_index=True)
    bronze["_source_file_sha256"] = meta["workbook_sha256"]
    bronze["_extracted_at_utc"] = meta["extracted_at_utc"]
    bronze["_ingested_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

    out = settings.path("bronze") / "online_retail_lines.parquet"
    bronze.to_parquet(out, index=False)
    log.info("bronze written: %s rows -> %s", len(bronze), rel(out))
    return bronze
