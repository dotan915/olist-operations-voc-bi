select
    seller_id,
    lpad(btrim(seller_zip_code_prefix), 5, '0') as seller_zip_code_prefix,
    lower(btrim(seller_city)) as seller_city,
    upper(btrim(seller_state)) as seller_state
from {{ source('raw', 'sellers') }}
