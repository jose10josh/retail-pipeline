-- Un test en dbt falla cuando la query devuelve filas
-- Esta query devuelve 1 fila si exchange_rates está vacía → test falla
-- Devuelve 0 filas si tiene datos → test pasa

SELECT 1
WHERE NOT EXISTS (
    SELECT 1 FROM {{ source('raw', 'exchange_rates') }}
)