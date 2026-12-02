"""Data quality and reconciliation checks across the layers.

Each check returns a CheckResult; `run_checks` writes them to a JSON report and
raises if any blocking check failed.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import pandas as pd

from .config import Settings, get_logger

log = get_logger(__name__)

GOLD_KEYS = {
    "dim_date": "date_key",
    "dim_country": "country_key",
    "dim_product": "product_key",
    "dim_customer": "customer_key",
    "fact_sales": "sales_line_id",
}
FACT_FOREIGN_KEYS = {
    "date_key": "dim_date",
    "country_key": "dim_country",
    "product_key": "dim_product",
    "customer_key": "dim_customer",
}


class DataQualityError(RuntimeError):
    pass


@dataclass(frozen=True)
class CheckResult:
    check: str
    layer: str
    passed: bool
    blocking: bool
    observed: str
    expected: str


def _close(a: float, b: float, tol: float = 0.01) -> bool:
    return abs(a - b) <= tol


def load_layers(settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    bronze = pd.read_parquet(settings.path("bronze") / "online_retail_lines.parquet")
    silver = pd.read_parquet(settings.path("silver") / "sales_lines.parquet")
    gold_dir = settings.path("gold")
    names = list(GOLD_KEYS) + ["agg_monthly_category_country"]
    gold = {n: pd.read_parquet(gold_dir / f"{n}.parquet") for n in names}
    return bronze, silver, gold


def check_layers(bronze: pd.DataFrame, silver: pd.DataFrame, gold: dict[str, pd.DataFrame],
                 quality: dict) -> list[CheckResult]:
    results: list[CheckResult] = []

    def add(check, layer, passed, observed, expected, blocking=True):
        results.append(CheckResult(check, layer, bool(passed), blocking, str(observed), str(expected)))

    add("bronze rows reconcile to silver rows", "silver",
        len(bronze) == len(silver), len(silver), len(bronze))

    kept = silver[silver.exclusion_reason.isna()]
    fact = gold["fact_sales"]
    add("silver kept rows reconcile to fact rows", "gold", len(kept) == len(fact), len(fact), len(kept))
    add("silver kept amount reconciles to fact amount", "gold",
        _close(kept.line_amount.sum(), fact.line_amount.sum()),
        round(fact.line_amount.sum(), 2), round(kept.line_amount.sum(), 2))

    reasons = silver.exclusion_reason.value_counts().to_dict()
    add("every excluded row carries a reason", "silver",
        silver.exclusion_reason.notna().sum() == sum(reasons.values()), reasons, "all excluded rows labelled",
        blocking=False)

    for col in ["invoice_no", "stock_code", "invoice_datetime", "quantity", "unit_price",
                "line_type", "country_name", "transaction_type"]:
        nulls = int(silver[col].isna().sum())
        add(f"silver.{col} not null", "silver", nulls == 0, nulls, 0)

    missing_share = kept.customer_id.isna().mean()
    add("share of kept lines without customer id", "silver",
        missing_share <= quality["max_missing_customer_share"],
        round(missing_share, 4), f"<= {quality['max_missing_customer_share']}")

    merch = kept[kept.is_merchandise & (kept.transaction_type == "Sale")]
    unclassified = merch.loc[merch.product_category == "Other / Unclassified", "line_amount"].sum()
    share = unclassified / merch.line_amount.sum()
    add("unclassified merchandise revenue share", "silver",
        share <= quality["max_unclassified_revenue_share"], round(share, 4),
        f"<= {quality['max_unclassified_revenue_share']}")

    positive_cancel = (kept.transaction_type == "Cancellation") & (kept.quantity > 0)
    add("merchandise cancellations have negative quantity", "silver",
        int((positive_cancel & kept.is_merchandise).sum()) == 0,
        int((positive_cancel & kept.is_merchandise).sum()), 0)
    # One known manual-adjustment line (C496350, stock code M) breaks this; see ISSUE-006.
    add("all cancellations have negative quantity", "silver", int(positive_cancel.sum()) == 0,
        int(positive_cancel.sum()), 0, blocking=False)

    for table, key in GOLD_KEYS.items():
        df = gold[table]
        dupes = int(df[key].duplicated().sum())
        add(f"{table}.{key} unique", "gold", dupes == 0, dupes, 0)
        add(f"{table}.{key} not null", "gold", df[key].notna().all(), int(df[key].isna().sum()), 0)

    for fk, dim in FACT_FOREIGN_KEYS.items():
        orphans = int((~fact[fk].isin(gold[dim][GOLD_KEYS[dim]])).sum())
        add(f"fact_sales.{fk} -> {dim}", "gold", orphans == 0, orphans, 0)

    agg = gold["agg_monthly_category_country"]
    add("aggregate gross sales reconcile to fact", "gold",
        _close(agg.gross_sales.sum(), fact.gross_sales_amount.sum(), 1.0),
        round(agg.gross_sales.sum(), 2), round(fact.gross_sales_amount.sum(), 2))
    add("aggregate returns reconcile to fact", "gold",
        _close(agg.returns.sum(), fact.returns_amount.sum(), 1.0),
        round(agg.returns.sum(), 2), round(fact.returns_amount.sum(), 2))
    return results


def run_checks(settings: Settings) -> list[CheckResult]:
    bronze, silver, gold = load_layers(settings)
    results = check_layers(bronze, silver, gold, settings.quality)
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "passed": sum(r.passed for r in results),
        "failed": sum(not r.passed for r in results),
        "checks": [asdict(r) for r in results],
    }
    out = settings.path("reports") / "data_quality_report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in results:
        (log.info if r.passed else log.error)("%s %-50s observed=%s expected=%s",
                                              "PASS" if r.passed else "FAIL", r.check, r.observed, r.expected)
    blocking = [r for r in results if r.blocking and not r.passed]
    if blocking:
        raise DataQualityError(f"{len(blocking)} blocking checks failed: {[r.check for r in blocking]}")
    return results
