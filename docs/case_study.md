# Olist marketplace operations and voice of customer

This case study connects 99,092 orders, R$13.54 million in merchandise value, and 14,254 classifiable review comments to delivery performance and customer issues from January 2017 through August 2018. [Download the Power BI report (23.4 MB)](https://github.com/dotan915/olist-operations-voc-bi/releases/download/v1.0.0/olist_ops_voc_bi.pbix) · [Editable dashboard project](../powerbi/olist_ops_voc_bi.pbip) · [Release QA status](../qa_and_validation/pre_release_qa_checklist.md)

| Audience | Decision | Report page |
| --- | --- | --- |
| Marketplace leadership | Identify months, states, and categories that need attention | [Executive Overview](../powerbi/screenshots/executive_overview.png) |
| Logistics and seller operations | Prioritize dispatch and delivery pilots, then estimate their potential effect | [Operations and What-if](../powerbi/screenshots/operations_sla_what_if.png) |
| Customer experience | Route recurring complaints and inspect the underlying Portuguese review | [Voice of Customer](../powerbi/screenshots/ai_voice_of_customer.png) |

Nine Olist CSVs load into PostgreSQL. dbt standardizes the source tables and builds order and line facts. The dashboard joins review classifications by order and uses shared dimensions to filter each fact independently. [dbt lineage](../powerbi/screenshots/dbt_dag.png) · [Desktop Model View](../powerbi/screenshots/model_view.png) · [Star schema](../powerbi/screenshots/star_schema.png)

## Findings and recommended tests

1. **Prioritize Rio de Janeiro and São Paulo after the March SLA breach.** March 2018 on-time delivery was **81.04%**, against a **92%** benchmark. RJ and SP contributed **578 of 1,328 late deliveries** with usable milestones, or **43.52%**. Of those late orders, 253 retained comments were classified under delivery delay. RJ had the higher late rate among valid delivered orders, **34.49%** versus **9.42%** in SP. Start an RJ handoff and transit pilot, and track SP separately because its order volume creates material exposure even at a lower late rate.
2. **Test whether fewer late deliveries improve ratings.** Among delivered orders with valid milestones and a rating, **62.42%** of late orders received 1–2 stars compared with **9.25%** of on-time orders. Mean ratings were **2.27** and **4.29**, respectively. The default What-if scenario, a 20% reduction in late deliveries at a 12% assumed take rate, estimates **R$94,910.42** in protected GMV and **R$11,389.25** in marketplace revenue. Test against a comparable control before using those estimates to justify rollout.
3. **Treat shipping and fulfillment as separate issues in bed, bath, and table.** The category had **1,628 classified reviews**, including **487 delivery-delay**, **465 wrong-or-missing-item**, and **413 quality-mismatch** labels. Review a sample with warehouse and logistics leads, then track fulfillment and carrier changes against their respective complaint counts per 1,000 category orders.
4. **Add a structured reason to low-rating reviews.** The model classified every eligible comment in the reporting window. Only **14,254 of 22,492** retained 1–3 star reviews included text, leaving **8,238** reviews outside the text classifier’s coverage. Test a short reason menu and measure completion, coverage, and the mix of complaint categories.

[Reconciliation](../qa_and_validation/reconciliation_report.md) · [PostgreSQL evidence queries](../sql_profiling/02_portfolio_evidence.sql) · [What-if regression and release QA](../qa_and_validation/pre_release_qa_checklist.md)

## Engineering highlights

| Data issue | Observed evidence | Design response |
| --- | --- | --- |
| Item-to-payment fan-out | R$617,471.64 phantom GMV, up 4.543% at full-history grain | Aggregate items and payments separately before joining at order grain. |
| Geolocation duplication | 1,000,163 rows over 19,015 ZIP prefixes | Reduce geolocation to one row per prefix before enriching dimensions. |
| Duplicate review associations | 547 orders have multiple reviews | Retain the latest review per order and use `order_id` for AI enrichment. |
| Category gaps | 610 products lack a category and two categories lack translations | Normalize missing and translated categories in staging. |
| Partial boundary months | Four orders in September 2016 and 16 in September 2018 | Default comparative analysis to the complete-month window. |
| SLA milestone anomalies | Eight delivered orders have missing or invalid customer delivery data | Validate timestamps and make the ambiguous bucket explicit. |

The current pipeline passed **65 dbt data tests**. Power BI matched PostgreSQL for **24 of 24 comparisons at 0.00% displayed difference**, covering eight KPIs across three reporting scopes. [Profiling details](../sql_profiling/profiling_findings.md) · [Reconciliation details](../qa_and_validation/reconciliation_report.md)

| Classification approach | Accuracy | Macro-F1 |
| --- | ---: | ---: |
| Portuguese regex baseline | 50.67% | 44.85% |
| DeepSeek V4 Pro with Prompt v1 | 92.00% | 90.15% |
| DeepSeek V4 Pro with Prompt v2 | 95.33% | 93.40% |
| Gemini 4 Hydrogen with batch Prompt v2 | 98.00% | 97.16% |

Scores measure agreement with the same 150 AI-assisted reference labels. The sample lacked independent human adjudication, and Prompt v2 was refined using V1 errors from this sample. Prompt v2 added examples for shipment absence, missing line items, and product mismatch. The full-history classification export contains **14,375** eligible orders, and `ai_response_model` records the provider or model responsible for each result. [Error analysis and model provenance](ai_error_analysis.md)

The dataset covers historical Brazilian orders from 2016 to 2018. The 3.12% observed repeat-purchase rate and available shipment and review data make operations a better fit than LTV analysis. The scenario uses an assumed commission, since the source contains no platform take rate or margin data. [Data dictionary](data_dictionary.md) · [Metric dictionary](metric_dictionary.md)

## 90-second walkthrough

The video uses verified Power BI screenshots, English narration, and selectable English and Vietnamese captions. [Watch the walkthrough](olist_demo_90s.mp4) · [Download Vietnamese subtitles](olist_demo_90s.vi.srt)

| Time | Screen | Finding |
| --- | --- | --- |
| 0:00–0:24 | Executive Overview | Across 99,092 orders, GMV reached R$13.54 million. On-time delivery was 93.21% overall and 81.04% in March 2018. Rio de Janeiro and São Paulo accounted for 578 of the 1,328 March late deliveries with usable milestones. |
| 0:24–0:49 | Operations and What-if | Low ratings affected 62.42% of rated late deliveries and 9.25% of rated on-time deliveries. A scenario with 50% fewer late deliveries and a 12% assumed take rate estimates R$28,473.13 in protected platform revenue. |
| 0:49–1:05 | Voice of Customer | Bed, bath, and table had 487 reviews labeled delivery delay and 465 labeled wrong or missing item. The labels support separate carrier and warehouse reviews. |
| 1:05–1:30 | Star schema, dbt lineage, and reconciliation | Separate order and line facts prevent double-counting. The raw line-to-payment join inflates GMV by 4.543%. DeepSeek v2 reached 93.40% Macro-F1 on 150 reference labels. All 24 KPI comparisons and all 65 dbt data tests passed. |

## Interview notes

1. **Why operations instead of RFM?** Only 2,997 of 96,096 customers bought more than once. Delivery milestones and review comments offer stronger evidence for fulfillment and experience decisions in this sample.
2. **How does fan-out inflate GMV?** A multi-line order with multiple payments generates every line–payment pair in a raw join. I aggregate each side to one row per order, and I test that line and order totals reconcile independently.
3. **Why two fact tables?** SLA, reviews, and order count depend on order grain. Product mix and dispatch depend on line grain. Shared date and customer dimensions filter both facts, and category or seller filters reach order metrics through distinct order IDs.
4. **Why classify only 1–3 star reviews with text?** They give the complaint taxonomy usable evidence. The current window has 14,254 such comments, and the same 150 reference labels support a baseline and model comparison.
5. **Which errors shape the prompt?** Shipment absence and a missing item can both look like non-delivery. Prompt v2 gives examples of whole-order, line-item, and description issues. Audit the remaining disagreements against fixed reference labels.
6. **How is What-if interpreted?** Multiply the reduction in late orders by the observed rating-rate gap, average order value, and assumed take rate. A comparable pilot is the next step to validate the estimate.
7. **How do you know the dashboard matches the database?** An independent SQL query and a live Power BI DAX query run on the same three scopes. The comparison covers eight KPIs per scope, counts match exactly, and money matches to the cent.
8. **What changes for daily production?** Incrementally refresh only affected orders, preserve reproducible model and prompt versions, and monitor classification quality using periodic reviewed samples. Apply schema and freshness checks before refreshing the dashboard.
