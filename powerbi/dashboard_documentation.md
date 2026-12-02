# Dashboard guide

Three pages, each answering one question, plus a drill-through page and two tooltip pages. Every page has the same slicers (year, market, region, product category; year defaults to 2011) and an "In brief" panel. Its three sentences are written by DAX from the current selection, so they change with the slicers.

![Executive overview](../docs/images/01_executive_overview.jpg)

## 1. Executive Overview: how did the business do, and where did sales come from?

| Visual | Question it answers |
|---|---|
| KPI tiles: net sales, orders, average order value, active customers, return rate | How big, and better or worse than the same period last year (▲/▼, green = good news, red = bad) |
| Metric picker + "When" line chart | When did it happen? Pick any of the five KPIs; grey is the same month a year earlier |
| "What" category bars | Which product groups carry the business (leader highlighted; right-click to drill through) |
| "Where" region bars and top 8 international countries | Where the sales come from beyond the UK |

## 2. Sales Performance: is growth coming from more orders or bigger orders?

![Sales performance](../docs/images/02_sales_performance.jpg)

| Visual | Question it answers |
|---|---|
| Orders (columns) and average order value (line) by month | Volume vs basket size: in 2011, fewer but bigger orders |
| Category scorecard | Which categories grew (green/red) and which have a returns problem (amber) |
| Where returns come from | Returned £ by category: the rate and the absolute value tell different stories |
| Top 10 products | Which products carry the business |

## 3. Customers & Markets: who is buying, are they coming back, and where?

![Customers and markets](../docs/images/03_customers_markets.jpg)

| Visual | Question it answers |
|---|---|
| Customer tiles | Active, new, returning rate, sales per customer, share of sales from known customers |
| New vs returning by month | Is the base growing or relying on repeat buyers |
| Net sales by RFM segment | Which customers matter most (Champions produce about two-thirds of 2011 net sales) |
| Market scorecard | Region → country → customer drill-down with growth, orders, AOV and return rate |

## Category Detail (drill-through)

Right-click any category bar → Drill through → Category Detail. It shows the category's KPIs, its rank among all categories, its monthly trend, and every product in it (the only list that scrolls, by design: it's the record-level view).

## Tooltip pages

"Tooltip Sales" and "Tooltip Customers" add context on hover: net and gross sales, returns, return rate, orders, AOV, prior-year value and change, and share of the current selection. They're bound to the charts but not yet visually confirmed (see ISSUE-015).

## Interactions worth trying

- Set Year to 2010 or All: the "In brief" text and the trend lines switch to "pick one year to compare" wording, because a full prior year isn't available.
- Switch the metric to Return rate: two spikes show, January and December 2011. Each is a single bulk order cancelled the same day it was placed (see business_metrics.md).
- Set Market to International: every page re-tells the story for non-UK customers.
