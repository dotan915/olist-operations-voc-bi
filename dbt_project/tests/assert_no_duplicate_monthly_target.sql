select year_month, count(*) as row_count
from {{ ref('monthly_targets') }}
group by year_month
having count(*) > 1
