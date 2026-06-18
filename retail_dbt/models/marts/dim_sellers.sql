-- models/marts/dim_sellers.sql
SELECT
    seller_id,
    zip_code,
    city,
    state
FROM {{ ref('stg_sellers') }}