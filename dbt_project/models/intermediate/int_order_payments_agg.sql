with totals_by_type as (
    select
        order_id,
        payment_type,
        sum(payment_value) as payment_value,
        count(*) as payment_row_count,
        max(payment_installments) as max_installments
    from {{ ref('stg_order_payments') }}
    group by order_id, payment_type
),
ranked as (
    select *,
        row_number() over (
            partition by order_id
            order by payment_value desc nulls last, payment_type
        ) as type_rank
    from totals_by_type
)
select
    order_id,
    sum(payment_value) as total_payment_value,
    sum(payment_row_count)::bigint as payment_row_count,
    max(max_installments) as max_installments,
    max(payment_type) filter (where type_rank = 1) as primary_payment_type
from ranked
group by order_id
