with sized as (
    select
        *,
        product_length_cm::bigint * product_height_cm * product_width_cm as volume_cm3
    from {{ ref('stg_products') }}
)
select
    p.product_id,
    p.product_category_name as category_name_pt,
    t.product_category_name_english as category_name_en,
    p.product_weight_g,
    p.volume_cm3,
    case
        when p.product_weight_g is null and p.volume_cm3 is null then null
        when p.product_weight_g >= 20000 or p.volume_cm3 >= 100000 then 'Bulky'
        when p.product_weight_g >= 5000 or p.volume_cm3 >= 30000 then 'Large'
        when p.product_weight_g >= 1000 or p.volume_cm3 >= 5000 then 'Medium'
        else 'Small'
    end as size_tier
from sized as p
left join {{ ref('stg_category_translation') }} as t using (product_category_name)
