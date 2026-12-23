with typed as (
    select
        lpad(btrim(geolocation_zip_code_prefix), 5, '0') as geolocation_zip_code_prefix,
        geolocation_lat::double precision as geolocation_lat,
        geolocation_lng::double precision as geolocation_lng,
        upper(btrim(geolocation_state)) as geolocation_state
    from {{ source('raw', 'geolocation') }}
)
select
    geolocation_zip_code_prefix,
    avg(geolocation_lat) as geolocation_lat,
    avg(geolocation_lng) as geolocation_lng,
    mode() within group (order by geolocation_state) as geolocation_state
from typed
group by geolocation_zip_code_prefix
