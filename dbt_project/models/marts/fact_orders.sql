with order_values as (
    select
        o.*,
        c.customer_unique_id,
        d.date_key as order_purchase_date_key,
        coalesce(d.is_complete_analysis_window, false) as is_complete_analysis_window,
        coalesce(a.primary_root_cause, 'not_classified') as root_cause_key,
        coalesce(i.item_count, 0) as item_count,
        coalesce(i.seller_count, 0) as seller_count,
        coalesce(i.total_item_value, 0)::numeric(14, 2) as total_item_value,
        coalesce(i.total_freight_value, 0)::numeric(14, 2) as total_freight_value,
        i.min_shipping_limit_date,
        coalesce(i.has_late_seller_dispatch, false) as has_late_seller_dispatch,
        coalesce(p.total_payment_value, 0)::numeric(14, 2) as total_payment_value,
        coalesce(p.payment_row_count, 0) as payment_row_count,
        p.primary_payment_type,
        p.max_installments,
        r.review_id,
        r.review_score,
        r.review_comment_message,
        coalesce(a.sentiment, 'not_classified') as ai_sentiment,
        a.severity_score as ai_severity_score,
        a.short_english_summary as ai_short_summary,
        coalesce(a.response_model, 'not_classified') as ai_response_model
    from {{ ref('stg_orders') }} as o
    left join {{ ref('stg_customers') }} as c using (customer_id)
    left join {{ ref('dim_date') }} as d on d.full_date = o.order_purchase_timestamp::date
    left join {{ ref('int_order_items_agg') }} as i using (order_id)
    left join {{ ref('int_order_payments_agg') }} as p using (order_id)
    left join {{ ref('stg_order_reviews') }} as r using (order_id)
    left join {{ source('raw', 'ai_review_enrichment') }} as a using (order_id)
),
metrics as (
    select
        *,
        total_item_value + total_freight_value as total_order_value,
        total_payment_value - (total_item_value + total_freight_value) as payment_diff,
        case when order_approved_at >= order_purchase_timestamp
             then extract(epoch from order_approved_at - order_purchase_timestamp) / 3600
        end as approval_hours,
        case when order_delivered_carrier_date >= order_approved_at
             then extract(epoch from order_delivered_carrier_date - order_approved_at) / 86400
        end as seller_handover_days,
        case when order_delivered_customer_date >= order_delivered_carrier_date
             then extract(epoch from order_delivered_customer_date - order_delivered_carrier_date) / 86400
        end as carrier_transit_days,
        case when order_delivered_customer_date >= order_purchase_timestamp
             then extract(epoch from order_delivered_customer_date - order_purchase_timestamp) / 86400
        end as actual_delivery_days,
        case when order_estimated_delivery_date >= order_purchase_timestamp
             then extract(epoch from order_estimated_delivery_date - order_purchase_timestamp) / 86400
        end as estimated_delivery_days,
        case when order_status = 'delivered'
                  and order_delivered_customer_date >= order_purchase_timestamp
                  and order_estimated_delivery_date::date >= order_purchase_timestamp::date
             then order_delivered_customer_date::date - order_estimated_delivery_date::date
        end as delay_days
    from order_values
)
select
    order_id,
    customer_unique_id,
    order_purchase_date_key,
    root_cause_key,
    order_status,
    is_complete_analysis_window,
    item_count,
    seller_count,
    total_item_value,
    total_freight_value,
    total_order_value,
    total_payment_value,
    payment_diff,
    payment_row_count,
    primary_payment_type,
    max_installments,
    min_shipping_limit_date,
    has_late_seller_dispatch,
    approval_hours,
    seller_handover_days,
    carrier_transit_days,
    actual_delivery_days,
    estimated_delivery_days,
    delay_days,
    coalesce(delay_days > 0, false) as is_late_delivery,
    case
        when delay_days is null then 'Not Delivered'
        when delay_days <= 0 then 'On-Time'
        when delay_days <= 3 then '1-3 Days Late'
        when delay_days <= 7 then '4-7 Days Late'
        when delay_days <= 14 then '8-14 Days Late'
        else '>14 Days Late'
    end as delay_bucket,
    review_id,
    review_score,
    review_comment_message,
    review_comment_message is not null as has_review_comment,
    coalesce(review_score in (1, 2), false) as is_low_rating,
    ai_sentiment,
    ai_severity_score,
    ai_short_summary,
    ai_response_model
from metrics
