-- models/staging/stg_orders.sql
WITH source AS (
    SELECT * FROM {{ source('raw', 'orders') }}
),

deduped AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY order_purchase_timestamp DESC
        ) AS rn
    FROM source
    WHERE order_status IN (
        'delivered', 'shipped', 'canceled',
        'processing', 'invoiced', 'unavailable', 'approved', 'created'
    )
)

SELECT
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp::TIMESTAMP      AS order_purchase_timestamp,
    order_approved_at::TIMESTAMP             AS order_approved_at,
    order_delivered_carrier_date::TIMESTAMP  AS order_delivered_carrier_date,
    order_delivered_customer_date::TIMESTAMP AS order_delivered_customer_date,
    order_estimated_delivery_date::TIMESTAMP AS order_estimated_delivery_date
FROM deduped
WHERE rn = 1