with calendar as (
    select day::date as full_date
    from generate_series(timestamp '2016-09-01', timestamp '2018-12-31', interval '1 day') as days(day)
)
select
    to_char(full_date, 'YYYYMMDD')::integer as date_key,
    full_date,
    extract(year from full_date)::integer as year,
    extract(quarter from full_date)::integer as quarter,
    extract(month from full_date)::integer as month,
    to_char(full_date, 'FMMonth') as month_name,
    to_char(full_date, 'YYYY-MM') as year_month,
    extract(isodow from full_date)::integer as day_of_week,
    extract(isodow from full_date) in (6, 7) as is_weekend,
    full_date between date '2017-01-01' and date '2018-08-31' as is_complete_analysis_window
from calendar
