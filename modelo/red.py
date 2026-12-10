"""Microsimulación de la red vial completa del corredor Parque San Agustín - Parque Central.

Extiende el modelo microscópico de Gipps (1981) desde un único segmento 1D hacia
un grafo dirigido de nodos (A-H) y tramos de sentido único, incorporando:
  - Entradas ponderadas en A, C, E, G y H con llegadas de Poisson.
  - Nodo H: bifurcación sur de Cl 10a. Recibe desde F (14 m) y desde el sur, y
    solo entrega hacia G (65 m). F ya no es entrada; solo entrega y permite salir.
  - Dos semáforos en fases opuestas en el nodo A0 (accesos externos norte y oeste)
    y dos semáforos en fases opuestas en el nodo D (tramos internos A0-D y C-D).
  - Probabilidades de giro en A, D y F, con transferencia segura entre tramos.
  - Medición de colas al final de cada rojo en los cuatro accesos semaforizados y
    métricas de tiempo de recorrido, velocidad media y balance de vehículos.
"""
import math
from dataclasses import dataclass, field

import numpy as np

VERDE, AMARILLO, ROJO = "verde", "amarillo", "rojo"

# Nodo de la red al que pertenece cada clave de entrada externa
_NODO_DE_ENTRADA = {"A0_norte": "A0", "A0_oeste": "A0"}


@dataclass
class VehiculoRed:
    id: int
    cat: str
    origen_entrada: str     # nodo donde fue generado (A, C, E, F, G)
    tramo_id: str
    carril: int
    x: float                # posición longitudinal en el tramo actual [m]
    v: float                # velocidad actual [m/s]
    t_generado: float       # instante de llegada Poisson [s]
    t_entrada_red: float    # instante de ingreso al primer tramo interno (o NaN en acceso A)
    siguiente: str          # próximo tramo_id o "SALIDA"
    distancia_interna_m: float = 0.0
    t_salida: float = math.nan
    frenando: bool = False
    tramos_recorridos: list = field(default_factory=list)
    # Paradas de buseta para subir/bajar pasajeros
    parada_x: float = None          # posición de la parada en el tramo actual (None = sin parada)
    parada_duracion: float = 0.0    # duración de la parada [s]
    parada_restante: float = 0.0    # tiempo restante de parada [s]
    en_parada: bool = False         # True mientras la buseta está detenida


@dataclass
class ResultadosRed:
    vehiculos: list = field(default_factory=list)     # vehículos que completaron salida
    colas: list = field(default_factory=list)         # registros de cola al fin de rojo
    generados: int = 0
    salidos: int = 0
    en_red: int = 0
    en_espera_entrada: int = 0
    generados_por_nodo: dict = field(default_factory=dict)
    salidos_por_nodo: dict = field(default_factory=dict)
    min_separacion_m: float = math.inf
    v_min_m_s: float = math.inf
    v_max_m_s: float = -math.inf


class SemaforoOposicion:
    """Controlador de dos accesos en fases opuestas (nunca verde simultáneo)."""

    def __init__(self, nodo_id, cfg_sem):
        self.nodo_id = nodo_id
        self.acceso_1 = cfg_sem["acceso_1"]
        self.acceso_2 = cfg_sem["acceso_2"]
        self.v1 = float(cfg_sem["verde_1_s"])
        self.a1 = float(cfg_sem["amarillo_1_s"])
        self.v2 = float(cfg_sem["verde_2_s"])
        self.a2 = float(cfg_sem["amarillo_2_s"])
        self.tr = float(cfg_sem.get("todo_rojo_s", 0.0))
        self.desfase = float(cfg_sem.get("desfase_s", 0.0))
        self.ciclo = self.v1 + self.a1 + self.tr + self.v2 + self.a2 + self.tr

    def estado(self, t):
        """Devuelve {acceso: (fase, tiempo_restante_fase_s)} en el instante t."""
        r = (t + self.desfase) % self.ciclo
        t_a1 = self.v1 + self.a1
        t_r1 = t_a1 + self.tr
        t_v2 = t_r1 + self.v2
        t_a2 = t_v2 + self.a2

        if r < self.v1:
            return {
                self.acceso_1: (VERDE, self.v1 - r),
                self.acceso_2: (ROJO, t_r1 - r),
            }
        if r < t_a1:
            return {
                self.acceso_1: (AMARILLO, t_a1 - r),
                self.acceso_2: (ROJO, t_r1 - r),
            }
        if r < t_r1:
            return {
                self.acceso_1: (ROJO, self.ciclo - r),
                self.acceso_2: (ROJO, t_r1 - r),
            }
        if r < t_v2:
            return {
                self.acceso_1: (ROJO, self.ciclo - r),
                self.acceso_2: (VERDE, t_v2 - r),
            }
        if r < t_a2:
            return {
                self.acceso_1: (ROJO, self.ciclo - r),
                self.acceso_2: (AMARILLO, t_a2 - r),
            }
        return {
            self.acceso_1: (ROJO, self.ciclo - r),
            self.acceso_2: (ROJO, self.ciclo - r),
        }

    def fase(self, t, acceso):
        return self.estado(t)[acceso][0]


class TramoRed:
    """Arco dirigido de sentido único con N carriles y opcionalmente semáforo al final."""

    def __init__(self, tid, origen, destino, calle, longitud_m, carriles, puntos,
                 es_externo=False, x_semaforo=None):
        self.id = tid
        self.origen = origen
        self.destino = destino
        self.calle = calle
        self.L = float(longitud_m)
        self.n_carriles = int(carriles)
        self.puntos = puntos
        self.es_externo = es_externo
        self.x_semaforo = x_semaforo
        self.activos = []

    def lideres_por_carril(self):
        por_carril = [[] for _ in range(self.n_carriles)]
        for v in self.activos:
            por_carril[v.carril].append(v)
        for lista in por_carril:
            lista.sort(key=lambda v: -v.x)
        return por_carril


class SimulacionRed:
    """Microsimulación de la red completa (nodos A-G) basada en Gipps (1981)."""

    def __init__(self, cfg, semilla=None):
        self.cfg = cfg
        self.semilla = int(cfg["simulacion"]["semilla"] if semilla is None else semilla)
        self.rng = np.random.default_rng(self.semilla)

        self.tau = float(cfg["gipps"]["tau_s"])
        self.dt = self.tau
        self.margen = float(cfg["gipps"]["margen_m"])
        self.cats = cfg["categorias"]
        comp = cfg["demanda"]["composicion"]
        self.nombres_cat = list(comp.keys())
        self.prob_cat = np.array([comp[c] for c in self.nombres_cat], dtype=float)
        self.v_cola = float(cfg["cola"]["umbral_velocidad_m_s"])
        self.sep_cola = float(cfg["cola"]["umbral_separacion_m"])
        self.duracion = float(cfg["simulacion"]["duracion_s"])

        geom = cfg["geometria"]
        margen_sem = float(geom.get("margen_semaforo_m", 5.0))
        l_aprox_a = float(geom.get("distancia_aprox_entrada_a_m", 60.0))
        carriles_def = int(geom.get("carriles_defecto", 2))

        # Semáforos en A y B
        self.semaforos = {
            nid: SemaforoOposicion(nid, scfg)
            for nid, scfg in cfg["semaforos"].items()
        }
        self._sem_por_tramo = {}
        for sem in self.semaforos.values():
            self._sem_por_tramo[sem.acceso_1] = sem
            self._sem_por_tramo[sem.acceso_2] = sem

        # Tramos internos + accesos externos semaforizados de A
        self.tramos = {}
        for t in cfg["tramos"]:
            tid = t["id"]
            x_sem = float(t["longitud_m"]) - margen_sem if tid in self._sem_por_tramo else None
            self.tramos[tid] = TramoRed(
                tid=tid, origen=t["origen"], destino=t["destino"], calle=t["calle"],
                longitud_m=t["longitud_m"], carriles=t.get("carriles", carriles_def),
                puntos=t["puntos"], es_externo=False, x_semaforo=x_sem,
            )

        for aid, acfg in cfg["accesos_externos"].items():
            x_sem = l_aprox_a - margen_sem if aid in self._sem_por_tramo else None
            self.tramos[aid] = TramoRed(
                tid=aid, origen="EXT", destino=acfg["nodo"], calle=acfg["calle"],
                longitud_m=l_aprox_a, carriles=carriles_def,
                puntos=acfg["puntos"], es_externo=True, x_semaforo=x_sem,
            )

        # Rutas de entrada por nodo según pesos relativos
        self._configurar_demanda()

        self.t = 0.0
        self._sig_id = 0
        self.esperas = {k: [] for k in self.lambdas_entrada}
        self.salientes_visuales = []
        self.historial_series = []
        self._ultimo_muestreo_serie = -1e9
        self.res = ResultadosRed(
            generados_por_nodo={nid: 0 for nid in cfg["nodos"]},
            salidos_por_nodo={nid: 0 for nid in cfg["nodos"]},
        )

    def _configurar_demanda(self):
        cfg = self.cfg
        flujo_total = float(cfg["demanda"]["flujo_total_veh_h"]) * float(cfg["demanda"]["factor_flujo"])
        pesos = {nid: max(0.0, float(n.get("peso_entrada", 0.0))) for nid, n in cfg["nodos"].items()}
        suma_pesos = sum(pesos.values())
        self.lambdas_entrada = {}
        if suma_pesos <= 0 or flujo_total <= 0:
            for clave in ("A0_norte", "A0_oeste", "C0", "E", "B", "A"):
                self.lambdas_entrada[clave] = 0.0
            return

        # A reparte su peso entre A_norte y A_oeste
        peso_a = pesos.get("A0", 0.0)
        acc = cfg["accesos_externos"]
        w_an = float(acc["A0_norte"].get("peso", 0.5))
        w_ao = float(acc["A0_oeste"].get("peso", 0.5))
        s_a = max(w_an + w_ao, 1e-9)
        self.lambdas_entrada["A0_norte"] = (flujo_total * (peso_a / suma_pesos) * (w_an / s_a)) / 3600.0
        self.lambdas_entrada["A0_oeste"] = (flujo_total * (peso_a / suma_pesos) * (w_ao / s_a)) / 3600.0
        for nid in ("C0", "E", "B", "A"):
            self.lambdas_entrada[nid] = (flujo_total * (pesos.get(nid, 0.0) / suma_pesos)) / 3600.0

        self._configurar_composicion_por_entrada()

    def _configurar_composicion_por_entrada(self):
        """Reparte la cuota global de busetas, en mitades, entre A_oeste y H."""
        comp = self.cfg["demanda"]["composicion"]
        total_lam = sum(self.lambdas_entrada.values())
        p_bus_global = float(comp.get("buseta", 0.0))
        sum_otros = sum(float(comp[c]) for c in self.nombres_cat if c != "buseta")
        # Reparto de la cuota global de busetas: A 45 %, H 45 %, G 10 %.
        cuotas_bus = {"A0_oeste": 0.45, "A": 0.45, "B": 0.10}

        p_bus_por_clave = {}
        for clave, frac in cuotas_bus.items():
            share = (self.lambdas_entrada.get(clave, 0.0) / total_lam) if total_lam > 0 else 0.0
            cuota = p_bus_global * frac
            p = min(1.0, cuota / share) if (share > 0 and cuota > 0) else 0.0
            if sum_otros <= 0 and cuota > 0:
                p = 1.0
            p_bus_por_clave[clave] = p

        self.prob_cat_por_entrada = {}
        for clave in self.lambdas_entrada:
            if clave in p_bus_por_clave:
                p_bus = p_bus_por_clave[clave]
                probs = []
                for c in self.nombres_cat:
                    if c == "buseta":
                        probs.append(p_bus)
                    elif sum_otros > 0:
                        probs.append((1.0 - p_bus) * (float(comp[c]) / sum_otros))
                    else:
                        probs.append(0.0)
            else:
                probs = []
                for c in self.nombres_cat:
                    if c == "buseta":
                        probs.append(0.0)
                    elif sum_otros > 0:
                        probs.append(float(comp[c]) / sum_otros)
                    else:
                        probs.append(float(comp[c]))
            arr = np.array(probs, dtype=float)
            s = arr.sum()
            self.prob_cat_por_entrada[clave] = arr / s if s > 0 else self.prob_cat

    def actualizar_parametros_en_vivo(self, flujo_total_veh_h=None, factor_flujo=None,
                                      composicion=None, semaforos=None, giros=None):
        """Permite ajustar demanda, composición, semáforos y giros en caliente desde la UI."""
        if flujo_total_veh_h is not None:
            self.cfg["demanda"]["flujo_total_veh_h"] = max(0.0, float(flujo_total_veh_h))
        if factor_flujo is not None:
            self.cfg["demanda"]["factor_flujo"] = max(0.0, float(factor_flujo))
        if composicion:
            limpia = {c: max(0.0, float(composicion.get(c, 0.0))) for c in self.nombres_cat}
            total_c = sum(limpia.values())
            if total_c > 0:
                self.cfg["demanda"]["composicion"] = {c: limpia[c] / total_c for c in self.nombres_cat}
                self.prob_cat = np.array([self.cfg["demanda"]["composicion"][c] for c in self.nombres_cat], dtype=float)
        self._configurar_demanda()

        if semaforos:
            for nid, vals in semaforos.items():
                if nid in self.cfg["semaforos"]:
                    self.cfg["semaforos"][nid].update(vals)
                    self.semaforos[nid] = SemaforoOposicion(nid, self.cfg["semaforos"][nid])
                    sem = self.semaforos[nid]
                    self._sem_por_tramo[sem.acceso_1] = sem
                    self._sem_por_tramo[sem.acceso_2] = sem

        if giros:
            for clave, probs in giros.items():
                if clave in self.cfg["probabilidades_giro"] and abs(sum(probs.values()) - 1.0) <= 1e-4:
                    self.cfg["probabilidades_giro"][clave].update(probs)

    # ------------------------------------------------------------------ decisiones de giro
    def _elegir_giro(self, clave_giro):
        probs = self.cfg["probabilidades_giro"][clave_giro]
        opciones = list(probs.keys())
        p = np.array([probs[k] for k in opciones], dtype=float)
        p /= p.sum()
        return opciones[int(self.rng.choice(len(opciones), p=p))]

    def _siguiente_desde_tramo(self, tramo_id, cat=None):
        if cat == "buseta":
            # Buseta: entra por A (A->B o A->C->E->F), por H (H->G->D->B)
            # o por G (G->D->B). Sale por la calle este si llega a B desde A;
            # si llega a B desde D, sale por la calle norte.
            if tramo_id in ("A0_norte", "A0_oeste"):
                return self._elegir_giro("A0")
            if tramo_id == "A0-C0":
                return "C0-E"
            if tramo_id == "C0-E":
                return "E-F"
            if tramo_id == "B_este":
                return "B-C"
            if tramo_id in ("A_sur", "F-A"):
                return "A-B"
            if tramo_id == "A-B":
                return "B-C"
            if tramo_id == "B-C":
                return "C-D"
            return "SALIDA"

        if tramo_id in ("A0_norte", "A0_oeste"):
            return self._elegir_giro("A0")
        if tramo_id in ("A0-D", "C-D"):
            return "SALIDA"
        if tramo_id in ("A0-C0", "C-C0"):
            return "C0-E"
        if tramo_id == "C0-E":
            return "E-F"
        if tramo_id == "E-F":
            return self._elegir_giro("F_desde_E")
        if tramo_id == "B_este":
            return "B-C"
        if tramo_id in ("F-A", "A_sur"):
            return "A-B"
        if tramo_id == "A-B":
            return "B-C"
        if tramo_id == "B-C":
            return self._elegir_giro("C")
        return "SALIDA"

    def _elegir_salida_visual(self, nodo_salida, tramo_origen, cat=None):
        if nodo_salida == "D" and cat == "buseta":
            # Buseta desde A (A0) sale por D_este; buseta desde el corredor (via C) sale por D_norte.
            return "D_norte" if tramo_origen == "C-D" else "D_este"
        if nodo_salida == "D":
            if tramo_origen == "C-D":
                return "D_norte" if self.rng.random() < 0.75 else "D_este"
            return "D_este" if self.rng.random() < 0.75 else "D_norte"
        if nodo_salida == "C":
            return "C_este"
        return "F_sur"

    # ------------------------------------------------------------------ Gipps
    def _v_gipps(self, cat, v, gap_neto, v_lider):
        p = self.cats[cat]
        a, B, V, tau = p["a_m_s2"], p["b_m_s2"], p["v_deseada_m_s"], self.tau
        v_acc = v + 2.5 * a * tau * (1.0 - v / V) * math.sqrt(0.025 + v / V)
        v_acc = min(v_acc, V)
        if gap_neto is None:
            return max(0.0, v_acc)
        B_hat = (B + 3.0) / 2.0
        g = gap_neto - self.margen
        rad = B * B * tau * tau + B * (2.0 * g - v * tau + (v_lider ** 2) / B_hat)
        v_seg = -B * tau + math.sqrt(max(rad, 0.0))
        return max(0.0, min(v_acc, v_seg))

    def _puede_frenar(self, cat, x, v, x_linea):
        dist = x_linea - x
        if dist < 0:
            return False
        B = self.cats[cat]["b_m_s2"]
        return dist + 1e-9 >= (v ** 2) / (2.0 * B)

    def _candidato_ingreso(self, tramo, cat, v_deseada_entrada):
        """Evalúa en qué carril de `tramo` hay espacio seguro para entrar en x=0."""
        por_carril = tramo.lideres_por_carril()
        candidatos = []
        for c, lista in enumerate(por_carril):
            lider = lista[-1] if lista else None
            if lider is None:
                v_in = min(v_deseada_entrada, self.cats[cat]["v_deseada_m_s"] * 0.65)
                candidatos.append((float("inf"), c, v_in))
                continue
            gap = lider.x - self.cats[lider.cat]["longitud_m"]
            v_in = min(v_deseada_entrada, self.cats[cat]["v_deseada_m_s"] * 0.65, lider.v)
            v_seg = self._v_gipps(cat, v_in, gap, lider.v)
            if gap > self.margen and v_seg >= v_in - 1e-9:
                candidatos.append((gap, c, v_in))
        if not candidatos:
            return None
        mejor = max(x[0] for x in candidatos)
        elegibles = [x for x in candidatos if x[0] == mejor]
        _, carril, v_in = elegibles[int(self.rng.integers(len(elegibles)))]
        return carril, v_in

    # ------------------------------------------------------------------ llegadas y entradas
    def _generar_llegadas(self, dt_paso):
        for clave, lam in self.lambdas_entrada.items():
            if lam <= 0:
                continue
            n = int(self.rng.poisson(lam * dt_paso))
            nodo_origen = _NODO_DE_ENTRADA.get(clave, clave)
            probs_cat = self.prob_cat_por_entrada.get(clave, self.prob_cat)
            for _ in range(n):
                cat = self.nombres_cat[int(self.rng.choice(len(self.nombres_cat), p=probs_cat))]
                self.esperas[clave].append((self._sig_id, cat, nodo_origen, self.t))
                self._sig_id += 1
                self.res.generados += 1
                self.res.generados_por_nodo[nodo_origen] += 1

    def _intentar_entradas(self):
        mapa_tramo_inicial = {
            "A0_norte": "A0_norte",
            "A0_oeste": "A0_oeste",
            "C0": "C0-E",
            "E": "E-F",
            "B": "B_este",
            "A": "A_sur",
        }
        for clave, cola in self.esperas.items():
            tramo = self.tramos[mapa_tramo_inicial[clave]]
            while cola:
                vid, cat, nodo_origen, t_gen = cola[0]
                res_ing = self._candidato_ingreso(tramo, cat, self.cats[cat]["v_deseada_m_s"] * 0.5)
                if res_ing is None:
                    break
                carril, v_in = res_ing
                cola.pop(0)
                sig = self._siguiente_desde_tramo(tramo.id, cat)
                t_ent_red = math.nan if tramo.es_externo else self.t
                tramos_rec = [] if tramo.es_externo else [tramo.id]
                v_obj = VehiculoRed(
                    id=vid, cat=cat, origen_entrada=nodo_origen, tramo_id=tramo.id,
                    carril=carril, x=0.0, v=v_in, t_generado=t_gen, t_entrada_red=t_ent_red,
                    siguiente=sig, tramos_recorridos=tramos_rec,
                )
                if cat == "buseta":
                    # Programar (o no) una parada de pasajeros en este tramo.
                    if self.rng.random() < 0.40:
                        v_obj.parada_x = float(self.rng.uniform(0.25 * tramo.L, 0.75 * tramo.L))
                        v_obj.parada_duracion = float(self.rng.uniform(6.0, 14.0))
                    else:
                        v_obj.parada_x = None
                tramo.activos.append(v_obj)

    # ------------------------------------------------------------------ dinámica
    def _gap_cruce_destino(self, veh, tramo_actual):
        """Distancia libre mirando dentro del tramo destino para evitar frenazos bruscos en nodos."""
        if veh.siguiente == "SALIDA" or veh.siguiente not in self.tramos:
            return None
        dest = self.tramos[veh.siguiente]
        por_carril = dest.lideres_por_carril()
        mejores = []
        for lista in por_carril:
            if not lista:
                return None
            ultimo = lista[-1]
            gap_dest = ultimo.x - self.cats[ultimo.cat]["longitud_m"]
            mejores.append((gap_dest, ultimo.v))
        gap_dest, v_ult = max(mejores, key=lambda x: x[0])
        return (tramo_actual.L - veh.x) + gap_dest, v_ult

    def _paso_dinamica(self, dt_paso):
        # 0. Cambio de carril de motos que quedan detrás de una buseta parada:
        # la moto intenta rodear la buseta por el carril adyacente si hay espacio.
        for tramo in self.tramos.values():
            motos = [v for v in tramo.activos if v.cat == "moto"]
            for moto in motos:
                por_carril = tramo.lideres_por_carril()
                lista = por_carril[moto.carril] if moto.carril < len(por_carril) else []
                idx = next((i for i, v in enumerate(lista) if v.id == moto.id), None)
                if idx is None:
                    continue
                # ¿Hay una buseta parada a menos de 30 m delante en el mismo carril?
                bus_parada_adelante = False
                for i in range(idx):
                    v = lista[i]
                    if v.x - moto.x > 30.0:
                        break
                    if v.cat == "buseta" and v.en_parada:
                        bus_parada_adelante = True
                        break
                if not bus_parada_adelante:
                    continue
                # Intentar carril adyacente con espacio suficiente.
                for dc in (-1, 1):
                    nc = moto.carril + dc
                    if nc < 0 or nc >= tramo.n_carriles:
                        continue
                    target = por_carril[nc]
                    ahead = [v for v in target if v.x > moto.x]
                    behind = [v for v in target if v.x < moto.x]
                    if ahead:
                        a = min(ahead, key=lambda v: v.x)
                        gap_ahead = a.x - self.cats[a.cat]["longitud_m"] - moto.x
                    else:
                        gap_ahead = float("inf")
                    if behind:
                        b = max(behind, key=lambda v: v.x)
                        gap_behind = moto.x - self.cats[moto.cat]["longitud_m"] - b.x
                    else:
                        gap_behind = float("inf")
                    if gap_ahead >= self.margen + 3.0 and gap_behind >= self.margen + 3.0:
                        moto.carril = nc
                        break

        nuevas_v = {}
        # 1. Calcular velocidades en todos los tramos usando el estado previo
        for tid, tramo in self.tramos.items():
            sem = self._sem_por_tramo.get(tid)
            fase = sem.fase(self.t, tid) if sem else VERDE
            for lista in tramo.lideres_por_carril():
                for i, veh in enumerate(lista):
                    gap, v_lider = None, 0.0
                    if i > 0:
                        lider = lista[i - 1]
                        gap = lider.x - self.cats[lider.cat]["longitud_m"] - veh.x
                        v_lider = lider.v
                    else:
                        # Sin líder delante en este tramo: mirar si hay semáforo o congestión en el tramo destino
                        if tramo.x_semaforo is not None and fase != VERDE and veh.x < tramo.x_semaforo:
                            if self._puede_frenar(veh.cat, veh.x, veh.v, tramo.x_semaforo):
                                gap = tramo.x_semaforo - veh.x
                                v_lider = 0.0
                        cruce = self._gap_cruce_destino(veh, tramo)
                        if cruce is not None:
                            gap_c, v_c = cruce
                            if gap is None or gap_c < gap:
                                gap, v_lider = gap_c, v_c
                    nuevas_v[veh.id] = self._v_gipps(veh.cat, veh.v, gap, v_lider)

        # 2. Actualizar posiciones y gestionar cruces de nodos
        pendientes_cruce = []
        for tid, tramo in self.tramos.items():
            sobrevivientes = []
            for veh in tramo.activos:
                # Buseta detenida en parada: no avanza, cuenta regresiva.
                if veh.en_parada:
                    veh.parada_restante -= dt_paso
                    veh.v = 0.0
                    veh.frenando = True
                    if veh.parada_restante <= 0.0:
                        veh.en_parada = False
                        veh.parada_restante = 0.0
                        veh.v = 0.0
                    sobrevivientes.append(veh)
                    continue

                v_new = nuevas_v[veh.id]
                veh.frenando = v_new < veh.v - 0.15
                x_old = veh.x
                # ¿La buseta debe detenerse en su parada programada este paso?
                parada_este_paso = False
                if (veh.cat == "buseta" and veh.parada_x is not None and not veh.en_parada
                        and x_old < veh.parada_x):
                    x_est = x_old + 0.5 * (veh.v + v_new) * dt_paso
                    if x_est >= veh.parada_x:
                        parada_este_paso = True
                if parada_este_paso:
                    veh.x = float(veh.parada_x)
                    veh.v = 0.0
                    veh.en_parada = True
                    veh.parada_restante = float(veh.parada_duracion)
                    veh.frenando = True
                    veh.parada_x = None  # ya usada
                    sobrevivientes.append(veh)
                    continue

                x_new = x_old + 0.5 * (veh.v + v_new) * dt_paso
                if x_new >= tramo.L:
                    frac = (tramo.L - x_old) / max(x_new - x_old, 1e-12)
                    t_cruce = self.t + frac * dt_paso
                    # Se queda al final del tramo hasta resolver el cruce, para que el
                    # vehículo de atrás lo siga viendo como líder y no acelere de más.
                    veh.x, veh.v = tramo.L, v_new
                    pendientes_cruce.append((t_cruce, veh, tramo, v_new))
                    sobrevivientes.append(veh)
                else:
                    veh.x, veh.v = x_new, v_new
                    sobrevivientes.append(veh)
            tramo.activos = sobrevivientes

        # Procesar cruces ordenados por instante exacto de llegada al nodo
        pendientes_cruce.sort(key=lambda item: item[0])
        l_stub = float(self.cfg["geometria"].get("distancia_salida_visual_m", 30.0))
        for t_cruce, veh, tramo, v_new in pendientes_cruce:
            if not tramo.es_externo:
                veh.distancia_interna_m += tramo.L

            if veh.siguiente == "SALIDA":
                tramo.activos.remove(veh)
                veh.t_salida = t_cruce
                veh.x = tramo.L
                veh.v = v_new
                self.res.vehiculos.append(veh)
                self.res.salidos += 1
                self.res.salidos_por_nodo[tramo.destino] += 1
                salida_id = self._elegir_salida_visual(tramo.destino, tramo.id, veh.cat)
                self.salientes_visuales.append({
                    "id": veh.id,
                    "cat": veh.cat,
                    "salida_id": salida_id,
                    "s": 0.0,
                    "v": max(v_new, 3.0),
                    "L": l_stub,
                })
                continue

            dest = self.tramos[veh.siguiente]
            ing = self._candidato_ingreso(dest, veh.cat, max(v_new, 2.0))
            if ing is None:
                # Espera de manera segura justo al final del tramo actual
                veh.x = tramo.L
                veh.v = 0.0
                veh.frenando = True
                if not tramo.es_externo:
                    veh.distancia_interna_m -= tramo.L
                continue

            tramo.activos.remove(veh)
            carril_dest, v_in = ing
            rem_dt = max(0.0, (self.t + dt_paso) - t_cruce)
            x_dest = min(v_in * rem_dt, max(0.0, dest.L - 0.5))
            # Garantizar que no rebase al último vehículo del carril destino en el mismo paso
            lideres_dest = dest.lideres_por_carril()[carril_dest]
            if lideres_dest:
                ultimo = lideres_dest[-1]
                max_x = ultimo.x - self.cats[ultimo.cat]["longitud_m"] - self.margen
                x_dest = max(0.0, min(x_dest, max_x))
            if math.isnan(veh.t_entrada_red):
                veh.t_entrada_red = t_cruce
            veh.tramo_id = dest.id
            veh.carril = carril_dest
            veh.x = x_dest
            veh.v = v_in
            veh.siguiente = self._siguiente_desde_tramo(dest.id, veh.cat)
            veh.tramos_recorridos.append(dest.id)
            # Programar (o no) una parada de pasajeros en el nuevo tramo si es buseta.
            if veh.cat == "buseta":
                if self.rng.random() < 0.40:
                    veh.parada_x = float(self.rng.uniform(0.25 * dest.L, 0.75 * dest.L))
                    veh.parada_duracion = float(self.rng.uniform(6.0, 14.0))
                else:
                    veh.parada_x = None
                veh.en_parada = False
                veh.parada_restante = 0.0
            dest.activos.append(veh)

        # 3. Restricción dura de seguridad: nadie queda por debajo del margen de Gipps.
        # Necesaria cuando un vehículo se detiene de golpe al final de un tramo lleno:
        # el de atrás ya venía acelerando y no alcanza a frenar en un solo paso.
        for tramo in self.tramos.values():
            for lista in tramo.lideres_por_carril():
                for i in range(1, len(lista)):
                    lider, seg = lista[i - 1], lista[i]
                    if seg.en_parada:
                        continue
                    if lider.x - self.cats[lider.cat]["longitud_m"] - seg.x < self.margen:
                        seg.x = max(0.0, lider.x - self.cats[lider.cat]["longitud_m"] - self.margen)
                        seg.v = min(seg.v, lider.v)
                        seg.frenando = True

        # Avanzar salidas visuales (solo estética, fuera del conteo de conservación)
        nuevos_vis = []
        for s in self.salientes_visuales:
            s["s"] += s["v"] * dt_paso
            if s["s"] < s["L"]:
                nuevos_vis.append(s)
        self.salientes_visuales = nuevos_vis

    # ------------------------------------------------------------------ medición
    def cola_en_tramo(self, tid):
        tramo = self.tramos[tid]
        x_lim = tramo.x_semaforo if tramo.x_semaforo is not None else tramo.L
        res_carril = []
        for lista in tramo.lideres_por_carril():
            previos = [v for v in lista if v.x <= x_lim + 1e-6]
            borde = x_lim
            n, cola_cola = 0, x_lim
            for veh in previos:
                if veh.v <= self.v_cola and (borde - veh.x) <= self.sep_cola:
                    n += 1
                    borde = veh.x - self.cats[veh.cat]["longitud_m"]
                    cola_cola = borde
                else:
                    break
            res_carril.append((n, max(0.0, x_lim - cola_cola) if n else 0.0))
        return sum(n for n, _ in res_carril), max((l for _, l in res_carril), default=0.0), res_carril

    def _registrar_colas_fin_de_rojo(self, dt_paso):
        for nid, sem in self.semaforos.items():
            est_ahora = sem.estado(self.t)
            est_sig = sem.estado(self.t + dt_paso)
            for acc in (sem.acceso_1, sem.acceso_2):
                if est_ahora[acc][0] == ROJO and est_sig[acc][0] != ROJO:
                    n_veh, long_max, por_carril = self.cola_en_tramo(acc)
                    self.res.colas.append({
                        "t_s": round(self.t, 3),
                        "nodo": nid,
                        "acceso": acc,
                        "n_vehiculos": n_veh,
                        "longitud_m": round(long_max, 3),
                        **{f"longitud_carril{c}_m": round(l, 3) for c, (_, l) in enumerate(por_carril)},
                    })

    def _auditar(self):
        r = self.res
        for tramo in self.tramos.values():
            for lista in tramo.lideres_por_carril():
                for i, veh in enumerate(lista):
                    r.v_min_m_s = min(r.v_min_m_s, veh.v)
                    r.v_max_m_s = max(r.v_max_m_s, veh.v)
                    if i > 0:
                        lider = lista[i - 1]
                        sep = lider.x - self.cats[lider.cat]["longitud_m"] - veh.x
                        r.min_separacion_m = min(r.min_separacion_m, sep)

    def _actualizar_contadores(self):
        self.res.en_red = sum(len(t.activos) for t in self.tramos.values())
        self.res.en_espera_entrada = sum(len(c) for c in self.esperas.values())

    def paso(self):
        dt_paso = min(self.dt, self.duracion - self.t)
        if dt_paso <= 0:
            return
        self._generar_llegadas(dt_paso)
        self._intentar_entradas()
        self._registrar_colas_fin_de_rojo(dt_paso)
        self._paso_dinamica(dt_paso)
        self._auditar()
        self.t = min(self.t + dt_paso, self.duracion)
        self._actualizar_contadores()

        if self.t - self._ultimo_muestreo_serie >= 4.0 - 1e-6:
            self._ultimo_muestreo_serie = self.t
            _, q_ab, _ = self.cola_en_tramo("A0-D")
            _, q_db, _ = self.cola_en_tramo("C-D")
            _, q_an, _ = self.cola_en_tramo("A0_norte")
            _, q_ao, _ = self.cola_en_tramo("A0_oeste")
            vel_inst = [v.v * 3.6 for tr in self.tramos.values() for v in tr.activos]
            self.historial_series.append({
                "t": round(self.t, 1),
                "q_AB": round(q_ab, 2),
                "q_DB": round(q_db, 2),
                "q_A": round(max(q_an, q_ao), 2),
                "vel_kmh": round(float(np.mean(vel_inst)), 2) if vel_inst else 0.0,
                "en_red": self.res.en_red,
            })
            if len(self.historial_series) > 360:
                self.historial_series = self.historial_series[-360:]

    def ejecutar(self):
        while self.t < self.duracion - 1e-12:
            self.paso()
        self._actualizar_contadores()
        return self.res

    # ------------------------------------------------------------------ snapshot UI
    def snapshot(self):
        """Estado compacto en JSON para la interfaz visual Web."""
        t0 = float(self.cfg["simulacion"]["calentamiento_s"])
        vehiculos_out = []
        stats_tramo = {}
        for tid, tr in self.tramos.items():
            vels = [v.v * 3.6 for v in tr.activos]
            n_q, l_q, _ = self.cola_en_tramo(tid)
            stats_tramo[tid] = {
                "n": len(tr.activos),
                "vel_kmh": round(float(np.mean(vels)), 1) if vels else None,
                "cola_m": round(l_q, 1),
                "cola_veh": n_q,
            }
            for v in tr.activos:
                vehiculos_out.append({
                    "id": v.id,
                    "cat": v.cat,
                    "tramo": tid,
                    "carril": v.carril,
                    "x": round(v.x, 2),
                    "L": round(tr.L, 2),
                    "v_kmh": round(v.v * 3.6, 1),
                    "frenando": v.frenando,
                    "parado": v.en_parada,
                    "origen": v.origen_entrada,
                    "sig": v.siguiente,
                })

        sems_out = {}
        for nid, sem in self.semaforos.items():
            est = sem.estado(self.t)
            sems_out[nid] = {
                acc: {"fase": f, "restante_s": round(rem, 1)}
                for acc, (f, rem) in est.items()
            }

        # Métricas acumuladas post-calentamiento
        completados = [v for v in self.res.vehiculos if not math.isnan(v.t_entrada_red) and v.t_entrada_red >= t0 and v.distancia_interna_m > 0]
        if completados:
            tts = [v.t_salida - v.t_entrada_red for v in completados]
            dists = [v.distancia_interna_m for v in completados]
            tt_medio = float(np.mean(tts))
            vel_media = 3.6 * sum(dists) / max(sum(tts), 1e-9)
        else:
            tt_medio, vel_media = None, None

        return {
            "t_s": round(self.t, 2),
            "duracion_s": self.duracion,
            "calentamiento_s": t0,
            "en_calentamiento": self.t < t0,
            "semaforos": sems_out,
            "vehiculos": vehiculos_out,
            "salientes": [
                {"id": s["id"], "cat": s["cat"], "salida_id": s["salida_id"], "u": round(s["s"] / s["L"], 3)}
                for s in self.salientes_visuales
            ],
            "tramos_stats": stats_tramo,
            "kpis": {
                "generados": self.res.generados,
                "en_red": self.res.en_red,
                "salidos": self.res.salidos,
                "en_espera": self.res.en_espera_entrada,
                "n_medidos": len(completados),
                "tt_medio_s": round(tt_medio, 1) if tt_medio is not None else None,
                "vel_media_kmh": round(vel_media, 1) if vel_media is not None else None,
                "cola_AB_m": stats_tramo["A0-D"]["cola_m"],
                "cola_DB_m": stats_tramo["C-D"]["cola_m"],
                "cola_A_m": round(max(stats_tramo["A0_norte"]["cola_m"], stats_tramo["A0_oeste"]["cola_m"]), 1),
                "flujo_efectivo_veh_h": round(self.cfg["demanda"]["flujo_total_veh_h"] * self.cfg["demanda"]["factor_flujo"], 0),
                "por_nodo_ent": self.res.generados_por_nodo,
                "por_nodo_sal": self.res.salidos_por_nodo,
            },
            "series": self.historial_series[-120:],
        }


def resumir_red(sim, res):
    """Calcula el resumen operacional de una corrida completa de red."""
    cfg = sim.cfg
    t0 = float(cfg["simulacion"]["calentamiento_s"])
    veh = [
        v for v in res.vehiculos
        if not math.isnan(v.t_entrada_red) and v.t_entrada_red >= t0 and v.distancia_interna_m > 0
    ]

    def metrics(lista):
        if not lista:
            return None, None
        tts = [v.t_salida - v.t_entrada_red for v in lista]
        dists = [v.distancia_interna_m for v in lista]
        return float(np.mean(tts)), 3.6 * sum(dists) / max(sum(tts), 1e-9)

    tt_medio, vel_media = metrics(veh)
    por_cat = {}
    for c in sim.nombres_cat:
        sub = [v for v in veh if v.cat == c]
        tt_c, vel_c = metrics(sub)
        por_cat[c] = {
            "n": len(sub),
            "tiempo_recorrido_medio_s": tt_c,
            "velocidad_promedio_kmh": vel_c,
        }

    colas_med = [c for c in res.colas if c["t_s"] >= t0]
    colas_por_acceso = {}
    # Visualización enfocada en el corredor A-B-C-D: solo accesos al nodo D.
    for acc in ("A0-D", "C-D"):
        sub = [c["longitud_m"] for c in colas_med if c["acceso"] == acc]
        colas_por_acceso[acc] = {
            "n_ciclos": len(sub),
            "cola_max_m": max(sub) if sub else 0.0,
            "cola_mediana_m": float(np.median(sub)) if sub else 0.0,
        }

    return {
        "n_vehiculos_medidos": len(veh),
        "tiempo_recorrido_medio_s": tt_medio,
        "velocidad_promedio_kmh": vel_media,
        "por_categoria": por_cat,
        "colas_por_acceso": colas_por_acceso,
        "cola_max_red_m": max((c["longitud_m"] for c in colas_med), default=0.0),
        "generados": res.generados,
        "salidos": res.salidos,
        "en_red_al_final": res.en_red,
        "en_espera_de_entrada_al_final": res.en_espera_entrada,
        "generados_por_nodo": res.generados_por_nodo,
        "salidos_por_nodo": res.salidos_por_nodo,
        "flujo_total_veh_h": cfg["demanda"]["flujo_total_veh_h"] * cfg["demanda"]["factor_flujo"],
        "factor_flujo": cfg["demanda"]["factor_flujo"],
        "composicion": dict(cfg["demanda"]["composicion"]),
        "semilla": sim.semilla,
        "min_separacion_m": res.min_separacion_m if res.min_separacion_m != math.inf else None,
        "calentamiento_s": t0,
        "duracion_total_s": sim.duracion,
    }
