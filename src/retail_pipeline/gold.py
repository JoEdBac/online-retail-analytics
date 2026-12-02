"""Gold: star schema for Power BI plus one monthly aggregate used for reconciliation."""
from __future__ import annotations

import duckdb
import pandas as pd

from .config import Settings, get_logger

log = get_logger(__name__)

GOLD_SQL = {
    "dim_date": """
        select
            cast(strftime(d, '%Y%m%d') as integer)        as date_key,
            cast(d as date)                               as date,
            year(d)                                       as year,
            quarter(d)                                    as quarter,
            'Q' || quarter(d) || ' ' || year(d)           as year_quarter,
            month(d)                                      as month_number,
            strftime(d, '%b')                             as month_short,
            strftime(d, '%b %Y')                          as year_month,
            year(d) * 100 + month(d)                      as year_month_key,
            cast(date_trunc('month', d) as date)          as month_start,
            isodow(d)                                     as day_of_week_number,
            strftime(d, '%a')                             as day_of_week,
            isodow(d) >= 6                                as is_weekend
        from range((select date_trunc('day', min(invoice_datetime)) from gold_lines),
                   (select date_trunc('day', max(invoice_datetime)) + interval 1 day from gold_lines),
                   interval 1 day) t(d)
    """,
    "dim_country": """
        select row_number() over (order by country_name)::integer as country_key,
               country_name, region, market
        from (select distinct country_name, region, market from gold_lines)
    """,
    "dim_product": """
        with desc_counts as (
            select stock_code, product_description, count(*) n
            from gold_lines where product_description is not null
            group by 1, 2
        ),
        descs as (
            select *, row_number() over (partition by stock_code
                                         order by n desc, product_description) rk
            from desc_counts
        ),
        codes as (
            select stock_code, any_value(line_type) line_type,
                   bool_or(is_merchandise) is_merchandise,
                   mode(product_category) product_category,
                   count(distinct product_description) description_variants
            from gold_lines group by 1
        )
        select row_number() over (order by c.stock_code)::integer as product_key,
               c.stock_code,
               coalesce(d.product_description, '(no description) ' || c.stock_code) as product_description,
               c.product_category, c.line_type, c.is_merchandise, c.description_variants
        from codes c left join descs d on d.stock_code = c.stock_code and d.rk = 1
    """,
    "dim_customer": """
        with sales as (
            select customer_id, invoice_no, invoice_datetime, country_name, line_amount
            from gold_lines
            where customer_id is not null and transaction_type = 'Sale' and is_merchandise
        ),
        orders as (
            select customer_id, invoice_no, min(invoice_datetime) dt, sum(line_amount) amt
            from sales group by 1, 2
        ),
        home_counts as (
            select customer_id, country_name, count(*) n
            from gold_lines where customer_id is not null group by 1, 2
        ),
        home as (
            select *, row_number() over (partition by customer_id order by n desc, country_name) rk
            from home_counts
        ),
        stats as (
            select customer_id,
                   cast(min(dt) as date) first_order_date,
                   cast(max(dt) as date) last_order_date,
                   count(*) lifetime_orders,
                   round(sum(amt), 2) lifetime_gross_sales
            from orders group by 1
        ),
        everyone as (
            select h.customer_id, s.first_order_date, s.last_order_date,
                   coalesce(s.lifetime_orders, 0) lifetime_orders,
                   coalesce(s.lifetime_gross_sales, 0) lifetime_gross_sales
            from home h left join stats s using (customer_id)
            where h.rk = 1
        ),
        rfm as (
            select s.*,
                   date_diff('day', s.last_order_date, (select max(cast(dt as date)) from orders)) recency_days,
                   -- Percentile bands, not ntile: ntile splits tied customers (e.g. the 1,618 one-order
                   -- customers) across scores by row order, which made segments non-reproducible.
                   least(5, 1 + floor(5 * percent_rank() over (partition by s.lifetime_orders > 0
                       order by date_diff('day', s.last_order_date, (select max(cast(dt as date)) from orders)) desc)))::integer r_score,
                   least(5, 1 + floor(5 * percent_rank() over (partition by s.lifetime_orders > 0
                       order by s.lifetime_orders)))::integer f_score,
                   least(5, 1 + floor(5 * percent_rank() over (partition by s.lifetime_orders > 0
                       order by s.lifetime_gross_sales)))::integer m_score
            from everyone s
        )
        select row_number() over (order by r.customer_id)::integer as customer_key,
               r.customer_id,
               'C' || r.customer_id::varchar as customer_label,
               h.country_name as home_country,
               r.first_order_date,
               cast(date_trunc('month', r.first_order_date) as date) as cohort_month,
               r.last_order_date, r.lifetime_orders, r.lifetime_gross_sales, r.recency_days,
               r.r_score, r.f_score, r.m_score,
               case
                   when r.lifetime_orders = 0 then 'Returns only'
                   when r.r_score >= 4 and r.f_score >= 4 then 'Champions'
                   when r.r_score >= 3 and r.f_score >= 3 then 'Loyal'
                   when r.r_score >= 4 and r.f_score <= 2 then 'New / Promising'
                   when r.r_score <= 2 and r.f_score >= 3 then 'At Risk'
                   when r.r_score <= 2 and r.f_score <= 2 then 'Lapsed'
                   else 'Needs Attention'
               end as rfm_segment
        from rfm r join home h on h.customer_id = r.customer_id and h.rk = 1
        union all
        select -1, null, 'Guest / not recorded', 'Unknown', null, null, null, null, null, null,
               null, null, null, 'Guest / not recorded'
    """,
    "fact_sales": """
        select
            l.sales_line_id,
            l.invoice_no,
            l.transaction_type,
            cast(strftime(l.invoice_datetime, '%Y%m%d') as integer) as date_key,
            l.invoice_datetime,
            coalesce(c.customer_key, -1)                          as customer_key,
            p.product_key,
            g.country_key,
            l.quantity,
            l.unit_price,
            l.line_amount,
            case when l.transaction_type = 'Sale' and l.is_merchandise
                 then l.line_amount else 0 end                     as gross_sales_amount,
            case when l.transaction_type = 'Cancellation' and l.is_merchandise
                 then -l.line_amount else 0 end                    as returns_amount,
            case when l.transaction_type = 'Sale' and l.is_merchandise
                 then l.quantity else 0 end                        as units_sold
        from gold_lines l
        join dim_product p on p.stock_code = l.stock_code
        join dim_country g on g.country_name = l.country_name
        left join dim_customer c on c.customer_id = l.customer_id
    """,
    "agg_monthly_category_country": """
        select d.year_month_key, d.year_month, p.product_category, g.country_name, g.market,
               count(distinct case when f.gross_sales_amount <> 0 then f.invoice_no end) as orders,
               round(sum(f.gross_sales_amount), 2) as gross_sales,
               round(sum(f.returns_amount), 2) as returns,
               round(sum(f.gross_sales_amount) - sum(f.returns_amount), 2) as net_sales,
               sum(f.units_sold) as units_sold
        from fact_sales f
        join dim_date d using (date_key)
        join dim_product p using (product_key)
        join dim_country g using (country_key)
        group by all
    """,
}

BUILD_ORDER = ["dim_date", "dim_country", "dim_product", "dim_customer", "fact_sales",
               "agg_monthly_category_country"]


def build_tables(gold_lines: pd.DataFrame) -> dict[str, pd.DataFrame]:
    con = duckdb.connect()
    con.register("gold_lines", gold_lines)
    tables: dict[str, pd.DataFrame] = {}
    for name in BUILD_ORDER:
        df = con.sql(GOLD_SQL[name]).df()
        con.register(name, df)
        tables[name] = df
    return tables


def build_gold(settings: Settings) -> dict[str, pd.DataFrame]:
    silver = pd.read_parquet(settings.path("silver") / "sales_lines.parquet")
    gold_lines = silver[silver["exclusion_reason"].isna()].copy()
    log.info("gold input: %d of %d silver lines", len(gold_lines), len(silver))
    tables = build_tables(gold_lines)
    out_dir = settings.path("gold")
    for name, df in tables.items():
        df.to_parquet(out_dir / f"{name}.parquet", index=False)
        log.info("gold %-30s %9d rows", name, len(df))
    return tables
