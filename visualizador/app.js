const RUTAS_RESALTADAS = {
  ninguna: new Set(),
  circuito: new Set(["A-C", "C-E", "E-F", "F-H", "H-G", "G-D", "D-B"]),
  calle11: new Set(["A-C", "C-E", "E-F"]),
  calle10a: new Set(["F-H", "H-G", "G-D", "D-B"]),
  cra13: new Set(["A-B"]),
  bucle: new Set(["C-E", "E-F", "F-H", "H-G", "G-D", "D-C"]),
};

const COLOR_CAT = {
  auto: "#1f77b4",
  moto: "#d62728",
  buseta: "#2ca02c",
};

const LONG_CAT = {
  auto: 4.5,
  moto: 2.0,
  buseta: 8.0,
};

const ANCHO_CAT = {
  auto: 2.1,
  moto: 1.1,
  buseta: 2.5,
};

const COLOR_FASE = {
  verde: "#16a34a",
  amarillo: "#eab308",
  rojo: "#dc2626",
};

const state = {
  topo: null,
  snap: null,
  prevSnap: null,
  lastTickAt: performance.now(),
  playing: false,
  speed: 2,
  ruta: "ninguna",
  showLabels: true,
  showVels: true,
  cam: { scale: 1.4, offsetX: 0, offsetY: 0 },
  drag: { active: false, x: 0, y: 0 },
  mouseWorld: null,
  busyStep: false,
  polylines: {},
  vehScreen: [],
  resultadosVisibles: false,
  cargandoResultados: false,
  corridas: [],
};

const canvas = document.getElementById("red-canvas");
const ctx = canvas.getContext("2d");
const chartCanvas = document.getElementById("chart-colas");
const chartCtx = chartCanvas.getContext("2d");
const tooltip = document.getElementById("tooltip");

// ------------------------------------------------------------------ utilidades geométricas
function buildPolyline(points) {
  const segs = [];
  let total = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[i + 1];
    const dx = x2 - x1;
    const dy = y2 - y1;
    const len = Math.hypot(dx, dy);
    segs.push({ x1, y1, x2, y2, dx, dy, len, start: total });
    total += len;
  }
  return { points, segs, total };
}

function samplePolyline(poly, u, laneOffsetMeters) {
  const clamped = Math.max(0, Math.min(1, u));
  const target = clamped * poly.total;
  let seg = poly.segs[poly.segs.length - 1];
  for (const s of poly.segs) {
    if (target <= s.start + s.len + 1e-6) {
      seg = s;
      break;
    }
  }
  const localU = seg.len > 0 ? (target - seg.start) / seg.len : 0;
  const cx = seg.x1 + seg.dx * localU;
  const cy = seg.y1 + seg.dy * localU;
  const angle = Math.atan2(seg.dy, seg.dx);
  // Normal derecha en sistema Y hacia abajo
  const nx = -Math.sin(angle);
  const ny = Math.cos(angle);
  return {
    x: cx + nx * laneOffsetMeters,
    y: cy + ny * laneOffsetMeters,
    angle,
  };
}

function fitCamera() {
  if (!state.topo) return;
  const rect = canvas.getBoundingClientRect();
  if (rect.width === 0 || rect.height === 0) return;

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  const addPts = (pts) => {
    for (const [x, y] of pts) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    }
  };
  for (const t of state.topo.tramos) addPts(t.puntos);
  for (const a of Object.values(state.topo.accesos_externos)) addPts(a.puntos);
  for (const s of Object.values(state.topo.salidas_externas)) addPts(s.puntos);

  const pad = 45;
  const worldW = maxX - minX + pad * 2;
  const worldH = maxY - minY + pad * 2;
  const scale = Math.min(rect.width / worldW, rect.height / worldH);
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  state.cam.scale = scale;
  state.cam.offsetX = rect.width / 2 - cx * scale;
  state.cam.offsetY = rect.height / 2 - cy * scale;
}

function worldToScreen(wx, wy) {
  return [wx * state.cam.scale + state.cam.offsetX, wy * state.cam.scale + state.cam.offsetY];
}

function screenToWorld(sx, sy) {
  return [(sx - state.cam.offsetX) / state.cam.scale, (sy - state.cam.offsetY) / state.cam.scale];
}

// ------------------------------------------------------------------ render Canvas principal
function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(rect.width * dpr) || canvas.height !== Math.round(rect.height * dpr)) {
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    fitCamera();
  }
}

function drawRoadPolyline(poly, { widthM, color, dashedCenter = false, arrow = false, highlight = false }) {
  const s = state.cam.scale;
  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  if (highlight) {
    ctx.beginPath();
    poly.points.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
    ctx.strokeStyle = "rgba(37, 99, 235, 0.25)";
    ctx.lineWidth = (widthM + 4.5);
    ctx.stroke();
  }

  ctx.beginPath();
  poly.points.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
  ctx.strokeStyle = highlight ? "#2563eb" : color;
  ctx.lineWidth = widthM;
  ctx.stroke();

  if (dashedCenter) {
    ctx.beginPath();
    poly.points.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
    ctx.strokeStyle = "rgba(255,255,255,0.65)";
    ctx.setLineDash([4, 4]);
    ctx.lineWidth = Math.max(0.45, 0.7 / Math.max(s * 0.4, 0.4));
    ctx.stroke();
    ctx.setLineDash([]);
  }

  if (arrow) {
    const mid = samplePolyline(poly, 0.52, 0);
    ctx.save();
    ctx.translate(mid.x, mid.y);
    ctx.rotate(mid.angle);
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.moveTo(2.4, 0);
    ctx.lineTo(-1.8, -1.8);
    ctx.lineTo(-1.1, 0);
    ctx.lineTo(-1.8, 1.8);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }
  ctx.restore();
}

function drawStopBarAndSignal(poly, tramoId, faseObj, margenSemM, totalLM) {
  if (!faseObj) return;
  const uStop = Math.max(0.1, (totalLM - margenSemM) / totalLM);
  const pos = samplePolyline(poly, uStop, 0);
  const color = COLOR_FASE[faseObj.fase] || "#dc2626";

  ctx.save();
  ctx.translate(pos.x, pos.y);
  ctx.rotate(pos.angle);

  // Línea de detención sobre la calzada
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(0, -3.5);
  ctx.lineTo(0, 3.5);
  ctx.stroke();

  // Cabezal semafórico al costado de la vía
  ctx.fillStyle = "#0f172a";
  ctx.beginPath();
  ctx.arc(0, -5.8, 3.2, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(0, -5.8, 2.2, 0, Math.PI * 2);
  ctx.fill();

  // Contador regresivo en pantalla
  ctx.rotate(-pos.angle);
  ctx.font = "600 4.2px 'Segoe UI', sans-serif";
  ctx.fillStyle = "#0f172a";
  ctx.textAlign = "center";
  ctx.fillText(`${Math.ceil(faseObj.restante_s)}s`, 0, -10.2);
  ctx.restore();
}

function drawVehicle(x, y, angle, cat, frenando) {
  const L = LONG_CAT[cat] || 4.5;
  const W = ANCHO_CAT[cat] || 2.0;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.fillStyle = COLOR_CAT[cat] || "#1f77b4";
  ctx.strokeStyle = "#0f172a";
  ctx.lineWidth = 0.25;

  // x está en el frente del vehículo: dibujamos hacia atrás (-L..0)
  const r = Math.min(0.6, W * 0.35);
  ctx.beginPath();
  ctx.roundRect(-L, -W / 2, L, W, r);
  ctx.fill();
  ctx.stroke();

  if (frenando) {
    ctx.fillStyle = "#ff2e2e";
    ctx.fillRect(-L, -W / 2 + 0.15, 0.55, W - 0.3);
  }
  ctx.restore();
}

function renderScene() {
  resizeCanvas();
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  if (!state.topo || !state.snap) {
    requestAnimationFrame(renderScene);
    return;
  }

  ctx.save();
  ctx.scale(dpr, dpr);

  // Grilla sutil de fondo
  ctx.fillStyle = "#fbfcfd";
  ctx.fillRect(0, 0, w / dpr, h / dpr);

  ctx.translate(state.cam.offsetX, state.cam.offsetY);
  ctx.scale(state.cam.scale, state.cam.scale);

  const rutaSet = RUTAS_RESALTADAS[state.ruta] || new Set();

  // 1. Accesos y salidas externas (más claras)
  for (const [aid, acc] of Object.entries(state.topo.accesos_externos)) {
    drawRoadPolyline(state.polylines[aid], { widthM: 6.2, color: "#94a3b8", dashedCenter: true, arrow: true });
  }
  for (const [sid, sal] of Object.entries(state.topo.salidas_externas)) {
    drawRoadPolyline(state.polylines[sid], { widthM: 5.5, color: "#cbd5e1", arrow: true });
  }

  // 2. Tramos internos
  for (const tr of state.topo.tramos) {
    const poly = state.polylines[tr.id];
    const hl = rutaSet.has(tr.id);
    drawRoadPolyline(poly, { widthM: 6.8, color: "#64748b", dashedCenter: true, arrow: true, highlight: hl });
  }

  // 3. Semáforos en accesos controlados
  const sems = state.snap.semaforos || {};
  const mSem = state.topo.geometria.margen_semaforo_m || 5.0;
  const lExt = state.topo.geometria.distancia_aprox_entrada_a_m || 60.0;
  if (sems.A) {
    drawStopBarAndSignal(state.polylines["A_norte"], "A_norte", sems.A["A_norte"], mSem, lExt);
    drawStopBarAndSignal(state.polylines["A_oeste"], "A_oeste", sems.A["A_oeste"], mSem, lExt);
  }
  if (sems.B) {
    const trAB = state.topo.tramos.find((t) => t.id === "A-B");
    const trDB = state.topo.tramos.find((t) => t.id === "D-B");
    drawStopBarAndSignal(state.polylines["A-B"], "A-B", sems.B["A-B"], mSem, trAB.longitud_m);
    drawStopBarAndSignal(state.polylines["D-B"], "D-B", sems.B["D-B"], mSem, trDB.longitud_m);
  }

  // 4. Interpolación suave de vehículos entre prevSnap y snap
  const now = performance.now();
  const intervalMs = Math.max(40, (667 / state.speed));
  const alpha = state.playing ? Math.min(1, (now - state.lastTickAt) / intervalMs) : 1;

  const prevMap = new Map();
  if (state.prevSnap) {
    for (const v of state.prevSnap.vehiculos) prevMap.set(v.id, v);
  }

  state.vehScreen = [];
  for (const v of state.snap.vehiculos) {
    const poly = state.polylines[v.tramo];
    if (!poly) continue;
    let u = v.x / v.L;
    const prev = prevMap.get(v.id);
    if (prev && prev.tramo === v.tramo) {
      const uPrev = prev.x / prev.L;
      u = uPrev + (u - uPrev) * alpha;
    }
    const laneOffset = v.carril === 0 ? -1.65 : 1.65;
    const pose = samplePolyline(poly, u, laneOffset);
    drawVehicle(pose.x, pose.y, pose.angle, v.cat, v.frenando);
    const [sx, sy] = worldToScreen(pose.x, pose.y);
    state.vehScreen.push({ sx, sy, v });
  }

  // Vehículos saliendo suavemente por los stubs externos
  for (const s of state.snap.salientes || []) {
    const poly = state.polylines[s.salida_id];
    if (!poly) continue;
    const pose = samplePolyline(poly, s.u, 0);
    drawVehicle(pose.x, pose.y, pose.angle, s.cat, false);
  }

  // 5. Nodos A-G
  for (const [nid, nd] of Object.entries(state.topo.nodos)) {
    const tieneSem = nid === "A" || nid === "B";
    if (tieneSem) {
      ctx.beginPath();
      ctx.arc(nd.x, nd.y, 7.2, 0, Math.PI * 2);
      ctx.strokeStyle = "#dc2626";
      ctx.lineWidth = 1.6;
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(nd.x, nd.y, 4.6, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 1.1;
    ctx.stroke();

    ctx.font = "700 4.8px 'Segoe UI', sans-serif";
    ctx.fillStyle = "#0f172a";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(nid, nd.x, nd.y + 0.2);

    // Etiqueta de intersección
    ctx.font = "500 3.7px 'Segoe UI', sans-serif";
    ctx.fillStyle = "#475569";
    ctx.textAlign = "left";
    ctx.fillText(nd.etiqueta, nd.x + 8.5, nd.y + 3.2);
  }

  // 6. Etiquetas de tramos y velocidades en vivo
  if (state.showLabels || state.showVels) {
    const stats = state.snap.tramos_stats || {};
    for (const tr of state.topo.tramos) {
      const poly = state.polylines[tr.id];
      const mid = samplePolyline(poly, 0.45, -7.8);
      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      if (state.showLabels) {
        ctx.font = "700 3.7px 'Segoe UI', sans-serif";
        ctx.fillStyle = "#1e293b";
        ctx.fillText(`${tr.id} (${tr.calle} · ${tr.longitud_m}m)`, mid.x, mid.y);
      }
      if (state.showVels && stats[tr.id]) {
        const st = stats[tr.id];
        const txt = st.vel_kmh !== null ? `${st.n} veh · ${st.vel_kmh} km/h` : `${st.n} veh`;
        ctx.font = "600 3.4px 'Segoe UI', sans-serif";
        ctx.fillStyle = st.cola_m > 15 ? "#b91c1c" : "#0369a1";
        ctx.fillText(txt, mid.x, mid.y + 4.3);
      }
      ctx.restore();
    }
  }

  ctx.restore();
  requestAnimationFrame(renderScene);
}

// ------------------------------------------------------------------ gráfica lateral
function renderChart() {
  const rect = chartCanvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  chartCanvas.width = Math.round(rect.width * dpr);
  chartCanvas.height = Math.round(145 * dpr);
  const c = chartCtx;
  c.save();
  c.scale(dpr, dpr);
  const W = rect.width;
  const H = 145;
  c.clearRect(0, 0, W, H);

  const series = (state.snap && state.snap.series) || [];
  if (series.length < 2) {
    c.fillStyle = "#94a3b8";
    c.font = "11px 'Segoe UI', sans-serif";
    c.fillText("Esperando muestras de simulación...", 12, H / 2);
    c.restore();
    return;
  }

  const pad = { l: 30, r: 10, t: 16, b: 20 };
  const gw = W - pad.l - pad.r;
  const gh = H - pad.t - pad.b;

  const maxQ = Math.max(40, ...series.map((d) => Math.max(d.q_AB, d.q_DB, d.q_A)));
  c.strokeStyle = "#e2e8f0";
  c.lineWidth = 1;
  for (let i = 0; i <= 2; i++) {
    const y = pad.t + (gh * i) / 2;
    c.beginPath();
    c.moveTo(pad.l, y);
    c.lineTo(W - pad.r, y);
    c.stroke();
    c.fillStyle = "#64748b";
    c.font = "9px 'Segoe UI', sans-serif";
    c.fillText(`${Math.round(maxQ * (1 - i / 2))}m`, 2, y + 3);
  }

  const drawLine = (key, color) => {
    c.beginPath();
    series.forEach((d, idx) => {
      const x = pad.l + (idx / (series.length - 1)) * gw;
      const y = pad.t + gh * (1 - d[key] / maxQ);
      if (idx === 0) c.moveTo(x, y);
      else c.lineTo(x, y);
    });
    c.strokeStyle = color;
    c.lineWidth = 1.8;
    c.stroke();
  };

  drawLine("q_AB", "#2563eb");
  drawLine("q_DB", "#dc2626");
  drawLine("q_A", "#16a34a");

  // Leyenda superior
  const items = [["B(A→B)", "#2563eb"], ["B(D→B)", "#dc2626"], ["Ent. A", "#16a34a"]];
  let lx = pad.l;
  c.font = "10px 'Segoe UI', sans-serif";
  for (const [lbl, col] of items) {
    c.fillStyle = col;
    c.fillRect(lx, 4, 9, 4);
    c.fillStyle = "#334155";
    c.fillText(lbl, lx + 12, 9);
    lx += 62;
  }
  c.restore();
}

// ------------------------------------------------------------------ actualizar DOM
function updateUI(snap) {
  state.prevSnap = state.snap;
  state.snap = snap;
  state.lastTickAt = performance.now();

  document.getElementById("lbl-tiempo").textContent = `${snap.t_s.toFixed(1)} / ${snap.duracion_s.toFixed(0)} s`;
  const badge = document.getElementById("badge-fase");
  if (snap.t_s >= snap.duracion_s - 1e-6) {
    badge.textContent = "Finalizada";
    badge.className = "badge badge-done";
    state.playing = false;
    document.getElementById("btn-play").textContent = "▶ Iniciar";
  } else if (snap.en_calentamiento) {
    badge.textContent = `Calentamiento (< ${snap.calentamiento_s}s)`;
    badge.className = "badge badge-warmup";
  } else {
    badge.textContent = "Medición activa";
    badge.className = "badge badge-measure";
  }

  const k = snap.kpis;
  document.getElementById("kpi-flujo").textContent = `${k.flujo_efectivo_veh_h} veh/h`;
  document.getElementById("kpi-activos").textContent = `${k.en_red} / ${k.en_espera}`;
  document.getElementById("kpi-balance").textContent = `${k.generados} / ${k.salidos}`;
  document.getElementById("kpi-medidos").textContent = `${k.n_medidos}`;
  document.getElementById("kpi-tt").textContent = k.tt_medio_s !== null ? `${k.tt_medio_s.toFixed(1)} s` : "—";
  document.getElementById("kpi-vel").textContent = k.vel_media_kmh !== null ? `${k.vel_media_kmh.toFixed(1)} km/h` : "—";
  document.getElementById("kpi-qab").textContent = `${k.cola_AB_m.toFixed(1)} m`;
  document.getElementById("kpi-qdb").textContent = `${k.cola_DB_m.toFixed(1)} m`;

  const updatePill = (elId, obj) => {
    const el = document.getElementById(elId);
    if (!el || !obj) return;
    el.textContent = `${obj.fase.toUpperCase()} ${Math.ceil(obj.restante_s)}s`;
    el.className = `pill pill-${obj.fase}`;
  };
  if (snap.semaforos.A) {
    updatePill("sem-A_norte", snap.semaforos.A.A_norte);
    updatePill("sem-A_oeste", snap.semaforos.A.A_oeste);
  }
  if (snap.semaforos.B) {
    updatePill("sem-D-B", snap.semaforos.B["D-B"]);
    updatePill("sem-A-B", snap.semaforos.B["A-B"]);
  }

  // Tabla por nodo
  const tbody = document.getElementById("tbody-nodos");
  if (state.topo) {
    tbody.innerHTML = Object.entries(state.topo.nodos)
      .map(([nid, nd]) => {
        const ent = k.por_nodo_ent[nid] ?? 0;
        const sal = k.por_nodo_sal[nid] ?? 0;
        return `<tr><td>${nid}</td><td>${nd.peso_entrada}</td><td>${ent}</td><td>${sal}</td></tr>`;
      })
      .join("");
  }

  renderChart();

  if (snap.t_s >= snap.duracion_s - 1e-6 && !state.resultadosVisibles) {
    mostrarResultados();
  }
}

// ------------------------------------------------------------------ resultados finales
const CLAVE_CORRIDAS = "ocana_corridas_v1";
const MAX_CORRIDAS = 12;

function fmtNum(v, dec = 1, suf = "") {
  if (v === null || v === undefined) return "—";
  return `${Number(v).toFixed(dec)}${suf}`;
}

// Gráfica de barras horizontales en SVG, sin librerías externas.
function barrasSVG(items, { series = ["Valor"], colores = ["#2563eb"], dec = 1, unidad = "" } = {}) {
  if (!items.length) return `<p class="subtitle">Sin datos.</p>`;
  const W = 320;
  const lblW = 78;
  const valW = 46;
  const areaW = W - lblW - valW;
  const filaH = 10 + series.length * 12;
  const H = items.length * filaH + 8;
  let max = 0;
  for (const it of items) for (const v of it.valores) max = Math.max(max, Number.isFinite(v) ? v : 0);
  if (max <= 0) max = 1;

  let y = 5;
  let svg = `<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img">`;
  for (const it of items) {
    svg += `<text x="0" y="${y + 8}" class="ch-lbl">${it.label}</text>`;
    it.valores.forEach((v, i) => {
      const by = y + i * 12 + 1;
      const w = Math.max(1, (Math.max(0, Number(v) || 0) / max) * areaW);
      const col = it.color || colores[i % colores.length];
      svg += `<rect x="${lblW}" y="${by}" width="${w}" height="9" rx="2" fill="${col}"></rect>`;
      svg += `<text x="${lblW + w + 4}" y="${by + 8}" class="ch-val">${Number(v || 0).toFixed(dec)}${unidad}</text>`;
    });
    y += filaH;
  }
  svg += "</svg>";
  if (series.length < 2) return svg;
  const leyenda = series
    .map((s, i) => `<span><i style="background:${colores[i % colores.length]}"></i>${s}</span>`)
    .join("");
  return svg + `<div class="ch-leyenda">${leyenda}</div>`;
}

// ---------------------------------------------------------- corridas guardadas
function cargarCorridas() {
  try {
    const lista = JSON.parse(localStorage.getItem(CLAVE_CORRIDAS) || "[]");
    return Array.isArray(lista) ? lista : [];
  } catch {
    return [];
  }
}

function persistirCorridas() {
  try {
    localStorage.setItem(CLAVE_CORRIDAS, JSON.stringify(state.corridas.slice(-MAX_CORRIDAS)));
  } catch {
    /* almacenamiento no disponible */
  }
}

function guardarCorrida(r) {
  const id = [r.semilla, r.generados, r.salidos, r.tiempo_recorrido_medio_s, r.velocidad_promedio_kmh].join("-");
  const previa = state.corridas.find((c) => c.id === id);
  if (previa) {
    previa.datos = r;
    previa.comp = r.composicion || previa.comp;
    persistirCorridas();
    return;
  }
  state.corridas.push({
    id,
    semilla: r.semilla,
    flujo: Math.round(r.flujo_total_veh_h),
    generados: r.generados,
    salidos: r.salidos,
    tt: r.tiempo_recorrido_medio_s,
    vel: r.velocidad_promedio_kmh,
    cola: r.cola_max_red_m,
    comp: r.composicion || null,
    datos: r,
  });
  state.corridas = state.corridas.slice(-MAX_CORRIDAS);
  persistirCorridas();
}

function renderComparacion() {
  const runs = state.corridas;
  const nota = document.getElementById("cmp-note");
  const ids = ["res-chart-cmp-tt", "res-chart-cmp-vel", "res-chart-cmp-bal"];
  if (!runs.length) {
    nota.textContent = "Aún no hay corridas guardadas. Cada corrida terminada se guarda sola.";
    document.getElementById("res-compare-tabla").innerHTML = "";
    ids.forEach((id) => {
      document.getElementById(id).innerHTML = `<p class="subtitle">Sin corridas.</p>`;
    });
    return;
  }
  nota.textContent = `${runs.length} corrida(s) guardada(s) en este navegador. Las gráficas muestran las últimas 8.`;

  let prevTT = null;
  document.getElementById("res-compare-tabla").innerHTML = runs
    .map((c) => {
      const dt = c.tt !== null && prevTT !== null ? c.tt - prevTT : null;
      if (c.tt !== null) prevTT = c.tt;
      const col = dt === null ? "" : dt > 0 ? "color:#b91c1c" : "color:#15803d";
      const txt = dt === null ? "—" : `${dt > 0 ? "+" : ""}${dt.toFixed(1)}`;
      return `<tr><td>#${c.semilla}</td><td>${c.flujo}</td><td>${c.generados}</td><td>${c.salidos}</td>` +
        `<td>${fmtNum(c.tt, 1)}</td><td>${fmtNum(c.vel, 1)}</td><td>${fmtNum(c.cola, 1)}</td>` +
        `<td style="${col}">${txt}</td></tr>`;
    })
    .join("");

  const ult = runs.slice(-8);
  document.getElementById("res-chart-cmp-tt").innerHTML = barrasSVG(
    ult.map((c) => ({ label: `#${c.semilla}`, valores: [c.tt ?? 0] })),
    { series: ["TT x̄ [s]"], colores: ["#2563eb"], dec: 1 }
  );
  document.getElementById("res-chart-cmp-vel").innerHTML = barrasSVG(
    ult.map((c) => ({ label: `#${c.semilla}`, valores: [c.vel ?? 0] })),
    { series: ["Vel. [km/h]"], colores: ["#dc2626"], dec: 1 }
  );
  document.getElementById("res-chart-cmp-bal").innerHTML = barrasSVG(
    ult.map((c) => ({ label: `#${c.semilla}`, valores: [c.generados, c.salidos] })),
    { series: ["Generados", "Salidos"], colores: ["#94a3b8", "#16a34a"], dec: 0 }
  );
}

// ------------------------------------------------------------------ exportar comparación
function csvCampo(v) {
  if (v === null || v === undefined) return "";
  const s = String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function numCSV(v, dec = 2) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "";
  return Number(v).toFixed(dec);
}

function construirCSVComparacion() {
  const cabecera = [
    "corrida", "semilla", "flujo_veh_h", "auto_pct", "moto_pct", "buseta_pct",
    "generados", "salidos", "en_red_final", "medidos", "tt_medio_s", "vel_media_kmh",
    "cola_max_red_m", "min_separacion_m",
    "tt_auto_s", "tt_moto_s", "tt_buseta_s", "vel_auto_kmh", "vel_moto_kmh", "vel_buseta_kmh",
  ];
  const filas = [cabecera];
  state.corridas.forEach((c, i) => {
    const d = c.datos || {};
    const comp = d.composicion || c.comp || {};
    const cat = d.por_categoria || {};
    filas.push([
      i + 1,
      c.semilla,
      c.flujo,
      numCSV(100 * (comp.auto ?? 0), 0),
      numCSV(100 * (comp.moto ?? 0), 0),
      numCSV(100 * (comp.buseta ?? 0), 0),
      c.generados,
      c.salidos,
      d.en_red_al_final ?? "",
      d.n_vehiculos_medidos ?? "",
      numCSV(c.tt, 2),
      numCSV(c.vel, 2),
      numCSV(c.cola, 1),
      numCSV(d.min_separacion_m, 2),
      numCSV(cat.auto ? cat.auto.tiempo_recorrido_medio_s : null, 2),
      numCSV(cat.moto ? cat.moto.tiempo_recorrido_medio_s : null, 2),
      numCSV(cat.buseta ? cat.buseta.tiempo_recorrido_medio_s : null, 2),
      numCSV(cat.auto ? cat.auto.velocidad_promedio_kmh : null, 2),
      numCSV(cat.moto ? cat.moto.velocidad_promedio_kmh : null, 2),
      numCSV(cat.buseta ? cat.buseta.velocidad_promedio_kmh : null, 2),
    ]);
  });
  return filas.map((f) => f.map(csvCampo).join(",")).join("\r\n");
}

function exportarComparacionCSV() {
  const nota = document.getElementById("cmp-note");
  if (!state.corridas.length) {
    nota.textContent = "No hay corridas guardadas para exportar.";
    return;
  }
  const ahora = new Date();
  const marca = ahora.toISOString().slice(0, 19).replace(/[:T]/g, "-");
  const blob = new Blob(["\ufeff" + construirCSVComparacion()], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `comparacion_corridas_${marca}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  const antes = nota.textContent;
  nota.textContent = `Descargado: comparacion_corridas_${marca}.csv (${state.corridas.length} corridas).`;
  setTimeout(() => { nota.textContent = antes; }, 6000);
}

function renderResultados(r) {
  document.getElementById("res-t").textContent =
    `(semilla ${r.semilla ?? "—"} · t = ${fmtNum(r.t_final_s, 0)} s · ${Math.round(r.flujo_total_veh_h)} veh/h)`;

  const kpis = [
    ["Generados", r.generados],
    ["Salieron", r.salidos],
    ["En red al final", r.en_red_al_final],
    ["En espera", r.en_espera_de_entrada_al_final],
    ["Medidos (post-cal.)", r.n_vehiculos_medidos],
    ["Tiempo recorrido x̄", fmtNum(r.tiempo_recorrido_medio_s, 1, " s")],
    ["Velocidad promedio", fmtNum(r.velocidad_promedio_kmh, 1, " km/h")],
    ["Separación mín.", fmtNum(r.min_separacion_m, 2, " m")],
  ];
  document.getElementById("res-kpis").innerHTML = kpis
    .map(([k, v]) => `<div class="kpi"><span class="k-lbl">${k}</span><span class="k-val">${v}</span></div>`)
    .join("");

  const porCat = r.por_categoria || {};
  document.getElementById("res-cat").innerHTML = Object.entries(porCat)
    .map(([c, d]) => `<tr><td>${c}</td><td>${d.n}</td><td>${fmtNum(d.tiempo_recorrido_medio_s, 1)}</td><td>${fmtNum(d.velocidad_promedio_kmh, 1)}</td></tr>`)
    .join("");

  const colas = r.colas_por_acceso || {};
  document.getElementById("res-colas").innerHTML = Object.entries(colas)
    .map(([a, d]) => `<tr><td>${a}</td><td>${d.n_ciclos}</td><td>${fmtNum(d.cola_max_m, 1)}</td><td>${fmtNum(d.cola_mediana_m, 1)}</td></tr>`)
    .join("");

  const ent = r.generados_por_nodo || {};
  const sal = r.salidos_por_nodo || {};
  const nodos = Object.keys(ent).length ? Object.keys(ent) : Object.keys(sal);
  document.getElementById("res-nodos").innerHTML = nodos
    .map((n) => `<tr><td>${n}</td><td>${ent[n] ?? 0}</td><td>${sal[n] ?? 0}</td></tr>`)
    .join("");

  // Gráficas de la corrida
  const cats = Object.entries(porCat);
  const totalCat = cats.reduce((a, [, d]) => a + d.n, 0) || 1;
  document.getElementById("res-chart-cat").innerHTML = barrasSVG(
    cats.map(([c, d]) => ({ label: `${c} ${Math.round((100 * d.n) / totalCat)}%`, valores: [d.n] })),
    { series: ["Vehículos"], colores: ["#0f766e"], dec: 0 }
  );
  document.getElementById("res-chart-tt").innerHTML = barrasSVG(
    cats.map(([c, d]) => ({ label: c, valores: [d.tiempo_recorrido_medio_s ?? 0] })),
    { series: ["TT x̄ [s]"], colores: ["#2563eb"], dec: 1 }
  );
  document.getElementById("res-chart-vel").innerHTML = barrasSVG(
    cats.map(([c, d]) => ({ label: c, valores: [d.velocidad_promedio_kmh ?? 0] })),
    { series: ["Vel. [km/h]"], colores: ["#dc2626"], dec: 1 }
  );
  document.getElementById("res-chart-colas").innerHTML = barrasSVG(
    Object.entries(colas).map(([a, d]) => ({ label: a, valores: [d.cola_max_m, d.cola_mediana_m] })),
    { series: ["Máx.", "Mediana"], colores: ["#b91c1c", "#f59e0b"], dec: 1 }
  );
  document.getElementById("res-chart-nodos").innerHTML = barrasSVG(
    nodos.map((n) => ({ label: n, valores: [ent[n] ?? 0, sal[n] ?? 0] })),
    { series: ["Entraron", "Salieron"], colores: ["#64748b", "#16a34a"], dec: 0 }
  );

  document.getElementById("card-resultados").classList.remove("hidden");

  // Guardar la corrida para la comparación
  guardarCorrida(r);
  renderComparacion();
}

// ------------------------------------------------------------------ pantalla completa
function alternarPantallaCompleta() {
  const card = document.getElementById("card-resultados");
  const activo = card.classList.toggle("pantalla-completa");
  document.body.classList.toggle("sin-scroll", activo);
  document.getElementById("btn-pantalla").textContent = activo ? "✕ Salir" : "⛶ Pantalla completa";
  if (activo) card.scrollTop = 0;
}

async function mostrarResultados() {
  if (state.cargandoResultados) return;
  state.cargandoResultados = true;
  state.resultadosVisibles = true;
  try {
    const data = await api("/api/results", "POST", {});
    updateUI(data.snapshot);
    renderResultados(data.resultados);
  } finally {
    state.cargandoResultados = false;
  }
}

// ------------------------------------------------------------------ comunicación API
async function api(url, method = "GET", body = null) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body !== null) opts.body = JSON.stringify(body);
  const res = await fetch(url, opts);
  return res.json();
}

async function init() {
  const data = await api("/api/init");
  state.topo = data.topologia;
  if (state.topo.demanda && state.topo.demanda.composicion) {
    const comp = state.topo.demanda.composicion;
    document.getElementById("inp-pct-auto").value = Math.round((comp.auto || 0) * 100);
    document.getElementById("inp-pct-moto").value = Math.round((comp.moto || 0) * 100);
    document.getElementById("inp-pct-buseta").value = Math.round((comp.buseta || 0) * 100);
    updateCompPreview();
  }
  for (const tr of state.topo.tramos) {
    state.polylines[tr.id] = buildPolyline(tr.puntos);
  }
  for (const [aid, acc] of Object.entries(state.topo.accesos_externos)) {
    state.polylines[aid] = buildPolyline(acc.puntos);
  }
  for (const [sid, sal] of Object.entries(state.topo.salidas_externas)) {
    state.polylines[sid] = buildPolyline(sal.puntos);
  }
  fitCamera();
  state.corridas = cargarCorridas();
  renderComparacion();
  updateUI(data.snapshot);
  requestAnimationFrame(renderScene);
}

async function doStep(pasos = 1) {
  if (state.busyStep) return;
  state.busyStep = true;
  try {
    const snap = await api("/api/step", "POST", { pasos });
    updateUI(snap);
  } finally {
    state.busyStep = false;
  }
}

let loopTimer = null;
function startLoop() {
  if (loopTimer) clearInterval(loopTimer);
  const tickMs = Math.max(45, Math.round(667 / state.speed));
  const stepsPerTick = state.speed >= 10 ? Math.round(state.speed / 5) : 1;
  const effMs = state.speed >= 10 ? Math.round((667 * stepsPerTick) / state.speed) : tickMs;
  loopTimer = setInterval(() => {
    if (state.playing) doStep(stepsPerTick);
  }, effMs);
}

// ------------------------------------------------------------------ eventos UI
document.getElementById("btn-play").addEventListener("click", () => {
  state.playing = !state.playing;
  document.getElementById("btn-play").textContent = state.playing ? "⏸ Pausar" : "▶ Iniciar";
  if (state.playing) startLoop();
});

document.getElementById("btn-step").addEventListener("click", () => {
  state.playing = false;
  document.getElementById("btn-play").textContent = "▶ Iniciar";
  doStep(1);
});

document.getElementById("btn-warmup").addEventListener("click", async () => {
  const snap = await api("/api/skip_warmup", "POST", {});
  updateUI(snap);
});

document.getElementById("btn-reset").addEventListener("click", async () => {
  state.playing = false;
  document.getElementById("btn-play").textContent = "▶ Iniciar";
  const payload = gatherControls();
  const snap = await api("/api/reset", "POST", payload);
  state.prevSnap = null;
  state.resultadosVisibles = false;
  document.getElementById("card-resultados").classList.add("hidden");
  updateUI(snap);
});

document.getElementById("btn-run-all").addEventListener("click", async () => {
  const btn = document.getElementById("btn-run-all");
  const original = btn.textContent;
  state.playing = false;
  document.getElementById("btn-play").textContent = "▶ Iniciar";
  btn.disabled = true;
  btn.textContent = "⏳ Calculando…";
  try {
    const data = await api("/api/run_all", "POST", {});
    state.resultadosVisibles = true;
    updateUI(data.snapshot);
    renderResultados(data.resultados);
    document.getElementById("card-resultados").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    const msg = document.getElementById("export-msg");
    msg.textContent = `No se pudo correr la simulación: ${err}`;
    msg.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
});

document.getElementById("btn-pantalla").addEventListener("click", alternarPantallaCompleta);

document.getElementById("btn-export-cmp").addEventListener("click", exportarComparacionCSV);

document.getElementById("btn-limpiar-corridas").addEventListener("click", () => {
  if (!state.corridas.length) return;
  if (!confirm("¿Borrar las corridas guardadas para comparar?")) return;
  state.corridas = [];
  persistirCorridas();
  renderComparacion();
});

document.getElementById("btn-nueva-corrida").addEventListener("click", async () => {
  const btn = document.getElementById("btn-nueva-corrida");
  const inp = document.getElementById("inp-semilla");
  inp.value = ((Number(inp.value) || 0) % 99999) + 1;
  const original = btn.textContent;
  state.playing = false;
  document.getElementById("btn-play").textContent = "▶ Iniciar";
  btn.disabled = true;
  btn.textContent = "⏳ Calculando…";
  try {
    const snap = await api("/api/reset", "POST", gatherControls());
    state.prevSnap = null;
    state.resultadosVisibles = false;
    document.getElementById("card-resultados").classList.add("hidden");
    updateUI(snap);
    const data = await api("/api/run_all", "POST", {});
    state.resultadosVisibles = true;
    updateUI(data.snapshot);
    renderResultados(data.resultados);
  } catch (err) {
    const msg = document.getElementById("export-msg");
    msg.textContent = `No se pudo correr la simulación: ${err}`;
    msg.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
});

document.addEventListener("keydown", (e) => {
  const card = document.getElementById("card-resultados");
  if (e.key === "Escape" && card.classList.contains("pantalla-completa")) alternarPantallaCompleta();
});

document.getElementById("btn-aplicar-vivo").addEventListener("click", async () => {
  const payload = gatherControls();
  const snap = await api("/api/update_live", "POST", payload);
  updateUI(snap);
});

document.getElementById("sel-velocidad").addEventListener("change", (e) => {
  state.speed = Number(e.target.value);
  if (state.playing) startLoop();
});

document.getElementById("sel-ruta").addEventListener("change", (e) => {
  state.ruta = e.target.value;
});
document.getElementById("chk-etiquetas").addEventListener("change", (e) => {
  state.showLabels = e.target.checked;
});
document.getElementById("chk-vels").addEventListener("change", (e) => {
  state.showVels = e.target.checked;
});
document.getElementById("btn-fit").addEventListener("click", fitCamera);

document.getElementById("inp-flujo").addEventListener("input", (e) => {
  document.getElementById("val-flujo").textContent = e.target.value;
});
document.getElementById("inp-factor").addEventListener("input", (e) => {
  document.getElementById("val-factor").textContent = `${Number(e.target.value).toFixed(1)}x`;
});

function updateCompPreview() {
  const a = Math.max(0, Number(document.getElementById("inp-pct-auto").value) || 0);
  const m = Math.max(0, Number(document.getElementById("inp-pct-moto").value) || 0);
  const b = Math.max(0, Number(document.getElementById("inp-pct-buseta").value) || 0);
  const tot = a + m + b;
  const lbl = document.getElementById("lbl-comp-norm");
  if (tot <= 0) {
    lbl.textContent = "(ingresa valores > 0)";
    return;
  }
  lbl.textContent = `(norm: auto ${Math.round((a / tot) * 100)}% · moto ${Math.round((m / tot) * 100)}% · buseta ${Math.round((b / tot) * 100)}%)`;
}

["inp-pct-auto", "inp-pct-moto", "inp-pct-buseta"].forEach((id) => {
  document.getElementById(id).addEventListener("input", updateCompPreview);
});

document.getElementById("btn-export").addEventListener("click", async () => {
  const res = await api("/api/export", "POST", {});
  const msg = document.getElementById("export-msg");
  msg.textContent = `Archivos guardados en: ${res.carpeta} (${res.n_vehiculos} vehículos, ${res.n_colas} registros de cola).`;
  msg.classList.remove("hidden");
  setTimeout(() => msg.classList.add("hidden"), 7000);
});

function gatherControls() {
  const a = Math.max(0, Number(document.getElementById("inp-pct-auto").value) || 0);
  const m = Math.max(0, Number(document.getElementById("inp-pct-moto").value) || 0);
  const b = Math.max(0, Number(document.getElementById("inp-pct-buseta").value) || 0);
  const tot = a + m + b;
  const composicion = tot > 0
    ? { auto: a / tot, moto: m / tot, buseta: b / tot }
    : { auto: 0.41, moto: 0.52, buseta: 0.07 };
  return {
    flujo_total_veh_h: Number(document.getElementById("inp-flujo").value),
    factor_flujo: Number(document.getElementById("inp-factor").value),
    composicion,
    semilla: Number(document.getElementById("inp-semilla").value),
    semaforos: {
      A: {
        verde_1_s: Number(document.getElementById("inp-av1").value),
        verde_2_s: Number(document.getElementById("inp-av2").value),
      },
      B: {
        verde_1_s: Number(document.getElementById("inp-bv1").value),
        verde_2_s: Number(document.getElementById("inp-bv2").value),
      },
    },
  };
}

// Pan, Zoom y Tooltip sobre el canvas
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = canvas.getBoundingClientRect();
  const sx = e.clientX - rect.left;
  const sy = e.clientY - rect.top;
  const [wx, wy] = screenToWorld(sx, sy);
  const factor = e.deltaY < 0 ? 1.12 : 0.89;
  state.cam.scale = Math.max(0.4, Math.min(8.0, state.cam.scale * factor));
  state.cam.offsetX = sx - wx * state.cam.scale;
  state.cam.offsetY = sy - wy * state.cam.scale;
}, { passive: false });

canvas.addEventListener("mousedown", (e) => {
  state.drag = { active: true, x: e.clientX, y: e.clientY };
});
window.addEventListener("mouseup", () => { state.drag.active = false; });
window.addEventListener("mousemove", (e) => {
  if (state.drag.active) {
    state.cam.offsetX += e.clientX - state.drag.x;
    state.cam.offsetY += e.clientY - state.drag.y;
    state.drag.x = e.clientX;
    state.drag.y = e.clientY;
  }
  const rect = canvas.getBoundingClientRect();
  const sx = e.clientX - rect.left;
  const sy = e.clientY - rect.top;
  if (sx < 0 || sy < 0 || sx > rect.width || sy > rect.height) {
    tooltip.classList.add("hidden");
    return;
  }
  let best = null;
  let bestD = 14;
  for (const item of state.vehScreen) {
    const d = Math.hypot(item.sx - sx, item.sy - sy);
    if (d < bestD) {
      bestD = d;
      best = item;
    }
  }
  if (best) {
    const v = best.v;
    tooltip.innerHTML = `<b>#${v.id} (${v.cat})</b><br>Tramo: ${v.tramo} · Carril ${v.carril + 1}<br>Vel: ${v.v_kmh} km/h · Origen: ${v.origen}<br>Próximo: ${v.sig}`;
    tooltip.style.left = `${sx + 12}px`;
    tooltip.style.top = `${sy + 12}px`;
    tooltip.classList.remove("hidden");
  } else {
    tooltip.classList.add("hidden");
  }
});

init();
