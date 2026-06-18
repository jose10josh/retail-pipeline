-- Crear los tres schemas (las tres capas del warehouse)
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS marts;

-- Confirmar
SELECT schema_name FROM information_schema.schemata
WHERE schema_name IN ('raw', 'staging', 'marts');