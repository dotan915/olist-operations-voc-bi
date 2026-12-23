-- 1. Repeat-purchase rate
with orders_per_customer as (
    select c.customer_unique_id, count(distinct o.order_id) as order_count
    from raw.orders as o
    join raw.customers as c using (customer_id)
    group by c.customer_unique_id
)
select
    count(*) as unique_customers,
    count(*) filter (where order_count > 1) as repeat_customers,
    round(100.0 * count(*) filter (where order_count > 1) / nullif(count(*), 0), 4)
        as repeat_purchase_pct
from orders_per_customer;

-- 2. GMV inflation from the item-to-payment fan-out
with item_gmv as (
    select sum(price::numeric(12, 2)) as brl
    from raw.order_items
),
joined_gmv as (
    select sum(i.price::numeric(12, 2)) as brl
    from raw.order_items as i
    join raw.order_payments as p using (order_id)
)
select
    item_gmv.brl as actual_item_gmv_brl,
    joined_gmv.brl as joined_item_gmv_brl,
    joined_gmv.brl - item_gmv.brl as inflation_brl,
    round(100 * (joined_gmv.brl - item_gmv.brl) / nullif(item_gmv.brl, 0), 4)
        as inflation_pct
from item_gmv cross join joined_gmv;

-- 3. Multiple geolocation rows per ZIP prefix
select
    count(*) as geolocation_rows,
    count(distinct geolocation_zip_code_prefix) as distinct_zip_prefixes,
    count(*) - count(distinct geolocation_zip_code_prefix) as extra_rows
from raw.geolocation;

-- 4. Review keys with more than one association
with orders_with_multiple_reviews as (
    select order_id
    from raw.order_reviews
    where order_id is not null
    group by order_id
    having count(*) > 1
),
reviews_with_multiple_orders as (
    select review_id
    from raw.order_reviews
    where review_id is not null
    group by review_id
    having count(distinct order_id) > 1
)
select
    (select count(*) from orders_with_multiple_reviews) as orders_with_multiple_reviews,
    (select count(*) from reviews_with_multiple_orders) as review_ids_with_multiple_orders;

-- 5. Missing product categories and Portuguese-to-English translations
select
    count(distinct p.product_id) filter (where p.product_category_name is null)
        as products_without_category,
    count(distinct p.product_category_name)
        filter (where ct.product_category_name is null) as categories_without_translation,
    string_agg(distinct p.product_category_name, ', ' order by p.product_category_name)
        filter (where ct.product_category_name is null) as missing_translations
from raw.products as p
left join raw.category_translation as ct using (product_category_name);

-- 6. Monthly order coverage and complete reporting window
with purchases as (
    select date_trunc(
        'month',
        case when pg_input_is_valid(order_purchase_timestamp, 'timestamp without time zone')
            then order_purchase_timestamp::timestamp end
    )::date as purchase_month
    from raw.orders
)
select
    purchase_month,
    count(*) as orders,
    coalesce(purchase_month between date '2017-01-01' and date '2018-08-01', false)
        as complete_analysis_window
from purchases
group by purchase_month
order by purchase_month nulls last;

-- 7. Invalid or inconsistent delivery milestones among delivered orders
with delivered as (
    select
        case when pg_input_is_valid(order_purchase_timestamp, 'timestamp without time zone')
            then order_purchase_timestamp::timestamp end as purchased_at,
        case when pg_input_is_valid(order_approved_at, 'timestamp without time zone')
            then order_approved_at::timestamp end as approved_at,
        case when pg_input_is_valid(order_delivered_carrier_date, 'timestamp without time zone')
            then order_delivered_carrier_date::timestamp end as carrier_at,
        case when pg_input_is_valid(order_delivered_customer_date, 'timestamp without time zone')
            then order_delivered_customer_date::timestamp end as delivered_at
    from raw.orders
    where lower(btrim(order_status)) = 'delivered'
)
select
    count(*) as delivered_orders,
    count(*) filter (where delivered_at is null) as missing_or_invalid_customer_delivery,
    count(*) filter (where delivered_at < purchased_at) as delivered_before_purchase,
    count(*) filter (where carrier_at < approved_at) as carrier_before_approval,
    count(*) filter (
        where delivered_at is null or delivered_at < purchased_at or carrier_at < approved_at
    ) as orders_with_any_of_the_above
from delivered;

-- 8. Raw review volume and LLM eligibility
with review_scope as (
    select
        count(*) as total_reviews,
        count(*) filter (where review_comment_message ~ '[^[:space:]]') as reviews_with_text,
        count(*) filter (
            where review_comment_message ~ '[^[:space:]]' and review_score in ('1', '2', '3')
        ) as eligible_reviews
    from raw.order_reviews
)
select
    *,
    round(100.0 * (total_reviews - eligible_reviews) / nullif(total_reviews, 0), 4)
        as reduction_vs_all_reviews_pct,
    round(100.0 * (reviews_with_text - eligible_reviews) / nullif(reviews_with_text, 0), 4)
        as reduction_vs_text_reviews_pct
from review_scope;
