{% macro generate_schema_name(custom_schema_name, node) -%}

    {%- set default_schema = target.schema -%}

    {%- if custom_schema_name is none -%}
        {{ default_schema }}

    {%- else -%}
        {#- 
            En lugar de marts_staging o marts_marts,
            usamos directamente el nombre del schema del modelo.
            En dev: dbt_dev_staging, dbt_dev_marts
            En prod: staging, marts (exactamente como queremos)
        -#}
        {%- if target.name == 'prod' -%}
            {{ custom_schema_name | trim }}
        {%- else -%}
            {{ default_schema }}_{{ custom_schema_name | trim }}
        {%- endif -%}

    {%- endif -%}

{%- endmacro %}