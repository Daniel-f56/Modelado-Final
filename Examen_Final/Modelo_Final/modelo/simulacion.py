"""Microsimulación del corredor: seguimiento vehicular de Gipps + semáforo + colas.

Mecanismo principal (ver informe, sección "Especificación del modelo"):
  1. Los vehículos llegan al punto E con un proceso de Poisson (flujo configurable).
  2. Cada vehículo avanza en su carril según el modelo de Gipps (1981):
     la velocidad en el siguiente paso es el mínimo entre la velocidad que
     alcanzaría acelerando y la máxima velocidad con la que aún podría frenar
     sin chocar con el vehículo de adelante.
  3. El semáforo se trata como un obstáculo detenido en la línea de detención
     mientras no esté en verde y el vehículo todavía pueda frenar a tiempo.
  4. Los vehículos salen en el punto X (fin del corredor).
  5. Se miden tiempo de recorrido E-X, velocidad promedio (= longitud / tiempo
     medio) y longitud de cola al final de cada fase roja (definiciones de la
     Tabla 4 del segundo parcial).

Limitaciones declaradas (todavía NO implementado):
  - cambios de carril (el carril se elige al entrar y no cambia);
  - posición lateral y maniobras propias de las motocicletas;
  - intersección con accesos laterales y paso peatonal.
"""
import math
from dataclasses import dataclass, field

import numpy as np

VERDE, AMARILLO, ROJO = "verde", "amarillo", "rojo"


@dataclass
class Vehiculo:
    id: int
    cat: str
    carril: int
    x: float          # posición del frente del vehículo [m] desde E
    v: float          # velocidad [m/s]
    t_generado: float  # instante en que llegó a la cola de entrada [s]
    t_entrada: float   # instante en que cruzó E (x = 0) [s]
    t_salida: float = math.nan


@dataclass
class Resultados:
    vehiculos: list = field(default_factory=list)   # vehículos que salieron
    colas: list = field(default_factory=list)       # una fila por fin de rojo
    trayectorias: list = field(default_factory=list)  # (id, cat, carril, t, x, v)
    generados: int = 0
    salidos: int = 0
    en_corredor: int = 0
    en_espera_entrada: int = 0
    min_separacion_m: float = math.inf
    v_min_m_s: float = math.inf
    v_max_m_s: float = -math.inf


class Simulacion:
    def __init__(self, cfg, semilla=None, registrar_trayectorias=False):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg["simulacion"]["semilla"] if semilla is None else semilla)
        self.registrar_tray = registrar_trayectorias

        self.L = cfg["geometria"]["longitud_m"]
        self.x_linea = cfg["geometria"]["x_semaforo_m"]
        self.n_carriles = cfg["geometria"]["carriles"]
        sem = cfg["semaforo"]
        self.t_verde, self.t_amar, self.t_rojo = sem["verde_s"], sem["amarillo_s"], sem["rojo_s"]
        self.ciclo = self.t_verde + self.t_amar + self.t_rojo
        self.desfase = sem["desfase_s"]
        self.tau = cfg["gipps"]["tau_s"]
        self.dt = self.tau  # el paso de tiempo coincide con el tiempo de reacción (Gipps, 1981)
        self.margen = cfg["gipps"]["margen_m"]
        self.cats = cfg["categorias"]
        comp = cfg["demanda"]["composicion"]
        self.nombres_cat = list(comp.keys())
        self.prob_cat = np.array([comp[c] for c in self.nombres_cat])
        self.lam_s = (cfg["demanda"]["flujo_veh_h"] * cfg["demanda"]["factor_flujo"]) / 3600.0
        self.v_cola = cfg["cola"]["umbral_velocidad_m_s"]
        self.sep_cola = cfg["cola"]["umbral_separacion_m"]
        self.duracion = cfg["simulacion"]["duracion_s"]

        self.t = 0.0
        self.activos = []        # vehículos dentro del corredor
        self.espera = []         # vehículos esperando para cruzar E (cola de entrada)
        self._sig_id = 0
        self.res = Resultados()

    # ------------------------------------------------------------------ semáforo
    def fase(self, t):
        """Fase del semáforo en el instante t. Orden del ciclo: verde, amarillo, rojo."""
        r = (t + self.desfase) % self.ciclo
        if r < self.t_verde:
            return VERDE
        if r < self.t_verde + self.t_amar:
            return AMARILLO
        return ROJO

    # ------------------------------------------------------------------ Gipps
    def _v_gipps(self, veh, gap_neto, v_lider, margen_extra=None):
        """Velocidad del vehículo en t+tau según Gipps (1981).

        gap_neto: distancia frente-del-lider(parte trasera) a frente-del-vehículo [m],
                  o None si no hay obstáculo delante.
        """
        p = self.cats[veh.cat]
        a, B, V, tau = p["a_m_s2"], p["b_m_s2"], p["v_deseada_m_s"], self.tau
        v = veh.v
        # Rama de aceleración libre
        v_acc = v + 2.5 * a * tau * (1.0 - v / V) * math.sqrt(0.025 + v / V)
        v_acc = min(v_acc, V)
        if gap_neto is None:
            return max(0.0, v_acc)
        # Rama de seguridad (frenado)
        B_hat = (B + 3.0) / 2.0   # estimación del frenado del líder, Gipps (1981)
        margen = self.margen if margen_extra is None else margen_extra
        g = gap_neto - margen
        radicando = B * B * tau * tau + B * (2.0 * g - v * tau + v_lider ** 2 / B_hat)
        v_seg = -B * tau + math.sqrt(max(radicando, 0.0))
        return max(0.0, min(v_acc, v_seg))

    def _puede_frenar(self, veh):
        """True si el vehículo alcanza a detenerse antes de la línea con su frenado b."""
        dist = self.x_linea - veh.x
        if dist < 0:
            return False
        B = self.cats[veh.cat]["b_m_s2"]
        return dist + 1e-9 >= veh.v ** 2 / (2.0 * B)

    def _lideres(self):
        """Devuelve, para cada carril, la lista de vehículos ordenada de adelante hacia atrás."""
        por_carril = [[] for _ in range(self.n_carriles)]
        for v in self.activos:
            por_carril[v.carril].append(v)
        for lista in por_carril:
            lista.sort(key=lambda v: -v.x)
        return por_carril

    # ------------------------------------------------------------------ llegadas y entrada
    def _generar_llegadas(self, dt_paso):
        n = self.rng.poisson(self.lam_s * dt_paso)
        for _ in range(n):
            cat = self.nombres_cat[int(self.rng.choice(len(self.nombres_cat), p=self.prob_cat))]
            self.espera.append((self._sig_id, cat, self.t))
            self._sig_id += 1
            self.res.generados += 1

    def _intentar_entradas(self):
        """Pasa de la cola de entrada al corredor, en orden de llegada (FIFO)."""
        while self.espera:
            vid, cat, t_gen = self.espera[0]
            por_carril = self._lideres()
            candidatos = []
            for c, lista in enumerate(por_carril):
                lider = lista[-1] if lista else None  # el más cercano a x = 0 es el último
                tmp = Vehiculo(vid, cat, c, 0.0, 0.0, t_gen, self.t)
                if lider is None:
                    v_in = self.cats[cat]["v_deseada_m_s"] * 0.5
                    candidatos.append((float("inf"), c, v_in))
                    continue
                gap = lider.x - self.cats[lider.cat]["longitud_m"] - 0.0
                v_in = min(self.cats[cat]["v_deseada_m_s"] * 0.5, lider.v)
                tmp.v = v_in
                v_seg = self._v_gipps(tmp, gap, lider.v)
                if gap > self.margen and v_seg >= v_in - 1e-9:
                    candidatos.append((gap, c, v_in))
            if not candidatos:
                break  # la cabeza de la cola no puede entrar: nadie más puede (FIFO)
            mejor = max(c[0] for c in candidatos)
            elegibles = [c for c in candidatos if c[0] == mejor]
            _, carril, v_in = elegibles[int(self.rng.integers(len(elegibles)))]
            self.espera.pop(0)
            self.activos.append(Vehiculo(vid, cat, carril, 0.0, v_in, t_gen, self.t))

    # ------------------------------------------------------------------ dinámica
    def _paso_dinamica(self, dt_paso):
        fase = self.fase(self.t)
        por_carril = self._lideres()
        nuevas_v = {}
        for lista in por_carril:
            for i, veh in enumerate(lista):
                gap, v_lider = None, 0.0
                if i > 0:
                    lider = lista[i - 1]
                    gap = lider.x - self.cats[lider.cat]["longitud_m"] - veh.x
                    v_lider = lider.v
                # El semáforo actúa como obstáculo detenido si no está en verde y
                # el vehículo aún puede frenar antes de la línea.
                if fase != VERDE and veh.x < self.x_linea and self._puede_frenar(veh):
                    gap_sem = self.x_linea - veh.x
                    if gap is None or gap_sem < gap:
                        gap, v_lider = gap_sem, 0.0
                nuevas_v[veh.id] = self._v_gipps(veh, gap, v_lider)
        # Actualización sincrónica de posiciones (regla del trapecio)
        sobrevivientes = []
        for veh in self.activos:
            v_new = nuevas_v[veh.id]
            x_old = veh.x
            x_new = x_old + 0.5 * (veh.v + v_new) * dt_paso
            if x_new >= self.L:
                frac = (self.L - x_old) / max(x_new - x_old, 1e-12)
                veh.t_salida = self.t + frac * dt_paso
                veh.x = self.L
                self.res.vehiculos.append(veh)
                self.res.salidos += 1
                continue
            veh.x, veh.v = x_new, v_new
            sobrevivientes.append(veh)
        self.activos = sobrevivientes

    # ------------------------------------------------------------------ medición
    def _cola_por_carril(self):
        """Cola en la aproximación al semáforo, según la definición de la Tabla 4."""
        resultado = []
        for lista in self._lideres():
            previos = [v for v in lista if v.x < self.x_linea]
            borde = self.x_linea
            n, cola_cola = 0, self.x_linea
            for veh in previos:
                if veh.v <= self.v_cola and (borde - veh.x) <= self.sep_cola:
                    n += 1
                    borde = veh.x - self.cats[veh.cat]["longitud_m"]
                    cola_cola = borde
                else:
                    break
            resultado.append((n, self.x_linea - cola_cola if n else 0.0))
        return resultado

    def _registrar_cola_fin_de_rojo(self):
        por_carril = self._cola_por_carril()
        self.res.colas.append({
            "t_s": round(self.t, 3),
            "n_vehiculos": sum(n for n, _ in por_carril),
            "longitud_m": max(l for _, l in por_carril),
            **{f"longitud_carril{c}_m": l for c, (_, l) in enumerate(por_carril)},
        })

    def _auditar(self):
        r = self.res
        for lista in self._lideres():
            for i, veh in enumerate(lista):
                r.v_min_m_s = min(r.v_min_m_s, veh.v)
                r.v_max_m_s = max(r.v_max_m_s, veh.v)
                if i > 0:
                    lider = lista[i - 1]
                    sep = lider.x - self.cats[lider.cat]["longitud_m"] - veh.x
                    r.min_separacion_m = min(r.min_separacion_m, sep)

    # ------------------------------------------------------------------ bucle principal
    def paso(self):
        # Acortar el último paso si la duración no es múltiplo exacto de dt.
        dt_paso = min(self.dt, self.duracion - self.t)
        if dt_paso <= 0:
            return
        fase_ahora = self.fase(self.t)
        fin_de_rojo = fase_ahora == ROJO and self.fase(self.t + dt_paso) != ROJO
        self._generar_llegadas(dt_paso)
        self._intentar_entradas()
        if fin_de_rojo:
            self._registrar_cola_fin_de_rojo()
        self._paso_dinamica(dt_paso)
        self._auditar()
        if self.registrar_tray:
            for veh in self.activos:
                self.res.trayectorias.append((veh.id, veh.cat, veh.carril, round(self.t, 3), round(veh.x, 3), round(veh.v, 3)))
        self.t = min(self.t + dt_paso, self.duracion)

    def ejecutar(self):
        while self.t < self.duracion - 1e-12:
            self.paso()
        self.res.en_corredor = len(self.activos)
        self.res.en_espera_entrada = len(self.espera)
        return self.res


# ---------------------------------------------------------------------- resumen
def resumir(sim, res):
    """Calcula las salidas de interés con las definiciones de la Tabla 4."""
    cfg = sim.cfg
    t0 = cfg["simulacion"]["calentamiento_s"]
    L = sim.L
    veh = [v for v in res.vehiculos if v.t_entrada >= t0]
    out = {"n_vehiculos_medidos": len(veh)}

    def tt_vel(lista):
        if not lista:
            return None, None
        tt = float(np.mean([v.t_salida - v.t_entrada for v in lista]))
        return tt, 3.6 * L / tt  # velocidad = longitud / tiempo medio (Tabla 4)

    out["tiempo_recorrido_medio_s"], out["velocidad_promedio_kmh"] = tt_vel(veh)
    out["por_categoria"] = {}
    for c in sim.nombres_cat:
        tt, vel = tt_vel([v for v in veh if v.cat == c])
        out["por_categoria"][c] = {"n": len([v for v in veh if v.cat == c]),
                                   "tiempo_recorrido_medio_s": tt, "velocidad_promedio_kmh": vel}
    colas = [c for c in res.colas if c["t_s"] >= t0]
    out["n_fines_de_rojo_medidos"] = len(colas)
    out["cola_max_m"] = max((c["longitud_m"] for c in colas), default=0.0)
    out["cola_mediana_m"] = float(np.median([c["longitud_m"] for c in colas])) if colas else 0.0
    out["cola_max_vehiculos"] = max((c["n_vehiculos"] for c in colas), default=0)
    # Reporte por intervalo (15 min por defecto)
    inter = cfg["simulacion"]["intervalo_reporte_s"]
    por_int = []
    k = 0
    while t0 + k * inter < sim.duracion - 1e-9:
        a = t0 + k * inter
        b = min(t0 + (k + 1) * inter, sim.duracion)
        cs = [c["longitud_m"] for c in colas if a <= c["t_s"] < b]
        por_int.append({"desde_s": a, "hasta_s": b, "n_colas": len(cs),
                        "cola_max_m": max(cs) if cs else 0.0,
                        "cola_mediana_m": float(np.median(cs)) if cs else 0.0})
        k += 1
    out["colas_por_intervalo"] = por_int
    out["generados"] = res.generados
    out["salidos"] = res.salidos
    out["en_corredor_al_final"] = res.en_corredor
    out["en_espera_de_entrada_al_final"] = res.en_espera_entrada
    # Los tiempos de recorrido se calculan solo para vehículos que completaron
    # el trayecto y entraron después del calentamiento. Los que siguen dentro
    # al terminar la corrida se contabilizan, pero no se imputan tiempos.
    out["vehiculos_medidos_no_completados"] = sum(
        1 for v in sim.activos if v.t_entrada >= t0
    )
    out["flujo_entrada_veh_h"] = cfg["demanda"]["flujo_veh_h"] * cfg["demanda"]["factor_flujo"]
    out["calentamiento_s"] = t0
    out["tiempo_medicion_s"] = sim.duracion - t0
    out["duracion_total_s"] = sim.duracion
    return out
