-- models/staging/stg_order_items.sql
WITH source AS (
    SELECT * FROM {{ source('raw', 'order_items') }}
),

deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id, order_item_id
            ORDER BY shipping_limit_date DESC
        ) AS rn
    FROM source
    WHERE price > 0
)

SELECT
    order_id,
    order_item_id,
    product_id,
    seller_id,
    shipping_limit_date::TIMESTAMP AS shipping_limit_date,
    price,
    freight_value,
    price + freight_value          AS total_item_value
FROM deduped
WHERE rn = 1