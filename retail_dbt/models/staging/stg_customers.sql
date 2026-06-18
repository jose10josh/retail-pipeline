-- models/staging/stg_customers.sql
WITH source AS (
    SELECT * FROM {{ source('raw', 'customers') }}
),

deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY customer_id
            ORDER BY customer_id
        ) AS rn
    FROM source
)

SELECT
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix     AS zip_code,
    INITCAP(TRIM(customer_city)) AS city,
    UPPER(TRIM(customer_state))  AS state
FROM deduped
WHERE rn = 1