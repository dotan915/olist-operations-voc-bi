select
    product_id,
    coalesce(nullif(lower(btrim(product_category_name)), ''), 'uncategorized') as product_category_name,
    product_name_lenght::numeric::integer as product_name_length,
    product_description_lenght::numeric::integer as product_description_length,
    product_photos_qty::numeric::integer as product_photos_qty,
    product_weight_g::numeric::integer as product_weight_g,
    product_length_cm::numeric::integer as product_length_cm,
    product_height_cm::numeric::integer as product_height_cm,
    product_width_cm::numeric::integer as product_width_cm
from {{ source('raw', 'products') }}
