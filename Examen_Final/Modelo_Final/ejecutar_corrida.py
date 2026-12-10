"""Ejecuta UNA corrida del modelo y guarda sus salidas.

Uso:
    py ejecutar_corrida.py                      # corrida base
    py ejecutar_corrida.py --factor 1.5 --salida ../Pruebas_Evidencias/otra_corrida
Opciones: --config RUTA.json  --factor F (multiplica el flujo)  --semilla N  --salida CARPETA
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from modelo import Simulacion, cargar_config  # noqa: E402
from modelo.graficas import diagrama_espacio_tiempo, grafica_colas  # noqa: E402
from modelo.simulacion import resumir  # noqa: E402

SALIDA_BASE = Path(__file__).resolve().parent.parent / "Experimentos_Resultados" / "resultados_sin_editar" / "corrida_base"


def ejecutar(cfg, semilla, salida, graficas=True):
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    sim = Simulacion(cfg, semilla=semilla, registrar_trayectorias=graficas)
    res = sim.ejecutar()
    resumen = resumir(sim, res)
    resumen["semilla"] = semilla

    with open(salida / "vehiculos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "categoria", "carril", "t_generado_s", "t_entrada_s", "t_salida_s", "tiempo_recorrido_s"])
        for v in res.vehiculos:
            w.writerow([v.id, v.cat, v.carril, round(v.t_generado, 3), round(v.t_entrada, 3),
                        round(v.t_salida, 3), round(v.t_salida - v.t_entrada, 3)])
    if res.colas:
        with open(salida / "colas.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(res.colas[0].keys()))
            w.writeheader()
            w.writerows(res.colas)
    with open(salida / "resumen.json", "w", encoding="utf-8") as f:
        json.dump(resumen, f, indent=2, ensure_ascii=False)
    with open(salida / "config_usada.json", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    if graficas:
        diagrama_espacio_tiempo(sim, res, salida / "diagrama_espacio_tiempo.png")
        grafica_colas(sim, res, salida / "colas_por_ciclo.png")
    return sim, res, resumen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--factor", type=float, default=None, help="factor multiplicativo del flujo de entrada")
    ap.add_argument("--semilla", type=int, default=None)
    ap.add_argument("--salida", default=str(SALIDA_BASE))
    args = ap.parse_args()

    cfg = cargar_config(args.config)
    if args.factor is not None:
        cfg["demanda"]["factor_flujo"] = args.factor
    semilla = cfg["simulacion"]["semilla"] if args.semilla is None else args.semilla
    _, _, r = ejecutar(cfg, semilla, args.salida)
    print(f"Flujo de entrada: {r['flujo_entrada_veh_h']:.0f} veh/h | semilla {semilla}")
    print(f"Vehículos medidos: {r['n_vehiculos_medidos']}")
    print(f"Tiempo de recorrido medio: {r['tiempo_recorrido_medio_s']:.1f} s")
    print(f"Velocidad promedio: {r['velocidad_promedio_kmh']:.1f} km/h")
    print(f"Cola: máx. {r['cola_max_m']:.1f} m ({r['cola_max_vehiculos']} veh), mediana {r['cola_mediana_m']:.1f} m")
    print(f"Salidas guardadas en: {Path(args.salida).resolve()}")


if __name__ == "__main__":
    main()
