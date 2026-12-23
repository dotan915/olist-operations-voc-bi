select
    s.seller_id,
    s.seller_zip_code_prefix,
    s.seller_city,
    s.seller_state,
    {{ brazil_region('s.seller_state') }} as seller_region,
    g.geolocation_lat as seller_lat,
    g.geolocation_lng as seller_lng
from {{ ref('stg_sellers') }} as s
left join {{ ref('stg_geolocation') }} as g
    on s.seller_zip_code_prefix = g.geolocation_zip_code_prefix
