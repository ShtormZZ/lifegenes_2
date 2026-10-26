// Global Info graphs (Delphi: TForm1.ShowGraph, ShowGraphMass, ShowGraphBio, ShowGraphPre).
// The server sends raw series: three histories (`stats.periods`, the first in the stats
// block, the others from /api/stats/history/{k}), a point per `every` iterations, up to
// `capacity` points; drawing happens here. The last point is at the right edge, and the
// axis under the plot gives the iteration numbers. All line graphs are drawn the same way,
// each in its own colour (user decision, 2026-10-04); Delphi's colours for its graphs.

const rgb = (r, g, b) => `rgb(${r}, ${g}, ${b})`;

// BIOCOLOR_R/G/B from Globals.pas, indexed by food type; the omnivores 7..12 (2026-10-17).
const BIOCOLOR = [
  [20, 200, 20], [180, 200, 20], [20, 160, 250], [220, 20, 20], [150, 20, 20], [160, 30, 250], [220, 90, 20],
  [20, 200, 80], [120, 200, 20], [20, 83, 250], [233, 30, 250], [20, 237, 250], [87, 30, 250],
];
const bio = (k) => rgb(...BIOCOLOR[k]);

const pct = (v) => `${(v * 100).toFixed(2)} %`;
const num = (v) => (Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-US') : v.toFixed(2));

// Ids of the line graphs are the server's series (stats.LINE_GRAPHS).
export const GRAPHS = [
  { id: 'cells', title: 'Number of cells', color: rgb(0, 255, 0), fmt: num },
  { id: 'evolution', title: 'Evolution speed', color: rgb(255, 0, 0), fmt: num },
  { id: 'evo_max', title: 'Max evo. tree height', color: rgb(255, 140, 90), fmt: num },
  {
    // the living cells and those that died in the iteration, on one scale (2026-10-05)
    id: 'age', title: 'Average Age', fmt: num,
    lines: [
      { id: 'age', label: 'Living', color: rgb(70, 110, 255) },
      { id: 'death_age', label: 'At death', color: rgb(230, 160, 70) },
    ],
  },
  { id: 'predators', title: 'Predators', color: rgb(240, 50, 50), fmt: pct },
  { id: 'viruses', title: 'Viruses', color: rgb(0, 250, 180), fmt: pct },
  { id: 'cruelty', title: 'World cruelty', color: rgb(200, 80, 80), fmt: num },
  { id: 'rescued', title: 'Rescued attacks', color: rgb(150, 170, 200), fmt: num },
  { id: 'sensors', title: 'Sensor usage index', color: rgb(200, 200, 240), fmt: num },
  {
    // the moves made and the moves that failed, in % of the cells (2026-10-16)
    id: 'movement', title: 'Movement', fmt: pct,
    lines: [
      { id: 'movement', label: 'Moved', color: rgb(230, 230, 0) },
      { id: 'move_blocked', label: 'Blocked', color: rgb(230, 120, 60) },
    ],
  },
  {
    // the moves made: the price before the discounts (by the movers' Mass) and what they
    // paid (2026-10-17)
    id: 'move-price', title: 'Move price', fmt: num,
    lines: [
      { id: 'move_price', label: 'Price', color: rgb(230, 230, 0) },
      { id: 'move_paid', label: 'Paid', color: rgb(120, 200, 255) },
    ],
  },
  {
    // the cells that sent a message in the iteration, and those that received one (2026-10-17)
    id: 'messages', title: 'Messages', fmt: pct,
    lines: [
      { id: 'msg_sent', label: 'Sent', color: rgb(255, 255, 255) },
      { id: 'msg_rcvd', label: 'Received', color: rgb(170, 140, 255) },
    ],
  },
  { id: 'energy', title: 'Average Energy', color: rgb(255, 150, 40), fmt: num },
  { id: 'energy_mass', title: 'Average Energy per 1 Mass', color: rgb(255, 200, 120), fmt: num },
  { id: 'mass_avg', title: 'Average Mass', color: rgb(200, 140, 255), fmt: num },
  { id: 'health', title: 'Average Health', color: rgb(255, 110, 160), fmt: num },
  { id: 'adults', title: 'Adult cells', color: rgb(90, 200, 255), fmt: pct },
  {
    // births per death in the iteration; no point if nobody died (user decision, 2026-10-05)
    id: 'born_died', title: 'Born / died ratio', fmt: (v) => v.toFixed(3),
    base: 1, baseLabel: 'born = died', up: rgb(40, 200, 90), down: rgb(230, 60, 60),
  },
  {
    id: 'mass', title: 'Mass', stacked: 'mass',
    // top to bottom, as ShowGraphMass stacks them
    layers: [
      { col: 0, label: 'CO', color: rgb(0, 255, 0) },
      { col: 1, label: 'O', color: rgb(0, 0, 255) },
      { col: 2, label: 'BIOD', color: rgb(255, 0, 0) },
      { col: 3, label: 'Biomass', color: rgb(255, 255, 0) },
    ],
  },
  {
    id: 'food', title: 'Food type', stacked: 'food',
    // ShowGraphBio order: food 0, 1, 2, 5, 3, 4, 6; the omnivores (7..12) together after
    // the plants (column 7, 2026-10-17).
    // Delphi bug #17 (fixed): the legend there swapped BIOD->CO (food 2) and BIOD->O (food 5).
    layers: [
      { col: 0, label: 'CO→O', color: bio(0) },
      { col: 1, label: 'O→CO', color: bio(1) },
      { col: 2, label: 'BIOD→CO', color: bio(2) },
      { col: 5, label: 'BIOD→O', color: bio(5) },
      { col: 7, label: 'Omnivores', color: rgb(205, 185, 140) },
      { col: 3, label: 'Predator', color: bio(3) },
      { col: 4, label: 'Parasite', color: bio(4) },
      { col: 6, label: 'Small predator', color: bio(6) },
    ],
  },
  {
    id: 'predator-types', title: 'Predator types', stacked: 'food', normalize: true,
    // ShowGraphPre: shares among the three predator food types
    layers: [
      { col: 3, label: 'Predator', color: rgb(230, 30, 30) },
      { col: 4, label: 'Parasite', color: rgb(140, 20, 40) },
      { col: 6, label: 'Small predator', color: rgb(220, 130, 10) },
    ],
  },
  {
    // the omnivore types 7..12: main / extra food (user decision, 2026-10-17)
    id: 'omni-types', title: 'Omnivore types', stacked: 'omni', normalize: true,
    layers: [
      { col: 0, label: 'CO→O / BIOD→O', color: bio(7) },
      { col: 1, label: 'O→CO / BIOD→CO', color: bio(8) },
      { col: 2, label: 'BIOD→CO / BIOD→O', color: bio(9) },
      { col: 3, label: 'BIOD→O / BIOD→CO', color: bio(10) },
      { col: 4, label: 'BIOD→CO / O→CO', color: bio(11) },
      { col: 5, label: 'BIOD→O / CO→O', color: bio(12) },
    ],
  },
  {
    // the omnivores on their main food and on their extra food (Memory set), 2026-10-17
    id: 'omni-food', title: 'Omnivore food', stacked: 'omnifood', normalize: true,
    layers: [
      { col: 0, label: 'Main', color: rgb(90, 190, 120) },
      { col: 1, label: 'Extra', color: rgb(230, 150, 60) },
    ],
  },
  {
    // the shares of the metabolism values (gene 3), from dark grey (x0.5) to yellow (x2.5)
    // (user decision, 2026-10-05)
    id: 'metab', title: 'Metabolism', stacked: 'metab',
    layers: [
      { col: 0, label: '×0.5', color: rgb(70, 70, 70) },
      { col: 1, label: '×0.75', color: rgb(107, 100, 56) },
      { col: 2, label: '×1', color: rgb(144, 130, 42) },
      { col: 3, label: '×1.5', color: rgb(181, 160, 28) },
      { col: 4, label: '×2', color: rgb(218, 190, 14) },
      { col: 5, label: '×2.5', color: rgb(255, 220, 0) },
    ],
  },
];

// Iterations, short: 18450 -> "18.4k", 1250000 -> "1.25M".
export function itsShort(v) {
  if (v >= 1e6) return `${+(v / 1e6).toFixed(2)}M`;
  if (v >= 1e3) return `${+(v / 1e3).toFixed(1)}k`;
  return String(v);
}

// The span of a history, for the period label: "18.4k it".
export const periodLabel = (p) => `${itsShort(p.every * p.capacity)} it`;

const AXIS_PX = 14; // CSS px under the plot for the iteration numbers

function fitCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const w = Math.max(1, Math.round(canvas.clientWidth * dpr));
  const h = Math.max(1, Math.round(canvas.clientHeight * dpr));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return { w, h, dpr };
}

// A cleared canvas with faint horizontal guides. With `axis` the plot leaves a strip at
// the bottom for the iteration numbers: `h` is the plot's height, `fullH` the canvas'.
function clearGraph(canvas, axis = false) {
  const { w, h: fullH, dpr } = fitCanvas(canvas);
  const h = axis ? Math.max(1, fullH - Math.round(AXIS_PX * dpr)) : fullH;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, w, fullH);
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
  ctx.lineWidth = 1;
  for (let k = 1; k < 4; k++) {
    ctx.beginPath();
    ctx.moveTo(0, Math.round((h * k) / 4) + 0.5);
    ctx.lineTo(w, Math.round((h * k) / 4) + 0.5);
    ctx.stroke();
  }
  if (axis) {
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.14)';
    ctx.beginPath();
    ctx.moveTo(0, h + 0.5);
    ctx.lineTo(w, h + 0.5);
    ctx.stroke();
  }
  return { ctx, w, h, fullH, dpr };
}

const alpha = (color, a) => color.replace('rgb', 'rgba').replace(')', `, ${a})`);

// The minimum and maximum of several series (nulls left out); null if there is no value.
function valueRange(...series) {
  let min = Infinity;
  let max = -Infinity;
  for (const values of series) {
    for (const v of values) {
      if (v == null) continue;
      if (v < min) min = v;
      if (v > max) max = v;
    }
  }
  return min > max ? null : { min, max };
}

// A line over `values` (null: no value, the line breaks there), point i at x
// (offset + i + 0.5) * w / capacity, on the scale of `range` (default: its own minimum and
// maximum). The fill goes down to the bottom, or to the value `base` if given.
// Returns { min, max, y } (y: value -> canvas y), or null if there is no value.
function drawLine(ctx, w, h, values, capacity, color,
  { offset = 0, dpr = 1, fill = true, range = null, base = null } = {}) {
  const r0 = range || valueRange(values);
  if (!r0 || !valueRange(values)) return null;
  const { min, max } = r0;
  const span = max - min;
  const step = w / capacity;
  const x = (i) => (offset + i + 0.5) * step;
  const y = (v) => (span > 0 ? (1 - (v - min) / span) * (h - 4 * dpr) + 2 * dpr : h / 2);
  const floor = base == null ? h : y(base);

  // runs of points with a value
  const runs = [];
  let run = null;
  values.forEach((v, i) => {
    if (v == null) run = null;
    else if (run) run.push(i);
    else runs.push((run = [i]));
  });
  let fillStyle = alpha(color, 0.3);
  if (base == null) {
    fillStyle = ctx.createLinearGradient(0, 0, 0, h);
    fillStyle.addColorStop(0, alpha(color, 0.45));
    fillStyle.addColorStop(1, alpha(color, 0.04));
  }
  for (const r of runs) {
    const first = r[0];
    const last = r[r.length - 1];
    if (fill) {
      ctx.beginPath();
      ctx.moveTo(x(first), floor);
      for (const i of r) ctx.lineTo(x(i), y(values[i]));
      ctx.lineTo(x(last), floor);
      ctx.closePath();
      ctx.fillStyle = fillStyle;
      ctx.fill();
    }
    ctx.beginPath();
    ctx.moveTo(x(first), y(values[first]));
    for (const i of r) ctx.lineTo(x(i), y(values[i]));
    ctx.strokeStyle = color;
    ctx.lineWidth = 2 * dpr;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.stroke();
    if (r.length === 1) { // a lone point: a dot, inside the plot
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(Math.min(x(first), w - 3 * dpr), y(values[first]), 3 * dpr, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  return { min, max, y };
}

// A ratio around `graph.base` (born / died: 1, as many born as died): the scale always
// shows the base line, dashed; the line and the area between them are graph.up above it
// and graph.down below (user decision, 2026-10-05).
function drawBalance(ctx, w, h, values, capacity, graph, offset, dpr) {
  const r = valueRange(values);
  if (!r) return null;
  const range = { min: Math.min(r.min, graph.base), max: Math.max(r.max, graph.base) };
  const span = range.max - range.min;
  const yb = span > 0 ? (1 - (graph.base - range.min) / span) * (h - 4 * dpr) + 2 * dpr : h / 2;
  let line = null;
  for (const [color, above] of [[graph.up, true], [graph.down, false]]) {
    ctx.save();
    ctx.beginPath();
    if (above) ctx.rect(0, 0, w, yb);
    else ctx.rect(0, yb, w, h - yb);
    ctx.clip();
    line = drawLine(ctx, w, h, values, capacity, color, { offset, dpr, range, base: graph.base });
    ctx.restore();
  }
  const yLine = Math.round(yb) + 0.5;
  ctx.save();
  ctx.setLineDash([4 * dpr, 3 * dpr]);
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.55)';
  ctx.lineWidth = dpr;
  ctx.beginPath();
  ctx.moveTo(0, yLine);
  ctx.lineTo(w, yLine);
  ctx.stroke();
  ctx.restore();
  // its label above the line, or below it when the line is at the top
  const high = yb < 14 * dpr;
  ctx.font = `${10 * dpr}px system-ui, sans-serif`;
  ctx.fillStyle = '#8b93a1';
  ctx.textAlign = 'left';
  ctx.textBaseline = high ? 'top' : 'bottom';
  ctx.fillText(graph.baseLabel, 4 * dpr, yb + (high ? 3 : -3) * dpr);
  return line;
}

function drawStacked(ctx, w, h, rows, capacity, graph, offset) {
  const step = w / capacity;
  rows.forEach((row, i) => {
    let total = 1;
    if (graph.normalize) {
      total = graph.layers.reduce((s, l) => s + row[l.col], 0) || 0.0001;
    }
    let top = 0;
    for (const layer of graph.layers) {
      const part = (row[layer.col] / total) * h;
      ctx.fillStyle = layer.color;
      ctx.fillRect((offset + i) * step, top, Math.ceil(step), part + 0.5);
      top += part;
    }
  });
}

// The iteration of the last point at the right edge, and up to 4 round iteration numbers
// left of it.
function drawAxis(ctx, w, h, fullH, dpr, hist) {
  const step = w / hist.capacity;
  const span = hist.every * hist.capacity;
  let tick = 0;
  for (let p = 10 ** Math.floor(Math.log10(span / 4)); !tick; p *= 10) {
    tick = [1, 2, 2.5, 5].map((k) => k * p).find((t) => span / t <= 4) || 0;
  }
  const xOf = (v) => w - step / 2 - ((hist.its - v) / hist.every) * step;
  ctx.font = `${10 * dpr}px system-ui, sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'center';
  ctx.lineWidth = 1;
  const yText = h + (fullH - h) / 2 + dpr;
  ctx.fillStyle = '#c9ced6';
  ctx.textAlign = 'right';
  const lastLabel = itsShort(hist.its);
  ctx.fillText(lastLabel, w - 2 * dpr, yText);
  const free = w - 2 * dpr - ctx.measureText(lastLabel).width - 8 * dpr; // right of it is taken
  ctx.textAlign = 'center';
  for (let v = Math.floor(hist.its / tick) * tick; v >= 0; v -= tick) {
    const px = xOf(v);
    if (px < 0) break;
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
    ctx.beginPath();
    ctx.moveTo(Math.round(px) + 0.5, 0);
    ctx.lineTo(Math.round(px) + 0.5, h + 3 * dpr);
    ctx.stroke();
    const label = itsShort(v);
    const half = ctx.measureText(label).width / 2 + 2 * dpr;
    const tx = Math.max(half, px);
    if (tx + half > free) continue;
    ctx.fillStyle = '#8b93a1';
    ctx.fillText(label, tx, yText);
  }
}

// The point under `hoverX` (0..1 of the width), or -1.
function pointAt(hist, n, hoverX) {
  if (hoverX == null || !n) return -1;
  const i = Math.floor(hoverX * hist.capacity) - (hist.capacity - n);
  return i >= 0 && i < n ? i : -1;
}

function drawCrosshair(ctx, px, h, dpr) {
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.45)';
  ctx.lineWidth = dpr;
  ctx.beginPath();
  ctx.moveTo(Math.round(px) + 0.5, 0);
  ctx.lineTo(Math.round(px) + 0.5, h);
  ctx.stroke();
}

// Draws graph `index` from history `hist` ({graphs, every, capacity, its}); `hoverX`
// (0..1 of the width, or null) picks the point the header and legend tell about.
// Returns { caption, ranges }: the header text (minimum – maximum of the history, or the
// hovered point) and, for stacked graphs, one text per legend item (the hovered point).
export function drawGraph(canvas, hist, index, hoverX = null) {
  const graph = GRAPHS[index];
  const { ctx, w, h, fullH, dpr } = clearGraph(canvas, true);
  const empty = { caption: '', ranges: null };
  if (!hist) return empty;
  const series = hist.graphs[graph.stacked || graph.lines?.[0].id || graph.id] || [];
  const n = series.length;
  if (!n) return { caption: 'no points yet', ranges: null };
  const offset = hist.capacity - n;
  const step = w / hist.capacity;
  drawAxis(ctx, w, h, fullH, dpr, hist);
  const i = pointAt(hist, n, hoverX);
  const at = (k) => `it ${(hist.its - (n - 1 - k) * hist.every).toLocaleString('en-US')}`;

  if (graph.stacked) {
    drawStacked(ctx, w, h, series, hist.capacity, graph, offset);
    if (i < 0) return empty;
    drawCrosshair(ctx, (offset + i + 0.5) * step, h, dpr);
    const row = series[i];
    const total = graph.normalize ? graph.layers.reduce((s, l) => s + row[l.col], 0) : 1;
    return { caption: at(i), ranges: graph.layers.map((l) => (total ? pct(row[l.col] / total) : '')) };
  }
  const px = (offset + i + 0.5) * step;
  const dot = (y, color) => {
    ctx.fillStyle = color;
    ctx.strokeStyle = '#0b0d10';
    ctx.lineWidth = 2 * dpr;
    ctx.beginPath();
    ctx.arc(px, y, 4 * dpr, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  };

  if (graph.lines) {
    // several lines on one scale; the legend tells the last values, or the hovered ones
    const all = graph.lines.map((l) => hist.graphs[l.id] || []);
    const range = valueRange(...all);
    if (!range) return { caption: 'no values yet', ranges: null };
    const drawn = graph.lines.map((l, k) => drawLine(ctx, w, h, all[k], hist.capacity, l.color,
      { offset, dpr, range, fill: k === 0 }));
    const k = i < 0 ? n - 1 : i;
    const ranges = all.map((values) => (values[k] == null ? '–' : graph.fmt(values[k])));
    if (i < 0) return { caption: `${graph.fmt(range.min)} – ${graph.fmt(range.max)}`, ranges };
    drawCrosshair(ctx, px, h, dpr);
    graph.lines.forEach((l, j) => {
      if (all[j][i] != null && drawn[j]) dot(drawn[j].y(all[j][i]), l.color);
    });
    return { caption: at(i), ranges };
  }

  const line = graph.base != null
    ? drawBalance(ctx, w, h, series, hist.capacity, graph, offset, dpr)
    : drawLine(ctx, w, h, series, hist.capacity, graph.color, { offset, dpr });
  if (!line) return { caption: 'no values yet', ranges: null };
  if (i < 0) return { caption: `${graph.fmt(line.min)} – ${graph.fmt(line.max)}`, ranges: null };
  drawCrosshair(ctx, px, h, dpr);
  const v = series[i];
  if (v == null) return { caption: `${at(i)}: none`, ranges: null };
  const color = graph.base == null ? graph.color : (v >= graph.base ? graph.up : graph.down);
  dot(line.y(v), color);
  return { caption: `${at(i)}: ${graph.fmt(v)}`, ranges: null };
}

export function legendItems(index) {
  return GRAPHS[index].layers || GRAPHS[index].lines || [];
}

// --- admin: where the time of an iteration goes (GET /api/perf, perf.py) ---------------

// The phases of an iteration, bottom to top; they add up to the engine loop's time.
export const PERF_PHASES = [
  { id: 'reset', label: 'Reset', color: rgb(130, 130, 150) },
  { id: 'life', label: 'Life', color: rgb(60, 200, 90) },
  { id: 'move', label: 'Move', color: rgb(230, 200, 40) },
  { id: 'environment', label: 'Diffusion', color: rgb(70, 140, 255) },
  { id: 'stats', label: 'Statistics', color: rgb(170, 110, 230) },
  { id: 'zoom', label: 'Zoom events', color: rgb(0, 200, 200) },
  { id: 'handover', label: 'To render', color: rgb(240, 130, 40) },
  { id: 'lock', label: 'Lock wait', color: rgb(230, 60, 60) },
  { id: 'other', label: 'Other', color: rgb(100, 100, 100) },
];

export const PERF_RENDER = [
  { label: 'ms per drawing', color: rgb(240, 130, 40) },
  { label: 'drawn iterations', color: rgb(130, 130, 150) },
];

const ms = (v) => `${v.toFixed(1)} ms`;

// Iteration time: ms per iteration of each phase, stacked on the scale of the largest
// total. Caption: the last total and iterations per second; legend: the last values.
export function drawPerf(canvas, perf) {
  const { ctx, w, h } = clearGraph(canvas);
  if (!perf?.ms?.length) return { caption: '', ranges: null };
  const cols = PERF_PHASES.map((p) => perf.phases.indexOf(p.id));
  const totals = perf.ms.map((row) => row.reduce((s, v) => s + v, 0));
  const top = Math.max(...totals) || 1;
  const step = w / perf.capacity;
  perf.ms.forEach((row, i) => {
    let y = h;
    PERF_PHASES.forEach((phase, k) => {
      const part = cols[k] < 0 ? 0 : (row[cols[k]] / top) * h;
      ctx.fillStyle = phase.color;
      ctx.fillRect(i * step, y - part, Math.ceil(step), part + 0.5);
      y -= part;
    });
  });
  const last = perf.ms[perf.ms.length - 1];
  const total = totals[totals.length - 1];
  return {
    caption: `${ms(total)} · ${(total > 0 ? 1000 / total : 0).toFixed(1)} it/s`,
    ranges: cols.map((c) => (c < 0 ? '' : ms(last[c]))),
  };
}

// The render thread draws all world views in parallel with the iterations: ms per
// drawing, and the share of the iterations it drew (the rest it skipped while busy).
export function drawPerfRender(canvas, perf) {
  const { ctx, w, h, dpr } = clearGraph(canvas);
  if (!perf?.render_ms?.length) return { caption: '', ranges: null };
  const { min, max } = drawLine(ctx, w, h, perf.render_ms, perf.capacity, PERF_RENDER[0].color, { dpr });
  const drawn = perf.drawn[perf.drawn.length - 1];
  return {
    caption: `${ms(min)} – ${ms(max)}`,
    ranges: [ms(perf.render_ms[perf.render_ms.length - 1]), pct(drawn)],
  };
}

// --- admin: this page's traffic and response time (netstats.js) -----------------------

// What the page receives, bottom to top (netstats.TRAFFIC_KINDS order).
export const NET_TRAFFIC = [
  { id: 'world', label: 'World picture', color: rgb(70, 140, 255) },
  { id: 'zoom', label: 'Zoom', color: rgb(60, 200, 90) },
  { id: 'stats', label: 'Global Info', color: rgb(170, 110, 230) },
  { id: 'other', label: 'Status etc.', color: rgb(130, 130, 150) },
  { id: 'http', label: 'HTTP', color: rgb(240, 130, 40) },
];

export const NET_LATENCY = [
  { label: 'ping', color: rgb(0, 200, 200) },
  { label: 'ping max', color: rgb(230, 60, 60) },
  { label: 'picture delay', color: rgb(230, 200, 40) },
];

const kbs = (v) => `${v < 10 ? v.toFixed(1) : Math.round(v)} KB/s`;
const mbytes = (b) => `${(b / 1048576).toFixed(b < 10485760 ? 1 : 0)} MB`;

// Traffic: KB/s of each kind, stacked on the scale of the largest total; the last point
// at the right edge. Caption: the last total and everything since the page started.
export function drawTraffic(canvas, net) {
  const { ctx, w, h } = clearGraph(canvas);
  const rows = net?.hist.traffic;
  if (!rows?.length) return { caption: 'no points yet', ranges: null };
  const totals = rows.map((row) => row.reduce((s, v) => s + v, 0));
  const top = Math.max(...totals) || 1;
  const step = w / net.hist.capacity;
  const offset = net.hist.capacity - rows.length;
  rows.forEach((row, i) => {
    let y = h;
    NET_TRAFFIC.forEach((kind, k) => {
      const part = (row[k] / top) * h;
      ctx.fillStyle = kind.color;
      ctx.fillRect((offset + i) * step, y - part, Math.ceil(step), part + 0.5);
      y -= part;
    });
  });
  const last = rows[rows.length - 1];
  return {
    caption: `${kbs(totals[totals.length - 1])} · ${mbytes(net.totalBytes())} in all`,
    ranges: last.map(kbs),
  };
}

// Response time: the median and the largest ping of each point, and the median delay of
// the pictures, on one scale from 0.
export function drawLatency(canvas, net) {
  const { ctx, w, h, dpr } = clearGraph(canvas);
  const rows = net?.hist.latency;
  if (!rows?.length) return { caption: 'no points yet', ranges: null };
  const series = NET_LATENCY.map((_, k) => rows.map((row) => row[k]));
  const range = valueRange(...series);
  if (!range) return { caption: 'no answers yet', ranges: null };
  range.min = 0;
  const offset = net.hist.capacity - rows.length;
  // the largest ping behind, unfilled; the median ping filled; the picture delay on top
  for (const k of [1, 0, 2]) {
    drawLine(ctx, w, h, series[k], net.hist.capacity, NET_LATENCY[k].color,
      { offset, dpr, range, fill: k === 0 });
  }
  const last = rows[rows.length - 1];
  return {
    caption: `0 – ${ms(range.max)}`,
    ranges: last.map((v) => (v == null ? '–' : ms(v))),
  };
}
