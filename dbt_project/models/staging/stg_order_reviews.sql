with typed as (
    select
        review_id,
        order_id,
        review_score::smallint as review_score,
        review_comment_title,
        nullif(regexp_replace(review_comment_message, '^[[:space:]]+|[[:space:]]+$', '', 'g'), '')
            as review_comment_message,
        {{ safe_timestamp('review_creation_date') }} as review_creation_date,
        {{ safe_timestamp('review_answer_timestamp') }} as review_answer_timestamp
    from {{ source('raw', 'order_reviews') }}
),
ranked as (
    select *,
        row_number() over (
            partition by order_id
            order by review_answer_timestamp desc nulls last,
                     review_creation_date desc nulls last,
                     review_id, review_score, review_comment_message, review_comment_title
        ) as review_rank
    from typed
)
select
    review_id,
    order_id,
    review_score,
    review_comment_title,
    review_comment_message,
    review_creation_date,
    review_answer_timestamp
from ranked
where review_rank = 1
