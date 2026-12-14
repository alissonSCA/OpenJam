/* Editor de partituras do OpenJam — a página. O servidor (editor_partituras.py) lê e grava
   os arquivos; aqui fica a edição, o desenho e o som (Web Audio).
   Posições e durações em TICKS: 24 por semínima. */
"use strict";

const TPQ = 24;
const KIND = {
  voz: { nome: "Voz", icone: "🎤", cor: "#ffb547" },
  guitarra: { nome: "Guitarra", icone: "🎸", cor: "#4fc3f7" },
  baixo: { nome: "Baixo", icone: "🎸", cor: "#b388ff" },
  teclado: { nome: "Teclado", icone: "🎹", cor: "#6fdc8c" },
  bateria: { nome: "Bateria", icone: "🥁", cor: "#ff6b9a" },
};
const TUNINGS = {
  guitarra: [["Padrão (Mi Lá Ré Sol Si Mi)", [40, 45, 50, 55, 59, 64]],
             ["Drop D (Ré Lá Ré Sol Si Mi)", [38, 45, 50, 55, 59, 64]],
             ["Meio tom abaixo", [39, 44, 49, 54, 58, 63]],
             ["Um tom abaixo", [38, 43, 48, 53, 57, 62]],
             ["7 cordas (Si grave)", [35, 40, 45, 50, 55, 59, 64]]],
  baixo: [["4 cordas (Mi Lá Ré Sol)", [28, 33, 38, 43]],
          ["5 cordas (Si Mi Lá Ré Sol)", [23, 28, 33, 38, 43]],
          ["Drop D (Ré Lá Ré Sol)", [26, 33, 38, 43]],
          ["Meio tom abaixo", [27, 32, 37, 42]]],
};
// bateria, de cima para baixo (como na tela de bateria do OpenJam)
const DRUMS = [[49, "Prato de ataque", "#ff963c"], [42, "Chimbal", "#5ad2e6"],
               [51, "Condução", "#f0d246"], [48, "Tom 1", "#5ad278"], [45, "Tom 2", "#5096ff"],
               [38, "Caixa", "#ff6eaa"], [43, "Surdo", "#be6eff"], [36, "Bumbo", "#eb505a"]];
const NOTE = ["Dó", "Dó♯", "Ré", "Ré♯", "Mi", "Fá", "Fá♯", "Sol", "Sol♯", "Lá", "Lá♯", "Si"];
const BLACK = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0];
const STRING_NAME = ["Dó", "Dó♯", "Ré", "Mi♭", "Mi", "Fá", "Fá♯", "Sol", "Sol♯", "Lá", "Si♭", "Si"];
const RANGE = { voz: [36, 96], teclado: [21, 108] };
const RULER = 26, SCROLLBAR = 10;
let GUT = 74;                         // margem esquerda (nomes das linhas)

// ------------------------------------------------------------------ estado
let P = null;                         // projeto
let cur = 0;                          // trilha escolhida
let doc = { caminho: null, pacote: null, partitura: null };
let A = freshAudio();
let fig = 24, zoom = 80;              // figura (ticks) e px por semínima
let scrollX = 0;
const scrollY = { voz: 0, teclado: 0 };
let sel = new Set();
let playQ = 0;                        // cursor (semínimas)
let playing = null;
let undoStack = [], redoStack = [];
let dirty = false;
let lastFret = 0;
let clip = null;
let drag = null;
let hover = null;
let ANCH = null;                      // mapa semínimas → segundos do áudio
let fretBuf = { v: "", t: 0 };

function freshAudio() {
  return { faixas: [], buf: [], env: [], ouvir: [], vol: [], batidas: [], k0: 0,
           pontos: null, fonte: "", onda: {} };
}

const $ = (id) => document.getElementById(id);
const cv = $("cv"), g = cv.getContext("2d");

// ------------------------------------------------------------------ utilidades
function noteName(p) { return NOTE[((p % 12) + 12) % 12] + (Math.floor(p / 12) - 1); }
function ML() { return P.compasso[0] * 4 * TPQ / P.compasso[1]; }
function pulseQ() { return P.compasso[1] === 8 ? 1.5 : 4 / P.compasso[1]; }
function track() { return P.trilhas[cur]; }
function totalTicks() { return P.compassos * ML(); }
function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function tuning(tr) { return (tr.afinacao || TUNINGS[tr.tipo][0][1]).slice().sort((a, b) => a - b); }
function stringPitch(tr, corda) { const t = tuning(tr); return t[t.length - corda]; }
function guessFret(tr, p) {
  const t = tuning(tr), n = t.length;
  let best = null;
  for (let i = 0; i < n; i++) {
    const f = p - t[i];
    if (f < 0 || f > 24) continue;
    const c = { corda: n - i, casa: f, k: (f <= 5 ? 0 : 100) + f };
    if (!best || c.k < best.k) best = c;
  }
  if (!best) { const i = p < t[0] ? 0 : n - 1; best = { corda: n - i, casa: Math.max(0, p - t[i]) }; }
  return best;
}
function clean(obj) {
  return JSON.parse(JSON.stringify(obj, (k, v) => (k.startsWith("_") ? undefined : v)));
}
function sorted(tr) { return tr.notas.slice().sort((a, b) => a.t - b.t || b.p - a.p); }

// ----- mapa de tempo: com faixas gravadas, cada clique do metrônomo é um tempo
function refreshMap() {
  if (A.pontos && A.pontos.length) ANCH = A.pontos;
  else if (A.batidas.length >= 2) {
    const pq = pulseQ();
    ANCH = A.batidas.map((b, k) => [(k - A.k0) * pq, b[0]]);
  } else ANCH = null;
}
function lin(x, i, j) {
  const a = ANCH, n = a.length;
  if (n === 1) return x - a[0][i] + a[0][j];
  let k;
  if (x <= a[0][i]) k = 0;
  else if (x >= a[n - 1][i]) k = n - 2;
  else {
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (a[m][i] <= x) lo = m; else hi = m; }
    k = lo;
  }
  const x0 = a[k][i], x1 = a[k + 1][i], y0 = a[k][j], y1 = a[k + 1][j];
  return y0 + (x - x0) * (y1 - y0) / ((x1 - x0) || 1e-9);
}
function q2a(q) { return ANCH ? lin(q, 0, 1) : q * 60 / P.bpm; }
function a2q(a) { return ANCH ? lin(a, 1, 0) : a * P.bpm / 60; }

// ------------------------------------------------------------------ geometria
function W() { return cv.clientWidth; }
function H() { return cv.clientHeight; }
function qx(q) { return GUT + q * zoom - scrollX; }
function xq(x) { return (x - GUT + scrollX) / zoom; }
function tx(t) { return qx(t / TPQ); }
function mode(tr = track()) {
  if (!tr) return "nada";
  if (tr.tipo === "bateria") return "bateria";
  if (tr.tipo === "guitarra" || tr.tipo === "baixo") return "tab";
  return "piano";
}
function rowH(tr = track()) {
  const m = mode(tr);
  return m === "piano" ? 14 : m === "tab" ? 30 : 34;
}
function bodyBottom() { return H() - SCROLLBAR; }
function nRows(tr = track()) {
  const m = mode(tr);
  if (m === "piano") { const r = RANGE[tr.tipo]; return r[1] - r[0] + 1; }
  if (m === "tab") return tuning(tr).length;
  return DRUMS.length;
}
function rowTop(tr = track()) {
  // tablatura e bateria: centralizadas; piano: com rolagem
  if (mode(tr) === "piano") return RULER - scrollY[tr.tipo];
  const h = nRows(tr) * rowH(tr), room = bodyBottom() - RULER;
  return RULER + Math.max(8, (room - h) / 2);
}
function rowOf(n, tr = track()) {
  const m = mode(tr);
  if (m === "piano") return RANGE[tr.tipo][1] - n.p;
  if (m === "tab") return (n.corda || 1) - 1;
  const i = DRUMS.findIndex((d) => d[0] === n.p);
  return i < 0 ? 5 : i;
}
function rowAt(y, tr = track()) { return Math.floor((y - rowTop(tr)) / rowH(tr)); }
function noteRect(n, tr = track()) {
  const x0 = tx(n.t), y = rowTop(tr) + rowOf(n, tr) * rowH(tr);
  let x1 = tx(n.t + n.d);
  if (mode(tr) === "bateria") x1 = Math.max(x0 + 10, Math.min(x1, x0 + 22));
  return { x: x0, y, w: Math.max(6, x1 - x0), h: rowH(tr) };
}
function hitNote(x, y) {
  const tr = track();
  if (!tr) return null;
  const list = sorted(tr);
  for (let i = list.length - 1; i >= 0; i--) {
    const n = list[i], r = noteRect(n, tr);
    const pad = mode(tr) === "tab" ? 6 : 1;
    if (x >= r.x - 2 && x <= r.x + r.w + 2 && y >= r.y + pad && y <= r.y + r.h - pad) {
      return { n, edge: mode(tr) !== "bateria" && x >= r.x + r.w - 7 && r.w > 12 };
    }
  }
  return null;
}
function snapT(t) { return Math.max(0, Math.round(t / fig) * fig); }
function floorT(t) { return Math.max(0, Math.floor(t / fig) * fig); }

// ------------------------------------------------------------------ desfazer
function pushUndo() {
  undoStack.push(JSON.stringify({ P, cur }));
  if (undoStack.length > 200) undoStack.shift();
  redoStack = [];
  markDirty();
}
function restore(snap) {
  const s = JSON.parse(snap);
  P = s.P; cur = clamp(s.cur, 0, P.trilhas.length - 1);
  sel.clear(); refreshMap(); buildUI(); draw();
}
function undo() { if (!undoStack.length) return; redoStack.push(JSON.stringify({ P, cur })); restore(undoStack.pop()); markDirty(); }
function redo() { if (!redoStack.length) return; undoStack.push(JSON.stringify({ P, cur })); restore(redoStack.pop()); markDirty(); }
function markDirty() { dirty = true; status(); }

// ------------------------------------------------------------------ desenho
const DPR = () => window.devicePixelRatio || 1;
function resize() {
  const r = cv.getBoundingClientRect();
  cv.width = Math.round(r.width * DPR()); cv.height = Math.round(r.height * DPR());
  g.setTransform(DPR(), 0, 0, DPR(), 0, 0);
  draw();
}
let drawQueued = false;
function draw() {
  if (drawQueued) return;
  drawQueued = true;
  requestAnimationFrame(() => { drawQueued = false; paint(); });
}
function setGut() { GUT = track() && mode(track()) === "bateria" ? 128 : 74; }
function paint() {
  setGut();
  const w = W(), h = H(), tr = track();
  g.fillStyle = "#14161c"; g.fillRect(0, 0, w, h);
  if (!P || !tr) {
    g.fillStyle = "#9aa1b2"; g.font = "15px system-ui";
    g.fillText("Adicione uma trilha à esquerda (Voz, Guitarra, Baixo, Teclado ou Bateria).", GUT + 20, 80);
    return;
  }
  const m = mode(tr), rh = rowH(tr), top = rowTop(tr), rows = nRows(tr);
  const bot = bodyBottom();
  g.save();
  g.beginPath(); g.rect(GUT, RULER, w - GUT, bot - RULER); g.clip();
  // fundo das linhas
  for (let r = 0; r < rows; r++) {
    const y = top + r * rh;
    if (y + rh < RULER || y > bot) continue;
    if (m === "piano") {
      const p = RANGE[tr.tipo][1] - r;
      g.fillStyle = BLACK[p % 12] ? "#171a21" : "#1d2029";
      g.fillRect(GUT, y, w, rh);
      if (p % 12 === 0) { g.fillStyle = "#2c3140"; g.fillRect(GUT, y + rh - 1, w, 1); }
    } else if (m === "bateria") {
      g.fillStyle = r % 2 ? "#1a1d25" : "#1d2029"; g.fillRect(GUT, y, w, rh);
    }
  }
  // onda da faixa gravada de referência
  drawWave(tr, m === "piano" ? RULER : top, m === "piano" ? bot : top + rows * rh);
  // fim da música
  const endX = tx(totalTicks());
  if (endX < w) { g.fillStyle = "rgba(0,0,0,.35)"; g.fillRect(Math.max(GUT, endX), RULER, w, bot); }
  // grade
  const t0 = Math.max(0, Math.floor(xq(GUT) * TPQ / fig) * fig);
  const t1 = xq(w) * TPQ;
  const ml = ML(), pt = pulseQ() * TPQ;
  const minor = fig * zoom / TPQ >= 7;
  for (let t = t0; t <= t1; t += fig) {
    const x = Math.round(tx(t)) + 0.5;
    if (t % ml === 0) { g.strokeStyle = "#596079"; g.lineWidth = 1.5; }
    else if (t % pt === 0) { g.strokeStyle = "#353b4b"; g.lineWidth = 1; }
    else if (minor) { g.strokeStyle = "#23272f"; g.lineWidth = 1; }
    else continue;
    g.beginPath(); g.moveTo(x, RULER); g.lineTo(x, bot); g.stroke();
  }
  // cordas da tablatura
  if (m === "tab") {
    g.strokeStyle = "#7c8496"; g.lineWidth = 1;
    for (let r = 0; r < rows; r++) {
      const y = Math.round(top + r * rh + rh / 2) + 0.5;
      g.beginPath(); g.moveTo(GUT, y); g.lineTo(w, y); g.stroke();
    }
  }
  // notas
  const col = KIND[tr.tipo].cor;
  for (const n of sorted(tr)) {
    const r = noteRect(n, tr);
    if (r.x > w || r.x + r.w < GUT) continue;
    const s = sel.has(n);
    if (m === "piano") {
      g.fillStyle = s ? "#fff3d6" : col; roundRect(r.x + 0.5, r.y + 1, r.w - 1, r.h - 2, 3); g.fill();
      if (s) { g.strokeStyle = "#ffffff"; g.lineWidth = 1.5; g.stroke(); }
      if (tr.tipo === "voz" && n.letra) {
        g.fillStyle = "#e6e8ee"; g.font = "12px system-ui";
        g.fillText(n.letra, r.x + 2, r.y + r.h + 12);
      }
    } else if (m === "tab") {
      const cy = r.y + rh / 2;
      g.fillStyle = s ? "rgba(255,243,214,.35)" : "rgba(79,195,247,.28)";
      g.fillRect(r.x, cy - 2, r.w, 4);
      const txt = String(n.casa ?? "?"), tw = Math.max(18, 8 * txt.length + 8);
      g.fillStyle = s ? "#fff3d6" : "#0f1218";
      roundRect(r.x + 1, cy - 10, tw, 20, 5); g.fill();
      g.strokeStyle = s ? "#ffffff" : col; g.lineWidth = s ? 2 : 1.3; g.stroke();
      g.fillStyle = s ? "#14161c" : "#e6e8ee"; g.font = "bold 13px system-ui"; g.textAlign = "center";
      g.fillText(txt, r.x + 1 + tw / 2, cy + 4.5); g.textAlign = "left";
    } else {
      const lane = DRUMS[rowOf(n, tr)];
      g.fillStyle = s ? "#fff3d6" : lane[2];
      g.beginPath(); g.arc(r.x + 8, r.y + rh / 2, 8, 0, Math.PI * 2); g.fill();
      if (s) { g.strokeStyle = "#fff"; g.lineWidth = 2; g.stroke(); }
    }
  }
  // seleção por caixa
  if (drag && drag.mode === "box") {
    g.fillStyle = "rgba(79,195,247,.12)"; g.strokeStyle = "#4fc3f7"; g.lineWidth = 1;
    const x = Math.min(drag.x0, drag.x1), y = Math.min(drag.y0, drag.y1);
    g.fillRect(x, y, Math.abs(drag.x1 - drag.x0), Math.abs(drag.y1 - drag.y0));
    g.strokeRect(x + 0.5, y + 0.5, Math.abs(drag.x1 - drag.x0), Math.abs(drag.y1 - drag.y0));
  }
  // cursor de reprodução
  const px = qx(playQ);
  g.strokeStyle = playing ? "#6fdc8c" : "#ffb547"; g.lineWidth = 2;
  g.beginPath(); g.moveTo(px, RULER); g.lineTo(px, bot); g.stroke();
  g.restore();

  // régua
  g.fillStyle = "#1c1f27"; g.fillRect(0, 0, w, RULER);
  g.fillStyle = "#2e3340"; g.fillRect(0, RULER - 1, w, 1);
  g.font = "12px system-ui"; g.fillStyle = "#cfd5e2";
  const b0 = Math.max(0, Math.floor(xq(GUT) * TPQ / ml));
  for (let b = b0; b * ml <= t1; b++) {
    const x = tx(b * ml);
    if (x < GUT - 2) continue;
    g.fillStyle = b < P.compassos ? "#cfd5e2" : "#5b6170";
    g.fillRect(x, 12, 1, RULER - 12);
    g.fillText(String(b + 1), x + 4, 16);
  }
  if (px >= GUT) {
    g.fillStyle = playing ? "#6fdc8c" : "#ffb547";
    g.beginPath(); g.moveTo(px - 6, 0); g.lineTo(px + 6, 0); g.lineTo(px, 9); g.fill();
  }
  // margem esquerda (nomes das linhas)
  g.fillStyle = "#1c1f27"; g.fillRect(0, RULER, GUT, bot - RULER);
  g.save(); g.beginPath(); g.rect(0, RULER, GUT, bot - RULER); g.clip();
  g.font = "12px system-ui";
  for (let r = 0; r < rows; r++) {
    const y = top + r * rh;
    if (y + rh < RULER || y > bot) continue;
    if (m === "piano") {
      const p = RANGE[tr.tipo][1] - r;
      g.fillStyle = BLACK[p % 12] ? "#0d0f14" : "#e9ebf1";
      g.fillRect(GUT - 22, y, 22, rh - (BLACK[p % 12] ? 0 : 1));
      if (p % 12 === 0 || (hover && hover.row === r)) {
        g.fillStyle = hover && hover.row === r ? "#ffb547" : "#9aa1b2";
        g.fillText(noteName(p), 6, y + rh - 3);
      }
    } else if (m === "tab") {
      const p = stringPitch(tr, r + 1);
      g.fillStyle = "#cfd5e2";
      g.fillText(`${r + 1}ª  ${STRING_NAME[p % 12]}`, 10, y + rh / 2 + 4);
    } else {
      g.fillStyle = DRUMS[r][2];
      g.beginPath(); g.arc(12, y + rh / 2, 5, 0, Math.PI * 2); g.fill();
      g.fillStyle = "#cfd5e2"; g.fillText(DRUMS[r][1], 22, y + rh / 2 + 4);
    }
  }
  g.restore();
  g.fillStyle = "#2e3340"; g.fillRect(GUT - 1, RULER, 1, bot - RULER);
  // barra de rolagem horizontal
  const total = Math.max(totalTicks() / TPQ, xq(w) - 0) * zoom + 200;
  const vis = w - GUT, x0 = GUT + (scrollX / total) * vis, bw = Math.max(30, vis * vis / total);
  g.fillStyle = "#181a21"; g.fillRect(GUT, bot, vis, SCROLLBAR);
  g.fillStyle = "#3a4050"; roundRect(x0, bot + 2, bw, SCROLLBAR - 4, 3); g.fill();
}
function roundRect(x, y, w, h, r) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}
function drawWave(tr, y0, y1) {
  const i = A.onda[tr.tipo];
  if (i === undefined || i === null || i < 0 || !A.env[i]) return;
  const env = A.env[i], off = A.faixas[i].atraso || 0, mid = (y0 + y1) / 2, amp = (y1 - y0) * 0.45;
  g.fillStyle = "rgba(120,140,190,.16)";
  for (let x = GUT; x < W(); x += 2) {
    const a = q2a(xq(x)) - off;
    const k = Math.floor(a * 100);
    if (k < 0 || k >= env.length) continue;
    const v = Math.min(1, env[k] * 1.4) * amp;
    g.fillRect(x, mid - v, 2, v * 2 || 1);
  }
}

// ------------------------------------------------------------------ mouse
cv.addEventListener("contextmenu", (e) => e.preventDefault());
cv.addEventListener("mousedown", (e) => {
  closeLyric(true);
  const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  if (y >= bodyBottom()) { drag = { mode: "scroll", x0: x, s0: scrollX }; return; }
  if (y < RULER) {            // régua: posiciona o cursor
    setPlay(Math.max(0, snapT(xq(x) * TPQ) / TPQ));
    drag = { mode: "ruler" }; return;
  }
  const tr = track();
  if (!tr || x < GUT) return;
  const m = mode(tr), hit = hitNote(x, y);
  if (e.button === 2) {       // botão direito: apaga
    if (hit) { pushUndo(); tr.notas.splice(tr.notas.indexOf(hit.n), 1); sel.delete(hit.n); draw(); updateList(); }
    return;
  }
  if (hit) {
    if (e.shiftKey) { sel.has(hit.n) ? sel.delete(hit.n) : sel.add(hit.n); draw(); return; }
    if (!sel.has(hit.n)) { sel.clear(); sel.add(hit.n); }
    pushUndo();
    drag = { mode: hit.edge ? "resize" : "move", x0: x, y0: y, n: hit.n, moved: false,
             orig: [...sel].map((n) => ({ n, t: n.t, d: n.d, p: n.p, corda: n.corda, casa: n.casa })) };
    if (m === "tab" && hit.n.casa != null) lastFret = hit.n.casa;
    preview(tr, hit.n);
    draw(); return;
  }
  if (e.shiftKey) { drag = { mode: "box", x0: x, y0: y, x1: x, y1: y }; return; }
  // nota nova
  const row = rowAt(y, tr);
  if (row < 0 || row >= nRows(tr)) { sel.clear(); draw(); return; }
  pushUndo();
  const t = floorT(xq(x) * TPQ);
  let n;
  if (m === "piano") n = { t, d: fig, p: RANGE[tr.tipo][1] - row };
  else if (m === "tab") { const corda = row + 1; n = { t, d: fig, corda, casa: lastFret, p: stringPitch(tr, corda) + lastFret }; }
  else n = { t, d: Math.min(fig, 12), p: DRUMS[row][0] };
  tr.notas.push(n);
  sel.clear(); sel.add(n);
  fretBuf = { v: "", t: 0 };
  preview(tr, n);
  extendBars();
  drag = m === "bateria" ? { mode: "move", x0: x, y0: y, n, moved: false, orig: [{ n, t: n.t, d: n.d, p: n.p }] }
                         : { mode: "resize", x0: x, y0: y, n, moved: false, fresh: true,
                             orig: [{ n, t: n.t, d: n.d, p: n.p, corda: n.corda, casa: n.casa }] };
  updateList(); draw();
});
window.addEventListener("mousemove", (e) => {
  const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  const tr = track();
  if (!drag) {
    if (tr && x > GUT && y > RULER && y < bodyBottom() && e.target === cv) {
      const hit = hitNote(x, y);
      cv.style.cursor = hit && hit.edge ? "ew-resize" : hit ? "move" : "crosshair";
      const row = rowAt(y, tr);
      if (!hover || hover.row !== row) { hover = { row }; if (mode(tr) === "piano") draw(); }
      status(x, y);
    }
    return;
  }
  if (drag.mode === "scroll") {
    const total = Math.max(totalTicks() / TPQ, xq(W())) * zoom + 200, vis = W() - GUT;
    scrollX = clamp(drag.s0 + (x - drag.x0) * total / vis, 0, total);
    draw(); return;
  }
  if (drag.mode === "ruler") { setPlay(Math.max(0, snapT(xq(x) * TPQ) / TPQ)); return; }
  if (drag.mode === "box") { drag.x1 = x; drag.y1 = y; boxSelect(); draw(); return; }
  const m = mode(tr), rh = rowH(tr);
  if (drag.mode === "move") {
    const dt = Math.round((x - drag.x0) / zoom * TPQ / fig) * fig;
    const dr = Math.round((y - drag.y0) / rh);
    const minT = Math.min(...drag.orig.map((o) => o.t));
    const dtc = Math.max(dt, -minT);
    for (const o of drag.orig) {
      o.n.t = o.t + dtc;
      if (m === "piano") o.n.p = clamp(o.p - dr, RANGE[tr.tipo][0], RANGE[tr.tipo][1]);
      else if (m === "tab") {
        const nc = clamp(o.corda + dr, 1, tuning(tr).length);
        const casa = o.p - stringPitch(tr, nc);
        if (casa >= 0 && casa <= 24) { o.n.corda = nc; o.n.casa = casa; o.n.p = o.p; }
        else { o.n.corda = o.corda; o.n.casa = o.casa; o.n.p = o.p; }
      } else {
        const i0 = DRUMS.findIndex((d) => d[0] === o.p);
        o.n.p = DRUMS[clamp((i0 < 0 ? 5 : i0) + dr, 0, DRUMS.length - 1)][0];
      }
    }
    if (dt || dr) {
      if (!drag.moved || drag.lastP !== drag.n.p) preview(tr, drag.n);
      drag.moved = true; drag.lastP = drag.n.p;
    }
  } else if (drag.mode === "resize") {
    const end = Math.round(xq(x) * TPQ / fig) * fig;
    for (const o of drag.orig) o.n.d = Math.max(fig, end - o.n.t + (o === drag.orig[0] ? 0 : 0));
    if (drag.orig.length > 1) {          // várias: muda todas pela mesma diferença
      const delta = drag.n.d - drag.orig.find((o) => o.n === drag.n).d;
      for (const o of drag.orig) if (o.n !== drag.n) o.n.d = Math.max(fig, o.d + delta);
    }
    drag.moved = true;
  }
  draw();
});
window.addEventListener("mouseup", () => {
  if (!drag) return;
  if ((drag.mode === "move" || drag.mode === "resize") && !drag.moved && !drag.fresh) {
    if (undoStack.length) undoStack.pop();        // só um clique: nada mudou
  }
  if (drag.mode === "move" || drag.mode === "resize") { extendBars(); updateList(); }
  drag = null; draw();
});
cv.addEventListener("dblclick", (e) => {
  const r = cv.getBoundingClientRect(), hit = hitNote(e.clientX - r.left, e.clientY - r.top);
  if (hit && track().tipo === "voz") openLyric(hit.n);
});
cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  const tr = track();
  if (e.ctrlKey) {
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, q = xq(x);
    zoom = clamp(zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15), 12, 400);
    scrollX = Math.max(0, q * zoom - (x - GUT));
  } else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY) || !tr || mode(tr) !== "piano") {
    scrollX = Math.max(0, scrollX + (e.deltaX || e.deltaY));
  } else {
    const maxY = nRows(tr) * rowH(tr) - (bodyBottom() - RULER);
    scrollY[tr.tipo] = clamp(scrollY[tr.tipo] + e.deltaY, 0, Math.max(0, maxY));
  }
  draw();
}, { passive: false });

function boxSelect() {
  const tr = track(), x0 = Math.min(drag.x0, drag.x1), x1 = Math.max(drag.x0, drag.x1);
  const y0 = Math.min(drag.y0, drag.y1), y1 = Math.max(drag.y0, drag.y1);
  sel.clear();
  for (const n of tr.notas) {
    const r = noteRect(n, tr);
    if (r.x < x1 && r.x + r.w > x0 && r.y < y1 && r.y + r.h > y0) sel.add(n);
  }
}
function setPlay(q) {
  playQ = q;
  if (playing) { stop(); play(); }
  draw(); status();
}
function extendBars() {
  const end = Math.max(0, ...P.trilhas.flatMap((t) => t.notas.map((n) => n.t + n.d)));
  const need = Math.ceil(end / ML());
  if (need > P.compassos) { P.compassos = need; $("f-compassos").value = need; }
}

// ------------------------------------------------------------------ teclado
document.addEventListener("keydown", (e) => {
  // só os campos de digitar ficam com as teclas; caixinhas, controles de volume e botões não
  // (senão o Espaço desligava a faixa clicada por último em vez de tocar)
  const el = document.activeElement;
  const inField = el.tagName === "TEXTAREA" || el.tagName === "SELECT"
    || (el.tagName === "INPUT" && !["checkbox", "range", "button", "radio"].includes(el.type));
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && e.key.toLowerCase() === "s") { e.preventDefault(); save(false); return; }
  if (!$("modal").classList.contains("oculto")) {
    if (e.key === "Escape") closeModal(false);
    return;
  }
  if (inField) return;
  const tr = track(), m = mode(tr);
  const k = e.key;
  if (k === " ") { e.preventDefault(); playing ? stop() : play(); return; }
  if (ctrl && k.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
  if (ctrl && k.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
  if (!tr) return;
  if (ctrl && k.toLowerCase() === "a") { e.preventDefault(); sel = new Set(tr.notas); draw(); return; }
  if (ctrl && k.toLowerCase() === "c") { copy(); return; }
  if (ctrl && k.toLowerCase() === "x") { copy(); delSel(); return; }
  if (ctrl && k.toLowerCase() === "v") { paste(); return; }
  if (ctrl && k.toLowerCase() === "d") { e.preventDefault(); duplicate(); return; }
  if (k === "Delete" || k === "Backspace") { e.preventDefault(); delSel(); return; }
  if (k === "Home") { setPlay(0); scrollX = 0; draw(); return; }
  if (k === "Escape") { sel.clear(); draw(); return; }
  if (k === "Enter" && tr.tipo === "voz") {
    const n = [...sel][0] || sorted(tr)[0];
    if (n) { e.preventDefault(); openLyric(n); }
    return;
  }
  if (m === "tab" && /^[0-9]$/.test(k) && sel.size) {
    const now = performance.now();
    let v = (now - fretBuf.t < 900 && fretBuf.v.length === 1) ? fretBuf.v + k : k;
    if (+v > 24) v = k;
    fretBuf = { v, t: now };
    pushUndo();
    for (const n of sel) { n.casa = +v; n.p = stringPitch(tr, n.corda) + n.casa; }
    lastFret = +v;
    preview(tr, [...sel][0]); draw(); return;
  }
  if (k === "ArrowUp" || k === "ArrowDown") {
    if (!sel.size) return;
    e.preventDefault();
    const up = k === "ArrowUp" ? 1 : -1;
    pushUndo();
    for (const n of sel) {
      if (m === "piano") n.p = clamp(n.p + up * (e.shiftKey ? 12 : 1), RANGE[tr.tipo][0], RANGE[tr.tipo][1]);
      else if (m === "tab") { n.casa = clamp((n.casa || 0) + up, 0, 24); n.p = stringPitch(tr, n.corda) + n.casa; lastFret = n.casa; }
      else { const i = DRUMS.findIndex((d) => d[0] === n.p); n.p = DRUMS[clamp(i - up, 0, DRUMS.length - 1)][0]; }
    }
    preview(tr, [...sel][0]); draw(); return;
  }
  if (k === "ArrowLeft" || k === "ArrowRight") {
    e.preventDefault();
    const dir = k === "ArrowRight" ? 1 : -1, step = e.shiftKey ? ML() : fig;
    if (!sel.size) { setPlay(Math.max(0, (snapT(playQ * TPQ) + dir * step) / TPQ)); followPlay(); return; }
    const minT = Math.min(...[...sel].map((n) => n.t));
    if (dir < 0 && minT - step < 0) return;
    pushUndo();
    for (const n of sel) n.t += dir * step;
    extendBars(); draw(); return;
  }
});

function delSel() {
  const tr = track();
  if (!sel.size) return;
  pushUndo();
  tr.notas = tr.notas.filter((n) => !sel.has(n));
  sel.clear(); updateList(); draw();
}
function copy() {
  if (!sel.size) return;
  const ns = [...sel], t0 = Math.min(...ns.map((n) => n.t));
  clip = { tipo: track().tipo, notas: ns.map((n) => ({ ...n, t: n.t - t0 })) };
  toast(`${ns.length} nota(s) copiada(s) — Ctrl+V cola no cursor`);
}
function paste() {
  const tr = track();
  if (!clip) return;
  const pitched = (k) => k !== "bateria";
  if (clip.tipo !== tr.tipo && (pitched(clip.tipo) !== pitched(tr.tipo))) { toast("Só dá para colar numa trilha do mesmo tipo.", true); return; }
  pushUndo();
  const t0 = snapT(playQ * TPQ);
  sel.clear();
  for (const c of clip.notas) {
    const n = { ...c, t: c.t + t0 };
    if (mode(tr) === "tab" && (n.corda == null || clip.tipo !== tr.tipo)) Object.assign(n, guessFret(tr, n.p));
    if (mode(tr) === "tab") n.p = stringPitch(tr, n.corda) + n.casa;
    if (tr.tipo !== "voz") delete n.letra;
    tr.notas.push(n); sel.add(n);
  }
  extendBars(); updateList(); draw();
}
function duplicate() {
  const tr = track();
  if (!sel.size) { toast("Selecione as notas (Shift+arrastar ou Ctrl+A) para repetir.", true); return; }
  const ns = [...sel], ml = ML();
  const start = Math.floor(Math.min(...ns.map((n) => n.t)) / ml) * ml;
  const end = Math.max(...ns.map((n) => n.t + n.d));
  const off = Math.max(1, Math.ceil((end - start) / ml)) * ml;
  pushUndo();
  sel.clear();
  for (const n of ns) { const c = { ...n, t: n.t + off }; tr.notas.push(c); sel.add(c); }
  extendBars(); updateList(); draw();
  toast(`Repetido ${off / ml} compasso(s) adiante`);
}

// ------------------------------------------------------------------ sílabas (voz)
const syl = $("silaba");
let sylNote = null;
function openLyric(n) {
  sylNote = n;
  sel.clear(); sel.add(n);
  const r = noteRect(n), cr = cv.getBoundingClientRect(), tr = $("tela").getBoundingClientRect();
  if (r.x < GUT || r.x > W() - 100) { scrollX = Math.max(0, scrollX + r.x - GUT - 120); draw(); return setTimeout(() => openLyric(n), 30); }
  if (r.y < RULER || r.y > bodyBottom() - 30) {
    const tv = track().tipo;
    scrollY[tv] = Math.max(0, scrollY[tv] + r.y - (RULER + bodyBottom()) / 2); draw();
    return setTimeout(() => openLyric(n), 30);
  }
  syl.style.left = (cr.left - tr.left + r.x) + "px";
  syl.style.top = (cr.top - tr.top + r.y + r.h + 1) + "px";
  syl.style.display = "block";
  syl.value = n.letra || "";
  syl.focus(); syl.select();
  draw();
}
function closeLyric(commit) {
  if (!sylNote) return;
  if (commit) {
    const v = syl.value.trim();
    if ((sylNote.letra || "") !== v) { pushUndo(); if (v) sylNote.letra = v; else delete sylNote.letra; }
  }
  sylNote = null; syl.style.display = "none"; syl.blur(); draw();
}
function nextLyric(dir) {
  const n = sylNote, list = sorted(track()), i = list.indexOf(n);
  closeLyric(true);
  const nx = list[i + dir];
  if (nx) openLyric(nx);
}
syl.addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Escape") { closeLyric(false); return; }
  if (e.key === "Enter" || e.key === "Tab" || e.key === " ") { e.preventDefault(); nextLyric(e.shiftKey ? -1 : 1); return; }
  if (e.key === "-") { e.preventDefault(); syl.value = syl.value.replace(/-+$/, "") + "-"; nextLyric(1); return; }
  if (e.key === "Backspace" && syl.value === "") { e.preventDefault(); nextLyric(-1); }
});
syl.addEventListener("blur", () => setTimeout(() => { if (sylNote && document.activeElement !== syl) closeLyric(true); }, 0));

// ------------------------------------------------------------------ som
let AC = null, master = null, noise = null;
function ac() {
  if (!AC) {
    AC = new (window.AudioContext || window.webkitAudioContext)();
    master = AC.createGain(); master.gain.value = 0.9; master.connect(AC.destination);
    noise = AC.createBuffer(1, AC.sampleRate, AC.sampleRate);
    const d = noise.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  if (AC.state === "suspended") AC.resume();
  return AC;
}
const hz = (m) => 440 * Math.pow(2, (m - 69) / 12);
function env(gain, when, a, peak, decayTo, end) {
  gain.gain.setValueAtTime(0.0001, when);
  gain.gain.exponentialRampToValueAtTime(peak, when + a);
  gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, decayTo), Math.max(when + a + 0.01, end));
  gain.gain.exponentialRampToValueAtTime(0.0001, end + 0.08);
}
function synth(kind, p, when, end, out = master) {
  const c = AC, dur = Math.max(0.06, end - when);
  if (kind === "bateria") return drum(p, when, out);
  const gn = c.createGain(); gn.connect(out);
  const f = hz(p);
  if (kind === "voz") {
    const o = c.createOscillator(); o.type = "sine"; o.frequency.value = f;
    const o2 = c.createOscillator(); o2.type = "triangle"; o2.frequency.value = f;
    const g2 = c.createGain(); g2.gain.value = 0.25;
    const lfo = c.createOscillator(), lg = c.createGain(); lfo.frequency.value = 5.3; lg.gain.value = f * 0.004;
    lfo.connect(lg); lg.connect(o.frequency); lg.connect(o2.frequency);
    o.connect(gn); o2.connect(g2); g2.connect(gn);
    gn.gain.setValueAtTime(0.0001, when);
    gn.gain.exponentialRampToValueAtTime(0.16, when + 0.04);
    gn.gain.setValueAtTime(0.16, when + dur - 0.03);
    gn.gain.exponentialRampToValueAtTime(0.0001, when + dur + 0.06);
    for (const x of [o, o2, lfo]) { x.start(when); x.stop(when + dur + 0.1); }
    return;
  }
  const o = c.createOscillator(), lp = c.createBiquadFilter();
  lp.type = "lowpass";
  if (kind === "guitarra") { o.type = "sawtooth"; lp.frequency.value = 2600; env(gn, when, 0.005, 0.13, 0.02, when + Math.min(dur, 2.5)); }
  else if (kind === "baixo") { o.type = "sawtooth"; lp.frequency.value = 700; env(gn, when, 0.008, 0.3, 0.08, when + Math.min(dur, 2.5)); }
  else { o.type = "triangle"; lp.frequency.value = 4000; env(gn, when, 0.005, 0.18, 0.03, when + Math.min(dur, 3)); }
  o.frequency.value = f; o.connect(lp); lp.connect(gn);
  o.start(when); o.stop(when + Math.min(dur, 3) + 0.15);
  if (kind === "teclado") {
    const o2 = c.createOscillator(), g2 = c.createGain(); o2.type = "sine"; o2.frequency.value = f * 2;
    g2.gain.value = 0.35; o2.connect(g2); g2.connect(gn); o2.start(when); o2.stop(when + Math.min(dur, 3) + 0.15);
  }
}
function drum(p, when, out = master) {
  const c = AC;
  const tone = (f0, f1, len, vol) => {
    const o = c.createOscillator(), gn = c.createGain();
    o.frequency.setValueAtTime(f0, when); o.frequency.exponentialRampToValueAtTime(f1, when + len);
    gn.gain.setValueAtTime(vol, when); gn.gain.exponentialRampToValueAtTime(0.001, when + len);
    o.connect(gn); gn.connect(out); o.start(when); o.stop(when + len + 0.02);
  };
  const hiss = (type, freq, len, vol) => {
    const s = c.createBufferSource(), f = c.createBiquadFilter(), gn = c.createGain();
    s.buffer = noise; f.type = type; f.frequency.value = freq;
    gn.gain.setValueAtTime(vol, when); gn.gain.exponentialRampToValueAtTime(0.001, when + len);
    s.connect(f); f.connect(gn); gn.connect(out); s.start(when, Math.random() * 0.5); s.stop(when + len + 0.02);
  };
  if (p === 36) tone(140, 45, 0.32, 0.9);
  else if (p === 38) { hiss("bandpass", 1900, 0.16, 0.7); tone(220, 160, 0.08, 0.35); }
  else if (p === 42) hiss("highpass", 7500, 0.05, 0.35);
  else if (p === 49) hiss("highpass", 4500, 1.1, 0.35);
  else if (p === 51) { hiss("highpass", 6500, 0.4, 0.18); tone(3200, 3000, 0.3, 0.04); }
  else if (p === 48) tone(240, 150, 0.25, 0.6);
  else if (p === 45) tone(180, 110, 0.28, 0.6);
  else tone(120, 75, 0.35, 0.65);
}
function click(when, strong) {
  const c = AC, o = c.createOscillator(), gn = c.createGain();
  o.frequency.value = strong ? 1600 : 1000;
  gn.gain.setValueAtTime(strong ? 0.35 : 0.22, when); gn.gain.exponentialRampToValueAtTime(0.001, when + 0.05);
  o.connect(gn); gn.connect(master); o.start(when); o.stop(when + 0.06);
}
function preview(tr, n) {
  if (!n || playing) return;
  try { ac(); synth(tr.tipo, n.p, AC.currentTime + 0.01, AC.currentTime + 0.35); } catch (e) { /* sem som */ }
}
function clickStem() { return A.faixas.findIndex((f) => f.tipo === "metronomo"); }

function stemOn(i) { return i === clickStem() ? $("f-metro").checked : A.ouvir[i]; }
function startStem(i) {
  // começa a faixa i no ponto certo da reprodução em curso
  const p = playing, f = A.faixas[i];
  if (!p || !A.buf[i] || !stemOn(i) || p.started.has(i)) return;
  const s = AC.createBufferSource(), gn = AC.createGain();
  s.buffer = A.buf[i]; gn.gain.value = A.vol[i];
  s.connect(gn); gn.connect(master);
  const now = Math.max(AC.currentTime + 0.02, p.t0);
  const off = p.startA + (now - p.t0) - (f.atraso || 0);
  if (off >= s.buffer.duration) return;
  if (off >= 0) s.start(now, off); else s.start(now - off, 0);
  p.srcs.push(s); p.started.add(i);
  p.endA = Math.max(p.endA, (f.atraso || 0) + s.buffer.duration);
}
let playToken = 0;
async function play() {
  const c = ac();
  stop();
  const tok = ++playToken;
  if (c.state !== "running") { try { await c.resume(); } catch (e) { /* segue */ } }
  if (tok !== playToken) return;          // apertaram Parar enquanto o som acordava
  refreshMap();
  const startQ = playQ, startA = q2a(startQ), t0 = c.currentTime + 0.1;
  const metro = $("f-metro").checked, cs = clickStem();
  const endA = Math.max(q2a(totalTicks() / TPQ),
                        ...A.faixas.map((f, i) => (stemOn(i) ? (f.atraso || 0) + (f.duracao || 0) : 0)));
  const pending = A.faixas.filter((f, i) => stemOn(i) && !A.buf[i]).length;
  if (pending) toast(`Ainda carregando ${pending} faixa(s): elas entram assim que estiverem prontas.`);
  const evs = [];
  P.trilhas.forEach((tr) => {
    if (tr._mudo) return;
    for (const n of tr.notas) {
      const q0 = n.t / TPQ;
      if (q0 < startQ - 1e-6) continue;
      evs.push({ a: q2a(q0), b: q2a((n.t + n.d) / TPQ), kind: tr.tipo, p: n.p });
    }
  });
  if (metro && (cs < 0 || !A.buf[cs])) {
    const pq = pulseQ(), perBar = ML() / TPQ / pq;
    for (let k = Math.ceil(startQ / pq - 1e-6); k * pq <= totalTicks() / TPQ; k++) {
      evs.push({ a: q2a(k * pq), click: true, strong: Math.round(k % perBar) === 0 });
    }
  }
  evs.sort((x, y) => x.a - y.a);
  playing = { t0, startA, srcs: [], started: new Set(), evs, i: 0, endA,
              timer: setInterval(schedule, 25) };
  A.faixas.forEach((f, i) => startStem(i));
  schedule();
  $("b-tocar").textContent = "■ Parar";
  requestAnimationFrame(tick);
}
function schedule() {
  const p = playing;
  if (!p) return;
  const horizon = AC.currentTime + 0.3;
  while (p.i < p.evs.length) {
    const e = p.evs[p.i], when = p.t0 + (e.a - p.startA);
    if (when > horizon) break;
    if (when >= AC.currentTime - 0.03) {
      if (e.click) click(when, e.strong);
      else synth(e.kind, e.p, when, p.t0 + (e.b - p.startA));
    }
    p.i++;
  }
}
function tick() {
  if (!playing) return;
  const a = playing.startA + (AC.currentTime - playing.t0);
  if (a > playing.endA + 0.3) { stop(); return; }
  playQ = Math.max(0, a2q(a));
  followPlay();
  draw();
  requestAnimationFrame(tick);
}
function followPlay() {
  const x = qx(playQ);
  if (x > W() * 0.85 || x < GUT) scrollX = Math.max(0, playQ * zoom - (W() - GUT) * 0.15);
}
function stop() {
  playToken++;
  if (!playing) return;
  clearInterval(playing.timer);
  for (const s of playing.srcs) { try { s.stop(); } catch (e) { /* já parou */ } }
  playing = null;
  $("b-tocar").textContent = "▶ Tocar";
  draw();
}

// ------------------------------------------------------------------ faixas gravadas
async function loadStems() {
  ac();
  A.buf = A.faixas.map(() => null); A.env = A.faixas.map(() => null);
  let done = 0;
  const msg = () => { $("status").textContent = `Carregando as faixas… ${done}/${A.faixas.length}`; };
  msg();
  await Promise.all(A.faixas.map(async (f, i) => {
    try {
      const r = await fetch(`/faixa/${i}`);
      const buf = await AC.decodeAudioData(await r.arrayBuffer());
      A.buf[i] = buf; A.env[i] = envelope(buf);
      startStem(i);                       // já estava tocando? entra no ponto certo
    } catch (e) { console.warn("faixa", f.nome, e); }
    done++; msg(); draw();
  }));
  status();
  buildFaixas();
}
function envelope(buf) {
  const sr = buf.sampleRate, hop = Math.round(sr / 100), n = Math.floor(buf.length / hop);
  const out = new Float32Array(n), chs = [];
  for (let c = 0; c < buf.numberOfChannels; c++) chs.push(buf.getChannelData(c));
  let peak = 1e-6;
  for (let k = 0; k < n; k++) {
    let m = 0;
    for (const d of chs) for (let i = k * hop, e = i + hop; i < e; i += 4) { const v = Math.abs(d[i]); if (v > m) m = v; }
    out[k] = m; if (m > peak) peak = m;
  }
  for (let k = 0; k < n; k++) out[k] /= peak;
  return out;
}
function pickWave() {
  A.onda = {};
  for (const kind of Object.keys(KIND)) {
    const i = A.faixas.findIndex((f) => f.categoria === kind);
    A.onda[kind] = i >= 0 ? i : -1;
  }
}
// A sincronia salva no pacote só vale se cobrir a música; uma que cobre um pedacinho (ex.: um
// ajuste automático que falhou) jogaria o compasso 1 para fora da gravação.
function checkSavedSync() {
  const pts = A.pontos;
  if (!pts || !pts.length) return "";
  const dur = Math.max(0, ...A.faixas.map((f) => (f.atraso || 0) + (f.duracao || 0)));
  const ref = A.batidas.length >= 2 ? A.batidas[A.batidas.length - 1][0] - A.batidas[0][0] : dur;
  const span = pts[pts.length - 1][1] - pts[0][1];
  ANCH = pts;
  const start = lin(0, 0, 1);              // onde o compasso 1 cai na gravação
  if (span >= 0.6 * ref && start > -5 && start < dur) return "";
  A.pontos = null;
  A.syncDropped = true;
  const onde = A.batidas.length >= 2 ? (A.fonte === "metronomo" ? "a grade do metrônomo" : "a grade da bateria")
                                      : "o andamento ♩";
  return `A sincronia salva no pacote só cobria ${Math.round(span)} s dos ${Math.round(ref)} s da gravação `
       + `(o compasso 1 cairia em ${start.toFixed(0)} s). Passei a usar ${onde}: confira ouvindo `
       + `(◀ ▶ em “Compasso 1 começa no clique”) e salve para corrigir o pacote.`;
}
function gridFromClicks(setTempo) {
  const b = A.batidas;
  A.k0 = Math.max(0, b.findIndex((x) => x[1]));
  if (!setTempo || b.length < 3) return;
  const d = b.slice(1).map((x, i) => x[0] - b[i][0]).sort((x, y) => x - y);
  const med = d[d.length >> 1];
  const downs = b.map((x, i) => (x[1] ? i : -1)).filter((i) => i >= 0);
  const gaps = {};
  downs.slice(1).forEach((v, i) => { const k = v - downs[i]; gaps[k] = (gaps[k] || 0) + 1; });
  const per = +Object.entries(gaps).sort((x, y) => y[1] - x[1])[0]?.[0] || 4;
  P.compasso = [per >= 2 && per <= 7 ? per : 4, 4];
  P.bpm = Math.round(60 / med);
  refreshMap();
  const dur = Math.max(...A.faixas.map((f) => (f.atraso || 0) + (f.duracao || 0)), 0);
  P.compassos = Math.max(P.compassos, Math.ceil(a2q(dur) * TPQ / ML()));
}

// ------------------------------------------------------------------ painel lateral
function buildUI() {
  $("f-titulo").value = P.titulo || "";
  $("f-artista").value = P.artista || "";
  $("f-bpm").value = P.bpm;
  $("f-compasso").value = P.compasso.join("/");
  $("f-compassos").value = P.compassos;
  document.querySelectorAll("#figuras button").forEach((b) => b.classList.toggle("ativo", +b.dataset.fig === fig));
  updateList(); buildProps(); buildFaixas(); hints(); status();
}
function updateList() {
  const ul = $("trilhas");
  ul.innerHTML = "";
  P.trilhas.forEach((tr, i) => {
    const li = document.createElement("li");
    li.className = i === cur ? "sel" : "";
    li.innerHTML = `<span class="cor" style="background:${KIND[tr.tipo].cor}"></span>
      <span>${KIND[tr.tipo].icone}</span><span class="nome"></span>
      <span class="qtd">${tr.notas.length}</span>
      <button class="${tr._mudo ? "mudo" : ""}" title="Ouvir esta trilha ao tocar">${tr._mudo ? "🔇" : "🔊"}</button>`;
    li.querySelector(".nome").textContent = tr.nome || KIND[tr.tipo].nome;
    li.onclick = () => selectTrack(i);
    li.querySelector("button").onclick = (e) => { e.stopPropagation(); tr._mudo = !tr._mudo; updateList(); };
    ul.appendChild(li);
  });
}
function selectTrack(i) {
  closeLyric(true);
  cur = i; sel.clear(); setGut();
  const tr = track();
  if (tr && mode(tr) === "piano") centerPiano(tr);
  updateList(); buildProps(); hints(); draw();
}
function centerPiano(tr) {
  const ps = tr.notas.map((n) => n.p).sort((a, b) => a - b);
  const mid = ps.length ? ps[ps.length >> 1] : (tr.tipo === "voz" ? 64 : 60);
  const y = (RANGE[tr.tipo][1] - mid) * rowH(tr) - (bodyBottom() - RULER) / 2;
  scrollY[tr.tipo] = Math.max(0, y);
}
function buildProps() {
  const box = $("props"), tr = track();
  box.innerHTML = "";
  if (!tr) { box.style.display = "none"; return; }
  box.style.display = "";
  const nome = document.createElement("label");
  nome.innerHTML = "Nome <input>";
  const ni = nome.querySelector("input"); ni.value = tr.nome || "";
  ni.onchange = () => { pushUndo(); tr.nome = ni.value.trim() || KIND[tr.tipo].nome; updateList(); };
  box.appendChild(nome);
  if (tr.tipo === "guitarra" || tr.tipo === "baixo") {
    const l = document.createElement("label");
    l.innerHTML = "Afinação <select></select>";
    const s = l.querySelector("select"), cur_t = JSON.stringify(tuning(tr));
    let found = false;
    TUNINGS[tr.tipo].forEach(([nm, t], i) => {
      const o = new Option(nm, i);
      if (JSON.stringify(t) === cur_t) { o.selected = true; found = true; }
      s.add(o);
    });
    if (!found) { const o = new Option("Do arquivo: " + tuning(tr).map((p) => STRING_NAME[p % 12]).join(" "), "x"); o.selected = true; s.add(o); }
    s.onchange = () => {
      if (s.value === "x") return;
      pushUndo();
      tr.afinacao = TUNINGS[tr.tipo][+s.value][1].slice();
      const n = tr.afinacao.length;
      for (const nt of tr.notas) {
        if (nt.corda > n) Object.assign(nt, guessFret(tr, nt.p));
        nt.p = stringPitch(tr, nt.corda) + nt.casa;     // mantém as casas (a tablatura)
      }
      draw();
    };
    box.appendChild(l);
  }
  if (A.faixas.length) {
    const l = document.createElement("label");
    l.innerHTML = "Onda de fundo <select></select>";
    const s = l.querySelector("select");
    s.add(new Option("nenhuma", -1));
    A.faixas.forEach((f, i) => { if (f.tipo !== "metronomo") s.add(new Option(f.nome, i)); });
    s.value = A.onda[tr.tipo] ?? -1;
    s.onchange = () => { A.onda[tr.tipo] = +s.value; draw(); };
    box.appendChild(l);
  }
  const row = document.createElement("div"); row.className = "linha";
  const del = document.createElement("button"); del.textContent = "Apagar trilha";
  del.onclick = () => {
    if (tr.notas.length && !confirm(`Apagar a trilha “${tr.nome}” e as ${tr.notas.length} notas dela?`)) return;
    pushUndo(); P.trilhas.splice(cur, 1); cur = clamp(cur, 0, P.trilhas.length - 1); sel.clear(); buildUI(); draw();
  };
  const up = document.createElement("button"); up.textContent = "↑"; up.title = "Subir a trilha";
  up.onclick = () => { if (cur > 0) { pushUndo(); [P.trilhas[cur - 1], P.trilhas[cur]] = [P.trilhas[cur], P.trilhas[cur - 1]]; cur--; updateList(); } };
  row.append(del, up); box.appendChild(row);
}
function buildFaixas() {
  const box = $("faixas");
  if (!doc.pacote) return;
  box.innerHTML = "";
  const info = document.createElement("div"); info.className = "info";
  const name = doc.pacote.split(/[\\/]/).pop();
  let grade = "sem grade de tempos (use o andamento ♩)";
  if (A.pontos) grade = "usando a sincronia salva no pacote";
  else if (A.fonte === "metronomo") grade = `grade pelo <b>metrônomo</b> (${A.batidas.length} cliques)`;
  else if (A.fonte === "bateria") grade = "grade detectada na <b>bateria</b> (aproximada — confira ouvindo)";
  info.innerHTML = `<b></b><br>${grade}`;
  info.querySelector("b").textContent = name;
  box.appendChild(info);
  if (A.batidas.length >= 2) {
    const row = document.createElement("div"); row.className = "linha";
    row.innerHTML = `<span class="dica">Compasso 1 começa no clique</span>
      <button title="Um tempo antes">◀</button><b>${A.pontos ? "—" : A.k0 + 1}</b><button title="Um tempo depois">▶</button>`;
    const [b1, b2] = row.querySelectorAll("button");
    const shift = (d) => { A.pontos = null; A.k0 = clamp(A.k0 + d, 0, A.batidas.length - 2); refreshMap(); markDirty(); buildFaixas(); draw(); };
    b1.onclick = () => shift(-1); b2.onclick = () => shift(1);
    box.appendChild(row);
    if (A.pontos) {
      const re = document.createElement("button"); re.textContent = "Refazer a grade pelos cliques";
      re.onclick = () => { A.pontos = null; refreshMap(); markDirty(); buildFaixas(); draw(); };
      box.appendChild(re);
    }
  }
  const cs = clickStem();
  A.faixas.forEach((f, i) => {
    const d = document.createElement("div"); d.className = "faixa";
    const metro = i === cs;
    d.innerHTML = `<input type="checkbox" ${metro ? ($("f-metro").checked ? "checked" : "") : (A.ouvir[i] ? "checked" : "")}>
      <span></span><input type="range" min="0" max="1.5" step="0.05" value="${A.vol[i]}">`;
    d.querySelector("span").textContent = (A.buf[i] ? "" : "… ") + f.nome;
    if (metro) d.title = "É a mesma caixinha “Metrônomo” do alto da tela";
    const [ck, vol] = d.querySelectorAll("input");
    ck.onchange = () => { if (metro) $("f-metro").checked = ck.checked; else A.ouvir[i] = ck.checked; if (playing) { stop(); play(); } };
    vol.oninput = () => { A.vol[i] = +vol.value; };
    box.appendChild(d);
  });
  if (A.faixas.some((f) => f.tipo === "voz")) {
    const b = document.createElement("button"); b.textContent = "Transcrever a voz gravada (rascunho)";
    b.title = "Tira as notas da faixa de voz e põe na trilha de voz, para você corrigir";
    b.onclick = transcribe; box.appendChild(b);
  }
}
function hints() {
  const tr = track(), m = mode(tr);
  const k = (s) => `<kbd>${s}</kbd>`;
  const common = `${k("Espaço")} toca/para · clique na régua põe o cursor · ${k("Shift")}+arrastar seleciona · ${k("Ctrl+C")}/${k("Ctrl+V")} copia e cola no cursor · ${k("Ctrl+D")} repete · ${k("Del")} ou botão direito apaga · ${k("Ctrl+Z")} desfaz`;
  let t = "";
  if (m === "piano" && tr.tipo === "voz") t = `Clique põe uma nota (arraste para alongar) · arraste a nota para mover · borda direita muda a duração · ${k("↑")}${k("↓")} meio tom (${k("Shift")}: oitava) · <b>duplo clique</b> ou ${k("Enter")} escreve a sílaba: ${k("Espaço")} vai para a próxima, ${k("-")} liga com a próxima (“can-” “tar”).`;
  else if (m === "piano") t = `Clique põe uma nota (arraste para alongar) · acordes: notas uma em cima da outra · ${k("↑")}${k("↓")} meio tom · abaixo do Dó4 = mão esquerda.`;
  else if (m === "tab") t = `Clique na <b>corda</b> e digite o número da <b>casa</b> (0–24) · ${k("↑")}${k("↓")} muda a casa · arraste para mover (para outra corda, a nota continua a mesma) · borda direita muda a duração.`;
  else if (m === "bateria") t = `Clique na linha da peça para pôr a batida · clique e arraste para mudar de lugar ou de peça · a figura escolhida é o passo da grade.`;
  $("dicas").innerHTML = t ? `${t}<br>${common}` : "";
}
function status(x, y) {
  const st = $("status");
  if (!P) return;
  const parts = [];
  if (x !== undefined && track()) {
    const t = xq(x) * TPQ, ml = ML(), bar = Math.floor(t / ml) + 1;
    const beat = Math.floor((t % ml) / (pulseQ() * TPQ)) + 1;
    parts.push(`compasso ${bar}, tempo ${beat}`);
    const tr = track(), row = rowAt(y, tr);
    if (mode(tr) === "piano" && row >= 0) parts.push(noteName(RANGE[tr.tipo][1] - row));
    if (mode(tr) === "tab" && row >= 0 && row < nRows(tr)) parts.push(`${row + 1}ª corda`);
  }
  const where = doc.pacote ? doc.pacote.split(/[\\/]/).pop() : doc.caminho ? doc.caminho.split(/[\\/]/).pop() : "não salvo ainda";
  parts.push((dirty ? "● " : "") + where);
  st.textContent = parts.join("  ·  ");
}

// ------------------------------------------------------------------ campos do topo
$("f-titulo").onchange = () => { pushUndo(); P.titulo = $("f-titulo").value; };
$("f-artista").onchange = () => { pushUndo(); P.artista = $("f-artista").value; };
$("f-bpm").onchange = () => { pushUndo(); P.bpm = clamp(+$("f-bpm").value || 90, 20, 300); $("f-bpm").value = P.bpm; refreshMap(); draw(); };
$("f-compasso").onchange = () => {
  pushUndo(); P.compasso = $("f-compasso").value.split("/").map(Number);
  if (A.batidas.length && !A.pontos) refreshMap();
  extendBars(); draw();
};
$("f-compassos").onchange = () => {
  pushUndo(); P.compassos = clamp(Math.round(+$("f-compassos").value || 1), 1, 999); extendBars();
  $("f-compassos").value = P.compassos; draw();
};
$("f-metro").onchange = () => { buildFaixas(); if (playing) { stop(); play(); } };
document.querySelectorAll("#figuras button").forEach((b) => b.onclick = () => {
  fig = +b.dataset.fig; buildUI(); draw();
});
document.querySelectorAll("[data-add]").forEach((b) => b.onclick = () => {
  const kind = b.dataset.add;
  pushUndo();
  const n = P.trilhas.filter((t) => t.tipo === kind).length;
  const tr = { tipo: kind, nome: KIND[kind].nome + (n ? " " + (n + 1) : ""), notas: [] };
  if (TUNINGS[kind]) tr.afinacao = TUNINGS[kind][0][1].slice();
  P.trilhas.push(tr);
  if (A.onda[kind] === undefined) A.onda[kind] = A.faixas.findIndex((f) => f.categoria === kind);
  selectTrack(P.trilhas.length - 1);
});
$("b-zoom-").onclick = () => { zoom = clamp(zoom / 1.25, 12, 400); draw(); };
$("b-zoom+").onclick = () => { zoom = clamp(zoom * 1.25, 12, 400); draw(); };
$("b-desfazer").onclick = undo;
$("b-refazer").onclick = redo;
$("b-duplicar").onclick = duplicate;
$("b-tocar").onclick = () => (playing ? stop() : play());

// ------------------------------------------------------------------ arquivos
async function api(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-OpenJam": "1" },
                                body: JSON.stringify(body || {}) });
  return r.json();
}
// chama a API; se o computador não tiver janela de arquivos, pede o caminho digitado
async function withPath(path, body, key, pergunta) {
  let r = await api(path, body);
  if (r.erro === "sem-janela") {
    const p = await ask(pergunta, `<p>Não consegui abrir a janela de arquivos (instale o <b>zenity</b> ou o
      <b>python3-tk</b>). Digite o caminho completo:</p><input type="text" id="m-caminho" placeholder="/home/…">`,
      () => $("m-caminho").value.trim());
    if (!p) return { cancelado: true };
    r = await api(path, { ...body, [key]: p });
  }
  if (r.erro) toast(r.erro, true);
  return r;
}
function savePoints() { refreshMap(); return doc.pacote && ANCH ? ANCH.map(([q, a]) => [q, a]) : null; }
function saveBody(extra) {
  return { projeto: clean(P), caminho: doc.caminho, pacote: doc.pacote, partitura: doc.partitura,
           pontos: savePoints(), ...extra };
}
async function save(como) {
  closeLyric(true);
  const body = saveBody({ como });
  const r = await withPath("/api/salvar", body, "novo_caminho", "Salvar como…");
  if (r.cancelado || r.erro) return false;
  if (!como || !doc.pacote) {
    if (r.caminho) doc.caminho = r.caminho;
    if (r.partitura) doc.partitura = r.partitura;
    dirty = false;
  }
  toast(r.mensagem || "Salvo");
  status();
  return true;
}
async function open(pasta) {
  if (dirty && !confirm("Há mudanças não salvas. Abrir outro arquivo mesmo assim?")) return;
  const r = await withPath("/api/abrir", { pasta }, "caminho", pasta ? "Pasta de faixas" : "Abrir");
  if (r.cancelado || r.erro) return;
  load(r);
}
function load(info) {
  stop(); closeLyric(false);
  P = info.projeto;
  P.trilhas = P.trilhas || [];
  P.compasso = P.compasso || [4, 4];
  for (const tr of P.trilhas) {
    tr.notas = tr.notas || [];
    if (TUNINGS[tr.tipo] && !tr.afinacao) tr.afinacao = TUNINGS[tr.tipo][0][1].slice();
    if (mode(tr) === "tab") for (const n of tr.notas) if (n.corda == null || n.casa == null) Object.assign(n, guessFret(tr, n.p));
  }
  doc = { caminho: info.caminho || null, pacote: info.pacote || null, partitura: info.partitura || null };
  A = freshAudio();
  if (info.tipo === "pacote") {
    A.faixas = info.faixas;
    A.ouvir = A.faixas.map((f) => f.tipo !== "metronomo");
    A.vol = A.faixas.map(() => 1);
    A.batidas = info.batidas || [];
    A.fonte = info.fonte_batidas || "";
    A.pontos = info.pontos || null;
    const novo = !info.partitura && !info.partitura_outra;
    gridFromClicks(novo);
    info.aviso = info.aviso || checkSavedSync();
    pickWave();
    $("f-metro").checked = false;      // a gravação já tem o ritmo; o clique liga aqui
  } else {
    $("f-metro").checked = true;
    const box = $("faixas");
    box.innerHTML = `<p class="dica">Abra o zip (ou a pasta) que o <b>Moises</b> exporta para escrever por cima da gravação:
      a partitura fica no tempo da música e é salva dentro do pacote.</p>`;
  }
  refreshMap();
  cur = 0; sel.clear(); undoStack = []; redoStack = []; dirty = false;
  if (A.syncDropped) dirty = true;      // a grade mudou: salvar corrige o pacote
  scrollX = 0; playQ = 0;
  extendBars();
  if (track() && mode(track()) === "piano") centerPiano(track());
  for (const k of ["voz", "teclado"]) if (!P.trilhas.some((t) => t.tipo === k && t.notas.length)) scrollY[k] = scrollY[k] || 0;
  buildUI(); draw();
  if (info.aviso) toast(info.aviso);
  else if (info.partitura_outra) toast(`A partitura ${info.partitura_outra} do pacote foi aberta para edição; ao salvar, vira ${"partitura.musicxml"}.`);
  if (A.faixas.length) loadStems();
}
$("b-novo").onclick = () => {
  if (dirty && !confirm("Há mudanças não salvas. Começar outra música mesmo assim?")) return;
  load({ tipo: "novo", projeto: { titulo: "Nova música", artista: "", bpm: 90, compasso: [4, 4], compassos: 8,
                                  trilhas: [{ tipo: "voz", nome: "Voz", notas: [] }] } });
};
$("b-abrir").onclick = () => open(false);
$("b-pasta").onclick = () => open(true);
$("b-salvar").onclick = () => save(false);
$("b-como").onclick = () => save(true);
$("b-testar").onclick = async () => {
  closeLyric(true);
  if (!track()) return;
  const r = await api("/api/testar", saveBody({ trilha: cur }));
  if (r.erro) { toast(r.erro, true); return; }
  if (doc.pacote || doc.caminho) dirty = false;
  toast(r.mensagem); status();
};
window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

// ----- letra
function vozTrack() {
  let i = track() && track().tipo === "voz" ? cur : P.trilhas.findIndex((t) => t.tipo === "voz");
  if (i < 0) { P.trilhas.unshift({ tipo: "voz", nome: "Voz", notas: [] }); i = 0; }
  return i;
}
$("b-letra").onclick = async () => {
  const r = await withPath("/api/letra", { pacote: doc.pacote }, "caminho", "Letra sincronizada (.lrc)");
  if (r.cancelado || r.erro || !r.linhas) return;
  pushUndo();
  const i = vozTrack(), tr = P.trilhas[i];
  const words = [];
  for (const ln of r.linhas) ln.palavras.forEach((w, k) => words.push({ q: a2q(w.t), texto: w.texto, fimLinha: k === ln.palavras.length - 1, fim: a2q(ln.fim) }));
  if (!words.length) { toast("A letra não tem linhas com tempo.", true); return; }
  let usadas = 0, criadas = 0, soltas = 0;
  if (tr.notas.length) {
    // a trilha já tem notas: cada palavra vai para a nota que começa mais perto dela
    // (andando sempre para a frente); notas sem palavra no meio ficam como melisma
    const list = sorted(tr);
    for (const n of list) delete n.letra;
    let j = 0;
    for (const w of words) {
      const wt = w.q * TPQ;
      while (j < list.length && list[j].t < wt - 0.75 * TPQ) j++;
      let best = -1, bd = 1e9;
      for (let k = j; k < list.length && list[k].t <= wt + 1.5 * TPQ; k++) {
        const d = Math.abs(list[k].t - wt);
        if (d < bd) { bd = d; best = k; }
      }
      if (best >= 0) { list[best].letra = w.texto; j = best + 1; usadas++; }
      else soltas++;
    }
  } else {
    for (const w of words) { tr.notas.push(wordNote(w, words)); criadas++; }
  }
  extendBars();
  selectTrack(i);
  const aj = r.ajuste && r.ajuste.aplicado ? ` · encaixada na faixa de voz (${r.ajuste.texto})` : "";
  toast(`Letra “${r.arquivo}”: ${words.length} palavras${aj}` + (usadas ? ` · ${usadas} nas notas da voz` : "")
        + (criadas ? ` · uma nota por palavra, em Mi4: arraste cada uma para a altura certa` : "")
        + (soltas ? ` · ${soltas} sem nota por perto (a letra está adiantada/atrasada? confira)` : ""), soltas > words.length / 3);
};
function wordNote(w, words) {
  const t = Math.max(0, Math.round(w.q * TPQ / 6) * 6);
  const i = words.indexOf(w), nx = words[i + 1];
  let end = w.fimLinha || !nx ? Math.min(w.fim * TPQ, t + 24) : nx.q * TPQ;
  end = Math.round(end / 6) * 6;
  return { t, d: clamp(end - t, 6, 48), p: 64, letra: w.texto };
}
$("b-colar").onclick = async () => {
  const i = vozTrack(); selectTrack(i);
  const tr = track(), list = sorted(tr);
  if (!list.length) { toast("Primeiro escreva as notas da voz; depois a letra é espalhada por elas.", true); return; }
  let txt = "";
  for (const n of list) if (n.letra) txt += n.letra + (n.letra.endsWith("-") ? "" : " ");
  const start = sel.size ? list.indexOf([...sel].sort((a, b) => a.t - b.t)[0]) : 0;
  const v = await ask("Escrever / colar letra", `<p>Uma sílaba por nota, a partir da nota ${start + 1}${sel.size ? " (a selecionada)" : ""}.
     Separe as sílabas com hífen: <b>can-tar a mú-si-ca</b>.</p><textarea id="m-letra"></textarea>`,
     () => $("m-letra").value, () => { $("m-letra").value = txt.trim(); });
  if (v == null) return;
  const syls = [];
  for (const word of v.split(/\s+/).filter(Boolean)) {
    const parts = word.split("-").filter((s) => s !== "");
    parts.forEach((s, k) => syls.push(k < parts.length - 1 ? s + "-" : s));
  }
  pushUndo();
  for (let k = start; k < list.length; k++) delete list[k].letra;
  syls.forEach((s, k) => { if (list[start + k]) list[start + k].letra = s; });
  const sobra = syls.length - (list.length - start);
  draw();
  toast(sobra > 0 ? `Sobraram ${sobra} sílaba(s): faltam notas.` : `${syls.length} sílabas colocadas.`, sobra > 0);
};
async function transcribe() {
  toast("Tirando as notas da faixa de voz… (na primeira vez demora um pouco)");
  const r = await api("/api/transcrever", { pacote: doc.pacote });
  if (r.erro) { toast(r.erro, true); return; }
  const v = (r.vozes || [])[0];
  if (!v || !v.notas.length) { toast("Não achei notas na faixa de voz.", true); return; }
  const i = vozTrack(), tr = P.trilhas[i];
  if (tr.notas.length && !confirm(`Trocar as ${tr.notas.length} notas da trilha “${tr.nome}” pelas da gravação?`)) return;
  pushUndo();
  const out = [];
  for (const [s, e, m] of v.notas) {
    const t = Math.round(a2q(s) * TPQ / 6) * 6, end = Math.round(a2q(e) * TPQ / 6) * 6;
    if (t < 0 || end - t < 6) continue;
    const prev = out[out.length - 1];
    if (prev && prev.t + prev.d > t) { prev.d = t - prev.t; if (prev.d < 6) out.pop(); }
    out.push({ t, d: end - t, p: Math.round(m) });
  }
  tr.notas = out;
  extendBars(); selectTrack(i);
  toast(`${out.length} notas tiradas de “${v.nome}”. É um rascunho: confira ouvindo e corrija.`);
}

// ------------------------------------------------------------------ janelinhas
let modalDone = null;
function ask(title, html, getValue, init) {
  $("m-titulo").textContent = title;
  $("m-corpo").innerHTML = html;
  $("modal").classList.remove("oculto");
  if (init) init();
  const f = $("m-corpo").querySelector("input, textarea");
  if (f) setTimeout(() => f.focus(), 30);
  return new Promise((res) => { modalDone = (ok) => res(ok ? getValue() : null); });
}
function closeModal(ok) {
  $("modal").classList.add("oculto");
  if (modalDone) { const f = modalDone; modalDone = null; f(ok); }
}
$("m-ok").onclick = () => closeModal(true);
$("m-cancelar").onclick = () => closeModal(false);
let toastTimer = null;
function toast(msg, erro) {
  const a = $("aviso");
  a.textContent = msg; a.className = erro ? "erro" : "";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => a.classList.add("oculto"), Math.max(erro ? 7000 : 4500, msg.length * 60));
}

// ------------------------------------------------------------------ início
document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.matches("input[type=checkbox], input[type=range], select")) t.blur();
});
document.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) b.blur(); });
window.addEventListener("resize", resize);
(async () => {
  const r = await api("/api/inicial", {});
  if (r.erro) toast(r.erro, true);
  load(r.projeto ? r : { tipo: "novo", projeto: r.projeto });
  resize();
})();
// para os testes automáticos
window.__editor = { get P() { return P; }, get sel() { return sel; }, get doc() { return doc; },
                    get A() { return A; }, q2a, a2q, save, load, play, stop, startStem, get playing() { return playing; },
                    selectTrack, get cur() { return cur; } };
