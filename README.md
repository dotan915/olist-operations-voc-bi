# Olist Marketplace Operations, Delivery SLA & Voice of Customer

This Power BI case study tracks **99,092 orders**, **R$13.54M GMV**, and **14,254 AI-classified reviews** to identify where delivery performance broke down and which teams should address recurring complaints. The reporting window is January 2017 through August 2018.

[Download the Power BI report (23.4 MB)](https://github.com/dotan915/olist-operations-voc-bi/releases/download/v1.0.0/olist_ops_voc_bi.pbix) · [90-second demo](docs/olist_demo_90s.mp4) · [Full case study](docs/case_study.md)

## Dashboard preview

[![Executive Overview dashboard with marketplace GMV and delivery SLA](powerbi/screenshots/executive_overview.png)](powerbi/screenshots/executive_overview.png)

<p>
  <a href="powerbi/screenshots/operations_sla_what_if.png"><img src="powerbi/screenshots/operations_sla_what_if.png" width="49%" alt="Operations, seller SLA, and the delivery improvement simulator"></a>
  <a href="powerbi/screenshots/ai_voice_of_customer.png"><img src="powerbi/screenshots/ai_voice_of_customer.png" width="49%" alt="Voice of Customer dashboard with complaint categories and review details"></a>
</p>

[Operations and What-if](powerbi/screenshots/operations_sla_what_if.png) · [Voice of Customer](powerbi/screenshots/ai_voice_of_customer.png) · [Vietnamese subtitles](docs/olist_demo_90s.vi.srt)

## Key findings

- **Prioritize Rio de Janeiro and São Paulo after the March SLA breach.** March 2018 on-time delivery fell to **81.04%** against a **92%** target. RJ and SP accounted for **578 of 1,328 late deliveries (43.52%)**. Pilot changes to handoff and transit in RJ, where **34.49%** of deliveries with valid dates were late.
- **Test whether fewer late deliveries improve ratings.** Among rated deliveries with valid dates, **62.42%** of late orders received 1–2 stars versus **9.25%** of on-time orders. A scenario with 20% fewer late orders and a 12% assumed take rate estimates **R$11,389.25** in protected marketplace revenue. Validate the estimate with a comparable control group.
- **Separate carrier and fulfillment issues in bed, bath, and table.** Of **1,628 classified reviews** in the category, **487** concerned delivery delays, **465** concerned wrong or missing items, and **413** concerned product quality or listing mismatches. Track carrier and warehouse interventions separately.
- **Capture a structured reason for low ratings.** The classifier covered all **14,254** eligible text reviews. Another **8,238** retained 1–3 star reviews had no text. Test a short reason menu to measure how much coverage it adds.

[Evidence queries](sql_profiling/02_portfolio_evidence.sql) · [Full case study](docs/case_study.md)

## Data traps and how the model handles them

| Data issue | Observed evidence | Design response |
| --- | --- | --- |
| Item-to-payment fan-out | R$617,471.64 phantom GMV, up 4.543% at full-history grain | Aggregate items and payments separately before joining at order grain. |
| Geolocation duplication | 1,000,163 rows over 19,015 ZIP prefixes | Reduce geolocation to one row per prefix before enriching dimensions. |
| Duplicate review associations | 547 orders have multiple reviews | Retain the latest review per order and use `order_id` for AI enrichment. |
| Category gaps | 610 products lack a category and two categories lack translations | Normalize missing and translated categories in staging. |
| Partial boundary months | Four orders in September 2016 and 16 in September 2018 | Default comparative analysis to the complete-month window. |
| SLA milestone anomalies | Eight delivered orders have missing or invalid customer delivery data | Validate timestamps and make the ambiguous bucket explicit. |

**65 dbt data tests passed.** All **24 Power BI KPI comparisons** matched PostgreSQL across three reporting scopes. [dbt lineage](powerbi/screenshots/dbt_dag.png) · [Star schema](powerbi/screenshots/star_schema.png) · [Reconciliation](qa_and_validation/reconciliation_report.md) · [Release QA evidence](qa_and_validation/pre_release_qa_checklist.md)

## AI evaluation

| Classification approach | Accuracy | Macro-F1 |
| --- | ---: | ---: |
| Portuguese regex baseline | 50.67% | 44.85% |
| DeepSeek V4 Pro with Prompt v1 | 92.00% | 90.15% |
| DeepSeek V4 Pro with Prompt v2 | 95.33% | 93.40% |
| Gemini 4 Hydrogen with batch Prompt v2 | 98.00% | 97.16% |

Scores measure agreement with the same 150 AI-assisted reference labels. The sample lacked independent human adjudication, and Prompt v2 was refined using V1 errors from this sample. [Error analysis and model provenance](docs/ai_error_analysis.md)

Data source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). This case study adapts the dataset for the dashboard, reference sample, and metrics. [Data dictionary](docs/data_dictionary.md) · [Metric dictionary](docs/metric_dictionary.md)

## Local setup

1. Download the nine CSVs from the [Olist dataset on Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) and extract them into `data/raw/`.
2. Create an `olist_bi` database in PostgreSQL 16. Copy `.env.example` to `.env` and fill in the local connection settings. For the project instance, use `127.0.0.1:55432`.
3. From the project root on Windows, use Python 3.11 or later to run:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe scripts/00_load_raw_to_postgres.py
   ```

The loader reads each CSV in batches of 10,000 and copies rows into PostgreSQL. It checks row counts and ZIP-code prefixes in one transaction. Rerunning it refreshes the raw tables while preserving their identities and any dependent dbt views.

## Stakeholders

| Stakeholder | Decision | Report |
| --- | --- | --- |
| Marketplace leadership | Identify markets and categories missing growth or delivery targets. | Executive Overview |
| Logistics and seller operations | Prioritize late-dispatch sellers and estimate the effect of fewer late deliveries. | Operations, Seller SLA & What-If Simulator |
| Customer experience | Route recurring complaints to the teams responsible and inspect the underlying reviews. | AI Voice of Customer & Root Cause |

## Verified raw load

The PostgreSQL 16 load was run twice against the Kaggle archive. Every persisted row count matched an independent CSV count.

| Raw table | CSV rows | PostgreSQL rows | ZIP prefixes starting with zero |
| --- | ---: | ---: | ---: |
| `raw.orders` | 99,441 | 99,441 | - |
| `raw.order_items` | 112,650 | 112,650 | - |
| `raw.order_payments` | 103,886 | 103,886 | - |
| `raw.order_reviews` | 99,224 | 99,224 | - |
| `raw.customers` | 99,441 | 99,441 | 23,995 |
| `raw.sellers` | 3,095 | 3,095 | 1,027 |
| `raw.products` | 32,951 | 32,951 | - |
| `raw.geolocation` | 1,000,163 | 1,000,163 | 245,733 |
| `raw.category_translation` | 71 | 71 | - |

## dbt build

From the project root, run:

```powershell
.\.venv\Scripts\python.exe scripts/run_dbt.py seed
.\.venv\Scripts\python.exe scripts/run_dbt.py run
.\.venv\Scripts\python.exe scripts/run_dbt.py test
.\.venv\Scripts\python.exe scripts/run_dbt.py docs generate
.\.venv\Scripts\python.exe scripts/run_dbt.py docs serve --host 127.0.0.1 --port 8091
```

The first build creates the empty enrichment source for Phase 3. After loading 14,375 AI classifications, the dbt build and all 65 data tests passed on PostgreSQL. The raw items, order fact, and line-item fact each total **13,591,643.70 BRL** in GMV across the full source history, with a difference of **0.00 BRL**.

The monthly seed uses the preceding complete month's observed GMV as a benchmark. January 2017 anchors the series to its own observed GMV. The SLA and rating targets are the plan's illustrative benchmarks of 92% and 4.20. The eighth root-cause dimension row is `not_classified` and covers orders without an AI classification.

Product tiers start at 1 kg or 5,000 cm3 for Medium, 5 kg or 30,000 cm3 for Large, and 20 kg or 100,000 cm3 for Bulky. The larger of the weight tier and volume tier applies. A missing weight and volume leaves the tier empty.

The `Not Delivered` bucket covers orders without usable actual and estimated delivery milestones, including 8 orders marked delivered.

[SQL profiling results](sql_profiling/profiling_findings.md)

[dbt lineage screenshot](powerbi/screenshots/dbt_dag.png)

## Review classification

The [reference labels](ai_enrichment/reference_labels_150.csv) identify the 150-review evaluation sample using anonymized IDs. See the [reproduction instructions](ai_enrichment/labeling_guide.md#reproduce-the-saved-evaluation-sample) and [evaluation results](docs/ai_error_analysis.md).

## Power BI report

Open the [editable PBIP project](powerbi/olist_ops_voc_bi.pbip) in Power BI Desktop after preparing the local data below. The pages cover executive KPIs, seller and delivery operations with a What-if simulator, and customer review root causes with the original Portuguese text. The default report window is January 2017 through August 2018.

[Executive Overview](powerbi/screenshots/executive_overview.png) · [Operations and What-if](powerbi/screenshots/operations_sla_what_if.png) · [Voice of Customer](powerbi/screenshots/ai_voice_of_customer.png) · [Desktop Model View](powerbi/screenshots/model_view.png) · [Star schema diagram](powerbi/screenshots/star_schema.png)

On a new checkout, build the project and export the local snapshot after running dbt.

```powershell
.\.venv\Scripts\python.exe powerbi/build_project.py --refresh-snapshot
```

With an existing report, run `python powerbi/build_project.py --snapshot-only` from the project environment to export updated data, then refresh the imported model in Desktop. For a direct import from PostgreSQL, set the `OlistSourceMode` Power Query parameter to `PostgreSQL` and supply the local database credentials in Desktop. The default `Snapshot` mode imports the same dbt marts through local CSV files that Git ignores.

Date and customer dimensions filter both facts in one direction. Product and seller selections apply to line amounts and filter order measures through distinct matching order IDs. A multi-category order can appear in more than one category, so category review counts should not be summed. The monthly target seed represents marketplace-wide benchmarks, and the GMV card shows variance only at that scope. The scenario estimates use the observed rating gap between late and on-time orders, with a default 20% late-order reduction and 12% marketplace take rate.

The reopened PBIX matched PostgreSQL for all 24 KPI comparisons and passed all five What-if cases. Desktop QA verified selecting and clearing the Delivery delay bar. Performance Analyzer recorded wall-clock visual refresh spans of 613 ms, 292 ms, and 1,025 ms across the three pages. All required release QA checks passed. [Reconciliation results](qa_and_validation/reconciliation_report.md) · [Pre-release QA and evidence](qa_and_validation/pre_release_qa_checklist.md)
