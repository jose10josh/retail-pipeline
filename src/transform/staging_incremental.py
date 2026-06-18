import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy import types as sa_types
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
    """
    Reutilizamos la tabla pipeline_control para staging también.
    Staging procesa hasta donde raw cargó exitosamente.
    """
    result = pd.read_sql("""
        SELECT watermark_to
        FROM raw.pipeline_control
        WHERE pipeline_name = 'staging_orders'
          AND status = 'success'
        ORDER BY execution_date DESC
        LIMIT 1
    """, engine)

    if result.empty:
        # Primera vez: procesar desde el inicio del dataset
        return datetime(2018, 8, 31, 23, 59, 59)

    return pd.to_datetime(result["watermark_to"].iloc[0])

def get_raw_watermark(engine) -> datetime:
    """
    ¿Hasta qué fecha cargó raw exitosamente?
    Staging no debe adelantarse a raw.
    """
    result = pd.read_sql("""
        SELECT watermark_to
        FROM raw.pipeline_control
        WHERE pipeline_name = 'olist_orders'
          AND status = 'success'
        ORDER BY execution_date DESC
        LIMIT 1
    """, engine)

    if result.empty:
        raise Exception("Raw no tiene ejecuciones exitosas. Corre primero el pipeline de extracción.")

    return pd.to_datetime(result["watermark_to"].iloc[0])

def stage_new_orders(engine, watermark_from: datetime, watermark_to: datetime):
    """
    Procesa solo las órdenes nuevas desde el último watermark de staging.
    """
    print(f"  Procesando órdenes desde {watermark_from.date()} hasta {watermark_to.date()}")

    # Leer SOLO los registros nuevos de raw
    df = pd.read_sql("""
        SELECT *
        FROM raw.orders
        WHERE order_purchase_timestamp > %(from)s
          AND order_purchase_timestamp <= %(to)s
    """, engine, params={"from": watermark_from, "to": watermark_to})

    if df.empty:
        print("  ℹ️  No hay órdenes nuevas para procesar en staging")
        return 0

    # ── Aplicar misma lógica de limpieza que staging.py ──────
    date_cols = [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date"
    ]
    for col in date_cols:
        df[col] = pd.to_datetime(df[col], errors="coerce")

    # Deduplicar
    df = df.drop_duplicates(subset=["order_id"])

    # Filtrar status inválidos
    valid_statuses = {
        "delivered", "shipped", "canceled",
        "processing", "invoiced", "unavailable", "approved", "created"
    }
    df = df[df["order_status"].isin(valid_statuses)]

    # ── UPSERT: actualizar si existe, insertar si no existe ───
    # Esto es crítico: una orden puede aparecer en raw como "shipped"
    # hoy y mañana llegar como "delivered". Necesitamos actualizar,
    # no duplicar.
    with engine.begin() as conn:
        # Eliminar versión anterior de estas órdenes si existía
        order_ids = df["order_id"].tolist()
        conn.execute(text("""
            DELETE FROM staging.orders
            WHERE order_id = ANY(:ids)
        """), {"ids": order_ids})

        # Insertar versión actualizada
        date_dtype = {col: sa_types.TIMESTAMP() for col in date_cols}
        df.to_sql("orders", con=conn, schema="staging",
                  if_exists="append", index=False,
                  dtype=date_dtype)

    print(f"  ✓ {len(df)} órdenes procesadas en staging")
    return len(df)

def stage_new_order_items(engine, watermark_from: datetime, watermark_to: datetime):
    """
    Procesa ítems de las órdenes nuevas.
    Los unimos por order_id para mantener consistencia con orders.
    """
    df = pd.read_sql("""
        SELECT i.*
        FROM raw.order_items i
        JOIN raw.orders o ON i.order_id = o.order_id
        WHERE o.order_purchase_timestamp > %(from)s
          AND o.order_purchase_timestamp <= %(to)s
    """, engine, params={"from": watermark_from, "to": watermark_to})

    if df.empty:
        return 0

    df["shipping_limit_date"] = pd.to_datetime(
        df["shipping_limit_date"], errors="coerce"
    )
    df = df.drop_duplicates(subset=["order_id", "order_item_id"])
    df = df[df["price"] > 0]

    with engine.begin() as conn:
        order_ids = df["order_id"].tolist()
        conn.execute(text("""
            DELETE FROM staging.order_items
            WHERE order_id = ANY(:ids)
        """), {"ids": order_ids})

        df.to_sql("order_items", con=conn, schema="staging",
                  if_exists="append", index=False,
                  dtype={"shipping_limit_date": sa_types.TIMESTAMP()})

    print(f"  ✓ {len(df)} ítems procesados en staging")
    return len(df)

def register_staging_run(engine, status: str,
                          watermark_from: datetime,
                          watermark_to: datetime,
                          rows: int = 0,
                          error: str = None):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO raw.pipeline_control
                (pipeline_name, watermark_from, watermark_to,
                 rows_loaded, status, error_message)
            VALUES
                ('staging_orders', :from, :to, :rows, :status, :error)
        """), {
            "from":   watermark_from,
            "to":     watermark_to,
            "rows":   rows,
            "status": status,
            "error":  error
        })

def main():
    engine = get_engine()

    print("=== Staging Incremental ===\n")

    # ── Verificar que raw está adelante de staging ────────────
    staging_watermark = get_last_watermark(engine)
    raw_watermark     = get_raw_watermark(engine)

    if staging_watermark >= raw_watermark:
        print("✅ Staging ya está al día con raw. Nada que procesar.")
        return

    print(f"  Staging watermark: {staging_watermark.date()}")
    print(f"  Raw watermark:     {raw_watermark.date()}")
    print(f"  Días a procesar:   {(raw_watermark - staging_watermark).days}\n")

    try:
        print("► Staging: orders")
        rows = stage_new_orders(engine, staging_watermark, raw_watermark)

        print("► Staging: order_items")
        stage_new_order_items(engine, staging_watermark, raw_watermark)

        register_staging_run(
            engine, "success",
            staging_watermark, raw_watermark, rows
        )
        print("\n✅ Staging incremental completado")

    except Exception as e:
        register_staging_run(
            engine, "failed",
            staging_watermark, raw_watermark,
            error=str(e)
        )
        raise

if __name__ == "__main__":
    main()