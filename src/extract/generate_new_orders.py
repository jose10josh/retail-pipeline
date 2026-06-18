import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
import uuid
import random

def generate_new_orders(reference_date: datetime, n_orders: int = 50):
    """
    Genera N órdenes nuevas a partir de reference_date.
    Simula el flujo diario de un e-commerce real.
    """

    # ── Cargar datos de referencia para IDs realistas ──────────
    customers = pd.read_csv("data/raw/olist/olist_customers_dataset.csv")
    products  = pd.read_csv("data/raw/olist/olist_products_dataset.csv")
    sellers   = pd.read_csv("data/raw/olist/olist_sellers_dataset.csv")

    customer_ids = customers["customer_id"].tolist()
    product_ids  = products["product_id"].tolist()
    seller_ids   = sellers["seller_id"].tolist()

    # Precios reales del dataset para que sean verosímiles
    items_ref = pd.read_csv("data/raw/olist/olist_order_items_dataset.csv")
    price_samples    = items_ref["price"].dropna().tolist()
    freight_samples  = items_ref["freight_value"].dropna().tolist()

    orders_rows       = []
    order_items_rows  = []

    for _ in range(n_orders):
        order_id       = str(uuid.uuid4()).replace("-", "")
        customer_id    = random.choice(customer_ids)
        purchase_ts    = reference_date + timedelta(
            hours=random.randint(0, 23),
            minutes=random.randint(0, 59)
        )

        # Simular días de procesamiento y entrega
        approved_ts    = purchase_ts  + timedelta(hours=random.randint(1, 24))
        carrier_ts     = approved_ts  + timedelta(days=random.randint(1, 3))
        estimated_days = random.randint(7, 30)
        estimated_ts   = purchase_ts  + timedelta(days=estimated_days)

        # 85% de órdenes se entregan, 10% en camino, 5% canceladas
        # (refleja distribución real del dataset original)
        status_roll = random.random()
        if status_roll < 0.85:
            status       = "delivered"
            actual_days  = random.randint(5, estimated_days + 5)
            delivered_ts = purchase_ts + timedelta(days=actual_days)
        elif status_roll < 0.95:
            status       = "shipped"
            delivered_ts = None
        else:
            status       = "canceled"
            delivered_ts = None

        orders_rows.append({
            "order_id":                      order_id,
            "customer_id":                   customer_id,
            "order_status":                  status,
            "order_purchase_timestamp":      purchase_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "order_approved_at":             approved_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "order_delivered_carrier_date":  carrier_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "order_delivered_customer_date": delivered_ts.strftime("%Y-%m-%d %H:%M:%S")
                                             if delivered_ts else None,
            "order_estimated_delivery_date": estimated_ts.strftime("%Y-%m-%d %H:%M:%S"),
        })

        # Cada orden tiene entre 1 y 4 ítems
        n_items = random.randint(1, 4)
        for item_idx in range(1, n_items + 1):
            order_items_rows.append({
                "order_id":            order_id,
                "order_item_id":       item_idx,
                "product_id":          random.choice(product_ids),
                "seller_id":           random.choice(seller_ids),
                "shipping_limit_date": carrier_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "price":               round(random.choice(price_samples), 2),
                "freight_value":       round(random.choice(freight_samples), 2),
            })

    return pd.DataFrame(orders_rows), pd.DataFrame(order_items_rows)


def save_daily_batch(reference_date: datetime):
    """
    Guarda el batch del día en data/raw/incremental/
    Un archivo por día para tener histórico de lo que llegó cada día.
    """
    date_str    = reference_date.strftime("%Y-%m-%d")
    output_dir  = Path("data/raw/incremental")
    output_dir.mkdir(parents=True, exist_ok=True)

    orders_file = output_dir / f"orders_{date_str}.csv"
    items_file  = output_dir / f"order_items_{date_str}.csv"

    # Idempotencia: si el archivo ya existe, no lo regeneramos
    # Esto permite re-ejecutar el pipeline sin duplicar datos
    if orders_file.exists():
        print(f"  ℹ️  Batch {date_str} ya existe, usando el existente")
        return pd.read_csv(orders_file), pd.read_csv(items_file)

    n_orders = random.randint(40, 120)  # variación diaria realista
    orders, items = generate_new_orders(reference_date, n_orders)

    orders.to_csv(orders_file, index=False)
    items.to_csv(items_file,   index=False)

    print(f"  ✓ Batch {date_str}: {len(orders)} órdenes, {len(items)} ítems")
    return orders, items


if __name__ == "__main__":
    # Simular "hoy" como el día después del último watermark
    today = datetime(2018, 9, 1)
    save_daily_batch(today)