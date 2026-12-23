select order_id, review_score
from {{ ref('fact_orders') }}
where review_score not in (1, 2, 3, 4, 5)
