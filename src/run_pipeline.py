"""
Pipeline orquestador completo.
Corre en orden: extract → staging → marts → quality check
Si cualquier paso falla, detiene todo y registra el error.
"""
import subprocess
import sys
from datetime import datetime

STEPS = [
    ("Extracción incremental",  "src/extract/incremental_load.py"),
    ("Staging incremental",     "src/transform/staging_incremental.py"),
    ("Marts incremental",       "src/transform/marts_incremental.py"),
    ("Quality check",           "src/quality/dq_report.py"),
]

def run_step(name: str, script: str) -> bool:
    print(f"\n{'='*50}")
    print(f"► {name}")
    print(f"{'='*50}")

    result = subprocess.run(
        [sys.executable, script],
        capture_output=False  # muestra output en tiempo real
    )

    if result.returncode != 0:
        print(f"\n❌ FALLÓ: {name}")
        print(f"   El pipeline se detuvo. Revisa el error arriba.")
        return False

    return True

def main():
    start = datetime.now()
    print(f"🚀 Pipeline iniciado: {start.strftime('%Y-%m-%d %H:%M:%S')}")

    for name, script in STEPS:
        success = run_step(name, script)
        if not success:
            sys.exit(1)  # exit code 1 = GitHub Actions marca el job como fallido

    duration = (datetime.now() - start).seconds
    print(f"\n{'='*50}")
    print(f"✅ Pipeline completado en {duration}s")
    print(f"{'='*50}")

if __name__ == "__main__":
    main()