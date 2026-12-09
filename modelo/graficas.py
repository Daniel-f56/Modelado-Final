"""Gráficas de la corrida base. Todas llevan unidades y los datos de configuración."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORES = {"auto": "#1f77b4", "moto": "#d62728", "buseta": "#2ca02c"}


def _subtitulo(sim):
    c = sim.cfg
    return (f"flujo {c['demanda']['flujo_veh_h'] * c['demanda']['factor_flujo']:.0f} veh/h · "
            f"semáforo V{sim.t_verde:.0f}/A{sim.t_amar:.0f}/R{sim.t_rojo:.0f} s · "
            f"línea de detención en x={sim.x_linea:.0f} m · SUPUESTOS NO VALIDADOS")


def diagrama_espacio_tiempo(sim, res, ruta, ventana=(300.0, 900.0)):
    """Trayectorias posición-tiempo en una ventana; las colas aparecen como tramos planos."""
    fig, ax = plt.subplots(figsize=(10, 5.5))
    tray = {}
    for vid, cat, carril, t, x, v in res.trayectorias:
        if ventana[0] <= t <= ventana[1]:
            tray.setdefault((vid, cat), []).append((t, x))
    for (vid, cat), pts in tray.items():
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=COLORES.get(cat, "k"), lw=0.6, alpha=0.7)
    # franjas de rojo en la línea de detención
    t = ventana[0]
    while t < ventana[1]:
        r0 = (t + sim.desfase) % sim.ciclo
        if r0 >= sim.t_verde + sim.t_amar:
            fin = min(t + (sim.ciclo - r0), ventana[1])
            ax.hlines(sim.x_linea, t, fin, colors="red", lw=4)
            t = fin
        else:
            t += 1.0
    ax.set_xlim(*ventana)
    ax.set_ylim(0, sim.L)
    ax.set_xlabel("Tiempo de simulación [s]")
    ax.set_ylabel("Posición desde el punto de entrada E [m]")
    ax.set_title("Diagrama espacio–tiempo (corrida base)\n" + _subtitulo(sim), fontsize=9)
    for cat, col in COLORES.items():
        ax.plot([], [], color=col, label=cat)
    ax.plot([], [], color="red", lw=4, label="rojo en la línea de detención")
    ax.legend(loc="lower right", fontsize=8, framealpha=0.9)
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)


def grafica_colas(sim, res, ruta):
    """Longitud de cola medida al final de cada fase roja (definición de la Tabla 4)."""
    t0 = sim.cfg["simulacion"]["calentamiento_s"]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ts = [c["t_s"] for c in res.colas]
    ls = [c["longitud_m"] for c in res.colas]
    ax.plot(ts, ls, "o-", ms=3)
    ax.axvspan(0, t0, color="grey", alpha=0.2, label="calentamiento (no se mide)")
    ax.set_xlabel("Tiempo de simulación [s]")
    ax.set_ylabel("Longitud de cola al final del rojo [m]")
    ax.set_title("Longitud de cola por ciclo (corrida base)\n" + _subtitulo(sim), fontsize=9)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)
