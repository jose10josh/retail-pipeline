import pandas as pd
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv
import time
import os

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

MAX_RETRIES = 3
RETRY_WAIT  = 5  # segundos entre reintentos

def get_engine():
    return create_engine(DB_URL)

# ─────────────────────────────────────────────────────────────
# WATERMARK
# ─────────────────────────────────────────────────────────────

def get_last_watermark(engine, pipeline_name: str) -> datetime:
    """
    Lee la última fecha cargada exitosamente para este pipeline.
    Si no hay registro, usa el inicio del dataset.
    """
    result = pd.read_sql("""
        SELECT watermark_to
        FROM raw.pipeline_control
        WHERE pipeline_name = %(name)s
          AND status = 'success'
        ORDER BY execution_date DESC
        LIMIT 1
    """, engine, params={"name": pipeline_name})

    if result.empty:
        return datetime(2018, 8, 31, 23, 59, 59)

    return pd.to_datetime(result["watermark_to"].iloc[0])

def register_run(engine, pipeline_name: str, status: str,
                 watermark_from: datetime, watermark_to: datetime,
                 rows_extracted: int = 0, rows_loaded: int = 0,
                 error_message: str = None, duration: float = 0):
    """
    Registra el resultado de cada ejecución en pipeline_control.
    Es el log de auditoría del pipeline.
    """
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO raw.pipeline_control
                (pipeline_name, watermark_from, watermark_to,
                 rows_extracted, rows_loaded, status,
                 error_message, duration_seconds)
            VALUES
                (:name, :wm_from, :wm_to,
                 :extracted, :loaded, :status,
                 :error, :duration)
        """), {
            "name":      pipeline_name,
            "wm_from":   watermark_from,
            "wm_to":     watermark_to,
            "extracted": rows_extracted,
            "loaded":    rows_loaded,
            "status":    status,
            "error":     error_message,
            "duration":  duration,
        })

# ─────────────────────────────────────────────────────────────
# CARGA INCREMENTAL CON TRANSACCIÓN Y REINTENTOS
# ─────────────────────────────────────────────────────────────

def load_incremental_batch(engine, orders: pd.DataFrame,
                           items: pd.DataFrame,
                           watermark_from: datetime,
                           watermark_to: datetime):
    """
    Carga un batch de datos nuevos usando una transacción.
    Si cualquier paso falla → rollback automático.
    La tabla queda exactamente como estaba antes.
    """
    from sqlalchemy import types as sa_types

    date_dtype = {"order_purchase_timestamp":      sa_types.TIMESTAMP(),
                  "order_approved_at":             sa_types.TIMESTAMP(),
                  "order_delivered_carrier_date":  sa_types.TIMESTAMP(),
                  "order_delivered_customer_date": sa_types.TIMESTAMP(),
                  "order_estimated_delivery_date": sa_types.TIMESTAMP()}

    # Convertir fechas antes de insertar
    for col in date_dtype:
        if col in orders.columns:
            orders[col] = pd.to_datetime(orders[col], errors="coerce")

    with engine.begin() as conn:  # transacción automática
        # ── 1. Evitar duplicados: eliminar si ya existían ──────
        # Esto hace el proceso idempotente:
        # si el pipeline corre dos veces el mismo día, no duplica
        order_ids = orders["order_id"].tolist()
        if order_ids:
            conn.execute(text("""
                DELETE FROM raw.orders
                WHERE order_id = ANY(:ids)
            """), {"ids": order_ids})

            conn.execute(text("""
                DELETE FROM raw.order_items
                WHERE order_id = ANY(:ids)
            """), {"ids": order_ids})

        # ── 2. Insertar nuevos registros ───────────────────────
        orders.to_sql("orders", con=conn, schema="raw",
                      if_exists="append", index=False,
                      dtype=date_dtype)

        items.to_sql("order_items", con=conn, schema="raw",
                     if_exists="append", index=False)

        # Si llegamos aquí sin error → COMMIT automático
        # Si cualquier línea anterior lanzó excepción → ROLLBACK

    return len(orders), len(items)

def run_with_retries(engine, orders, items,
                     watermark_from, watermark_to,
                     pipeline_name):
    """
    Ejecuta la carga con reintentos automáticos.
    Registra cada intento en pipeline_control.
    """
    start_time = time.time()

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"  Intento {attempt}/{MAX_RETRIES}...")
            rows_orders, rows_items = load_incremental_batch(
                engine, orders.copy(), items.copy(),
                watermark_from, watermark_to
            )
            duration = round(time.time() - start_time, 2)

            # Registrar éxito
            register_run(
                engine, pipeline_name,
                status          = "success",
                watermark_from  = watermark_from,
                watermark_to    = watermark_to,
                rows_extracted  = rows_orders,
                rows_loaded     = rows_orders,
                duration        = duration
            )
            print(f"  ✅ Éxito en intento {attempt} ({duration}s)")
            return True

        except Exception as e:
            print(f"  ⚠️  Intento {attempt} falló: {str(e)[:100]}")

            if attempt < MAX_RETRIES:
                print(f"  ⏳ Esperando {RETRY_WAIT}s antes de reintentar...")
                time.sleep(RETRY_WAIT)
            else:
                # Agotamos los reintentos → registrar fallo
                duration = round(time.time() - start_time, 2)
                register_run(
                    engine, pipeline_name,
                    status          = "failed",
                    watermark_from  = watermark_from,
                    watermark_to    = watermark_to,
                    error_message   = str(e),
                    duration        = duration
                )
                print(f"  ❌ Pipeline falló después de {MAX_RETRIES} intentos")
                raise  # re-lanza la excepción para que GitHub Actions lo detecte

    return False

# ─────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────

def main():
    from generate_new_orders import save_daily_batch

    engine         = get_engine()
    pipeline_name  = "olist_orders"

    # 1. ¿Desde dónde cargar?
    last_watermark = get_last_watermark(engine, pipeline_name)
    today          = last_watermark + timedelta(days=1)
    today          = today.replace(hour=0, minute=0, second=0)

    print(f"=== Pipeline Incremental ===")
    print(f"  Último watermark: {last_watermark.date()}")
    print(f"  Cargando datos de: {today.date()}\n")

    # 2. Generar/obtener datos del día
    print("► Extrayendo datos nuevos...")
    orders, items = save_daily_batch(today)

    if orders.empty:
        print("  ℹ️  No hay datos nuevos para cargar")
        return

    # 3. Cargar con reintentos y transacción
    print(f"\n► Cargando {len(orders)} órdenes a raw...")
    run_with_retries(
        engine, orders, items,
        watermark_from = last_watermark,
        watermark_to   = today.replace(hour=23, minute=59, second=59),
        pipeline_name  = pipeline_name
    )

    # 4. Mostrar historial de ejecuciones
    print("\n► Historial reciente:")
    history = pd.read_sql("""
        SELECT pipeline_name, execution_date::date,
               watermark_to::date AS loaded_date,
               rows_loaded, status, duration_seconds
        FROM raw.pipeline_control
        ORDER BY execution_date DESC
        LIMIT 5
    """, engine)
    print(history.to_string(index=False))

if __name__ == "__main__":
    main()