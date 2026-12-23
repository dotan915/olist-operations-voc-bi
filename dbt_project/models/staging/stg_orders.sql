select
    order_id,
    customer_id,
    lower(btrim(order_status)) as order_status,
    {{ safe_timestamp('order_purchase_timestamp') }} as order_purchase_timestamp,
    {{ safe_timestamp('order_approved_at') }} as order_approved_at,
    {{ safe_timestamp('order_delivered_carrier_date') }} as order_delivered_carrier_date,
    {{ safe_timestamp('order_delivered_customer_date') }} as order_delivered_customer_date,
    {{ safe_timestamp('order_estimated_delivery_date') }} as order_estimated_delivery_date
from {{ source('raw', 'orders') }}
