select order_id, actual_delivery_days
from {{ ref('fact_orders') }}
where order_status = 'delivered' and actual_delivery_days < 0
