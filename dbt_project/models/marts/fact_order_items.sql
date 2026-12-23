select
    i.order_item_sk,
    i.order_id,
    i.order_item_id,
    i.product_id,
    i.seller_id,
    c.customer_unique_id,
    to_char(o.order_purchase_timestamp, 'YYYYMMDD')::integer as order_purchase_date_key,
    o.order_status,
    i.price,
    i.freight_value,
    i.freight_value / nullif(i.price, 0) as freight_ratio,
    coalesce(o.order_delivered_carrier_date > i.shipping_limit_date, false) as is_seller_late_dispatch
from {{ ref('stg_order_items') }} as i
left join {{ ref('stg_orders') }} as o using (order_id)
left join {{ ref('stg_customers') }} as c using (customer_id)
