CREATE TABLE IF NOT EXISTS raw.pipeline_control (
    id                  SERIAL PRIMARY KEY,
    pipeline_name       VARCHAR(100) NOT NULL,
    execution_date      TIMESTAMP DEFAULT NOW(),
    watermark_from      TIMESTAMP,
    watermark_to        TIMESTAMP,
    rows_extracted      INTEGER,
    rows_loaded         INTEGER,
    status              VARCHAR(20),  -- 'running', 'success', 'failed'
    error_message       TEXT,
    duration_seconds    NUMERIC(10,2)
);

-- Registro inicial: le decimos al pipeline que la última
-- carga exitosa fue hasta el inicio del dataset
INSERT INTO raw.pipeline_control
    (pipeline_name, watermark_to, status)
VALUES
    ('olist_orders', '2018-08-31 23:59:59', 'success');