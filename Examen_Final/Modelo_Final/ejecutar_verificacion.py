"""Corre las 9 pruebas de verificación y guarda la tabla en Pruebas_Evidencias/.

Uso:  python ejecutar_verificacion.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modelo import verificacion  # noqa: E402

SALIDA = Path(__file__).resolve().parent.parent / "Pruebas_Verificacion" / "resultados_pruebas.csv"


def main():
    filas = [f() for f in verificacion.TODAS]
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with open(SALIDA, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    for fila in filas:
        print(f"{fila['id']} {fila['prueba']:<36} {fila['estado']:<10} {fila['observado']}")
    print(f"\nTabla guardada en: {SALIDA}")
    return 0 if all(f["estado"] == "Cumple" for f in filas) else 1


if __name__ == "__main__":
    sys.exit(main())
