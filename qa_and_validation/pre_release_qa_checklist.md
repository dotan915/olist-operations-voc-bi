# Olist pre-release QA

The model checks ran against the local Power BI Desktop model and the dbt marts in PostgreSQL. The reporting window was January 2017 through August 2018.

## Data and edge cases

| Check | Result | Evidence |
| --- | --- | --- |
| SQL–Power BI reconciliation | PASS | 24 of 24 values match at 0.00% across three reporting scopes. |
| Small-state filters | PASS (DAX and SQL) | AP has 68 orders, R$ 13,474.30 GMV, 97.01% on-time delivery, and 8 classified reviews. RR has 44 orders, R$ 7,716.84 GMV, 87.50% on-time delivery, and 9 classified reviews. |
| Review-detail filter | PASS (DAX and SQL) | The delivery delay selection returns 5,019 visible order reviews with original comments. The full classified count is 14,254. |
| What-if options and endpoints | PASS (DAX) | All 11 reduction options and all 13 take-rate options are present. The requested value equals the value used by each of the five test cases. |

## Scenario regression

The previous decimal series did not reliably match the exact upper-end values of 50% and 20%. The two parameter tables now use fixed decimals, and the corrected model was processed in Power BI Desktop.

| Scenario | Late reduction | Take rate | Protected GMV | Estimated platform revenue |
| --- | ---: | ---: | ---: | ---: |
| Zero reduction | 0% | 12% | R$ 0.00 | R$ 0.00 |
| Default | 20% | 12% | R$ 94,910.42 | R$ 11,389.25 |
| Maximum reduction | 50% | 12% | R$ 237,276.04 | R$ 28,473.13 |
| Minimum take rate | 20% | 8% | R$ 94,910.42 | R$ 7,592.83 |
| Maximum take rate | 20% | 20% | R$ 94,910.42 | R$ 18,982.08 |

[What-if DAX regression query](power_bi_what_if_qa.dax)

## Visual and usability review

| Check | Result | Evidence |
| --- | --- | --- |
| Three report pages render | PASS at default slicer settings | [Executive overview](../powerbi/screenshots/executive_overview.png), [Operations and What-if](../powerbi/screenshots/operations_sla_what_if.png), [Voice of Customer](../powerbi/screenshots/ai_voice_of_customer.png). |
| RR page filter and benchmark scope | PASS (rendered QA copy) | The executive page shows 44 orders, 87.5% on-time delivery, and R$7,716.84 GMV. Its GMV card displays the marketplace benchmark scope without a percentage comparison. The all-market comparison remains +5.7%. [RR screenshot](evidence/state_rr.png) |
| What-if at 50% and 12% take rate | PASS (rendered QA copy) | Both selectors and the R$28,473.13 estimated revenue match the verified DAX case. [What-if screenshot](evidence/what_if_50.png) |
| Delivery-delay page filter | PASS (rendered QA copy) | The page shows 5,019 classified reviews, and the visible review detail contains only the selected reason. |
| Click a root-cause bar and inspect the detail grid | PASS | Selecting the Delivery delay bar at the default reporting window changed Classified reviews to **5,019**, matching SQL/DAX. The matrix narrowed to Delivery delay and every detail row visible in the captured grid belonged to Delivery Delay / Not Received. Clearing the selection restored **14,254** classified reviews and mixed causes. [Filter selected](evidence/click_delivery_delay_filtered.png) · [Filter cleared](evidence/click_delivery_delay_cleared.png) |
| Performance Analyzer | PASS | Recorded `Start recording` → `Refresh visuals` → `Stop` → `Export` on all three pages in Power BI Desktop. Every page completed well under the **2,000 ms** wall-clock target (`613 ms`, `292 ms`, and `1,025 ms` parallel wall-clock load; slowest visual `995 ms`). See the Performance Analyzer section below and exported JSON/PNG evidence in `qa_and_validation/evidence/`. |
| PBIX and Desktop model view | PASS | Saved the local `olist_ops_voc_bi.pbix` (23.4 MB) via **File → Save As** while keeping [olist_ops_voc_bi.pbip](../powerbi/olist_ops_voc_bi.pbip) as the editable source. Reopened the `.pbix` in a fresh Power BI Desktop session and verified all three pages and live data loaded ([Page 1](evidence/pbix_reopen_page1_executive.png), [Page 2](evidence/pbix_reopen_page2_operations.png), [Page 3](evidence/pbix_reopen_page3_voc.png)). Captured live Desktop Model View showing all core Fact/Dimension tables, keys, and `1 → *` single-direction relationships: [model_view.png](../powerbi/screenshots/model_view.png). |

The technical visual review removed the clipped duplicate slicer headers, repaired the seller scatter visual, and shortened the root-cause labels so all seven can fit in the heatmap. The latest pass also restricted the GMV variance to marketplace scope. The QA copy applied filters directly through report definitions and used Power BI Desktop to render the results.

The saved PBIX was reopened and queried against its imported data without a refresh. All **24 KPI values** matched a fresh PostgreSQL query and all **five What-if cases** returned the requested parameter values. The saved model returned **R$28,473.13** in estimated platform revenue at 50% late-order reduction and a 12% take rate.

## Automated closeout timings

Representative DAX queries ran on the open local model. The revised report was refreshed in a fresh Power BI Desktop instance, then each page rendered three times through Desktop Bridge at scale 1. Capture time includes rendering, PNG encoding, and transport. Record Performance Analyzer timings separately to evaluate the release threshold.

| Page | DAX first run | DAX median of five repeats | First page capture | Median of two repeat captures |
| --- | ---: | ---: | ---: | ---: |
| Executive Overview | 195.1 ms | 18.2 ms | 407 ms | 748 ms |
| Operations, Seller SLA & What-If | 45.7 ms | 14.5 ms | 5,934 ms | 4,328 ms |
| AI Voice of Customer & Root Cause | 12.9 ms | 5.3 ms | 8,138 ms | 4,074 ms |

The Executive query returned three reconciliation rows, the Operations query returned five simulator scenarios, and the Voice of Customer query returned 20 delivery-delay detail rows.

## Desktop Performance Analyzer results

Recorded in Power BI Desktop (**Optimize → Performance Analyzer → Start recording → Refresh visuals → Stop → Export**) on each page at default slicers (`01/2017–08/2018`). Because visuals refresh concurrently, **wall-clock page load time** (`max(end) − min(start)` across all `Visual Container Lifecycle` events in the exported JSON) is reported separately from the **sum of individual visual durations**.

| Page | Visuals | Wall-clock page load (parallel) | Sum of visual durations | Slowest visual (Total = DAX + Display + Other) | < 2,000 ms target | Evidence |
| --- | ---: | ---: | ---: | --- | :---: | --- |
| Executive Overview | 19 | **613 ms** | 3,955 ms | `Top 8 categories by GMV` (`598 ms` = 464 + 8 + 126 ms) | **PASS** | [JSON](evidence/perf_executive_overview.json), [PNG](evidence/perf_executive_overview.png) |
| Operations, Seller SLA & What-If | 15 | **292 ms** | 2,424 ms | `Seller dispatch performance \| 20+ orders` (`261 ms` JSON / `262 ms` UI = 31 + 34 + 196 ms) | **PASS** | [JSON](evidence/perf_operations_what_if.json), [PNG](evidence/perf_operations_what_if.png) |
| AI Voice of Customer & Root Cause | 12 | **1,025 ms** | 2,093 ms | `Top 10 categories × root cause` (`995 ms` = 902 + 21 + 72 ms) | **PASS** | [JSON](evidence/perf_ai_voice_of_customer.json), [PNG](evidence/perf_ai_voice_of_customer.png) |

**Threshold result:** all three pages passed the 2,000 ms wall-clock threshold. The slowest span was 1,025 ms on the Voice of Customer page. Its root-cause matrix took 995 ms, including 902 ms of DAX query time. Visual lifecycles overlapped, producing summed visual durations of 2,093–3,955 ms across the three pages. The page spans and slowest visual durations were independently recalculated from the saved JSON events.

## Release QA status

All required release checks passed. [Download the Power BI report (23.4 MB)](https://github.com/dotan915/olist-operations-voc-bi/releases/download/v1.0.0/olist_ops_voc_bi.pbix).

[Reconciliation results](reconciliation_report.md)
