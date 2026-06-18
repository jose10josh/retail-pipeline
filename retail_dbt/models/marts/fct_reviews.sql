-- models/marts/fct_reviews.sql
{{
    config(
        materialized='incremental',
        unique_key='review_id'
    )
}}

WITH reviews AS (
    SELECT * FROM {{ source('raw', 'order_reviews') }}
),

orders AS (
    SELECT order_id, customer_id
    FROM {{ ref('stg_orders') }}
),

final AS (
    SELECT
        r.review_id,
        r.order_id,
        o.customer_id,
        r.review_score,
        r.review_creation_date::TIMESTAMP          AS review_creation_date,
        TO_CHAR(
            r.review_creation_date::TIMESTAMP,
            'YYYYMMDD'
        )::INT                                     AS review_date_id,
        CASE
            WHEN r.review_score >= 4 THEN 'positive'
            WHEN r.review_score =  3 THEN 'neutral'
            ELSE 'negative'
        END                                        AS sentiment,
        CASE
            WHEN r.review_comment_message IS NOT NULL
                 AND LENGTH(TRIM(r.review_comment_message)) > 0
            THEN TRUE
            ELSE FALSE
        END                                        AS has_comment
    FROM reviews r
    JOIN orders o ON r.order_id = o.order_id

    {% if is_incremental() %}
        WHERE r.review_creation_date::TIMESTAMP > (
            SELECT MAX(review_creation_date)
            FROM {{ this }}
        )
    {% endif %}
)

SELECT * FROM final