import pandas as pd
import numpy as np

df = pd.read_csv("data/raw/olist/olist_order_payments_dataset.csv")

# 1. Duplicar 500 filas al azar (pasa cuando alguien copia/pega en Excel)
duplicates = df.sample(500, random_state=42)
df = pd.concat([df, duplicates])

# 2. Meter nulls en payment_value (celdas que alguien borró)
idx = df.sample(300, random_state=1).index
df.loc[idx, "payment_value"] = np.nan

# 3. Desordenar las filas
df = df.sample(frac=1, random_state=7)

df.to_csv("data/raw/manual/payments_from_finance.csv", index=False)
print(f"Archivo sucio creado: {len(df)} filas (original tenía menos)")