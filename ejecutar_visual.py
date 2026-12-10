"""Servidor web local para visualizar en tiempo real la red vial de Ocaña.

Uso:
    python ejecutar_visual.py
    python ejecutar_visual.py --puerto 8050 --no-browser
"""
import argparse
import csv
import json
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DIR_UI = RAIZ / "visualizador"
DIR_SALIDA = RAIZ.parent / "Pruebas_Evidencias" / "corrida_red"

sys.path.insert(0, str(RAIZ))
from modelo import SimulacionRed, cargar_config_red, resumir_red  # noqa: E402


def resultados_red(sim):
    """Resumen de la corrida, listo para mostrar en la interfaz."""
    resumen = resumir_red(sim, sim.res)
    resumen["t_final_s"] = round(sim.t, 1)
    return resumen


class EstadoServidor:
    def __init__(self, ruta_cfg=None, semilla=None):
        self.ruta_cfg = ruta_cfg
        self.lock = threading.Lock()
        self.reiniciar(semilla=semilla)

    def reiniciar(self, semilla=None, overrides=None):
        cfg = cargar_config_red(self.ruta_cfg)
        if overrides:
            if "flujo_total_veh_h" in overrides:
                cfg["demanda"]["flujo_total_veh_h"] = float(overrides["flujo_total_veh_h"])
            if "factor_flujo" in overrides:
                cfg["demanda"]["factor_flujo"] = float(overrides["factor_flujo"])
            if "composicion" in overrides and isinstance(overrides["composicion"], dict):
                comp = cfg["demanda"]["composicion"]
                limpia = {c: max(0.0, float(overrides["composicion"].get(c, comp[c]))) for c in comp}
                tot = sum(limpia.values())
                if tot > 0:
                    cfg["demanda"]["composicion"] = {c: limpia[c] / tot for c in comp}
            if "semaforos" in overrides:
                for nid, vals in overrides["semaforos"].items():
                    if nid in cfg["semaforos"]:
                        cfg["semaforos"][nid].update(vals)
            if "semilla" in overrides and overrides["semilla"] is not None:
                semilla = int(overrides["semilla"])
        self.sim = SimulacionRed(cfg, semilla=semilla)
        return self.sim.snapshot()

    def ejecutar_todo(self):
        """Corre la simulación hasta el final y devuelve el resumen de resultados."""
        while self.sim.t < self.sim.duracion - 1e-12:
            self.sim.paso()
        return resultados_red(self.sim)

    def topologia(self):
        c = self.sim.cfg
        # Visualización enfocada en el corredor A-B-C-D: solo se envían al
        # navegador los elementos de esa vía (más pequeños stubs de entrada/salida).
        nodos_visibles = {"A", "B", "C", "D"}
        tramos_visibles = {"F-A", "A-B", "B-C", "C-D", "A0-D", "C-C0"}
        accesos_visibles = {"A_sur", "B_este"}
        salidas_visibles = {"D_norte", "D_este", "C_este"}
        return {
            "geometria": c["geometria"],
            "nodos": {k: v for k, v in c["nodos"].items() if k in nodos_visibles},
            "tramos": [t for t in c["tramos"] if t["id"] in tramos_visibles],
            "accesos_externos": {k: v for k, v in c["accesos_externos"].items() if k in accesos_visibles},
            "salidas_externas": {k: v for k, v in c["salidas_externas"].items() if k in salidas_visibles},
            "demanda": c["demanda"],
        }


def crear_handler(estado: EstadoServidor):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return  # silenciar logs por cada tick

        def _send_json(self, data, status=HTTPStatus.OK):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type: str):
            data = path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self):
            if self.path == "/" or self.path == "/index.html":
                return self._send_file(DIR_UI / "index.html", "text/html; charset=utf-8")
            if self.path == "/styles.css":
                return self._send_file(DIR_UI / "styles.css", "text/css; charset=utf-8")
            if self.path == "/app.js":
                return self._send_file(DIR_UI / "app.js", "application/javascript; charset=utf-8")
            if self.path == "/api/init":
                with estado.lock:
                    return self._send_json({
                        "topologia": estado.topologia(),
                        "snapshot": estado.sim.snapshot(),
                    })
            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self):
            try:
                payload = self._read_json()
                with estado.lock:
                    if self.path == "/api/step":
                        pasos = max(1, min(200, int(payload.get("pasos", 1))))
                        for _ in range(pasos):
                            if estado.sim.t < estado.sim.duracion - 1e-12:
                                estado.sim.paso()
                        return self._send_json(estado.sim.snapshot())

                    if self.path == "/api/skip_warmup":
                        t0 = float(estado.sim.cfg["simulacion"]["calentamiento_s"])
                        while estado.sim.t < t0 - 1e-9 and estado.sim.t < estado.sim.duracion - 1e-12:
                            estado.sim.paso()
                        return self._send_json(estado.sim.snapshot())

                    if self.path == "/api/run_all":
                        resumen = estado.ejecutar_todo()
                        return self._send_json({
                            "snapshot": estado.sim.snapshot(),
                            "resultados": resumen,
                        })

                    if self.path == "/api/results":
                        return self._send_json({
                            "snapshot": estado.sim.snapshot(),
                            "resultados": resultados_red(estado.sim),
                        })

                    if self.path == "/api/reset":
                        snap = estado.reiniciar(overrides=payload)
                        return self._send_json(snap)

                    if self.path == "/api/update_live":
                        estado.sim.actualizar_parametros_en_vivo(
                            flujo_total_veh_h=payload.get("flujo_total_veh_h"),
                            factor_flujo=payload.get("factor_flujo"),
                            composicion=payload.get("composicion"),
                            semaforos=payload.get("semaforos"),
                            giros=payload.get("giros"),
                        )
                        return self._send_json(estado.sim.snapshot())

                    if self.path == "/api/export":
                        DIR_SALIDA.mkdir(parents=True, exist_ok=True)
                        res = estado.sim.res
                        resumen = resumir_red(estado.sim, res)
                        with open(DIR_SALIDA / "vehiculos_red.csv", "w", newline="", encoding="utf-8") as f:
                            w = csv.writer(f)
                            w.writerow(["id", "categoria", "origen_entrada", "t_generado_s", "t_entrada_red_s",
                                        "t_salida_s", "distancia_interna_m", "tiempo_recorrido_s", "ruta"])
                            for v in res.vehiculos:
                                tt = v.t_salida - v.t_entrada_red if v.t_entrada_red == v.t_entrada_red else ""
                                w.writerow([
                                    v.id, v.cat, v.origen_entrada, round(v.t_generado, 3),
                                    round(v.t_entrada_red, 3) if v.t_entrada_red == v.t_entrada_red else "",
                                    round(v.t_salida, 3), round(v.distancia_interna_m, 1),
                                    round(tt, 3) if tt != "" else "", " -> ".join(v.tramos_recorridos),
                                ])
                        if res.colas:
                            with open(DIR_SALIDA / "colas_red.csv", "w", newline="", encoding="utf-8") as f:
                                w = csv.DictWriter(f, fieldnames=list(res.colas[0].keys()))
                                w.writeheader()
                                w.writerows(res.colas)
                        with open(DIR_SALIDA / "resumen_red.json", "w", encoding="utf-8") as f:
                            json.dump(resumen, f, indent=2, ensure_ascii=False)
                        with open(DIR_SALIDA / "config_red_usada.json", "w", encoding="utf-8") as f:
                            json.dump(estado.sim.cfg, f, indent=2, ensure_ascii=False)
                        return self._send_json({
                            "carpeta": str(DIR_SALIDA.resolve()),
                            "n_vehiculos": len(res.vehiculos),
                            "n_colas": len(res.colas),
                            "resumen": resumen,
                        })
                self.send_error(HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=None)
    ap.add_argument("--puerto", type=int, default=8050)
    ap.add_argument("--semilla", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    estado = EstadoServidor(ruta_cfg=args.config, semilla=args.semilla)
    servidor = ThreadingHTTPServer(("127.0.0.1", args.puerto), crear_handler(estado))
    url = f"http://127.0.0.1:{args.puerto}"
    print(f"Simulador visual ejecutándose en: {url}")
    print("Presiona Ctrl+C para detener el servidor.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
