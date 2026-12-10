"""Variación preliminar: cambia SOLO el factor del flujo de entrada y compara salidas.

Los factores son ilustrativos: NO son los escenarios definitivos, que deben salir de
los aforos (ver informe). Se usan 5 semillas por factor para no interpretar una sola corrida.

Uso:  python variacion_flujo.py
"""
import csv
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modelo import Simulacion, cargar_config  # noqa: E402
from modelo.simulacion import resumir  # noqa: E402

SALIDA = Path(__file__).resolve().parent.parent / "Experimentos_Resultados" / "resultados_sin_editar" / "variacion_preliminar"
FACTORES = [0.5, 1.0, 1.5, 2.0]
SEMILLAS = [101, 102, 103, 104, 105]


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    filas = []
    for f in FACTORES:
        for s in SEMILLAS:
            cfg = cargar_config(demanda={"factor_flujo": f})
            sim = Simulacion(cfg, semilla=s)
            res = sim.ejecutar()
            r = resumir(sim, res)
            filas.append({"factor_flujo": f, "flujo_veh_h": r["flujo_entrada_veh_h"], "semilla": s,
                          "tiempo_recorrido_medio_s": r["tiempo_recorrido_medio_s"],
                          "velocidad_promedio_kmh": r["velocidad_promedio_kmh"],
                          "cola_max_m": r["cola_max_m"], "cola_mediana_m": r["cola_mediana_m"],
                          "cola_max_vehiculos": r["cola_max_vehiculos"],
                          "n_vehiculos_medidos": r["n_vehiculos_medidos"],
                          "en_espera_de_entrada_al_final": r["en_espera_de_entrada_al_final"]})
    with open(SALIDA / "variacion_flujo_detalle.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    metricas = ["tiempo_recorrido_medio_s", "velocidad_promedio_kmh", "cola_max_m", "cola_mediana_m"]
    resumen = []
    for f in FACTORES:
        sub = [x for x in filas if x["factor_flujo"] == f]
        fila = {"factor_flujo": f, "flujo_veh_h": sub[0]["flujo_veh_h"], "n_replicas": len(sub)}
        for m in metricas:
            vals = np.array([x[m] for x in sub], dtype=float)
            fila[m + "_media"] = round(float(vals.mean()), 2)
            fila[m + "_desv"] = round(float(vals.std(ddof=1)), 2)
        resumen.append(fila)
    with open(SALIDA / "variacion_flujo_resumen.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(resumen[0].keys()))
        w.writeheader()
        w.writerows(resumen)

    etiquetas = {"tiempo_recorrido_medio_s": "Tiempo de recorrido medio [s]",
                 "velocidad_promedio_kmh": "Velocidad promedio [km/h]",
                 "cola_max_m": "Cola máxima al final del rojo [m]"}
    fig, axs = plt.subplots(1, 3, figsize=(12, 3.8))
    x = [r["flujo_veh_h"] for r in resumen]
    for ax, (m, et) in zip(axs, etiquetas.items()):
        ax.errorbar(x, [r[m + "_media"] for r in resumen], yerr=[r[m + "_desv"] for r in resumen],
                    marker="o", capsize=3)
        ax.set_xlabel("Flujo de entrada [veh/h]")
        ax.set_ylabel(et)
        ax.grid(alpha=0.3)
    fig.suptitle("Variación preliminar del flujo (media ± desv. estándar, 5 semillas) · valores ilustrativos NO validados",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(SALIDA / "variacion_flujo.png", dpi=150)
    plt.close(fig)

    print("factor | flujo  | TT medio [s] | vel [km/h] | cola máx [m] | cola mediana [m]")
    for r in resumen:
        print(f"{r['factor_flujo']:>5} | {r['flujo_veh_h']:>6.0f} | "
              f"{r['tiempo_recorrido_medio_s_media']:>6.1f}±{r['tiempo_recorrido_medio_s_desv']:<4.1f} | "
              f"{r['velocidad_promedio_kmh_media']:>5.1f}±{r['velocidad_promedio_kmh_desv']:<4.1f} | "
              f"{r['cola_max_m_media']:>6.1f}±{r['cola_max_m_desv']:<5.1f} | "
              f"{r['cola_mediana_m_media']:>6.1f}±{r['cola_mediana_m_desv']:<4.1f}")
    print(f"\nSalidas guardadas en: {SALIDA}")


if __name__ == "__main__":
    main()
