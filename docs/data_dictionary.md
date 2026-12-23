# Olist data dictionary

The dbt marts use Brazilian reais (BRL) and calendar dates at purchase grain. The default Power BI window covers January 2017 through August 2018.

| Table | Grain | Key | Role |
| --- | --- | --- | --- |
| `marts.fact_orders` | One row per order | `order_id` | Order value, status, delivery milestones, customer review and AI label |
| `marts.fact_order_items` | One row per order line | `order_item_sk` | Item price, freight, product, seller and dispatch status |
| `marts.dim_date` | One row per calendar day | `date_key` | Purchase dates, reporting months and complete-window flag |
| `marts.dim_customer` | One row per unique customer | `customer_unique_id` | Latest observed purchase address, state and region |
| `marts.dim_product` | One row per product | `product_id` | Portuguese and English category, product dimensions and size tier |
| `marts.dim_seller` | One row per seller | `seller_id` | Seller state, region and ZIP-level coordinates |
| `marts.dim_issue_root_cause` | One row per label | `root_cause_key` | Seven complaint categories plus `not_classified` |
| `marts.fact_monthly_targets` | One row per complete reporting month | `target_date_key` | GMV benchmark, 92% on-time target and 4.20 rating target |

## Fields that affect interpretation

| Field | Definition |
| --- | --- |
| `order_purchase_date_key` | Purchase date encoded as an integer `YYYYMMDD` in both facts. |
| `is_complete_analysis_window` | True for calendar dates between `2017-01-01` and `2018-08-31`, inclusive. |
| `total_item_value`, `price` | Merchandise value at order and order-line grain, respectively. |
| `total_freight_value`, `freight_value` | Freight charged at order and order-line grain, respectively. |
| `delay_days` | Actual delivery date minus estimated delivery date in calendar days. Missing or invalid timestamps produce a null. |
| `is_late_delivery` | True when the order is delivered and `delay_days` is greater than zero. |
| `delay_bucket` | On-Time, 1–3 Days Late, 4–7 Days Late, 8–14 Days Late, Over 14 Days Late, or Not Delivered. The last bucket also covers unusable milestones. |
| `is_seller_late_dispatch` | True when the recorded carrier handoff follows the order line’s seller shipping limit. |
| `review_score`, `has_review_comment` | Score and text availability from the retained latest review per order. |
| `root_cause_key`, `ai_response_model` | Primary complaint label and the exact model used for that order. Unclassified rows use `not_classified`. |

Date and customer dimensions filter both facts in one direction. Seller and product dimensions filter the line fact. Order-level measures apply those selections through distinct matching order IDs. An order that contains two categories can appear in both categories’ review counts. [Power BI star schema](../powerbi/screenshots/star_schema.png)
