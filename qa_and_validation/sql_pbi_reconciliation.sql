-- Order-grain benchmarks for the three Power BI reporting scopes.
with reporting_orders as (
    select
        dates.year_month,
        orders.order_status,
        orders.total_item_value,
        orders.total_freight_value,
        orders.is_late_delivery,
        orders.review_score,
        orders.root_cause_key
    from marts.fact_orders as orders
    join marts.dim_date as dates on orders.order_purchase_date_key = dates.date_key
    where dates.is_complete_analysis_window
), scopes (sort_order, scope, year_month) as (
    values
        (1, '2017-01 to 2018-08', null::text),
        (2, '2017-11', '2017-11'),
        (3, '2018-03', '2018-03')
), totals as (
    select
        scopes.sort_order,
        scopes.scope,
        count(orders.year_month) as total_orders,
        count(*) filter (where orders.order_status = 'delivered') as delivered_orders,
        coalesce(sum(orders.total_item_value), 0) as gmv,
        coalesce(sum(orders.total_freight_value), 0) as total_freight,
        count(*) filter (where orders.order_status = 'delivered' and not orders.is_late_delivery) as on_time_orders,
        avg(orders.review_score) as avg_review_score,
        count(orders.review_score) as rated_orders,
        count(*) filter (where orders.review_score in (1, 2)) as low_rating_orders,
        count(*) filter (where orders.root_cause_key <> 'not_classified') as ai_classified_reviews
    from scopes
    left join reporting_orders as orders on scopes.year_month is null or scopes.year_month = orders.year_month
    group by scopes.sort_order, scopes.scope
)
select
    scope,
    total_orders,
    delivered_orders,
    gmv,
    total_freight,
    coalesce(on_time_orders::numeric / nullif(delivered_orders, 0), 0) as on_time_delivery_rate,
    avg_review_score,
    coalesce(low_rating_orders::numeric / nullif(rated_orders, 0), 0) as low_rating_rate,
    ai_classified_reviews
from totals
order by sort_order;
