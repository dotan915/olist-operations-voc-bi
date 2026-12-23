select
    i.order_id,
    count(*) as item_count,
    count(distinct i.seller_id) as seller_count,
    sum(i.price) as total_item_value,
    sum(i.freight_value) as total_freight_value,
    min(i.shipping_limit_date) as min_shipping_limit_date,
    bool_or(coalesce(o.order_delivered_carrier_date > i.shipping_limit_date, false))
        as has_late_seller_dispatch
from {{ ref('stg_order_items') }} as i
left join {{ ref('stg_orders') }} as o using (order_id)
group by i.order_id
