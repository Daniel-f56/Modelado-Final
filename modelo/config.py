"""Carga y modificación de la configuración (JSON) del modelo."""
import copy
import json
from pathlib import Path

RUTA_BASE = Path(__file__).resolve().parent.parent / "configuracion" / "base.json"
RUTA_RED = Path(__file__).resolve().parent.parent / "configuracion" / "red_ocana.json"


def cargar_config(ruta=None, **cambios):
    """Lee el JSON de configuración.

    `cambios` permite sobreescribir una sección completa con un diccionario,
    p. ej. cargar_config(demanda={"factor_flujo": 1.5}) mezcla esa clave con
    la sección 'demanda' original, sin perder las demás claves.
    """
    ruta = Path(ruta) if ruta else RUTA_BASE
    with open(ruta, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = copy.deepcopy(cfg)
    for seccion, valores in cambios.items():
        if seccion not in cfg:
            raise KeyError(f"Sección desconocida en la configuración: {seccion}")
        cfg[seccion].update(valores)
    validar_config(cfg)
    return cfg


def validar_config(cfg):
    """Comprueba rangos básicos para no correr con una configuración absurda."""
    g = cfg["geometria"]
    if not (0 < g["x_semaforo_m"] <= g["longitud_m"]):
        raise ValueError("x_semaforo_m debe estar dentro del corredor")
    if g["carriles"] < 1:
        raise ValueError("Se requiere al menos un carril")
    comp = cfg["demanda"]["composicion"]
    if abs(sum(comp.values()) - 1.0) > 1e-6:
        raise ValueError("La composición vehicular debe sumar 1")
    for cat in comp:
        if cat not in cfg["categorias"]:
            raise ValueError(f"Categoría sin parámetros: {cat}")
    if cfg["demanda"]["flujo_veh_h"] < 0 or cfg["demanda"]["factor_flujo"] < 0:
        raise ValueError("El flujo no puede ser negativo")
    s = cfg["simulacion"]
    if s["duracion_s"] <= 0 or s["calentamiento_s"] < 0:
        raise ValueError("La duración debe ser positiva y el calentamiento no puede ser negativo")
    if s["calentamiento_s"] >= s["duracion_s"]:
        raise ValueError("El calentamiento debe ser menor que la duración")
    if s["intervalo_reporte_s"] <= 0:
        raise ValueError("El intervalo de reporte debe ser positivo")


def cargar_config_red(ruta=None, **cambios):
    """Lee y valida la configuración JSON de la red vial completa."""
    ruta = Path(ruta) if ruta else RUTA_RED
    with open(ruta, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = copy.deepcopy(cfg)
    for seccion, valores in cambios.items():
        if seccion not in cfg:
            raise KeyError(f"Sección desconocida en la configuración de red: {seccion}")
        if isinstance(cfg[seccion], dict) and isinstance(valores, dict):
            cfg[seccion].update(valores)
        else:
            cfg[seccion] = valores
    validar_config_red(cfg)
    return cfg


def validar_config_red(cfg):
    """Valida topología, probabilidades de giro, semáforos y demanda de la red."""
    nodos = cfg["nodos"]
    tramos = {t["id"]: t for t in cfg["tramos"]}
    if not tramos:
        raise ValueError("La red debe contener al menos un tramo")
    for tid, t in tramos.items():
        if t["origen"] not in nodos or t["destino"] not in nodos:
            raise ValueError(f"Tramo {tid} referencia nodos inexistentes")
        if t["longitud_m"] <= 0 or t["carriles"] < 1:
            raise ValueError(f"Tramo {tid} requiere longitud > 0 y al menos 1 carril")

    comp = cfg["demanda"]["composicion"]
    if abs(sum(comp.values()) - 1.0) > 1e-6:
        raise ValueError("La composición vehicular debe sumar 1")
    for cat in comp:
        if cat not in cfg["categorias"]:
            raise ValueError(f"Categoría sin parámetros: {cat}")
    if cfg["demanda"]["flujo_total_veh_h"] < 0 or cfg["demanda"]["factor_flujo"] < 0:
        raise ValueError("El flujo no puede ser negativo")

    pesos_ent = [max(0.0, n.get("peso_entrada", 0.0)) for n in nodos.values()]
    if cfg["demanda"]["flujo_total_veh_h"] * cfg["demanda"]["factor_flujo"] > 0 and sum(pesos_ent) <= 0:
        raise ValueError("La suma de pesos de entrada debe ser positiva")

    for clave, probs in cfg["probabilidades_giro"].items():
        if abs(sum(probs.values()) - 1.0) > 1e-6:
            raise ValueError(f"Probabilidades de giro en '{clave}' deben sumar 1")
        for dest, p in probs.items():
            if p < 0:
                raise ValueError(f"Probabilidad negativa en '{clave}->{dest}'")
            if dest != "SALIDA" and dest not in tramos:
                raise ValueError(f"Destino de giro desconocido: {dest}")

    for nid, sem in cfg["semaforos"].items():
        if nid not in nodos:
            raise ValueError(f"Semáforo en nodo inexistente: {nid}")
        ciclo = sem["verde_1_s"] + sem["amarillo_1_s"] + sem["verde_2_s"] + sem["amarillo_2_s"] + 2.0 * sem.get("todo_rojo_s", 0.0)
        if ciclo <= 0:
            raise ValueError(f"El ciclo del semáforo en {nid} debe ser positivo")

    s = cfg["simulacion"]
    if s["duracion_s"] <= 0 or s["calentamiento_s"] < 0 or s["calentamiento_s"] >= s["duracion_s"]:
        raise ValueError("Ventana de simulación inválida")
    if s["intervalo_reporte_s"] <= 0:
        raise ValueError("El intervalo de reporte debe ser positivo")
