-- models/staging/stg_sellers.sql
WITH source AS (
    SELECT * FROM {{ source('raw', 'sellers') }}
),

deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY seller_id
            ORDER BY seller_id
        ) AS rn
    FROM source
)

SELECT
    seller_id,
    seller_zip_code_prefix       AS zip_code,
    INITCAP(TRIM(seller_city))   AS city,
    UPPER(TRIM(seller_state))    AS state
FROM deduped
WHERE rn = 1