# SQL–Power BI reconciliation

**All 24 KPI comparisons passed** with a 0.00% relative difference at the displayed precision.

The PostgreSQL query ran independently on the dbt marts. The DAX query ran against the refreshed Olist Power BI Desktop model after the What-if parameter fix. Both used the complete analysis window and the two specified monthly slices. Category, seller, and region filters were clear.

Counts matched exactly, BRL values matched to the cent, and rate and score comparisons used an absolute tolerance of 0.000000001 for representation differences. Relative differences use the absolute unrounded difference divided by the PostgreSQL value.

| Scope | KPI | PostgreSQL | Power BI | Difference | Status |
| --- | --- | ---: | ---: | ---: | --- |
| 2017-01 to 2018-08 | Total orders | 99,092 | 99,092 | 0.00% | PASS |
| 2017-01 to 2018-08 | Delivered orders | 96,211 | 96,211 | 0.00% | PASS |
| 2017-01 to 2018-08 | GMV | R$ 13,541,712.78 | R$ 13,541,712.78 | 0.00% | PASS |
| 2017-01 to 2018-08 | Total freight | R$ 2,244,490.79 | R$ 2,244,490.79 | 0.00% | PASS |
| 2017-01 to 2018-08 | On-time delivery | 93.21% | 93.21% | 0.00% | PASS |
| 2017-01 to 2018-08 | Average review score | 4.0886 | 4.0886 | 0.00% | PASS |
| 2017-01 to 2018-08 | Low rating rate (1–2★) | 14.63% | 14.63% | 0.00% | PASS |
| 2017-01 to 2018-08 | AI-classified reviews | 14,254 | 14,254 | 0.00% | PASS |
| 2017-11 | Total orders | 7,544 | 7,544 | 0.00% | PASS |
| 2017-11 | Delivered orders | 7,289 | 7,289 | 0.00% | PASS |
| 2017-11 | GMV | R$ 1,010,271.37 | R$ 1,010,271.37 | 0.00% | PASS |
| 2017-11 | Total freight | R$ 168,872.40 | R$ 168,872.40 | 0.00% | PASS |
| 2017-11 | On-time delivery | 87.60% | 87.60% | 0.00% | PASS |
| 2017-11 | Average review score | 3.9107 | 3.9107 | 0.00% | PASS |
| 2017-11 | Low rating rate (1–2★) | 18.77% | 18.77% | 0.00% | PASS |
| 2017-11 | AI-classified reviews | 1,299 | 1,299 | 0.00% | PASS |
| 2018-03 | Total orders | 7,211 | 7,211 | 0.00% | PASS |
| 2018-03 | Delivered orders | 7,003 | 7,003 | 0.00% | PASS |
| 2018-03 | GMV | R$ 983,213.44 | R$ 983,213.44 | 0.00% | PASS |
| 2018-03 | Total freight | R$ 171,913.38 | R$ 171,913.38 | 0.00% | PASS |
| 2018-03 | On-time delivery | 81.04% | 81.04% | 0.00% | PASS |
| 2018-03 | Average review score | 3.7529 | 3.7529 | 0.00% | PASS |
| 2018-03 | Low rating rate (1–2★) | 22.79% | 22.79% | 0.00% | PASS |
| 2018-03 | AI-classified reviews | 1,482 | 1,482 | 0.00% | PASS |

[PostgreSQL query](sql_pbi_reconciliation.sql) · [Power BI DAX query](power_bi_reconciliation.dax) · [Pre-release QA](pre_release_qa_checklist.md)
