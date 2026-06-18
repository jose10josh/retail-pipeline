import pandas as pd
from sqlalchemy import create_engine
from dotenv import load_dotenv
import os

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

def run_quality_checks(engine):
    checks = []

    def check(name, query, expect_zero=True):
        """
        Corre una query y registra si pasa o falla.
        expect_zero=True: el check PASA si el resultado es 0 (no hay problemas)
        """
        result = pd.read_sql(query, engine).iloc[0, 0]
        if expect_zero:
            status = "✅ PASS" if result == 0 else "❌ FAIL"
        else:
            status = "✅ PASS" if result > 0 else "❌ FAIL"
        checks.append({
            "check": name,
            "resultado": result,
            "status": status
        })

    print("=== DATA QUALITY REPORT ===\n")

    # ── Unicidad ──────────────────────────────────────────
    check(
        "fct_orders: sin duplicados (order_id + product_id)",
        """
        SELECT COUNT(*) - COUNT(DISTINCT order_id || product_id || order_item_id::text)
        FROM marts.fct_orders
        """
    )
    check(
        "dim_customers: customer_id único",
        "SELECT COUNT(*) - COUNT(DISTINCT customer_id) FROM marts.dim_customers"
    )
    check(
        "dim_products: product_id único",
        "SELECT COUNT(*) - COUNT(DISTINCT product_id) FROM marts.dim_products"
    )
    check(
        "dim_sellers: seller_id único",
        "SELECT COUNT(*) - COUNT(DISTINCT seller_id) FROM marts.dim_sellers"
    )

    # ── Integridad referencial ─────────────────────────────
    # ¿Hay customer_ids en fct_orders que no existen en dim_customers?
    check(
        "fct_orders → dim_customers: integridad referencial",
        """
        SELECT COUNT(*)
        FROM marts.fct_orders f
        LEFT JOIN marts.dim_customers c ON f.customer_id = c.customer_id
        WHERE c.customer_id IS NULL
        """
    )
    check(
        "fct_orders → dim_products: integridad referencial",
        """
        SELECT COUNT(*)
        FROM marts.fct_orders f
        LEFT JOIN marts.dim_products p ON f.product_id = p.product_id
        WHERE p.product_id IS NULL
        """
    )
    check(
        "fct_orders → dim_sellers: integridad referencial",
        """
        SELECT COUNT(*)
        FROM marts.fct_orders f
        LEFT JOIN marts.dim_sellers s ON f.seller_id = s.seller_id
        WHERE s.seller_id IS NULL
        """
    )
    check(
        "fct_orders → dim_dates (purchase): integridad referencial",
        """
        SELECT COUNT(*)
        FROM marts.fct_orders f
        LEFT JOIN marts.dim_dates d ON f.purchase_date_id = d.date_id
        WHERE f.purchase_date_id IS NOT NULL AND d.date_id IS NULL
        """
    )

    # ── Validez de valores ─────────────────────────────────
    check(
        "fct_orders: precios positivos",
        "SELECT COUNT(*) FROM marts.fct_orders WHERE item_price_brl <= 0"
    )
    check(
        "fct_orders: sin días de entrega negativos",
        """
        SELECT COUNT(*) FROM marts.fct_orders
        WHERE days_to_deliver < 0
        """
    )
    check(
        "fct_orders: sin días de entrega = 0 en órdenes entregadas",
        """
        SELECT COUNT(*) FROM marts.fct_orders
        WHERE order_status = 'delivered' AND days_to_deliver = 0
        """
    )

    # ── Completitud ────────────────────────────────────────
    check(
        "dim_products: sin categoría 'unknown'",
        "SELECT COUNT(*) FROM marts.dim_products WHERE category_english = 'unknown'"
    )

    # ── Sanity checks de negocio ───────────────────────────
    check(
        "fct_orders: hay órdenes entregadas (no vacío)",
        "SELECT COUNT(*) FROM marts.fct_orders WHERE order_status = 'delivered'",
        expect_zero=False
    )
    check(
        "dim_dates: cubre todo el rango del dataset",
        """
        SELECT COUNT(*) FROM marts.fct_orders f
        LEFT JOIN marts.dim_dates d ON f.purchase_date_id = d.date_id
        WHERE d.date_id IS NULL AND f.purchase_date_id IS NOT NULL
        """
    )

    # ── Reporte final ──────────────────────────────────────
    df_report = pd.DataFrame(checks)
    print(df_report.to_string(index=False))

    fails = df_report[df_report["status"].str.contains("FAIL")]
    print(f"\n{'─'*40}")
    print(f"Total checks: {len(checks)}")
    print(f"✅ Passed: {len(checks) - len(fails)}")
    print(f"❌ Failed: {len(fails)}")

    if len(fails) > 0:
        print("\n⚠️  Revisar antes de conectar Power BI:")
        for _, row in fails.iterrows():
            print(f"   • {row['check']}: {row['resultado']} filas afectadas")

if __name__ == "__main__":
    engine = create_engine(DB_URL)
    run_quality_checks(engine)