-- models/staging/stg_products.sql
WITH source AS (
    SELECT * FROM {{ source('raw', 'products') }}
),

deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY product_id
            ORDER BY product_id
        ) AS rn
    FROM source
)

SELECT
    product_id,
    COALESCE(product_category_name, 'unknown') AS product_category_name,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
FROM deduped
WHERE rn = 1