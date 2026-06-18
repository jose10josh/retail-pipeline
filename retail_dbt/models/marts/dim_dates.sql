-- models/marts/dim_dates.sql
-- Usa el macro que genera fechas compatible con PostgreSQL y Snowflake

WITH date_series AS (
    {{ generate_date_series('2016-01-01', '2019-12-31') }}
),

final AS (
    SELECT
        TO_CHAR(date, 'YYYYMMDD')::INT          AS date_id,
        date,
        EXTRACT(YEAR FROM date)::INT             AS year,
        EXTRACT(QUARTER FROM date)::INT          AS quarter,
        'Q' || EXTRACT(QUARTER FROM date)::TEXT  AS quarter_name,
        EXTRACT(MONTH FROM date)::INT            AS month,
        TO_CHAR(date, 'Month')                   AS month_name,
        TO_CHAR(date, 'Mon')                     AS month_name_short,
        EXTRACT(WEEK FROM date)::INT             AS week_of_year,
        EXTRACT(DOW FROM date)::INT              AS day_of_week,
        TO_CHAR(date, 'Day')                     AS day_name,
        TO_CHAR(date, 'YYYY-MM')                 AS year_month,
        CASE
            WHEN EXTRACT(DOW FROM date) IN (0, 6)
            THEN TRUE ELSE FALSE
        END                                      AS is_weekend
    FROM date_series
)

SELECT * FROM final