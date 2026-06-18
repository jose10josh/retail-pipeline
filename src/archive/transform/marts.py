import pandas as pd
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

def get_engine():
    return create_engine(DB_URL)

def build_dim_dates(engine):
    """
    dim_dates: la generamos nosotros, no viene de ninguna fuente.
    Cubre todo el rango de fechas del dataset + margen.
    """
    print("► Construyendo dim_dates...")

    dates = pd.date_range(start="2016-01-01", end="2019-12-31", freq="D")
    df = pd.DataFrame({"date": dates})

    df["date_id"] = df["date"].dt.strftime("%Y%m%d").astype(int)  # PK: 20161231
    df["year"] = df["date"].dt.year
    df["quarter"] = df["date"].dt.quarter
    df["quarter_name"] = "Q" + df["quarter"].astype(str)
    df["month"] = df["date"].dt.month
    df["month_name"] = df["date"].dt.strftime("%B")       # January, February...
    df["month_name_short"] = df["date"].dt.strftime("%b") # Jan, Feb...
    df["week_of_year"] = df["date"].dt.isocalendar().week.astype(int)
    df["day_of_week"] = df["date"].dt.dayofweek           # 0=Lunes, 6=Domingo
    df["day_name"] = df["date"].dt.strftime("%A")         # Monday, Tuesday...
    df["is_weekend"] = df["day_of_week"].isin([5, 6])
    df["year_month"] = df["date"].dt.strftime("%Y-%m")    # Para agrupar por mes

    df.to_sql("dim_dates", con=engine, schema="marts",
              if_exists="replace", index=False)
    print(f"   → {len(df):,} filas en marts.dim_dates\n")

def build_dim_customers(engine):
    print("► Construyendo dim_customers...")

    df = pd.read_sql("""
        SELECT
            customer_id,
            customer_unique_id,
            customer_zip_code_prefix  AS zip_code,
            customer_city             AS city,
            customer_state            AS state
        FROM staging.customers
    """, engine)

    df.to_sql("dim_customers", con=engine, schema="marts",
              if_exists="replace", index=False)
    print(f"   → {len(df):,} filas en marts.dim_customers\n")

def build_dim_products(engine):
    """
    Combinamos products + category_translation para tener el nombre en inglés.
    """
    print("► Construyendo dim_products...")

    df = pd.read_sql("""
        SELECT
            p.product_id,
            COALESCE(t.product_category_name_english, 'unknown') AS category_english,
            p.product_category_name                               AS category_portuguese,
            p.product_weight_g,
            p.product_length_cm,
            p.product_height_cm,
            p.product_width_cm
        FROM staging.products p
        LEFT JOIN staging.category_translation t
            ON p.product_category_name = t.product_category_name
    """, engine)

    df.to_sql("dim_products", con=engine, schema="marts",
              if_exists="replace", index=False)
    print(f"   → {len(df):,} filas en marts.dim_products\n")

def build_dim_sellers(engine):
    print("► Construyendo dim_sellers...")

    df = pd.read_sql("""
        SELECT
            seller_id,
            seller_zip_code_prefix AS zip_code,
            seller_city            AS city,
            seller_state           AS state
        FROM staging.sellers
    """, engine)

    df.to_sql("dim_sellers", con=engine, schema="marts",
              if_exists="replace", index=False)
    print(f"   → {len(df):,} filas en marts.dim_sellers\n")

def build_fct_orders(engine):
    """
    La tabla de hechos central.
    Une todas las fuentes y calcula métricas derivadas.
    """
    print("► Construyendo fct_orders...")

    df = pd.read_sql("""
        SELECT
            -- Claves primarias y foráneas
            o.order_id,
            o.customer_id,
            i.seller_id,
            i.product_id,
            -- date_id para unir con dim_dates (formato YYYYMMDD)
            TO_CHAR(o.order_purchase_timestamp, 'YYYYMMDD')::INT AS purchase_date_id,
            TO_CHAR(o.order_delivered_customer_date, 'YYYYMMDD')::INT AS delivery_date_id,

            -- Fechas completas (útiles para calcular duraciones)
            o.order_purchase_timestamp,
            o.order_delivered_customer_date,
            o.order_estimated_delivery_date,
            o.order_status,

            -- Métricas del ítem
            i.order_item_id,
            i.price                                      AS item_price_brl,
            i.freight_value                              AS freight_brl,
            i.price + i.freight_value                    AS total_item_brl,

            -- Métricas de tiempo (días de entrega)
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                THEN EXTRACT(
                    DAY FROM (
                        o.order_delivered_customer_date - o.order_purchase_timestamp
                    )
                )
                ELSE NULL
            END AS days_to_deliver,

            -- ¿Llegó a tiempo?
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                     AND o.order_estimated_delivery_date IS NOT NULL
                THEN o.order_delivered_customer_date <= o.order_estimated_delivery_date
                ELSE NULL
            END AS delivered_on_time

        FROM staging.orders o
        JOIN staging.order_items i
            ON o.order_id = i.order_id
    """, engine)

    # Aplicar tipo de cambio BRL -> USD
    # Usamos la tasa más reciente disponible
    rates = pd.read_sql("""
        SELECT rate FROM raw.exchange_rates
        ORDER BY rate_date DESC
        LIMIT 1
    """, engine)
    usd_rate = rates["rate"].iloc[0]

    df["item_price_usd"] = (df["item_price_brl"] * usd_rate).round(2)
    df["freight_usd"] = (df["freight_brl"] * usd_rate).round(2)
    df["total_item_usd"] = (df["total_item_brl"] * usd_rate).round(2)

    df.to_sql("fct_orders", con=engine, schema="marts",
              if_exists="replace", index=False, chunksize=5000)
    print(f"   → {len(df):,} filas en marts.fct_orders\n")


def apply_fixes(engine):
    """
    Aplica correcciones post-validación documentadas.
    Cada fix tiene su justificación de negocio.
    """
    print("► Aplicando correcciones documentadas...\n")

    with engine.connect() as conn:

        # FIX 1: Marcar días de entrega = 0 como NULL
        # Justificación: físicamente imposible, error de captura en la fuente.
        # No eliminamos la fila porque la venta y el revenue son válidos.
        # Solo invalidamos esa métrica específica.
        result = conn.execute(text("""
            UPDATE marts.fct_orders
            SET days_to_deliver = NULL
            WHERE order_status = 'delivered'
              AND days_to_deliver = 0
        """))
        conn.commit()
        print(f"  ✓ Fix 1: {result.rowcount} filas con days_to_deliver=0 → NULL")
        print("    Razón: entrega registrada el mismo día de compra, imposible físicamente\n")

        # FIX 2: Etiquetar productos sin categoría como 'uncategorized'
        # Justificación: 'unknown' es ambiguo (¿es desconocido o sin clasificar?)
        # 'uncategorized' comunica claramente que es un pendiente del equipo de catálogo.
        result = conn.execute(text("""
            UPDATE marts.dim_products
            SET category_english = 'uncategorized'
            WHERE category_english = 'unknown'
        """))
        conn.commit()
        print(f"  ✓ Fix 2: {result.rowcount} productos → 'uncategorized'")
        print("    Razón: pendiente de clasificación por equipo de catálogo\n")


def build_fct_reviews(engine):
    print("► Construyendo fct_reviews...")

    df = pd.read_sql("""
        SELECT
            r.review_id,
            r.order_id,
            o.customer_id,
            r.review_score,

            -- Casteamos text → timestamp antes de operar
            r.review_creation_date::TIMESTAMP          AS review_creation_date,

            TO_CHAR(
                r.review_creation_date::TIMESTAMP,
                'YYYYMMDD'
            )::INT                                     AS review_date_id,

            CASE
                WHEN r.review_score >= 4 THEN 'positive'
                WHEN r.review_score = 3  THEN 'neutral'
                ELSE 'negative'
            END AS sentiment,

            CASE
                WHEN r.review_comment_message IS NOT NULL
                     AND LENGTH(TRIM(r.review_comment_message)) > 0
                THEN TRUE
                ELSE FALSE
            END AS has_comment

        FROM staging.orders o
        JOIN raw.order_reviews r ON o.order_id = r.order_id
    """, engine)

    df["review_creation_date"] = pd.to_datetime(df["review_creation_date"])

    df.to_sql("fct_reviews", con=engine, schema="marts",
              if_exists="replace", index=False, chunksize=5000)
    print(f"   → {len(df):,} filas en marts.fct_reviews\n")


def main():
    engine = get_engine()
    print("=== Construyendo capa MARTS (Star Schema) ===\n")

    # Dimensiones primero, luego la tabla de hechos
    build_dim_dates(engine)
    build_dim_customers(engine)
    build_dim_products(engine)
    build_dim_sellers(engine)
    build_fct_orders(engine)
    build_fct_reviews(engine)

    print("\n=== Aplicando correcciones ===\n")
    apply_fixes(engine)

    print("✅ Marts completados")


if __name__ == "__main__":
    main()