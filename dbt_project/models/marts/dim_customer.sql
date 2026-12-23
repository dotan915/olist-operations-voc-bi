with ranked as (
    select
        c.*,
        row_number() over (
            partition by c.customer_unique_id
            order by o.order_purchase_timestamp desc nulls last,
                     o.order_id desc nulls last, c.customer_id
        ) as address_rank
    from {{ ref('stg_customers') }} as c
    left join {{ ref('stg_orders') }} as o using (customer_id)
)
select
    c.customer_unique_id,
    c.customer_zip_code_prefix,
    c.customer_city,
    c.customer_state,
    {{ brazil_region('c.customer_state') }} as customer_region,
    g.geolocation_lat as customer_lat,
    g.geolocation_lng as customer_lng
from ranked as c
left join {{ ref('stg_geolocation') }} as g
    on c.customer_zip_code_prefix = g.geolocation_zip_code_prefix
where c.address_rank = 1
