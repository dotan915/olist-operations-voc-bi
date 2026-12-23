# Olist data profiling

Results from PostgreSQL 16 using the nine raw Kaggle CSVs.

## 1. Repeat-purchase rate

| Unique customers | Repeat customers | Repeat purchase pct |
| --- | --- | --- |
| 96096 | 2997 | 3.1188 |

Treat repeat purchasing as dataset context. Use operations and voice-of-customer metrics for the report.

## 2. GMV inflation from the item-to-payment fan-out

| Actual item gmv brl | Joined item gmv brl | Inflation brl | Inflation pct |
| --- | --- | --- | --- |
| 13591643.70 | 14209115.34 | 617471.64 | 4.5430 |

Aggregate item amounts and payments independently to order grain before joining.

## 3. Multiple geolocation rows per ZIP prefix

| Geolocation rows | Distinct zip prefixes | Extra rows |
| --- | --- | --- |
| 1000163 | 19015 | 981148 |

Aggregate coordinates and state to one record per ZIP prefix before joining geographic attributes.

## 4. Review keys with more than one association

| Orders with multiple reviews | Review ids with multiple orders |
| --- | --- |
| 547 | 789 |

Retain the latest review per order. Use the order identifier as the enrichment key.

## 5. Missing product categories and Portuguese-to-English translations

| Products without category | Categories without translation | Missing translations |
| --- | --- | --- |
| 610 | 2 | pc_gamer, portateis_cozinha_e_preparadores_de_alimentos |

Add the missing category translations and an Uncategorized label in staging.

## 6. Monthly order coverage and complete reporting window

| Purchase month | Orders | Complete analysis window |
| --- | --- | --- |
| 2016-09-01 | 4 | False |
| 2016-10-01 | 324 | False |
| 2016-12-01 | 1 | False |
| 2017-01-01 | 800 | True |
| 2017-02-01 | 1780 | True |
| 2017-03-01 | 2682 | True |
| 2017-04-01 | 2404 | True |
| 2017-05-01 | 3700 | True |
| 2017-06-01 | 3245 | True |
| 2017-07-01 | 4026 | True |
| 2017-08-01 | 4331 | True |
| 2017-09-01 | 4285 | True |
| 2017-10-01 | 4631 | True |
| 2017-11-01 | 7544 | True |
| 2017-12-01 | 5673 | True |
| 2018-01-01 | 7269 | True |
| 2018-02-01 | 6728 | True |
| 2018-03-01 | 7211 | True |
| 2018-04-01 | 6939 | True |
| 2018-05-01 | 6873 | True |
| 2018-06-01 | 6167 | True |
| 2018-07-01 | 6292 | True |
| 2018-08-01 | 6512 | True |
| 2018-09-01 | 16 | False |
| 2018-10-01 | 4 | False |

Keep all purchase months in the fact table. Use the plan's January 2017 through August 2018 window as the default filter.

## 7. Invalid or inconsistent delivery milestones among delivered orders

| Delivered orders | Missing or invalid customer delivery | Delivered before purchase | Carrier before approval | Orders with any of the above |
| --- | --- | --- | --- | --- |
| 96478 | 8 | 0 | 1350 | 1358 |

Calculate durations only when both timestamps exist and are in chronological order.

## 8. Raw review volume and LLM eligibility

| Total reviews | Reviews with text | Eligible reviews | Reduction vs all reviews pct | Reduction vs text reviews pct |
| --- | --- | --- | --- | --- |
| 99224 | 40950 | 14445 | 85.4420 | 64.7253 |

Measure eligibility again after staging selects one review per order. The counts below are at raw review grain.
