import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import os
from pathlib import Path

load_dotenv()

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://warehouse_user:warehouse_pass@localhost:5432/retail_dw"
)

# Los 9 archivos de Olist que cargaremos
OLIST_FILES = {
    "orders":             "olist_orders_dataset.csv",
    "order_items":        "olist_order_items_dataset.csv",
    "order_payments":     "olist_order_payments_dataset.csv",
    "order_reviews":      "olist_order_reviews_dataset.csv",
    "customers":          "olist_customers_dataset.csv",
    "products":           "olist_products_dataset.csv",
    "sellers":            "olist_sellers_dataset.csv",
    "geolocation":        "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

def load_csv_to_raw(engine, table_name: str, filepath: Path):
    """
    Carga un CSV a la capa raw del warehouse.
    Usa if_exists='replace' para full load: borra y recarga.
    """
    print(f"  Cargando {filepath.name}...", end=" ")
    df = pd.read_csv(filepath)
    
    df.to_sql(
        name=table_name,
        con=engine,
        schema="raw",           # <-- va al schema raw
        if_exists="replace",    # borra la tabla y la recrea
        index=False,
        chunksize=5000          # inserta de 5000 en 5000, más eficiente
    )
    print(f"✓ {len(df):,} filas cargadas")

def load_exchange_rates(engine):
    """
    Lee todos los JSON de tipos de cambio y los carga como una tabla.
    """
    import json
    
    rates_dir = Path("data/raw/exchange_rates")
    records = []
    
    for json_file in rates_dir.glob("rates_*.json"):
        with open(json_file) as f:
            data = json.load(f)
        
        # Extraemos solo BRL->USD y guardamos la fecha
        records.append({
            "rate_date": data["time_last_update_utc"][:10],
            "base_currency": "BRL",
            "target_currency": "USD",
            "rate": data["rates"]["USD"]
        })
    
    df = pd.DataFrame(records)
    df.to_sql("exchange_rates", con=engine, schema="raw",
              if_exists="replace", index=False)
    print(f"  ✓ Exchange rates: {len(df)} registros cargados")

def load_dirty_payments(engine):
    """
    Carga el CSV sucio de finanzas.
    """
    filepath = Path("data/raw/manual/payments_from_finance.csv")
    df = pd.read_csv(filepath)
    df.to_sql("payments_dirty", con=engine, schema="raw",
              if_exists="replace", index=False)
    print(f"  ✓ Payments dirty: {len(df):,} filas cargadas")

def main():
    engine = create_engine(DB_URL)
    olist_dir = Path("data/raw/olist")
    
    print("=== Cargando datos a capa RAW ===\n")
    
    print("► Tablas Olist:")
    for table_name, filename in OLIST_FILES.items():
        load_csv_to_raw(engine, table_name, olist_dir / filename)
    
    print("\n► Exchange rates:")
    load_exchange_rates(engine)
    
    print("\n► CSV de finanzas (datos sucios):")
    load_dirty_payments(engine)
    
    print("\n✅ Carga RAW completada")

if __name__ == "__main__":
    main()