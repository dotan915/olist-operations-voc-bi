with original as (
    select
        lower(btrim(product_category_name)) as product_category_name,
        lower(btrim(product_category_name_english)) as product_category_name_english
    from {{ source('raw', 'category_translation') }}
),
supplements(product_category_name, product_category_name_english) as (
    values
        ('pc_gamer', 'pc_gamer'),
        ('portateis_cozinha_e_preparadores_de_alimentos', 'portable_kitchen_appliances'),
        ('portateis_cozinha_e_preparadores_de_alimentos_portateis', 'portable_kitchen_appliances'),
        ('uncategorized', 'uncategorized')
)
select product_category_name, product_category_name_english
from original

union all

select s.product_category_name, s.product_category_name_english
from supplements as s
where not exists (
    select 1
    from original as o
    where o.product_category_name = s.product_category_name
)
