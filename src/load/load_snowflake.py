import snowflake.connector
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv
import os

load_dotenv()

def get_snowflake_conn():
    return snowflake.connector.connect(
        account   = os.getenv("SNOWFLAKE_ACCOUNT"),
        user      = os.getenv("SNOWFLAKE_USER"),
        password  = os.getenv("SNOWFLAKE_PASSWORD"),
        warehouse = "retail_wh",
        database  = "retail_dw",
        schema    = "raw"
    )

# Tablas a cargar con sus archivos
OLIST_FILES = {
    "orders":               "olist_orders_dataset.csv",
    "order_items":          "olist_order_items_dataset.csv",
    "order_payments":       "olist_order_payments_dataset.csv",
    "order_reviews":        "olist_order_reviews_dataset.csv",
    "customers":            "olist_customers_dataset.csv",
    "products":             "olist_products_dataset.csv",
    "sellers":              "olist_sellers_dataset.csv",
    "geolocation":          "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

def create_raw_tables(cursor):
    """
    En Snowflake puedes crear tablas con tipos de datos flexibles.
    VARIANT = JSON, TEXT = string sin límite de longitud.
    """
    print("► Creando tablas en raw...")

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.orders (
            order_id                        TEXT,
            customer_id                     TEXT,
            order_status                    TEXT,
            order_purchase_timestamp        TEXT,
            order_approved_at               TEXT,
            order_delivered_carrier_date    TEXT,
            order_delivered_customer_date   TEXT,
            order_estimated_delivery_date   TEXT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.order_items (
            order_id            TEXT,
            order_item_id       NUMBER,
            product_id          TEXT,
            seller_id           TEXT,
            shipping_limit_date TEXT,
            price               FLOAT,
            freight_value       FLOAT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.customers (
            customer_id              TEXT,
            customer_unique_id       TEXT,
            customer_zip_code_prefix TEXT,
            customer_city            TEXT,
            customer_state           TEXT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.products (
            product_id                   TEXT,
            product_category_name        TEXT,
            product_name_lenght          NUMBER,
            product_description_lenght   NUMBER,
            product_photos_qty           NUMBER,
            product_weight_g             FLOAT,
            product_length_cm            FLOAT,
            product_height_cm            FLOAT,
            product_width_cm             FLOAT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.sellers (
            seller_id              TEXT,
            seller_zip_code_prefix TEXT,
            seller_city            TEXT,
            seller_state           TEXT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.order_reviews (
            review_id               TEXT,
            order_id                TEXT,
            review_score            NUMBER,
            review_comment_title    TEXT,
            review_comment_message  TEXT,
            review_creation_date    TEXT,
            review_answer_timestamp TEXT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.category_translation (
            product_category_name         TEXT,
            product_category_name_english TEXT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.exchange_rates (
            rate_date         TEXT,
            base_currency     TEXT,
            target_currency   TEXT,
            rate              FLOAT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.order_payments (
            order_id             TEXT,
            payment_sequential   NUMBER,
            payment_type         TEXT,
            payment_installments NUMBER,
            payment_value        FLOAT
        )
    """)

    cursor.execute("""
        CREATE OR REPLACE TABLE raw.geolocation (
            geolocation_zip_code_prefix TEXT,
            geolocation_lat             FLOAT,
            geolocation_lng             FLOAT,
            geolocation_city            TEXT,
            geolocation_state           TEXT
        )
    """)

    print("   ✓ Tablas creadas\n")

def table_already_loaded(cursor, table_name: str) -> bool:
    """
    Verifica si la tabla ya tiene datos.
    Si tiene filas, la saltamos para no duplicar.
    """
    try:
        result = cursor.execute(
            f"SELECT COUNT(*) FROM raw.{table_name}"
        ).fetchone()
        count = result[0]
        if count > 0:
            print(f"  ⏭️  {table_name} ya tiene {count:,} filas, saltando...")
            return True
        return False
    except Exception:
        return False  # tabla no existe, hay que cargarla
    

def upload_and_load(cursor, table_name: str, filepath: Path):
    """
    Snowflake load en 2 pasos:
    1. PUT: sube el archivo al stage interno
    2. COPY INTO: carga del stage a la tabla
    """
    print(f"  Cargando {filepath.name}...", end=" ")

    # Si ya tiene datos, no recargar
    if table_already_loaded(cursor, table_name):
        return
    
    # PUT sube el archivo comprimido automáticamente
    cursor.execute(f"PUT file://{filepath.absolute()} @raw.csv_stage AUTO_COMPRESS=TRUE")

    # COPY INTO carga del stage a la tabla
    cursor.execute(f"""
        COPY INTO raw.{table_name}
        FROM @raw.csv_stage/{filepath.name}.gz
        FILE_FORMAT = (
            TYPE = 'CSV'
            FIELD_OPTIONALLY_ENCLOSED_BY = '"'
            SKIP_HEADER = 1
            NULL_IF = ('', 'NULL', 'null')
            EMPTY_FIELD_AS_NULL = TRUE
        )
        ON_ERROR = 'CONTINUE'  -- registra errores pero no para la carga
    """)

    # Ver cuántas filas se cargaron
    result = cursor.execute(
        f"SELECT COUNT(*) FROM raw.{table_name}"
    ).fetchone()
    print(f"✓ {result[0]:,} filas")

def main():
    conn   = get_snowflake_conn()
    cursor = conn.cursor()

    print("=== Cargando datos a Snowflake RAW ===\n")

    # Usar el warehouse de cómputo
    cursor.execute("USE WAREHOUSE retail_wh")
    cursor.execute("USE DATABASE retail_dw")

    # Crear tablas
    create_raw_tables(cursor)

    # Cargar CSVs de Olist
    print("► Cargando archivos Olist:")
    olist_dir = Path("data/raw/olist")
    for table_name, filename in OLIST_FILES.items():
        upload_and_load(cursor, table_name, olist_dir / filename)

    # Cargar exchange rates
    print("\n► Cargando exchange rates:")
    import json
    rates_records = []
    for json_file in Path("data/raw/exchange_rates").glob("rates_*.json"):
        with open(json_file) as f:
            data = json.load(f)
        rates_records.append({
            "rate_date":       data["time_last_update_utc"][:10],
            "base_currency":   "BRL",
            "target_currency": "USD",
            "rate":            data["rates"]["USD"]
        })

    df_rates = pd.DataFrame(rates_records)
    # Para DataFrames pequeños, escribir directo es más simple que PUT/COPY
    from snowflake.connector.pandas_tools import write_pandas
    df_rates.columns = [col.upper() for col in df_rates.columns]
    write_pandas(
        conn,
        df_rates,
        "EXCHANGE_RATES",
        schema="RAW",
        database="RETAIL_DW",
        quote_identifiers=False  # no poner comillas → Snowflake usa mayúsculas
    )
    print(f"   ✓ {len(df_rates)} registros de exchange rates")

    cursor.close()
    conn.close()
    print("\n✅ Carga a Snowflake completada")

if __name__ == "__main__":
    main()