// Global Info graphs (Delphi: TForm1.ShowGraph, ShowGraphMass, ShowGraphBio, ShowGraphPre).
// The server sends raw series (one point per 50 iterations, up to `capacity` points);
// drawing happens here. Order and colours follow Delphi's Stat.GrN 1..11; the last graph
// ("Energy and adults") is a web addition.

const rgb = (r, g, b) => `rgb(${r}, ${g}, ${b})`;

// BIOCOLOR_R/G/B from Globals.pas, indexed by food type.
const BIOCOLOR = [
  [20, 200, 20], [180, 200, 20], [20, 160, 250], [220, 20, 20], [150, 20, 20], [160, 30, 250], [220, 90, 20],
];
const bio = (k) => rgb(...BIOCOLOR[k]);

const pct = (v) => `${(v * 100).toFixed(2)} %`;
const num = (v) => (Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-US') : v.toFixed(2));

export const GRAPHS = [
  { id: 'cells', title: 'Number of cells', color: rgb(0, 255, 0), fmt: num },
  { id: 'evolution', title: 'Evolution speed', color: rgb(255, 0, 0), fmt: num },
  { id: 'age', title: 'Average Age', color: rgb(70, 110, 255), fmt: num },
  { id: 'predators', title: 'Predators', color: rgb(240, 50, 50), fmt: pct },
  { id: 'viruses', title: 'Viruses', color: rgb(0, 250, 180), fmt: pct },
  { id: 'cruelty', title: 'World cruelty', color: rgb(200, 80, 80), fmt: num },
  { id: 'sensors', title: 'Sensor usage index', color: rgb(200, 200, 240), fmt: num },
  { id: 'movement', title: 'Cells perform movement', color: rgb(230, 230, 0), fmt: pct },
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
    // ShowGraphBio order: food 0, 1, 2, 5, 3, 4, 6.
    // Delphi bug #17 (fixed): the legend there swapped BIOD->CO (food 2) and BIOD->O (food 5).
    layers: [
      { col: 0, label: 'CO→O', color: bio(0) },
      { col: 1, label: 'O→CO', color: bio(1) },
      { col: 2, label: 'BIOD→CO', color: bio(2) },
      { col: 5, label: 'BIOD→O', color: bio(5) },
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
    // Web addition: two lines, each on its own scale; ranges are shown in the legend.
    id: 'energy-adults', title: 'Energy and adults',
    lines: [
      { id: 'energy', label: 'Average energy', color: rgb(255, 150, 40), fmt: num },
      { id: 'adults', label: 'Adult cells', color: rgb(90, 200, 255), fmt: pct },
    ],
  },
];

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

function drawLine(ctx, w, h, values, capacity, color, fill = true) {
  const n = values.length;
  let min = Infinity;
  let max = -Infinity;
  for (const v of values) {
    if (v < min) min = v;
    if (v > max) max = v;
  }
  const range = max - min;
  const step = w / capacity;
  const y = (v) => (range > 0 ? (1 - (v - min) / range) * (h - 4) + 2 : h / 2);

  if (fill) {
    ctx.beginPath();
    ctx.moveTo(0, h);
    for (let i = 0; i < n; i++) ctx.lineTo((i + 0.5) * step, y(values[i]));
    ctx.lineTo(n * step, h);
    ctx.closePath();
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, color.replace('rgb', 'rgba').replace(')', ', 0.55)'));
    grad.addColorStop(1, color.replace('rgb', 'rgba').replace(')', ', 0.05)'));
    ctx.fillStyle = grad;
    ctx.fill();
  }

  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const px = (i + 0.5) * step;
    if (i === 0) ctx.moveTo(px, y(values[i]));
    else ctx.lineTo(px, y(values[i]));
  }
  ctx.strokeStyle = color;
  ctx.lineWidth = Math.max(1.5, h / 90);
  ctx.stroke();
  return { min, max };
}

function drawStacked(ctx, w, h, rows, capacity, graph) {
  const step = w / capacity;
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    let total = 1;
    if (graph.normalize) {
      total = graph.layers.reduce((s, l) => s + row[l.col], 0) || 0.0001;
    }
    let top = 0;
    for (const layer of graph.layers) {
      const part = (row[layer.col] / total) * h;
      ctx.fillStyle = layer.color;
      ctx.fillRect(i * step, top, Math.ceil(step), part + 0.5);
      top += part;
    }
  }
}

// Draws graph `index` from stats.graphs. Returns { caption, ranges }: the value range for
// the header (single-line graphs) and one range text per legend item (multi-line graphs).
export function drawGraph(canvas, stats, index) {
  const graph = GRAPHS[index];
  const { w, h } = fitCanvas(canvas);
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, w, h);

  // faint horizontal guides
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
  ctx.lineWidth = 1;
  for (let k = 1; k < 4; k++) {
    ctx.beginPath();
    ctx.moveTo(0, Math.round((h * k) / 4) + 0.5);
    ctx.lineTo(w, Math.round((h * k) / 4) + 0.5);
    ctx.stroke();
  }

  const empty = { caption: '', ranges: null };
  if (!stats) return empty;
  const capacity = stats.capacity;
  if (graph.stacked) {
    const rows = stats.graphs[graph.stacked];
    if (!rows.length) return empty;
    drawStacked(ctx, w, h, rows, capacity, graph);
    return empty;
  }
  if (graph.lines) {
    const ranges = graph.lines.map((line, k) => {
      const values = stats.graphs[line.id];
      if (!values?.length) return '';
      const { min, max } = drawLine(ctx, w, h, values, capacity, line.color, k === 0);
      return `${line.fmt(min)} – ${line.fmt(max)}`;
    });
    return { caption: '', ranges };
  }
  const values = stats.graphs[graph.id];
  if (!values.length) return empty;
  const { min, max } = drawLine(ctx, w, h, values, capacity, graph.color);
  return { caption: `${graph.fmt(min)} – ${graph.fmt(max)}`, ranges: null };
}

export function legendItems(index) {
  return GRAPHS[index].layers || GRAPHS[index].lines || [];
}
