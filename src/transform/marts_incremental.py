import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from datetime import datetime
import os

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

def get_engine():
    return create_engine(DB_URL)

def get_last_watermark(engine) -> datetime:
    result = pd.read_sql("""
        SELECT watermark_to
        FROM raw.pipeline_control
        WHERE pipeline_name = 'marts_fct_orders'
          AND status = 'success'
        ORDER BY execution_date DESC
        LIMIT 1
    """, engine)

    if result.empty:
        return datetime(2018, 8, 31, 23, 59, 59)

    return pd.to_datetime(result["watermark_to"].iloc[0])

def get_staging_watermark(engine) -> datetime:
    result = pd.read_sql("""
        SELECT watermark_to
        FROM raw.pipeline_control
        WHERE pipeline_name = 'staging_orders'
          AND status = 'success'
        ORDER BY execution_date DESC
        LIMIT 1
    """, engine)

    if result.empty:
        raise Exception("Staging no tiene ejecuciones exitosas.")

    return pd.to_datetime(result["watermark_to"].iloc[0])

def build_incremental_fct_orders(engine,
                                  watermark_from: datetime,
                                  watermark_to: datetime):
    """
    Agrega a fct_orders solo las órdenes nuevas desde staging.
    Aplica tipo de cambio y calcula métricas igual que el full load.
    """
    print(f"  Procesando fct_orders desde {watermark_from.date()}")

    # Tipo de cambio más reciente
    rates = pd.read_sql("""
        SELECT rate FROM raw.exchange_rates
        ORDER BY rate_date DESC LIMIT 1
    """, engine)
    usd_rate = rates["rate"].iloc[0]

    # Solo órdenes nuevas desde staging
    df = pd.read_sql("""
        SELECT
            o.order_id,
            o.customer_id,
            i.seller_id,
            i.product_id,
            TO_CHAR(o.order_purchase_timestamp, 'YYYYMMDD')::INT  AS purchase_date_id,
            TO_CHAR(o.order_delivered_customer_date, 'YYYYMMDD')::INT AS delivery_date_id,
            o.order_purchase_timestamp,
            o.order_delivered_customer_date,
            o.order_estimated_delivery_date,
            o.order_status,
            i.order_item_id,
            i.price                    AS item_price_brl,
            i.freight_value            AS freight_brl,
            i.price + i.freight_value  AS total_item_brl,
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                THEN EXTRACT(DAY FROM (
                    o.order_delivered_customer_date - o.order_purchase_timestamp
                ))
                ELSE NULL
            END AS days_to_deliver,
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                     AND o.order_estimated_delivery_date IS NOT NULL
                THEN o.order_delivered_customer_date <= o.order_estimated_delivery_date
                ELSE NULL
            END AS delivered_on_time
        FROM staging.orders o
        JOIN staging.order_items i ON o.order_id = i.order_id
        WHERE o.order_purchase_timestamp > %(from)s
          AND o.order_purchase_timestamp <= %(to)s
    """, engine, params={"from": watermark_from, "to": watermark_to})

    if df.empty:
        print("  ℹ️  No hay datos nuevos para fct_orders")
        return 0

    # Aplicar tipo de cambio
    df["item_price_usd"] = (df["item_price_brl"] * usd_rate).round(2)
    df["freight_usd"]    = (df["freight_brl"]    * usd_rate).round(2)
    df["total_item_usd"] = (df["total_item_brl"] * usd_rate).round(2)

    # Corregir days_to_deliver = 0
    df.loc[df["days_to_deliver"] == 0, "days_to_deliver"] = None

    # UPSERT: eliminar versión anterior e insertar nueva
    with engine.begin() as conn:
        order_ids = df["order_id"].tolist()
        conn.execute(text("""
            DELETE FROM marts.fct_orders
            WHERE order_id = ANY(:ids)
        """), {"ids": order_ids})

        df.to_sql("fct_orders", con=conn, schema="marts",
                  if_exists="append", index=False, chunksize=5000)

    print(f"  ✓ {len(df)} filas agregadas a fct_orders")
    return len(df)

def register_marts_run(engine, status: str,
                        watermark_from: datetime,
                        watermark_to: datetime,
                        rows: int = 0, error: str = None):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO raw.pipeline_control
                (pipeline_name, watermark_from, watermark_to,
                 rows_loaded, status, error_message)
            VALUES
                ('marts_fct_orders', :from, :to, :rows, :status, :error)
        """), {
            "from": watermark_from, "to": watermark_to,
            "rows": rows, "status": status, "error": error
        })

def main():
    engine = get_engine()
    print("=== Marts Incremental ===\n")

    marts_watermark   = get_last_watermark(engine)
    staging_watermark = get_staging_watermark(engine)

    if marts_watermark >= staging_watermark:
        print("✅ Marts ya está al día con staging. Nada que procesar.")
        return

    print(f"  Marts watermark:   {marts_watermark.date()}")
    print(f"  Staging watermark: {staging_watermark.date()}\n")

    try:
        print("► fct_orders incremental")
        rows = build_incremental_fct_orders(
            engine, marts_watermark, staging_watermark
        )

        register_marts_run(
            engine, "success",
            marts_watermark, staging_watermark, rows
        )
        print("\n✅ Marts incremental completado")

    except Exception as e:
        register_marts_run(
            engine, "failed",
            marts_watermark, staging_watermark,
            error=str(e)
        )
        raise

if __name__ == "__main__":
    main()