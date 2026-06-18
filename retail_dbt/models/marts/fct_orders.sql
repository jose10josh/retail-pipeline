-- models/marts/fct_orders.sql
WITH orders AS (
    SELECT * FROM {{ ref('stg_orders') }}
),

items AS (
    SELECT * FROM {{ ref('stg_order_items') }}
),

-- Tipo de cambio más reciente disponible
exchange_rate AS (
    SELECT rate
    FROM {{ source('raw', 'exchange_rates') }}
    ORDER BY rate_date DESC
    LIMIT 1
),

joined AS (
    SELECT
        -- Claves
        o.order_id,
        o.customer_id,
        i.seller_id,
        i.product_id,
        i.order_item_id,

        -- Foreign keys a dimensiones
        TO_CHAR(
            o.order_purchase_timestamp, 'YYYYMMDD'
        )::INT                                      AS purchase_date_id,
        TO_CHAR(
            o.order_delivered_customer_date, 'YYYYMMDD'
        )::INT                                      AS delivery_date_id,

        -- Fechas completas
        o.order_purchase_timestamp,
        o.order_delivered_customer_date,
        o.order_estimated_delivery_date,
        o.order_status,

        -- Métricas en BRL
        i.price                                     AS item_price_brl,
        i.freight_value                             AS freight_brl,
        i.total_item_value                          AS total_item_brl,

        -- Conversión a USD
        ROUND(
            (i.price * er.rate)::NUMERIC, 2
        )                                           AS item_price_usd,
        ROUND(
            (i.freight_value * er.rate)::NUMERIC, 2
        )                                           AS freight_usd,
        ROUND(
            (i.total_item_value * er.rate)::NUMERIC, 2
        )                                           AS total_item_usd,

        -- Métricas de tiempo
        CASE
            WHEN o.order_delivered_customer_date IS NOT NULL
            THEN EXTRACT(DAY FROM (
                o.order_delivered_customer_date
                - o.order_purchase_timestamp
            ))::INT
            ELSE NULL
        END                                         AS days_to_deliver,

        -- ¿Llegó a tiempo?
        CASE
            WHEN o.order_delivered_customer_date IS NOT NULL
                 AND o.order_estimated_delivery_date IS NOT NULL
            THEN o.order_delivered_customer_date
                 <= o.order_estimated_delivery_date
            ELSE NULL
        END                                         AS delivered_on_time

    FROM orders o
    JOIN items i
        ON o.order_id = i.order_id
    CROSS JOIN exchange_rate er
),

final AS (
    SELECT
        order_id,
        customer_id,
        seller_id,
        product_id,
        order_item_id,
        purchase_date_id,
        delivery_date_id,
        order_purchase_timestamp,
        order_delivered_customer_date,
        order_estimated_delivery_date,
        order_status,
        item_price_brl,
        freight_brl,
        total_item_brl,
        item_price_usd,
        freight_usd,
        total_item_usd,
        delivered_on_time,
        -- Corregir days_to_deliver = 0 (error de captura en fuente)
        CASE
            WHEN days_to_deliver = 0 THEN NULL
            ELSE days_to_deliver
        END AS days_to_deliver
    FROM joined
)

SELECT * FROM final