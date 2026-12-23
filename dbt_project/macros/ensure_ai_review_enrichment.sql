{% macro ensure_ai_review_enrichment() %}
    create table if not exists {{ source('raw', 'ai_review_enrichment') }} (
        order_id text primary key,
        primary_root_cause text not null,
        secondary_root_cause text not null default 'none',
        sentiment text not null check (sentiment in ('negative', 'neutral', 'mixed')),
        severity_score smallint not null check (severity_score between 1 and 5),
        short_english_summary text not null,
        response_model text not null
    );
    alter table {{ source('raw', 'ai_review_enrichment') }}
        add column if not exists response_model text not null default 'unknown';
{% endmacro %}
