"""
Pipeline orquestador completo — versión con dbt.
Extract (Python) → Transform (dbt) → Quality (dbt test)
"""
import subprocess
import sys
from datetime import datetime

def run_command(name: str, command: list) -> bool:
    print(f"\n{'='*50}")
    print(f"► {name}")
    print(f"{'='*50}")

    result = subprocess.run(command, capture_output=False)

    if result.returncode != 0:
        print(f"\n❌ FALLÓ: {name}")
        return False
    return True

def main():
    start = datetime.now()
    print(f"🚀 Pipeline iniciado: {start.strftime('%Y-%m-%d %H:%M:%S')}")

    steps = [
        # Python: solo extracción e incremental a raw
        (
            "Extracción incremental → raw",
            [sys.executable, "src/extract/incremental_load.py"]
        ),

        # dbt: toda la transformación
        (
            "dbt run — staging y marts",
            ["dbt", "run", "--project-dir", "retail_dbt", "--target", "prod"]
        ),

        # dbt test: quality checks declarativos
        (
            "dbt test — validación de calidad",
            ["dbt", "test", "--project-dir", "retail_dbt", "--target", "prod"]
        ),
    ]

    for name, command in steps:
        if not run_command(name, command):
            sys.exit(1)

    duration = (datetime.now() - start).seconds
    print(f"\n{'='*50}")
    print(f"✅ Pipeline completado en {duration}s")
    print(f"{'='*50}")

if __name__ == "__main__":
    main()