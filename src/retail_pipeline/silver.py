"""Silver: typed, standardized, classified invoice lines with explicit quality flags.

No row is silently dropped. Rows that must not reach Gold are kept with
`exclusion_reason` set, so bronze -> silver reconciles exactly.
"""
from __future__ import annotations

import duckdb
import pandas as pd

from .config import PROJECT_ROOT, Settings, get_logger, rel

log = get_logger(__name__)

# The 2009-2010 sheet runs to 2010-12-09 while the 2010-2011 sheet starts on
# 2010-12-01; the overlapping rows are byte-identical (see ISSUE-002).
SHEET_OVERLAP_SHEET = "Year 2009-2010"
SHEET_OVERLAP_START = "2010-12-01"


class UnmappedValueError(ValueError):
    """A source value has no entry in its mapping table."""


def load_mappings(settings: Settings) -> dict[str, pd.DataFrame]:
    base = PROJECT_ROOT / settings.raw["paths"]["mappings"]
    return {
        "country_map": pd.read_csv(base / "country_mapping.csv", keep_default_na=False),
        "code_rules": pd.read_csv(base / "stock_code_classes.csv"),
        "category_rules": pd.read_csv(base / "product_category_rules.csv"),
    }


SILVER_SQL = r"""
with typed as (
    select
        _source_sheet                                   as source_sheet,
        _source_row                                     as source_row,
        _source_file_sha256                             as source_file_sha256,
        trim(Invoice)                                   as invoice_no,
        case
            when starts_with(upper(trim(Invoice)), 'C') then 'Cancellation'
            when starts_with(upper(trim(Invoice)), 'A') then 'Bad-debt adjustment'
            else 'Sale'
        end                                             as transaction_type,
        upper(trim(StockCode))                          as stock_code,
        nullif(regexp_replace(trim(Description), '\s+', ' ', 'g'), '') as product_description,
        cast(Quantity as integer)                       as quantity,
        cast(Price as decimal(12, 3))                   as unit_price,
        cast(InvoiceDate as timestamp)                  as invoice_datetime,
        cast(cast("Customer ID" as double) as integer)  as customer_id,
        trim(Country)                                   as source_country
    from bronze
),
coded as (
    select t.*,
        (select r.line_type from code_rules r
          where (r.match_type = 'exact' and t.stock_code = r.pattern)
             or (r.match_type = 'regex' and regexp_matches(t.stock_code, r.pattern))
          order by r.priority limit 1)                  as line_type,
        (select r.is_merchandise from code_rules r
          where (r.match_type = 'exact' and t.stock_code = r.pattern)
             or (r.match_type = 'regex' and regexp_matches(t.stock_code, r.pattern))
          order by r.priority limit 1)                  as is_merchandise
    from typed t
),
flagged as (
    select c.*,
        round(c.quantity * c.unit_price, 2)             as line_amount,
        cm.country_name, cm.region, cm.market,
        row_number() over (
            partition by c.source_sheet, c.invoice_no, c.stock_code, c.product_description,
                         c.quantity, c.unit_price, c.invoice_datetime, c.customer_id, c.source_country
            order by c.source_row)                      as dup_rank
    from coded c
    left join country_map cm on cm.source_country = c.source_country
)
select
    * exclude (dup_rank),
    dup_rank > 1                                         as is_exact_duplicate,
    case
        when source_sheet = '{overlap_sheet}' and invoice_datetime >= timestamp '{overlap_start}'
            then 'Sheet overlap duplicate'
        when dup_rank > 1 then 'Exact duplicate line'
        when line_type = 'Test record' then 'Test record'
        when transaction_type = 'Sale' and quantity < 0 and unit_price = 0
            then 'Inventory write-off'
        when transaction_type = 'Sale' and unit_price = 0 then 'Zero-price line'
        else null
    end                                                  as exclusion_reason
from flagged
"""


def transform_silver(bronze: pd.DataFrame, maps: dict[str, pd.DataFrame]) -> pd.DataFrame:
    con = duckdb.connect()
    con.register("bronze", bronze)
    for name, frame in maps.items():
        con.register(name, frame)

    sql = SILVER_SQL.format(overlap_sheet=SHEET_OVERLAP_SHEET, overlap_start=SHEET_OVERLAP_START)
    silver = con.sql(sql).df()

    unmapped_codes = silver.loc[silver.line_type.isna(), "stock_code"].unique()
    if len(unmapped_codes):
        raise UnmappedValueError(f"stock codes without a class: {sorted(unmapped_codes)[:20]}")
    unmapped_countries = silver.loc[silver.country_name.isna(), "source_country"].unique()
    if len(unmapped_countries):
        raise UnmappedValueError(f"countries without a mapping: {sorted(unmapped_countries)}")

    silver["product_category"] = _classify_products(con, silver)
    silver = silver.sort_values(["source_sheet", "source_row"], ignore_index=True)
    silver.insert(0, "sales_line_id", range(1, len(silver) + 1))
    return silver


def build_silver(settings: Settings) -> pd.DataFrame:
    bronze = pd.read_parquet(settings.path("bronze") / "online_retail_lines.parquet")
    silver = transform_silver(bronze, load_mappings(settings))
    out = settings.path("silver") / "sales_lines.parquet"
    silver.to_parquet(out, index=False)
    log.info("silver written: %d rows (%d excluded) -> %s",
             len(silver), silver.exclusion_reason.notna().sum(), rel(out))
    return silver


def _classify_products(con: duckdb.DuckDBPyConnection, silver: pd.DataFrame) -> pd.Series:
    """First matching keyword rule wins; non-merchandise lines take their line type."""
    descriptions = pd.DataFrame({"d": silver["product_description"].dropna().str.upper().unique()})
    con.register("descriptions", descriptions)
    lookup = con.sql("""
        select d, (select product_category from category_rules r
                   where regexp_matches(d, r.pattern) order by priority limit 1) as cat
        from descriptions
    """).df().set_index("d")["cat"]
    cat = silver["product_description"].str.upper().map(lookup).fillna("Other / Unclassified")
    return cat.where(silver["is_merchandise"].astype(bool), "Non-merchandise")
