import pandas as pd
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv
from sqlalchemy import types as sa_types

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

def get_engine():
    return create_engine(DB_URL)

# ─────────────────────────────────────────────
# REGLA: cada función de staging hace lo mismo:
# 1. Lee de raw
# 2. Limpia y valida
# 3. Reporta problemas encontrados
# 4. Escribe en staging
# ─────────────────────────────────────────────



def stage_orders(engine):
    print("► Staging: orders")
    df = pd.read_sql("SELECT * FROM raw.orders", engine)
    issues = []

    # 1. Castear fechas (raw las trae como texto)
    date_cols = [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date"
    ]
    for col in date_cols:
        df[col] = pd.to_datetime(df[col], errors="coerce")

    # 2. Verificar duplicados en order_id (debe ser único)
    dupes = df["order_id"].duplicated().sum()
    if dupes > 0:
        issues.append(f"  ⚠️  {dupes} order_ids duplicados — se eliminan")
        df = df.drop_duplicates(subset=["order_id"])

    # 3. Documentar nulls por columna (no los eliminamos, los entendemos)
    null_report = df.isnull().sum()
    null_report = null_report[null_report > 0]
    for col, count in null_report.items():
        pct = count / len(df) * 100
        issues.append(f"  ℹ️  {col}: {count} nulls ({pct:.1f}%)")

    # 4. Filtrar órdenes con status inválido
    valid_statuses = {
        "delivered", "shipped", "canceled",
        "processing", "invoiced", "unavailable", "approved", "created"
    }
    invalid = ~df["order_status"].isin(valid_statuses)
    if invalid.sum() > 0:
        issues.append(f"  ⚠️  {invalid.sum()} órdenes con status desconocido")
        df = df[~invalid]

    _write_to_staging(df, "orders", engine)
    _print_report("orders", df, issues)

def stage_order_items(engine):
    print("► Staging: order_items")
    df = pd.read_sql("SELECT * FROM raw.order_items", engine)
    issues = []

    # Castear fechas
    df["shipping_limit_date"] = pd.to_datetime(
        df["shipping_limit_date"], errors="coerce"
    )

    # price y freight_value deben ser positivos
    invalid_price = df["price"] <= 0
    if invalid_price.sum() > 0:
        issues.append(f"  ⚠️  {invalid_price.sum()} items con precio <= 0")
        df = df[~invalid_price]

    # Duplicados: la clave natural es (order_id, order_item_id)
    dupes = df.duplicated(subset=["order_id", "order_item_id"]).sum()
    if dupes > 0:
        issues.append(f"  ⚠️  {dupes} duplicados en (order_id, order_item_id)")
        df = df.drop_duplicates(subset=["order_id", "order_item_id"])

    _write_to_staging(df, "order_items", engine)
    _print_report("order_items", df, issues)

def stage_customers(engine):
    print("► Staging: customers")
    df = pd.read_sql("SELECT * FROM raw.customers", engine)
    issues = []

    # Normalizar texto: ciudad y estado a uppercase para consistencia
    df["customer_city"] = df["customer_city"].str.strip().str.title()
    df["customer_state"] = df["customer_state"].str.strip().str.upper()

    # customer_id debe ser único
    dupes = df["customer_id"].duplicated().sum()
    if dupes > 0:
        issues.append(f"  ⚠️  {dupes} customer_ids duplicados")
        df = df.drop_duplicates(subset=["customer_id"])

    _write_to_staging(df, "customers", engine)
    _print_report("customers", df, issues)

def stage_products(engine):
    print("► Staging: products")
    df = pd.read_sql("SELECT * FROM raw.products", engine)
    issues = []

    # Nulls en nombre de categoría: los marcamos explícitamente
    null_cat = df["product_category_name"].isnull().sum()
    if null_cat > 0:
        issues.append(f"  ℹ️  {null_cat} productos sin categoría → 'unknown'")
        df["product_category_name"] = df["product_category_name"].fillna("unknown")

    # Dimensiones físicas: nulls son aceptables (no todos los productos las tienen)
    dim_cols = [
        "product_name_lenght", "product_description_lenght",
        "product_photos_qty", "product_weight_g",
        "product_length_cm", "product_height_cm", "product_width_cm"
    ]
    for col in dim_cols:
        n = df[col].isnull().sum()
        if n > 0:
            issues.append(f"  ℹ️  {col}: {n} nulls (aceptable)")

    _write_to_staging(df, "products", engine)
    _print_report("products", df, issues)

def stage_sellers(engine):
    print("► Staging: sellers")
    df = pd.read_sql("SELECT * FROM raw.sellers", engine)
    issues = []

    df["seller_city"] = df["seller_city"].str.strip().str.title()
    df["seller_state"] = df["seller_state"].str.strip().str.upper()

    dupes = df["seller_id"].duplicated().sum()
    if dupes > 0:
        issues.append(f"  ⚠️  {dupes} seller_ids duplicados")
        df = df.drop_duplicates(subset=["seller_id"])

    _write_to_staging(df, "sellers", engine)
    _print_report("sellers", df, issues)

def stage_payments(engine):
    """
    Aquí limpiamos el CSV sucio de finanzas.
    """
    print("► Staging: payments (desde CSV sucio)")
    df = pd.read_sql("SELECT * FROM raw.payments_dirty", engine)
    issues = []

    original_len = len(df)

    # 1. Eliminar duplicados exactos
    df = df.drop_duplicates()
    dupes_removed = original_len - len(df)
    if dupes_removed > 0:
        issues.append(f"  ✓ {dupes_removed} duplicados eliminados")

    # 2. Nulls en payment_value: decisión de negocio
    # Un pago sin monto no es procesable → eliminamos
    null_values = df["payment_value"].isnull().sum()
    if null_values > 0:
        issues.append(
            f"  ⚠️  {null_values} pagos sin monto → eliminados "
            f"(decisión de negocio: no procesables)"
        )
        df = df.dropna(subset=["payment_value"])

    # 3. payment_value debe ser >= 0 (puede haber reembolsos en 0)
    invalid = df["payment_value"] < 0
    if invalid.sum() > 0:
        issues.append(f"  ⚠️  {invalid.sum()} pagos con valor negativo → eliminados")
        df = df[~invalid]

    _write_to_staging(df, "payments", engine)
    _print_report("payments", df, issues)

def stage_category_translation(engine):
    print("► Staging: category_translation")
    df = pd.read_sql("SELECT * FROM raw.category_translation", engine)
    # Esta tabla es pequeña y limpia, solo la pasamos
    _write_to_staging(df, "category_translation", engine)
    _print_report("category_translation", df, [])

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────
def _write_to_staging(df: pd.DataFrame, table_name: str, engine):
    dtype_map = {
        col: sa_types.TIMESTAMP()
        for col in df.columns
        if pd.api.types.is_datetime64_any_dtype(df[col])
    }

    df.to_sql(
        name=table_name,
        con=engine,
        schema="staging",
        if_exists="replace",
        index=False,
        chunksize=5000,
        dtype=dtype_map if dtype_map else None
    )

def _print_report(table_name: str, df: pd.DataFrame, issues: list):
    print(f"   → {len(df):,} filas en staging.{table_name}")
    for issue in issues:
        print(issue)
    print()

def main():
    engine = get_engine()
    print("=== Construyendo capa STAGING ===\n")

    stage_orders(engine)
    stage_order_items(engine)
    stage_customers(engine)
    stage_products(engine)
    stage_sellers(engine)
    stage_payments(engine)
    stage_category_translation(engine)

    print("✅ Staging completado")

if __name__ == "__main__":
    main()