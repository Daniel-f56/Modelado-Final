const RUTAS_RESALTADAS = {
  ninguna: new Set(),
  circuito: new Set(["A-C", "C-E", "E-F", "F-G", "G-D", "D-B"]),
  calle11: new Set(["A-C", "C-E", "E-F"]),
  calle10a: new Set(["F-G", "G-D", "D-B"]),
  cra13: new Set(["A-B"]),
  bucle: new Set(["C-E", "E-F", "F-G", "G-D", "D-C"]),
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
  updateUI(snap);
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
