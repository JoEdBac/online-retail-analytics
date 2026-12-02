"""Write Gold tables as UTF-8 CSV for Power BI and the Drive landing zone."""
from __future__ import annotations

import pandas as pd

from .config import Settings, get_logger
from .gold import BUILD_ORDER

log = get_logger(__name__)


def export_for_powerbi(settings: Settings) -> None:
    gold = settings.path("gold")
    out = gold / "csv"
    out.mkdir(exist_ok=True)
    for name in BUILD_ORDER:
        df = pd.read_parquet(gold / f"{name}.parquet")
        for col in df.select_dtypes(include=["datetime64[ns]", "datetime64[us]"]).columns:
            if (df[col].dropna().dt.normalize() == df[col].dropna()).all() and col != "invoice_datetime":
                df[col] = df[col].dt.strftime("%Y-%m-%d")
        df.to_csv(out / f"{name}.csv", index=False, encoding="utf-8", date_format="%Y-%m-%d %H:%M:%S")
        log.info("exported %s.csv (%d rows)", name, len(df))
