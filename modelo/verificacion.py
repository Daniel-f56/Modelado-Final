"""Pruebas de verificación: ¿el modelo fue implementado como se diseñó?

Cada función devuelve un diccionario con la información que va a la tabla de
pruebas del informe. Las usan tanto pytest (tests/) como `ejecutar_verificacion.py`,
que escribe Pruebas_Evidencias/resultados_pruebas.csv.
"""
import math

from .config import cargar_config
from .simulacion import Simulacion, Vehiculo, VERDE, resumir


def _fila(id_, nombre, proposito, entrada, esperado, observado, cumple):
    return {"id": id_, "prueba": nombre, "proposito": proposito, "entrada": entrada,
            "esperado": esperado, "observado": observado,
            "estado": "Cumple" if cumple else "No cumple"}


def t1_inicializacion():
    cfg = cargar_config()
    s = Simulacion(cfg)
    ok = (s.t == 0.0 and len(s.activos) == 0 and len(s.espera) == 0
          and s.fase(0.0) == VERDE and abs(s.ciclo - 108.0) < 1e-9)
    obs = (f"t={s.t}, vehículos={len(s.activos)}, en espera={len(s.espera)}, "
           f"fase(0)={s.fase(0.0)}, ciclo={s.ciclo:.0f} s")
    return _fila("T1", "Inicialización", "Verificar condiciones iniciales (corredor vacío, ciclo del semáforo).",
                 "base.json", "t=0, 0 vehículos, fase inicial verde, ciclo 108 s", obs, ok)


def t2_flujo_cero():
    cfg = cargar_config(demanda={"factor_flujo": 0.0}, simulacion={"duracion_s": 600.0, "calentamiento_s": 60.0})
    s = Simulacion(cfg)
    r = s.ejecutar()
    ok = r.generados == 0 and r.salidos == 0 and all(c["n_vehiculos"] == 0 for c in r.colas)
    obs = f"generados={r.generados}, salidos={r.salidos}, colas>0: {sum(c['n_vehiculos'] > 0 for c in r.colas)}"
    return _fila("T2", "Entrada cero", "Sin demanda no debe haber vehículos, salidas ni colas.",
                 "factor_flujo=0, 600 s", "0 generados, 0 salidos, 0 colas", obs, ok)


def t3_conservacion():
    detalle, ok = [], True
    for f in (0.5, 1.0, 2.0):
        cfg = cargar_config(demanda={"factor_flujo": f}, simulacion={"duracion_s": 900.0, "calentamiento_s": 60.0})
        s = Simulacion(cfg, semilla=7)
        r = s.ejecutar()
        cuadra = r.generados == r.salidos + r.en_corredor + r.en_espera_entrada
        ok &= cuadra
        detalle.append(f"x{f}: {r.generados}={r.salidos}+{r.en_corredor}+{r.en_espera_entrada}")
    return _fila("T3", "Conservación de vehículos", "Generados = salidos + en corredor + en espera de entrada.",
                 "factor 0.5, 1 y 2; 900 s; semilla 7", "La igualdad se cumple en las tres corridas", "; ".join(detalle), ok)


def t4_repetibilidad():
    def corrida(semilla):
        cfg = cargar_config(simulacion={"duracion_s": 600.0, "calentamiento_s": 60.0})
        s = Simulacion(cfg, semilla=semilla)
        r = s.ejecutar()
        return [(v.id, v.cat, v.carril, round(v.t_entrada, 6), round(v.t_salida, 6)) for v in r.vehiculos]
    a, b, c = corrida(42), corrida(42), corrida(43)
    ok = a == b and a != c
    obs = f"semilla 42 vs 42 idénticas: {a == b} ({len(a)} vehículos); semilla 42 vs 43 distintas: {a != c}"
    return _fila("T4", "Repetibilidad con semilla fija", "Misma semilla = mismos resultados; otra semilla = otros resultados.",
                 "semillas 42, 42 y 43; 600 s", "Idénticas con la misma semilla, distintas con otra", obs, ok)


def t5_un_paso_manual():
    """Compara un paso del código con el cálculo manual de la rama de aceleración de Gipps."""
    cfg = cargar_config()
    s = Simulacion(cfg)
    p = cfg["categorias"]["auto"]
    veh = Vehiculo(0, "auto", 0, 0.0, 0.0, 0.0, 0.0)
    esperado = 2.5 * p["a_m_s2"] * cfg["gipps"]["tau_s"] * (1 - 0 / p["v_deseada_m_s"]) * math.sqrt(0.025 + 0)
    observado = s._v_gipps(veh, None, 0.0)
    ok = abs(esperado - observado) < 1e-9
    return _fila("T5", "Comparación manual de un paso", "Un auto parado, sin líder, acelera según la ecuación de Gipps.",
                 "a=1.7 m/s², tau=0.6667 s, V=8.33 m/s, v=0", f"v = 2.5·a·tau·sqrt(0.025) = {esperado:.5f} m/s",
                 f"{observado:.5f} m/s", ok)


def t6_semaforo_rojo_permanente():
    cfg = cargar_config(semaforo={"verde_s": 0.0, "amarillo_s": 0.0, "rojo_s": 1e9},
                        simulacion={"duracion_s": 600.0, "calentamiento_s": 60.0})
    s = Simulacion(cfg)
    x_max = -math.inf
    while s.t < s.duracion:
        s.paso()
        if s.activos:
            x_max = max(x_max, max(v.x for v in s.activos))
    r = s.res
    ok = r.salidos == 0 and x_max < s.x_linea
    obs = f"salidos={r.salidos}, x máx. de un vehículo={x_max:.1f} m (línea en {s.x_linea:.0f} m), separación mín.={r.min_separacion_m:.2f} m"
    return _fila("T6", "Semáforo en rojo permanente", "Con rojo continuo ningún vehículo debe cruzar la línea de detención.",
                 "rojo=1e9 s, 600 s, flujo base", "0 salidas y todos los vehículos antes de la línea", obs, ok)


def t7_no_colision_y_rangos():
    cfg = cargar_config(demanda={"factor_flujo": 2.0}, simulacion={"duracion_s": 1800.0, "calentamiento_s": 60.0})
    s = Simulacion(cfg, semilla=11)
    r = s.ejecutar()
    vmax_cfg = max(c["v_deseada_m_s"] for c in cfg["categorias"].values())
    ok = (r.min_separacion_m >= cfg["gipps"]["margen_m"] - 1e-6 and r.v_min_m_s >= 0
          and r.v_max_m_s <= vmax_cfg + 1e-9)
    obs = (f"separación mín.={r.min_separacion_m:.2f} m, v mín.={r.v_min_m_s:.2f} m/s, "
           f"v máx.={r.v_max_m_s:.2f} m/s (límite {vmax_cfg:.2f})")
    return _fila("T7", "No colisión y rangos de velocidad", "Propiedad crítica de Gipps: separación nunca menor que el margen; 0 ≤ v ≤ V.",
                 "factor 2, 1800 s, semilla 11", f"separación ≥ {cfg['gipps']['margen_m']} m y 0 ≤ v ≤ {vmax_cfg:.2f} m/s", obs, ok)


def t8_duracion_exacta_e_intervalo_final():
    """La simulación termina en la duración configurada y limita el último intervalo."""
    cfg = cargar_config(simulacion={
        "duracion_s": 1000.1,
        "calentamiento_s": 100.0,
        "intervalo_reporte_s": 300.0,
    })
    s = Simulacion(cfg, semilla=19)
    r = s.ejecutar()
    resumen = resumir(s, r)
    ultimo = resumen["colas_por_intervalo"][-1]
    ok = (abs(s.t - 1000.1) < 1e-9
          and ultimo["hasta_s"] == 1000.1
          and ultimo["hasta_s"] <= s.duracion)
    obs = (f"tiempo final={s.t:.4f} s; último intervalo="
           f"[{ultimo['desde_s']:.1f}, {ultimo['hasta_s']:.1f}] s")
    return _fila("T8", "Duración e intervalo final", "La corrida no debe sobrepasar su duración y el último intervalo debe cerrarse en ella.",
                 "duración=1000.1 s; calentamiento=100 s; intervalo=300 s",
                 "tiempo final=1000.1 s y fin del último intervalo=1000.1 s", obs, ok)


def t9_duracion_base_65_minutos():
    """La configuración base usa 5 min de calentamiento y 60 min medidos."""
    cfg = cargar_config()
    s = cfg["simulacion"]
    medicion = s["duracion_s"] - s["calentamiento_s"]
    ok = (s["calentamiento_s"] == 300.0 and s["duracion_s"] == 3900.0
          and medicion == 3600.0)
    obs = (f"calentamiento={s['calentamiento_s']:.0f} s; duración total="
           f"{s['duracion_s']:.0f} s; medición={medicion:.0f} s")
    return _fila("T9", "Ventana de medición base", "Comprobar 5 min de calentamiento más 60 min completos de medición.",
                 "configuracion/base.json", "300 s + 3600 s = 3900 s", obs, ok)


TODAS = [t1_inicializacion, t2_flujo_cero, t3_conservacion, t4_repetibilidad,
         t5_un_paso_manual, t6_semaforo_rojo_permanente, t7_no_colision_y_rangos,
         t8_duracion_exacta_e_intervalo_final, t9_duracion_base_65_minutos]
