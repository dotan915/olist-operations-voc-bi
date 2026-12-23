# Olist Marketplace Operations, Delivery SLA & Voice of Customer

This project uses the public Olist Brazilian marketplace dataset to track sales, delivery performance, and customer issues. The source data spans 2016–2018. The default reporting window is January 2017 through August 2018, inclusive.

[Watch the 90-second demo](docs/olist_demo_90s.mp4) · [Read the case study](docs/portfolio_draft.md)

## Dashboard preview

[![Executive Overview dashboard showing R$13.54M GMV, 96,211 delivered orders, and 93.2% on-time delivery](powerbi/screenshots/executive_overview.png)](powerbi/screenshots/executive_overview.png)

[Operations and What-if](powerbi/screenshots/operations_sla_what_if.png) · [Voice of Customer](powerbi/screenshots/ai_voice_of_customer.png) · [Vietnamese subtitles](docs/olist_demo_90s.vi.srt) · [Data dictionary](docs/data_dictionary.md) · [Metric dictionary](docs/metric_dictionary.md)

Data source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). This case study adapts the dataset for the dashboard, reference sample, and metrics.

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
