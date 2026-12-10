"""Pruebas de verificación del modelo de red vial (nodos A-G y semáforos opuestos)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modelo import SimulacionRed, cargar_config_red, resumir_red  # noqa: E402
from modelo.red import AMARILLO, VERDE  # noqa: E402


def test_red_topologia_y_distancias():
    cfg = cargar_config_red()
    dist = {t["id"]: t["longitud_m"] for t in cfg["tramos"]}
    assert dist == {
        "A-B": 100.0,
        "A-C": 106.0,
        "C-E": 82.0,
        "E-F": 141.0,
        "F-H": 14.0,
        "H-G": 65.0,
        "G-D": 116.0,
        "D-B": 106.0,
        "D-C": 111.0,
    }


def test_red_semaforos_siempre_opuestos():
    cfg = cargar_config_red()
    sim = SimulacionRed(cfg, semilla=42)
    for nid, sem in sim.semaforos.items():
        for k in range(300):
            t = k * 0.5
            est = sem.estado(t)
            f1 = est[sem.acceso_1][0]
            f2 = est[sem.acceso_2][0]
            activos_ambos = f1 in (VERDE, AMARILLO) and f2 in (VERDE, AMARILLO)
            assert not activos_ambos, f"Semáforo {nid} tuvo paso simultáneo en t={t}: {est}"


def test_red_conservacion_vehiculos():
    for factor in (0.5, 1.0, 2.0):
        cfg = cargar_config_red(
            demanda={"flujo_total_veh_h": 1200.0, "factor_flujo": factor,
                     "composicion": {"auto": 0.65, "moto": 0.30, "buseta": 0.05}},
            simulacion={"duracion_s": 900.0, "calentamiento_s": 100.0, "semilla": 7, "intervalo_reporte_s": 300.0},
        )
        sim = SimulacionRed(cfg, semilla=7)
        res = sim.ejecutar()
        assert res.generados == res.salidos + res.en_red + res.en_espera_entrada


def test_red_flujo_cero():
    cfg = cargar_config_red(
        demanda={"flujo_total_veh_h": 1200.0, "factor_flujo": 0.0,
                 "composicion": {"auto": 0.65, "moto": 0.30, "buseta": 0.05}},
        simulacion={"duracion_s": 300.0, "calentamiento_s": 60.0, "semilla": 1, "intervalo_reporte_s": 120.0},
    )
    sim = SimulacionRed(cfg, semilla=1)
    res = sim.ejecutar()
    assert res.generados == 0
    assert res.salidos == 0
    assert res.en_red == 0


def test_red_no_colision_y_rangos():
    cfg = cargar_config_red(
        demanda={"flujo_total_veh_h": 1200.0, "factor_flujo": 2.0,
                 "composicion": {"auto": 0.65, "moto": 0.30, "buseta": 0.05}},
        simulacion={"duracion_s": 1200.0, "calentamiento_s": 120.0, "semilla": 11, "intervalo_reporte_s": 300.0},
    )
    sim = SimulacionRed(cfg, semilla=11)
    res = sim.ejecutar()
    vmax = max(c["v_deseada_m_s"] for c in cfg["categorias"].values())
    assert res.min_separacion_m >= cfg["gipps"]["margen_m"] - 1e-6
    assert res.v_min_m_s >= 0.0
    assert res.v_max_m_s <= vmax + 1e-9


def test_red_repetibilidad_y_resumen():
    def correr(semilla):
        cfg = cargar_config_red(simulacion={"duracion_s": 600.0, "calentamiento_s": 100.0, "semilla": semilla, "intervalo_reporte_s": 300.0})
        sim = SimulacionRed(cfg, semilla=semilla)
        res = sim.ejecutar()
        return resumir_red(sim, res)

    r1 = correr(42)
    r2 = correr(42)
    r3 = correr(43)
    assert r1 == r2
    assert r1["generados"] != r3["generados"] or r1["salidos"] != r3["salidos"]
    assert r1["n_vehiculos_medidos"] > 0
    assert r1["velocidad_promedio_kmh"] > 0


def test_red_proporciones_demanda_y_giros():
    cfg = cargar_config_red(
        simulacion={"duracion_s": 3900.0, "calentamiento_s": 300.0, "semilla": 99, "intervalo_reporte_s": 900.0}
    )
    sim = SimulacionRed(cfg, semilla=99)
    res = sim.ejecutar()
    gen = res.generados_por_nodo
    # Nodos sin entrada externa deben tener 0 generados
    assert gen["B"] == 0 and gen["D"] == 0
    # Pesos relativos: A=5, H=5, G=2, C=1.5, E=0.2. F ya no es entrada.
    assert gen["A"] > gen["G"] > gen["C"] > gen["E"]
    assert gen["F"] == 0
    assert gen["H"] > gen["G"]
    # Salidas solo en B, D y F
    sal = res.salidos_por_nodo
    assert sal["A"] == 0 and sal["C"] == 0 and sal["E"] == 0 and sal["G"] == 0
    assert sal["B"] > sal["D"] and sal["F"] > sal["D"]


def test_red_snapshot_ui():
    cfg = cargar_config_red()
    sim = SimulacionRed(cfg, semilla=42)
    for _ in range(40):
        sim.paso()
    snap = sim.snapshot()
    assert "vehiculos" in snap and "semaforos" in snap and "kpis" in snap
    assert "A" in snap["semaforos"] and "B" in snap["semaforos"]


def test_red_reglas_exclusivas_busetas():
    cfg = cargar_config_red(
        simulacion={"duracion_s": 3900.0, "calentamiento_s": 300.0, "semilla": 42, "intervalo_reporte_s": 900.0}
    )
    sim = SimulacionRed(cfg, semilla=42)
    tramos_prohibidos_buseta = {"A_norte", "F-H", "D-C"}
    carriles_ao_buseta = set()
    busetas_en_prohibidos = 0
    salida_por_id = {}

    while sim.t < sim.duracion - 1e-12:
        sim.paso()
        for tid in tramos_prohibidos_buseta:
            if any(v.cat == "buseta" for v in sim.tramos[tid].activos):
                busetas_en_prohibidos += 1
        for v in sim.tramos["A_oeste"].activos:
            if v.cat == "buseta":
                carriles_ao_buseta.add(v.carril)
        for s in sim.salientes_visuales:
            salida_por_id.setdefault(s["id"], s["salida_id"])

    res = sim.res
    busetas_salidas = [v for v in res.vehiculos if v.cat == "buseta"]
    assert busetas_en_prohibidos == 0
    assert len(busetas_salidas) > 20
    assert carriles_ao_buseta == {0, 1}
    busetas_de_a = [v for v in busetas_salidas if v.origen_entrada == "A"]
    busetas_de_h = [v for v in busetas_salidas if v.origen_entrada == "H"]
    busetas_de_g = [v for v in busetas_salidas if v.origen_entrada == "G"]
    assert busetas_de_a and busetas_de_h and busetas_de_g
    for b in busetas_de_a:
        # Sale por F o llega a B desde A (A-B) y sale por la calle este.
        assert b.tramos_recorridos in (["A-B"], ["A-C", "C-E", "E-F"])
        if b.tramos_recorridos == ["A-B"]:
            assert salida_por_id[b.id] == "B_este"
    for b in busetas_de_h:
        # Ruta fija: H -> G -> D -> B, salida por la calle norte de B.
        assert b.tramos_recorridos == ["H-G", "G-D", "D-B"]
        assert salida_por_id[b.id] == "B_norte"
    for b in busetas_de_g:
        # Ruta fija: G -> D -> B, salida por la calle norte de B.
        assert b.tramos_recorridos == ["G-D", "D-B"]
        assert salida_por_id[b.id] == "B_norte"

    # Autos y motos siguen usando toda la red, incluidos A-B, A-C-E-F y F-H-G-D-B
    autos_motos_fg = [v for v in res.vehiculos if v.cat in ("auto", "moto") and "H-G" in v.tramos_recorridos]
    autos_motos_ab = [v for v in res.vehiculos if v.cat in ("auto", "moto") and v.tramos_recorridos == ["A-B"]]
    assert len(autos_motos_fg) > 0
    assert len(autos_motos_ab) > 0

    # Promedio empírico sobre 5 réplicas: ~7 % busetas (Opción 1) y motos (52 %) > autos (41 %)
    tot_cat = {"auto": 0, "moto": 0, "buseta": 0}
    tot_bus_origen = {"A": 0, "H": 0, "G": 0}
    for sem in (101, 102, 103, 104, 105):
        r_rep = SimulacionRed(cfg, semilla=sem).ejecutar()
        for v in r_rep.vehiculos:
            tot_cat[v.cat] += 1
            if v.cat == "buseta":
                tot_bus_origen[v.origen_entrada] += 1
    tot_v = sum(tot_cat.values())
    prop_buseta = tot_cat["buseta"] / tot_v
    assert 0.06 <= prop_buseta <= 0.08
    assert tot_cat["moto"] > tot_cat["auto"]
    # Reparto de busetas: 45 % A, 45 % H, 10 % G.
    n_bus = sum(tot_bus_origen.values())
    assert 0.41 <= tot_bus_origen["A"] / n_bus <= 0.49
    assert 0.41 <= tot_bus_origen["H"] / n_bus <= 0.49
    assert 0.06 <= tot_bus_origen["G"] / n_bus <= 0.14


def test_red_nodo_h_bifurcacion():
    """H recibe desde F y desde el sur, y solo entrega hacia G. F ya no es entrada."""
    cfg = cargar_config_red()
    nodos = cfg["nodos"]
    assert nodos["F"]["peso_entrada"] == 0.0
    assert nodos["H"]["peso_entrada"] > 0.0
    assert [t["id"] for t in cfg["tramos"] if t["origen"] == "H"] == ["H-G"]
    assert [t["id"] for t in cfg["tramos"] if t["destino"] == "H"] == ["F-H"]
    assert cfg["accesos_externos"]["H_sur"]["nodo"] == "H"
    assert "F-G" not in {t["id"] for t in cfg["tramos"]}


def test_red_flujo_por_h_solo_va_a_g():
    cfg = cargar_config_red(
        simulacion={"duracion_s": 1200.0, "calentamiento_s": 120.0, "semilla": 5, "intervalo_reporte_s": 300.0}
    )
    res = SimulacionRed(cfg, semilla=5).ejecutar()
    de_h = [v for v in res.vehiculos if v.origen_entrada == "H"]
    pasan_por_h = [v for v in res.vehiculos if "H-G" in v.tramos_recorridos]
    assert de_h and pasan_por_h
    for v in de_h:
        assert v.tramos_recorridos[0] == "H-G"
    for v in pasan_por_h:
        i = v.tramos_recorridos.index("H-G")
        assert v.tramos_recorridos[i + 1] == "G-D"
    for v in res.vehiculos:
        if "F-H" in v.tramos_recorridos:
            assert v.tramos_recorridos[v.tramos_recorridos.index("F-H") + 1] == "H-G"
