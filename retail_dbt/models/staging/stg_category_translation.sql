-- models/staging/stg_category_translation.sql
SELECT
    product_category_name,
    product_category_name_english
FROM {{ source('raw', 'category_translation') }}