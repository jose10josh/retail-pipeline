{% macro generate_date_series(start_date, end_date) %}

    {% if target.type == 'postgres' %}

        SELECT
            generate_series(
                '{{ start_date }}'::DATE,
                '{{ end_date }}'::DATE,
                '1 day'::INTERVAL
            )::DATE AS date

    {% elif target.type == 'snowflake' %}

        {#- 
            Calculamos el número de días en Jinja (tiempo de compilación)
            no en SQL (tiempo de ejecución) — GENERATOR necesita constante
        -#}
        {%- set ns = namespace(start=start_date, end=end_date) -%}
        {%- set start = modules.datetime.date(
                start_date[:4] | int,
                start_date[5:7] | int,
                start_date[8:10] | int
        ) -%}
        {%- set end = modules.datetime.date(
                end_date[:4] | int,
                end_date[5:7] | int,
                end_date[8:10] | int
        ) -%}
        {%- set n_days = (end - start).days + 1 -%}

        SELECT
            DATEADD(
                day,
                SEQ4(),
                '{{ start_date }}'::DATE
            ) AS date
        FROM TABLE(GENERATOR(ROWCOUNT => {{ n_days }}))

    {% endif %}

{% endmacro %}