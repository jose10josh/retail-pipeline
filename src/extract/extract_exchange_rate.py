import requests
import json
from datetime import datetime
from pathlib import Path

def extract_exchange_rate():
    url = "https://open.er-api.com/v6/latest/BRL"  # API gratuita, sin key
    response = requests.get(url, timeout=10)
    response.raise_for_status()  # lanza error si el status no es 200

    data = response.json()

    # Guardamos el JSON CRUDO, con fecha en el nombre
    today = datetime.now().strftime("%Y-%m-%d")
    output_dir = Path("data/raw/exchange_rates")
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / f"rates_{today}.json"
    with open(output_file, "w") as f:
        json.dump(data, f, indent=2)

    print(f"✓ Guardado: {output_file}")

if __name__ == "__main__":
    extract_exchange_rate()