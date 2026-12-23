with totals as (
    select
        (select coalesce(sum(total_item_value), 0) from {{ ref('fact_orders') }}) as order_gmv,
        (select coalesce(sum(price), 0) from {{ ref('fact_order_items') }}) as item_gmv
)
select order_gmv, item_gmv, order_gmv - item_gmv as difference_brl
from totals
where abs(order_gmv - item_gmv) > 0.01
