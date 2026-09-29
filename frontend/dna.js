// DNA statistics page (not in Delphi): how the living cells use every gene, for balance
// analysis. A snapshot from /api/dna-stats (backend dnastats.py), taken when the page
// loads, a filter changes or Refresh is pressed; it does not follow the world live.

const $ = (id) => document.getElementById(id);

// the theme the main page chose (app.js keeps it in localStorage)
try {
  const theme = new URLSearchParams(location.search).get('theme') ?? localStorage.getItem('theme');
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
} catch { /* storage unavailable */ }

const LEAD_LABELS = 5; // values shown at the bar tips: the largest shares only

const int = (v) => Math.round(v).toLocaleString('en-US');
const pct = (v) => `${(v * 100).toFixed(v >= 0.1 ? 1 : 2)} %`;
const dec = (v) => (v === undefined ? '—' : v.toFixed(1));

let data = null;
const tableOpen = new Set(); // ids of the charts shown as tables

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

async function load() {
  $('charts').classList.add('loading');
  $('tiles').classList.add('loading');
  $('refresh').disabled = true;
  const q = new URLSearchParams({ food: $('f-food').value, stage: $('f-stage').value });
  try {
    const r = await fetch(`/api/dna-stats?${q}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `HTTP ${r.status}`);
    data = await r.json();
    fillFoods(data.foods);
    render();
  } catch (e) {
    $('snapshot').replaceChildren(el('span', 'error', `Could not load the statistics: ${e.message}`));
  } finally {
    $('charts').classList.remove('loading');
    $('tiles').classList.remove('loading');
    $('refresh').disabled = false;
  }
}

function fillFoods(foods) {
  const sel = $('f-food');
  if (sel.options.length > 1) return;
  for (const f of foods) sel.append(new Option(f.label, String(f.v)));
}

function render() {
  const s = data.summary;
  $('snapshot').textContent = `Snapshot at iteration ${int(s.its)} · ${int(s.cells)} living cells`;
  const tiles = [
    ['Cells selected', int(s.selected)],
    ['Families (Group ID)', int(s.families)],
    ['Mean energy', dec(s.energy)],
    ['Mean mass', dec(s.mass)],
    ['Mean age', dec(s.age)],
    ['Adults', pct(s.adult)],
  ];
  $('tiles').replaceChildren(...tiles.map(([label, value]) => {
    const t = el('div', 'tile');
    t.append(el('div', 'tile-label', label), el('div', 'tile-value', value));
    return t;
  }));
  $('charts').replaceChildren(...data.charts.map(chartCard));
}

function rowsOf(chart) {
  let rows = chart.values;
  if (!$('f-empty').checked) rows = rows.filter((r) => r.n > 0);
  if ($('f-sort').value === 'share' && !chart.sorted) rows = [...rows].sort((a, b) => b.n - a.n || a.v - b.v);
  return rows;
}

function chartCard(chart) {
  const card = el('section', 'chart');
  const head = el('div', 'chart-head');
  const titles = el('div');
  const genes = chart.genes.length > 1 ? `Genes ${chart.genes[0]}–${chart.genes.at(-1)}` : `Gene ${chart.genes[0]}`;
  titles.append(el('h2', null, chart.title), el('div', 'chart-note', chart.note || genes));
  const toggle = el('button', 'btn btn-sm', tableOpen.has(chart.id) ? 'Chart' : 'Table');
  toggle.title = 'Switch between the bars and a table of all values';
  toggle.addEventListener('click', () => {
    if (tableOpen.has(chart.id)) tableOpen.delete(chart.id);
    else tableOpen.add(chart.id);
    card.replaceWith(chartCard(chart));
  });
  head.append(titles, toggle);
  const rows = rowsOf(chart);
  card.append(head, tableOpen.has(chart.id) ? table(rows) : bars(rows));
  if (!rows.length) card.append(el('div', 'chart-note', 'No cells.'));
  return card;
}

function bars(rows) {
  const box = el('div', 'bars');
  const max = Math.max(...rows.map((r) => r.share), 1e-9);
  const lead = new Set([...rows].sort((a, b) => b.n - a.n).slice(0, LEAD_LABELS).filter((r) => r.n).map((r) => r.v));
  for (const r of rows) {
    const row = el('div', 'bar-row');
    row.tabIndex = 0;
    const label = el('div', `bar-label${r.n ? '' : ' empty'}`);
    label.append(el('b', null, String(r.v)), document.createTextNode(r.label || '—'));
    const track = el('div', 'bar-track');
    if (r.n) {
      const bar = el('div', 'bar');
      bar.style.width = `${(100 * r.share) / max}%`;
      track.append(bar);
    }
    const value = el('div', `bar-value${lead.has(r.v) ? ' lead' : ''}`, lead.has(r.v) ? pct(r.share) : '');
    row.append(label, track, value);
    row.addEventListener('pointermove', (e) => showTip(r, e.clientX, e.clientY));
    row.addEventListener('pointerleave', hideTip);
    row.addEventListener('focus', () => {
      const b = row.getBoundingClientRect();
      showTip(r, b.left + b.width / 2, b.bottom);
    });
    row.addEventListener('blur', hideTip);
    box.append(row);
  }
  return box;
}

function table(rows) {
  const wrap = el('div', 'table-wrap');
  const t = el('table', 'data');
  const head = el('tr');
  for (const [name, cls] of [['Value'], ['Description', 'text'], ['Cells'], ['Share'], ['Energy'], ['Mass'], ['Age'], ['Adults']]) {
    head.append(el('th', cls, name));
  }
  t.append(head);
  for (const r of rows) {
    const tr = el('tr');
    const cells = [String(r.v), r.label || '—', int(r.n), pct(r.share), dec(r.energy), dec(r.mass), dec(r.age),
      r.adult === undefined ? '—' : pct(r.adult)];
    cells.forEach((c, i) => tr.append(el('td', i === 1 ? 'text' : null, c)));
    t.append(tr);
  }
  wrap.append(t);
  return wrap;
}

function showTip(r, x, y) {
  const tip = $('tip');
  const grid = el('div', 'tip-grid');
  const metrics = r.n
    ? [['Mean energy', dec(r.energy)], ['Mean mass', dec(r.mass)], ['Mean age', dec(r.age)], ['Adults', pct(r.adult)]]
    : [];
  for (const [k, v] of metrics) grid.append(el('span', null, k), el('span', null, v));
  const top = el('div');
  top.append(el('span', 'tip-value', pct(r.share)), el('span', 'tip-sub', ` · ${int(r.n)} cells`));
  tip.replaceChildren(top, el('div', 'tip-label', `${r.v}: ${r.label || '—'}`), grid);
  tip.hidden = false;
  const w = tip.offsetWidth;
  const h = tip.offsetHeight;
  tip.style.left = `${Math.min(x + 14, window.innerWidth - w - 8)}px`;
  tip.style.top = `${y + 14 + h > window.innerHeight ? y - h - 10 : y + 14}px`;
}

function hideTip() {
  $('tip').hidden = true;
}

for (const id of ['f-food', 'f-stage']) $(id).addEventListener('change', load);
for (const id of ['f-sort', 'f-empty']) $(id).addEventListener('change', () => data && render());
$('refresh').addEventListener('click', load);

fetch('/api/info').then((r) => r.json()).then((info) => {
  if (info.version) $('app-version').textContent = `v${info.version}`;
}).catch(() => {});

load();
