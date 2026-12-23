select
    md5(order_id || '-' || order_item_id) as order_item_sk,
    order_id,
    order_item_id::integer as order_item_id,
    product_id,
    seller_id,
    {{ safe_timestamp('shipping_limit_date') }} as shipping_limit_date,
    price::numeric(12, 2) as price,
    freight_value::numeric(12, 2) as freight_value
from {{ source('raw', 'order_items') }}
