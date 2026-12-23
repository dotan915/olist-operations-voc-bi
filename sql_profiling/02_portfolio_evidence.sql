-- Evidence for the operational findings in docs/portfolio_draft.md.
with reporting_orders as (
    select *
    from marts.fact_orders
    where is_complete_analysis_window
), valid_deliveries as (
    select *
    from reporting_orders
    where order_status = 'delivered' and delay_days is not null
), march_deliveries as (
    select orders.*, customers.customer_state
    from valid_deliveries as orders
    join marts.dim_customer as customers using (customer_unique_id)
    where orders.order_purchase_date_key between 20180301 and 20180331
), march_states as (
    select
        customer_state,
        count(*) as delivered_with_valid_dates,
        count(*) filter (where is_late_delivery) as late_orders,
        count(*) filter (
            where is_late_delivery and root_cause_key = 'delivery_delay'
        ) as late_and_delivery_delay_label
    from march_deliveries
    group by customer_state
    order by late_orders desc, customer_state
    limit 5
), rating_by_sla as (
    select
        is_late_delivery,
        count(*) as delivered_with_valid_dates,
        count(review_score) as rated_orders,
        count(*) filter (where review_score in (1, 2)) as low_ratings,
        avg(review_score) as avg_rating,
        count(*) filter (where root_cause_key = 'delivery_delay') as delivery_delay_labels
    from valid_deliveries
    group by is_late_delivery
), category_orders as (
    select distinct orders.order_id, orders.root_cause_key
    from reporting_orders as orders
    join marts.fact_order_items as items using (order_id)
    join marts.dim_product as products using (product_id)
    where products.category_name_en = 'bed_bath_table'
      and orders.root_cause_key <> 'not_classified'
), category_counts as (
    select root_cause_key, count(*) as reviews
    from category_orders
    group by root_cause_key
), review_coverage as (
    select
        count(*) as orders,
        count(*) filter (where review_score in (1, 2, 3)) as rating_1_to_3,
        count(*) filter (where review_score in (1, 2, 3) and has_review_comment) as eligible_reviews,
        count(*) filter (where root_cause_key <> 'not_classified') as classified_reviews,
        sum(total_item_value) filter (where review_score in (1, 2)) as gmv_at_risk
    from reporting_orders
)
select json_build_object(
    'march_states', (select json_agg(states order by late_orders desc, customer_state) from march_states as states),
    'march_late_orders', (select count(*) from march_deliveries where is_late_delivery),
    'sla_rating', (select json_agg(ratings order by is_late_delivery) from rating_by_sla as ratings),
    'bed_bath_table', (select json_agg(categories order by reviews desc) from category_counts as categories),
    'coverage', (select row_to_json(coverage) from review_coverage as coverage)
) as portfolio_evidence;
