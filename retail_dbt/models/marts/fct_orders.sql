{{
    config(
        materialized='incremental',
        unique_key='order_id || \'-\' || order_item_id::text'
    )
}}

WITH orders AS (
    SELECT * FROM {{ ref('stg_orders') }}
),

items AS (
    SELECT * FROM {{ ref('stg_order_items') }}
),

exchange_rate AS (
    SELECT rate
    FROM {{ source('raw', 'exchange_rates') }}
    ORDER BY rate_date DESC
    LIMIT 1
),

joined AS (
    SELECT
        o.order_id,
        o.customer_id,
        i.seller_id,
        i.product_id,
        i.order_item_id,
        TO_CHAR(
            o.order_purchase_timestamp, 'YYYYMMDD'
        )::INT                                      AS purchase_date_id,
        TO_CHAR(
            o.order_delivered_customer_date, 'YYYYMMDD'
        )::INT                                      AS delivery_date_id,
        o.order_purchase_timestamp,
        o.order_delivered_customer_date,
        o.order_estimated_delivery_date,
        o.order_status,
        i.price                                     AS item_price_brl,
        i.freight_value                             AS freight_brl,
        i.total_item_value                          AS total_item_brl,
        ROUND(
            (i.price * er.rate)::NUMERIC, 2
        )                                           AS item_price_usd,
        ROUND(
            (i.freight_value * er.rate)::NUMERIC, 2
        )                                           AS freight_usd,
        ROUND(
            (i.total_item_value * er.rate)::NUMERIC, 2
        )                                           AS total_item_usd,
        CASE
            WHEN o.order_delivered_customer_date IS NOT NULL
            THEN EXTRACT(DAY FROM (
                o.order_delivered_customer_date
                - o.order_purchase_timestamp
            ))::INT
            ELSE NULL
        END                                         AS days_to_deliver,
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
        CASE
            WHEN days_to_deliver = 0 THEN NULL
            ELSE days_to_deliver
        END AS days_to_deliver
    FROM joined

    -- ─────────────────────────────────────────────────────
    -- CLAVE DEL MODELO INCREMENTAL:
    -- Este bloque solo existe en runs después del primero.
    -- En el primer run dbt ignora esto → full load automático.
    -- En runs siguientes filtra solo filas nuevas.
    -- ─────────────────────────────────────────────────────
    {% if is_incremental() %}
        WHERE o.order_purchase_timestamp > (
            SELECT MAX(order_purchase_timestamp)
            FROM {{ this }}
        )
    {% endif %}
)

SELECT * FROM final