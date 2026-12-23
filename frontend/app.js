import { api } from './api.js';
import {
  GRAPHS, NET_LATENCY, NET_TRAFFIC, PERF_PHASES, PERF_RENDER, drawGraph, drawLatency, drawPerf,
  drawPerfRender, drawTraffic, legendItems, periodLabel,
} from './graphs.js';
import { CellsView, PART_RGB, alltimeRgb } from './cells2.js';
import { NET_CAPACITY, NET_POINT_MS, createNetStats } from './netstats.js';
import { Playout } from './playout.js';
import { connectLive } from './ws.js';

const DEFAULT_FRAME_INTERVAL_MS = 500;

const $ = (id) => document.getElementById(id);

function messageBox(title, text) {
  $('msgbox-title').textContent = title;
  $('msgbox-text').textContent = text;
  $('msgbox').showModal();
}

function storageGet(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function storageSet(key, value) {
  try { localStorage.setItem(key, value); } catch { /* storage unavailable */ }
}

// --- theme: system -> light -> dark; ?theme=light|dark|system overrides -----------

const THEMES = ['system', 'light', 'dark'];

function applyTheme(theme) {
  if (theme === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  const btn = $('theme-toggle');
  btn.title = `Theme: ${theme}`;
  btn.querySelector('use').setAttribute('href', `#i-theme-${theme}`);
  storageSet('theme', theme);
}

function initialTheme() {
  const fromUrl = new URLSearchParams(location.search).get('theme');
  if (THEMES.includes(fromUrl)) return fromUrl;
  const stored = storageGet('theme');
  return THEMES.includes(stored) ? stored : 'system';
}

let theme = initialTheme();
applyTheme(theme);
$('theme-toggle').addEventListener('click', () => {
  theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  applyTheme(theme);
});

// --- menu actions -----------------------------------------------------------------

let info = null; // world and picture sizes, About text
api.info().then((i) => {
  info ??= i;
  zoomView.setPalette(info.colors);
  cellView.setPalette(info.colors);
  if (info.version) $('app-version').textContent = `v${info.version}`;
}).catch(() => { /* the About menu retries */ });

const menuActions = {
  async about() {
    info ??= await api.info();
    messageBox('About', info.about);
  },
  // a page of its own, for balance analysis (not in Delphi)
  async dnaStats() {
    window.open('/dna.html', '_blank');
  },
  async species() {
    messageBox('Unique species', (await api.species()).text);
  },
  settings: () => openSettings(),
  async logout() {
    await api.logout();
    location.href = '/';
  },
};

function wireActions(root) {
  root.querySelectorAll('[data-action]').forEach((el) => {
    el.addEventListener('click', () => {
      el.blur(); // closes the dropdown (it opens on :focus-within)
      menuActions[el.dataset.action]?.().catch((e) => messageBox('Error', e.message));
    });
  });
}

wireActions(document);

// --- admin: /admin signs in and gets the controls that change the world -------------

// Toolbar buttons that send engine commands (Inspect is a toggle, wired below).
const CONTROLS = ['start', 'pause', 'step', 'restart', 'doomsday'];
const WANT_ADMIN = location.pathname.replace(/\/+$/, '') === '/admin';
let isAdmin = false;
let lastStatus = null;

// A command refused because the sign-in ended (expired, new password, server restart).
function commandFailed(e) {
  if (e.status === 401) askPassword(true);
  else messageBox('Error', e.message);
}

// The controls are built from templates only after the server confirmed the sign-in;
// the server checks it again on every command.
function buildAdmin() {
  if (isAdmin) return;
  isAdmin = true;
  const controls = $('tpl-admin-controls').content.cloneNode(true);
  controls.querySelectorAll('[data-control]').forEach((btn) => {
    const name = btn.dataset.control;
    btn.addEventListener('click', async () => {
      try {
        renderStatus(await api.control(name));
      } catch (e) {
        commandFailed(e);
      }
    });
  });
  $('controls').prepend(controls);

  const actions = $('tpl-admin-actions').content.cloneNode(true);
  wireActions(actions);
  actions.querySelector('#autorestart').addEventListener('change', async (e) => {
    try {
      renderStatus(await api.autorestart(e.target.checked));
    } catch (err) {
      commandFailed(err);
    }
  });
  $('actions').prepend(actions);
  document.body.classList.add('is-admin');
  refreshSelect.disabled = false;
  $('dna-stats-item').hidden = false;
  initPerf();
  if (lastStatus) renderStatus(lastStatus);
}

const loginDialog = $('login-dialog');

function askPassword(enabled) {
  $('login-error').textContent = '';
  $('login-text').textContent = enabled
    ? 'The controls of the world are for the admin. Enter the password, or just watch.'
    : 'Signing in is turned off on this server (LIFEGENES_ADMIN_PASSWORD is not set). You can watch the world.';
  $('login-password').disabled = !enabled;
  $('login-submit').disabled = !enabled;
  if (!loginDialog.open) loginDialog.showModal();
}

$('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const submit = $('login-submit');
  submit.disabled = true;
  try {
    await api.login($('login-password').value);
    loginDialog.close();
    $('login-password').value = '';
    buildAdmin();
  } catch (err) {
    $('login-error').textContent = err.status === 401 ? 'Wrong password.' : err.message;
    $('login-password').select();
  } finally {
    submit.disabled = false;
  }
});

async function initRole() {
  if (!WANT_ADMIN) return;
  try {
    const who = await api.me();
    if (who.admin) buildAdmin();
    else askPassword(who.admin_enabled);
  } catch {
    setTimeout(initRole, 2000); // the server is not up yet
  }
}

const INDICATORS = {
  season: (v) => v && `Season: ${v}`,
  flow: (v) => v && 'Substance flow',
  no_viruses: (v) => v && 'No viruses',
  gravity: (v) => v && 'Gravity',
  no_predators: (v) => v && 'No predators',
  no_messages: (v) => v && 'No messages',
  // Settings > Restart the world after: when this world ends
  restart_after: (v) => v && `Restart at ${v >= 1e6 ? `${v / 1e6}M` : `${v / 1e3}k`}`,
  errors: (v) => v && 'Warning! Errors!',
};

const fmt = new Intl.NumberFormat('en-US');

function renderAdmin(st) {
  const ready = st.ready;
  for (const name of CONTROLS) {
    const btn = document.querySelector(`[data-control="${name}"]`);
    btn.disabled = !ready
      || (name === 'start' && st.running)
      || (name === 'pause' && !st.running)
      || (name === 'step' && st.running);
  }
  document.querySelector('[data-control="start"]').classList.toggle('is-active', st.running);
  document.querySelector('[data-control="pause"]').classList.toggle('is-active', ready && !st.running);
  document.querySelector('[data-action="settings"]').disabled = !ready;
  const auto = $('autorestart');
  auto.disabled = false;
  auto.checked = st.autorestart;
  $('quality-box').hidden = false;
  const quality = $('picture-quality');
  if (st.quality && document.activeElement !== quality) quality.value = st.quality;
}

function renderStatus(st) {
  lastStatus = st;
  const ready = st.ready;
  if (isAdmin) renderAdmin(st);
  renderRefresh(st);

  renderView(st.view);
  renderInspect(ready, st.inspect);
  renderCell(st.cell);
  if (ready && !viewSelect.options.length) initViewModes().catch(() => {});

  $('m-its').textContent = ready ? fmt.format(st.its) : '—';
  $('m-cells').textContent = ready ? fmt.format(st.cells) : '—';
  $('m-speed').textContent = st.running ? st.speed.toFixed(1) : '—';

  // the message and the world state, in the footer
  const message = $('message');
  const text = st.error || st.message;
  message.textContent = text;
  message.title = text || '';
  message.hidden = !text;
  message.classList.toggle('error', Boolean(st.error));

  const chips = Object.entries(INDICATORS)
    .map(([key, label]) => [key, label(st.indicators?.[key])])
    .filter(([, t]) => t);
  $('indicators').replaceChildren(...chips.map(([key, t]) => {
    const span = document.createElement('span');
    span.className = key === 'errors' ? 'indicator warn' : 'indicator';
    span.textContent = t;
    return span;
  }));
}

function setConnection(ok) {
  $('conn-dot').className = `dot ${ok ? 'ok' : 'bad'}`;
  $('conn-text').textContent = ok ? 'Connected' : 'Server unavailable';
}

// A page keeps running the JavaScript it was loaded with; reload when the server's
// frontend files change (e.g. after an update), so the UI never lags behind the API.
let frontendVersion = null;

function checkFrontendVersion(version) {
  if (!version) return;
  frontendVersion ??= version;
  if (version !== frontendVersion) location.reload();
}

// The server pushes the shared status and this tab's own part ("me": view, Inspect,
// message, selected cell) separately; the page shows them merged.
let shared = null;
let me = null;

function renderLive() {
  if (shared) renderStatus({ ...shared, ...(me ?? {}) });
}

function onMessage(msg) {
  if (msg.type === 'status') {
    checkFrontendVersion(msg.frontend_version);
    shared = msg;
    renderLive();
  } else if (msg.type === 'me') {
    const changed = me && (me.cell?.x !== msg.cell?.x || me.cell?.y !== msg.cell?.y);
    const cellChanged = JSON.stringify(me?.cell) !== JSON.stringify(msg.cell);
    me = msg;
    renderLive();
    // the open zoom marks the selection with its packets (header.sel), in step with the
    // followed cell
    if (!msg.cell || !msg.view?.zoom.open) zoomView.setSelected(msg.cell);
    if (changed) redrawStill(); // the selection mark is drawn here, over the picture
    if (cellChanged) liveCellDialog();
  } else if (msg.type === 'stats') {
    const next = mergeStats(msg.stats);
    if (next) renderStats(next);
    else live.send({ type: 'stats_full' }); // the new points do not fit what we have
  } else if (msg.type === 'pong') {
    net?.onPong(msg);
  } else if (msg.type === 'error') {
    messageBox('Error', msg.message);
  }
}

// After a reconnect: if the server has forgotten this tab (it restarted), it takes back
// the view this tab had.
function helloState() {
  if (!me?.view) return null;
  return { view: me.view, inspect: me.inspect, cell: me.cell && { x: me.cell.x, y: me.cell.y } };
}

// The world picture and Global Info are hidden in full screen, and the server sends them
// only while they are shown (hub.py, `show`): ~200 KB/s otherwise (2026-10-07). The graphs
// fold into the Graphs list, folded unless opened in this browser before: then the stats
// come without graph points and no history is fetched (user decision, 2026-10-16).
let liveOpen = false;
const GRAPHS_KEY = 'graphsOpen';
const graphsBox = $('graphs-box');
graphsBox.open = storageGet(GRAPHS_KEY) === '1';
const graphsShown = () => graphsBox.open && !zoomFull;
const showState = () => ({ world: !zoomFull, stats: !zoomFull, graphs: graphsShown() });

function sendShow() {
  if (liveOpen) live.send({ type: 'show', ...showState() });
}

graphsBox.addEventListener('toggle', () => {
  storageSet(GRAPHS_KEY, graphsBox.open ? '1' : '0');
  sendShow(); // unfolded: the server sends the whole first history at once
  if (graphsBox.open) {
    graphCards.forEach(renderGraph);
    fetchHistory(graphPeriod);
  }
});

// --- Global Info: statistics pages and all graphs ---------------------------------

let stats = null;

// A graph card in `grid`: a head with the title, the period (`entry.periodEl`, empty
// unless set) and a range, the canvas and a legend of `items` ({label, color}) with a
// value each. `render(entry)` draws it, also on resizes.
function makeGraphCard(grid, title, rangeTitle, items, render, fields = {}) {
  const card = document.createElement('div');
  card.className = 'graph-card';
  const head = document.createElement('div');
  head.className = 'graph-head';
  const name = document.createElement('span');
  name.className = 'graph-title';
  name.textContent = title;
  const periodEl = document.createElement('span');
  periodEl.className = 'graph-period';
  const range = document.createElement('span');
  range.className = 'graph-range';
  range.title = rangeTitle;
  head.append(name, periodEl, range);
  const canvas = document.createElement('canvas');
  const legend = document.createElement('div');
  legend.className = 'graph-legend';
  const legendRanges = [];
  legend.append(...items.map((item) => {
    const span = document.createElement('span');
    const swatch = document.createElement('i');
    swatch.style.background = item.color;
    const itemRange = document.createElement('small');
    legendRanges.push(itemRange);
    span.append(swatch, item.label, itemRange);
    return span;
  }));
  card.append(head, canvas, legend);
  grid.append(card);
  const entry = { ...fields, card, canvas, periodEl, range, legendRanges };
  new ResizeObserver(() => render(entry)).observe(canvas);
  return entry;
}

// The graphs show one of the server's histories (`stats.periods`: 20 000, 100 000 and
// 1 000 000 iterations); a click on any graph switches all of them to the next one (user
// decisions, 2026-10-04 and 2026-10-05). The choice is kept in this browser.
const PERIOD_KEY = 'graphPeriod';
const PERIOD_COUNT = 3;
let graphPeriod = (Number.parseInt(storageGet(PERIOD_KEY), 10) || 0) % PERIOD_COUNT;

const histories = [];          // [k]: history k >= 1 as /api/stats/history/{k} sent it
const fetchingHistory = new Set();

const graphCards = GRAPHS.map((graph, index) => {
  const entry = makeGraphCard(
    $('graph-grid'), graph.title, 'Minimum – maximum of the shown history', legendItems(index),
    renderGraph, { index, id: graph.id, hoverX: null },
  );
  entry.card.classList.add('switchable');
  entry.card.title = 'Click to show another period on all graphs';
  entry.card.addEventListener('click', () => {
    graphPeriod = (graphPeriod + 1) % PERIOD_COUNT;
    storageSet(PERIOD_KEY, String(graphPeriod));
    graphCards.forEach(renderGraph);
    fetchHistory(graphPeriod);
  });
  // the mouse over the plot shows the point under it (touch screens: the click only)
  entry.canvas.addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'mouse') return;
    entry.hoverX = e.offsetX / entry.canvas.clientWidth;
    renderGraph(entry);
  });
  entry.canvas.addEventListener('pointerleave', () => {
    entry.hoverX = null;
    renderGraph(entry);
  });
  return entry;
});

// History k as drawGraph takes it ({graphs, every, capacity, its}), null if not loaded.
function graphHistory(k) {
  if (!stats?.periods) return null;
  if (k === 0) return stats.graphs ? { ...stats.periods[0], graphs: stats.graphs } : null;
  return histories[k]?.version === stats.periods[k].version ? histories[k] : null;
}

// Loads history k when a graph shows it and the stats say it has new points.
async function fetchHistory(k) {
  const head = stats?.periods?.[k];
  if (!k || !graphsShown() || !head || fetchingHistory.has(k) || histories[k]?.version === head.version) return;
  fetchingHistory.add(k);
  try {
    histories[k] = await api.statsHistory(k);
  } catch { /* tried again with the next stats */ }
  fetchingHistory.delete(k);
  if (k === graphPeriod) graphCards.forEach(renderGraph);
}

function showGraph(entry, { caption, ranges }) {
  entry.range.textContent = caption;
  entry.legendRanges.forEach((el, i) => { el.textContent = ranges?.[i] ?? ''; });
}

function renderGraph(entry) {
  const head = stats?.periods?.[graphPeriod];
  entry.periodEl.textContent = head ? periodLabel(head) : '';
  entry.periodEl.title = head
    ? `${(head.every * head.capacity).toLocaleString('en-US')} iterations, a point per ${head.every}`
      + (head.every > 50 ? ' (the mean of its samples)' : '')
    : '';
  const hist = graphHistory(graphPeriod);
  const shown = drawGraph(entry.canvas, hist, entry.index, entry.hoverX);
  if (head && !hist) shown.caption = 'loading…';
  showGraph(entry, shown);
}

// --- admin: where the time of an iteration goes (GET /api/perf) ---------------------

const PERF_POLL_MS = 3000;
let perf = null;
let perfCards = [];

function renderPerfCard(entry) {
  showGraph(entry, entry.draw(entry.canvas, perf));
}

function renderPerf() {
  const n = perf?.ms.length ?? 0;
  $('perf-empty').hidden = n > 0;
  $('perf-meta').textContent = n ? `One point per ${perf.every} iterations` : '';
  perfCards.forEach(renderPerfCard);
}

// Polled while the page is shown; the server answers with the history only when it has
// a new point. A refused request (the sign-in ended) is left to the controls to report.
async function pollPerf() {
  if (!document.hidden && !zoomFull) { // full screen hides the card
    try {
      const next = await api.perf(perf?.version);
      if (next.ms) {
        perf = next;
        renderPerf();
      }
    } catch { /* retried on the next poll */ }
  }
  setTimeout(pollPerf, PERF_POLL_MS);
}

// This page's traffic and response time (netstats.js): measured here, from the time the
// admin controls appear, also in full screen where the card is hidden.
let net = null;
let netCards = [];

function renderNetCard(entry) {
  showGraph(entry, entry.draw(entry.canvas, net));
}

function initPerf() {
  $('perf-card').hidden = false;
  const grid = $('perf-grid');
  perfCards = [
    makeGraphCard(grid, 'Iteration time', 'The last point: ms per iteration and iterations per second',
      PERF_PHASES, renderPerfCard, { draw: drawPerf }),
    makeGraphCard(grid, 'Render thread', 'Minimum – maximum of ms per drawing of all world views',
      PERF_RENDER, renderPerfCard, { draw: drawPerfRender }),
  ];
  pollPerf();
  net = createNetStats({
    send: (msg) => live.send(msg),
    onPoint: () => { if (!zoomFull && !document.hidden) netCards.forEach(renderNetCard); },
  });
  const span = `${(NET_POINT_MS * NET_CAPACITY) / 60000} min`;
  const spanTitle = `This page, a point per ${NET_POINT_MS / 1000} s; starts over on reload`;
  netCards = [
    makeGraphCard(grid, 'Traffic',
      'The last point, and all this page got: WebSocket messages unpacked (the zoom, stats and '
      + 'status go 3-5 times smaller over the network, the pictures hardly), HTTP as sent',
      NET_TRAFFIC, renderNetCard, { draw: drawTraffic }),
    makeGraphCard(grid, 'Response time',
      'Ping over the WebSocket (median and largest of a point), and the median delay of the '
      + 'pictures from the server sending them to this page drawing them',
      NET_LATENCY, renderNetCard, { draw: drawLatency }),
  ];
  for (const entry of netCards) {
    entry.periodEl.textContent = span;
    entry.periodEl.title = spanTitle;
  }
}

function formatChange(change) {
  if (change == null) return '';
  const arrow = change > 0 ? '▲' : change < 0 ? '▼' : '';
  return `${arrow} ${Math.abs(change).toFixed(2)}%`.trim();
}

// After the first, a stats message carries only the new points of the first history
// (`append`, after its version `since`); null if they do not continue what we have.
function mergeStats(next) {
  if (!next.append) return next;
  // the points continue the graphs we have (none while folded: then all of them again)
  if (!stats?.graphs || stats.periods?.[0]?.version !== next.since) return null;
  const graphs = {};
  for (const [name, points] of Object.entries(next.append)) {
    const all = (stats.graphs[name] ?? []).concat(points);
    graphs[name] = all.slice(Math.max(0, all.length - next.capacity));
  }
  const { append, since, ...rest } = next;
  return { ...rest, graphs };
}

function renderStats(next) {
  stats = next;
  $('stats-list').replaceChildren(...stats.pages.map((page) => {
    const li = document.createElement('li');
    const label = document.createElement('span');
    label.className = 'stat-label';
    label.textContent = page.label;
    const value = document.createElement('span');
    value.className = 'stat-value';
    value.textContent = page.value;
    const change = document.createElement('span');
    change.className = 'stat-change';
    change.textContent = formatChange(page.change);
    change.title = 'Change since the previous sample (50 iterations ago)';
    li.append(label, value, change);
    return li;
  }));
  $('stats-empty').hidden = stats.pages.length > 0;
  $('stats-meta').textContent = stats.pages.length ? `At iteration ${fmt.format(stats.its)}` : '';
  if (!graphsShown()) return;
  graphCards.forEach(renderGraph);
  fetchHistory(graphPeriod);
}

// --- pictures: the world and the zoom window ----------------------------------------

const canvas = $('world');
const ctx = canvas.getContext('2d');
// The zoom window: cells drawn and animated by the browser (cells2.js, the server's zoom
// look "v2"; Delphi's frames, "v1", are left to the server tools).
const zoomCanvas = $('zoom');
const zoomView = new CellsView(zoomCanvas);
// its packets, each played at its time (playout.js)
const zoomPlayout = new Playout((header, bytes, when) => {
  if (!me?.view?.zoom.open) return;
  if (header.sel !== undefined) zoomView.setSelected(header.sel);
  zoomView.update(header, bytes, when);
  net?.pictureShown(header.t);
});
// The selected cell enlarged in the Current Cell panel, drawn the same way.
const cellView = new CellsView($('cell-view'));
let lastCellView = null; // the view data it shows, to redraw only on a change
// Zoom clicks are sent in the pixels of the server's zoom picture: 11 x 11 per cell.
const ZOOM_CELL_PX = 11;
// A zoomed cell on the page, px; the server's `scale` (2: right click) makes it larger.
const ZOOM_CELL_CSS = 16;

// Refresh: the time between pictures, ms, or SYNC n fps ("sync<n>": the world at most n
// iterations a second and the zoom of every iteration, engine.SYNC_FPS). The admin sets it
// for every page (PUT /api/refresh); the others see it, the list stays disabled for them
// (user decision, 2026-10-17). The status says which it is.
const refreshSelect = $('frame-interval');
let period = DEFAULT_FRAME_INTERVAL_MS; // the zoom's: its animations fill the time between pictures

function renderRefresh(st) {
  if (st.interval == null) return;
  const value = st.sync ? `sync${st.sync}` : String(st.interval);
  if (document.activeElement !== refreshSelect) refreshSelect.value = value;
  const ms = st.sync ? 1000 / st.sync : st.interval;
  if (ms !== period) {
    period = ms;
    zoomView.setPeriod(ms);
  }
}

zoomView.setPeriod(period);
refreshSelect.addEventListener('change', async () => {
  const m = /^sync(\d+)$/.exec(refreshSelect.value);
  const body = m ? { sync: Number(m[1]) } : { interval_ms: Number(refreshSelect.value), sync: 0 };
  try {
    renderStatus(await api.refresh(body));
  } catch (e) {
    commandFailed(e);
  }
});

// Quality of the world picture (render.WEBP_LEVELS): medium as before, high sharper, best
// without loss, ~8 times the bytes. The admin chooses it for every page (PUT /api/quality,
// user decision, 2026-10-16); the status says which it is.
const qualitySelect = $('picture-quality');
qualitySelect.addEventListener('change', async () => {
  try {
    renderStatus(await api.quality(qualitySelect.value));
  } catch (e) {
    commandFailed(e);
  }
});
let still = null; // the last world picture, kept to redraw the selection mark

// The world picture is shared by all clients, so the selected cell (white in Delphi's
// VisualizeSmall) is marked here. A picture pixel covers 2 x 2 cells. The zoom is drawn
// per client and already shows it.
function markSelectedCell() {
  const cell = lastStatus?.cell;
  if (!cell) return;
  const scale = info ? info.world.width / info.picture.width : 2;
  ctx.fillStyle = '#fff';
  ctx.fillRect(Math.floor((cell.x - 1) / scale), Math.floor((cell.y - 1) / scale), 1, 1);
}

// Each picture replaces the last one. The motion blur that mixed in part of the previous
// picture is gone: it smeared the picture (user decision, 2026-10-07).
function showWorld(bitmap) {
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  markSelectedCell();
  still?.close();
  still = bitmap;
}

// The last world picture again, without blending: the selection changed.
function redrawStill() {
  if (!still) return;
  ctx.drawImage(still, 0, 0, canvas.width, canvas.height);
  markSelectedCell();
}

// A picture pushed by the server; the next one of its kind comes after the ack.
async function onPicture(header, blob) {
  if (header.kind === 'zoom') {
    // cell records, drawn and animated here; anything else is not for this page
    if (header.fmt === 'cells' && me?.view?.zoom.open) zoomPlayout.push(header, blob);
  } else {
    try {
      showWorld(await createImageBitmap(blob));
      net?.pictureShown(header.t);
    } catch {
      /* not decodable: wait for the next one */
    }
  }
  live.send({ type: 'ack', kind: header.kind });
}

// Hidden tabs get no pictures (and the zoom stops animating).
document.addEventListener('visibilitychange', () => {
  live.send({ type: 'visible', on: !document.hidden });
  if (document.hidden) {
    zoomPlayout.clear();
    zoomView.stop();
    cellView.stop();
  } else {
    if (me?.view?.zoom.open) zoomView.start();
    if (me?.cell?.cell && !me.cell.track?.dead) cellView.start();
  }
});

// --- view: the world mode, the zoom window, clicks ---------------------------------

const viewSelect = $('view-mode');
const zoomPanel = $('zoom-panel');
const zoomBox = $('zoom-box');

// Touch screens have no right button: a long press (a finger held still) stands for the
// right click, a pinch for the mouse wheel. The hints name what the device has.
const TOUCH = window.matchMedia?.('(pointer: coarse)').matches ?? false;
const RIGHT = TOUCH ? 'Long press' : 'Right click';
const LONG_PRESS_MS = 500;
const LONG_PRESS_SLOP = 10; // px a finger may move and still be held still
let lastTouch = -Infinity;

// Calls `handler({clientX, clientY, button: 2})` after a long press on `el` with a finger or
// a pen. Returns a function that tells whether the last press on `el` was a long one, so
// the tap that ends it can be ignored.
function longPress(el, handler) {
  let press = null;
  let fired = false;
  const cancel = () => {
    if (press) clearTimeout(press.timer);
    press = null;
  };
  el.addEventListener('pointerdown', (e) => {
    fired = false;
    cancel();
    if (e.pointerType === 'mouse') return;
    lastTouch = performance.now();
    if (!e.isPrimary) return; // a second finger: a pinch, not a press
    const point = { clientX: e.clientX, clientY: e.clientY, button: 2 };
    press = {
      x: e.clientX,
      y: e.clientY,
      timer: setTimeout(() => {
        press = null;
        fired = true;
        handler(point);
      }, LONG_PRESS_MS),
    };
  });
  el.addEventListener('pointermove', (e) => {
    if (press && Math.hypot(e.clientX - press.x, e.clientY - press.y) > LONG_PRESS_SLOP) cancel();
  });
  el.addEventListener('pointerup', (e) => {
    if (e.pointerType !== 'mouse') lastTouch = performance.now();
    cancel();
  });
  el.addEventListener('pointercancel', cancel);
  return () => fired;
}

// Some browsers also send their own contextmenu for a long press: longPress() handles it.
const touchContextMenu = () => performance.now() - lastTouch < 1500;

function fillOptions(select, names) {
  select.replaceChildren(...names.map((name, i) => new Option(name, String(i))));
}

async function initViewModes() {
  const modes = await api.viewModes();
  fillOptions(viewSelect, modes.world);
  if (lastStatus?.view) renderView(lastStatus.view);
}

let zoomDrag = null; // { startX, startY, x0, y0, moved, button } while dragging the box

function renderView(view) {
  viewSelect.disabled = !view;
  $('zoom-open').disabled = !view;
  if (!view) return;
  if (document.activeElement !== viewSelect) viewSelect.value = String(view.world.mode);
  const z = view.zoom;
  zoomPanel.hidden = !z.open;
  zoomBox.hidden = !z.open;
  $('zoom-open').hidden = z.open;
  // the window size in cells comes from the server; styles.css sizes the panel from it
  // (the same width at either scale: fewer, larger cells)
  zoomPanel.style.setProperty('--zoom-w', z.w);
  zoomPanel.style.setProperty('--zoom-h', z.h);
  zoomPanel.style.setProperty('--zoom-cell', `${ZOOM_CELL_CSS * (z.scale || 1)}px`);
  $('zoom-follow').setAttribute('aria-pressed', String(Boolean(z.follow)));
  if (!z.open) {
    zoomPlayout.clear();
    zoomView.clear();
  }
  if (!zoomDrag) placeZoomBox(z.x0, z.y0);
  if (!zoomFull && z.open !== zoomWindowOpen) { // remembered for leaving full screen
    zoomWindowOpen = z.open;
    storageSet('zoomWindowOpen', String(z.open));
  }
  if (z.open) zoomFullOpening = false;
  else if (zoomFull && !zoomFullOpening) { // full screen from the last visit: open the zoom
    zoomFullOpening = true;
    sendZoom({ open: true });
  }
  syncZoomSize();
}

// The size of the zoom window in cells, asked from the server. Beside the world picture:
// ZOOM_WINDOW_COLS / scale columns, as high as the picture. Full screen: as many cells of
// the chosen size (zoomFullSize, mouse wheel) as fill the screen, larger when that would
// be more than the server sends. The last row may be cut. Bounds: render.py ZOOM_COLS,
// ZOOM_ROWS, ZOOM_MAX_CELLS.
const ZOOM_WINDOW_COLS = 24;
const ZOOM_COLS = [6, 160];
const ZOOM_ROWS = [6, 100];
const ZOOM_MAX_CELLS = 6000;
const ZOOM_FULL_SIZES = [24, 32, 48, 64]; // cell sizes of the full screen zoom, CSS px
let zoomFull = false;
let zoomFullSize = ZOOM_FULL_SIZES.includes(Number(storageGet('zoomFullSize')))
  ? Number(storageGet('zoomFullSize')) : 32;
let zoomSizeTimer = null;

const clampTo = (v, [lo, hi]) => Math.min(Math.max(v, lo), hi);

// [cols, rows] the page wants for zoom `z`, or null while it has no size.
function zoomTarget(z) {
  const w = zoomCanvas.clientWidth;
  const h = zoomCanvas.clientHeight;
  if (!z?.open) return null;
  let cols = ZOOM_WINDOW_COLS / (z.scale || 1);
  // back from full screen the window is still that wide and may squeeze the world
  // picture (and so its own height) to nothing: the columns first, the rows follow
  if (!w || !h) return zoomFull ? null : [cols, z.h];
  if (zoomFull) {
    const cell = Math.max(zoomFullSize, Math.sqrt((w * h) / (ZOOM_MAX_CELLS * 0.97)));
    cols = clampTo(Math.round(w / cell), ZOOM_COLS);
  }
  let rows = clampTo(Math.ceil(h / (w / cols) - 0.05), ZOOM_ROWS);
  rows = Math.min(rows, Math.floor(ZOOM_MAX_CELLS / cols));
  return [cols, rows];
}

// A new size keeps the middle of the window where it was: the server starts it on the
// middle of "LifeGenes" (render.ZOOM_START), so the full screen zoom opens on the logo.
function syncZoomSize() {
  const z = me?.view?.zoom;
  const t = zoomTarget(z);
  if (!t) return;
  clearTimeout(zoomSizeTimer);
  if (t[0] === z.w && t[1] === z.h) return;
  zoomSizeTimer = setTimeout(() => sendZoom({
    cols: t[0], rows: t[1],
    x0: z.x0 + Math.floor(z.w / 2) - Math.floor(t[0] / 2),
    y0: z.y0 + Math.floor(z.h / 2) - Math.floor(t[1] / 2),
  }), 120);
}
new ResizeObserver(() => {
  zoomView.resize();
  syncZoomSize();
}).observe(zoomCanvas);

// Full screen zoom: the page shows only the zoom between the top bar and the footer
// (styles.css body.zoom-full). The page starts in it, on the logo, as Delphi started
// zoomed in. Fullscreen toggle in the top bar, the button in the zoom window, F; Esc
// leaves it. Not in Delphi.
let zoomFullOpening = false; // asked the server to open the zoom for it
// Whether the zoom window beside the world picture is open: full screen opens the zoom,
// leaving it closes the zoom again if the window was closed before.
let zoomWindowOpen = storageGet('zoomWindowOpen') !== 'false';
function setZoomFull(on) {
  if (!on && zoomFull && !zoomWindowOpen && me?.view?.zoom.open) sendZoom({ open: false });
  zoomFull = on;
  document.body.classList.toggle('zoom-full', on);
  for (const btn of [$('zoom-full'), $('fullscreen-toggle')]) {
    btn.querySelector('use').setAttribute('href', on ? '#i-shrink' : '#i-expand');
    btn.title = on ? 'Leave full screen (Esc)' : 'Full screen zoom (F)';
  }
  $('fullscreen-toggle').setAttribute('aria-pressed', String(on));
  zoomCanvas.title = on
    ? `Click a cell to inspect it · Drag: move · Wheel or pinch: cell size · ${RIGHT}: centre here`
    : `Click a cell to inspect it · Drag: move · ${RIGHT} or pinch: cells 2× larger / back`;
  if (on && me?.view && !me.view.zoom.open) sendZoom({ open: true });
  syncZoomSize();
  sendShow();
}
$('zoom-full').addEventListener('click', () => setZoomFull(!zoomFull));
$('fullscreen-toggle').addEventListener('click', () => setZoomFull(!zoomFull));
setZoomFull(true);

document.addEventListener('keydown', (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest?.('input, select, textarea, dialog[open]')) return;
  if (document.querySelector('dialog[open]')) return;
  if (e.key === 'f' || e.key === 'F' || e.key === 'а' || e.key === 'А') setZoomFull(!zoomFull);
  else if (e.key === 'Escape' && zoomFull) setZoomFull(false);
  else return;
  e.preventDefault();
});

// Full screen: the wheel (or a pinch) picks the cell size, keeping the cell under the
// pointer in place.
let lastWheel = 0;
zoomCanvas.addEventListener('wheel', (e) => {
  if (!zoomFull) return;
  e.preventDefault();
  if (e.deltaY) stepZoomFullSize(e.deltaY < 0 ? 1 : -1, e);
}, { passive: false });

// One cell size larger (dir 1) or smaller (-1) around the point `e` ({clientX, clientY}).
function stepZoomFullSize(dir, e) {
  const z = me?.view?.zoom;
  const now = performance.now();
  if (!z || !lastStatus?.ready || now - lastWheel < 180) return;
  lastWheel = now;
  const k = ZOOM_FULL_SIZES.indexOf(zoomFullSize);
  const next = ZOOM_FULL_SIZES[clampTo(k + dir, [0, ZOOM_FULL_SIZES.length - 1])];
  if (next === zoomFullSize) return;
  const [i, j] = zoomCellAt(e, z);
  zoomFullSize = next;
  storageSet('zoomFullSize', String(next));
  const t = zoomTarget(z);
  if (!t) return;
  const rect = zoomCanvas.getBoundingClientRect();
  const cell = rect.width / t[0];
  const ni = Math.floor((e.clientX - rect.left) / cell);
  const nj = Math.floor((e.clientY - rect.top) / cell);
  clearTimeout(zoomSizeTimer);
  sendZoom({ cols: t[0], rows: t[1], x0: z.x0 + i - ni, y0: z.y0 + j - nj });
}

// Drag the zoom window's cells to move it (sent at most every 100 ms); a click without
// dragging selects the cell. Two fingers pinch: in full screen the cell size, as the
// wheel; beside the world, cells 2× larger or back, as the right click.
const PINCH_STEP = 1.3; // the change of the distance between the fingers for one step
let zoomPan = null; // { x, y, x0, y0, moved, to, id } while the button is down
let zoomNoClick = false; // the click that ends a drag, pinch or long press is not a cell click
let zoomPanTimer = null;
const zoomTouches = new Map(); // pointerId -> {clientX, clientY} of the fingers down
let zoomPinch = null; // { d }: the distance between the fingers at the last step

const pinchPoints = () => [...zoomTouches.values()];
function pinchDistance() {
  const [a, b] = pinchPoints();
  return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) || 1;
}

zoomCanvas.addEventListener('pointerdown', (e) => {
  const z = me?.view?.zoom;
  if (e.pointerType !== 'mouse') {
    if (!zoomTouches.size) zoomNoClick = false;
    zoomTouches.set(e.pointerId, { clientX: e.clientX, clientY: e.clientY });
    if (zoomTouches.size === 2) { // the second finger: a pinch instead of a drag
      zoomPan = null;
      zoomCanvas.classList.remove('panning');
      zoomNoClick = true;
      zoomPinch = { d: pinchDistance() };
      return;
    }
    if (zoomTouches.size > 2) return;
  } else {
    zoomNoClick = false;
  }
  if (e.button !== 0 || !z || !lastStatus?.ready) return;
  zoomPan = { x: e.clientX, y: e.clientY, x0: z.x0, y0: z.y0, moved: false, id: e.pointerId };
});

function pinchMove(e) {
  const z = me?.view?.zoom;
  zoomTouches.set(e.pointerId, { clientX: e.clientX, clientY: e.clientY });
  if (!z || !lastStatus?.ready) return;
  const ratio = pinchDistance() / zoomPinch.d;
  if (ratio < PINCH_STEP && ratio > 1 / PINCH_STEP) return;
  zoomPinch.d = pinchDistance();
  const [a, b] = pinchPoints();
  const mid = { clientX: (a.clientX + b.clientX) / 2, clientY: (a.clientY + b.clientY) / 2 };
  const dir = ratio > 1 ? 1 : -1;
  if (zoomFull) stepZoomFullSize(dir, mid);
  else setZoomScale(dir > 0 ? 2 : 1, mid, z);
}

zoomCanvas.addEventListener('pointermove', (e) => {
  const z = me?.view?.zoom;
  if (zoomPinch && zoomTouches.has(e.pointerId)) {
    pinchMove(e);
    return;
  }
  if (!zoomPan || !z || e.pointerId !== zoomPan.id) return;
  const mx = e.clientX - zoomPan.x;
  const my = e.clientY - zoomPan.y;
  if (!zoomPan.moved) {
    if (Math.abs(mx) + Math.abs(my) < 6) return;
    zoomPan.moved = true;
    zoomCanvas.setPointerCapture(zoomPan.id);
    zoomCanvas.classList.add('panning');
  }
  const cell = zoomCanvas.getBoundingClientRect().width / z.w;
  zoomPan.to = { x0: zoomPan.x0 - Math.round(mx / cell), y0: zoomPan.y0 - Math.round(my / cell) };
  zoomPanTimer ??= setTimeout(() => {
    zoomPanTimer = null;
    if (zoomPan?.to) sendZoom(zoomPan.to);
  }, 100);
});
function endZoomPan(e) {
  zoomTouches.delete(e.pointerId);
  if (zoomTouches.size < 2) zoomPinch = null;
  if (e.pointerId !== zoomPan?.id) return;
  const pan = zoomPan;
  zoomPan = null;
  zoomCanvas.classList.remove('panning');
  if (pan.moved) {
    zoomNoClick = true;
    if (pan.to) sendZoom(pan.to);
  }
}
zoomCanvas.addEventListener('pointerup', endZoomPan);
zoomCanvas.addEventListener('pointercancel', endZoomPan);

// A long press in the zoom window is its right click.
longPress(zoomCanvas, (p) => {
  zoomNoClick = true;
  zoomPan = null;
  zoomCanvas.classList.remove('panning');
  zoomRightClick(p);
});

// The zoom window as a frame over the world picture (in % of the world, so it follows
// the canvas size).
function placeZoomBox(x0, y0) {
  const z = me?.view?.zoom;
  const w = info?.world.width ?? 1458;
  const h = info?.world.height ?? 844;
  if (!z) return;
  Object.assign(zoomBox.style, {
    left: `${(100 * x0) / w}%`,
    top: `${(100 * y0) / h}%`,
    width: `${(100 * z.w) / w}%`,
    height: `${(100 * z.h) / h}%`,
  });
}

function sendZoom(fields) {
  live.send({ type: 'zoom', ...fields });
}

// Pixel of the world picture under a pointer event.
function picturePoint(e) {
  const rect = canvas.getBoundingClientRect();
  const clamp = (v, max) => Math.min(Math.max(Math.floor(v), 0), max - 1);
  return {
    x: clamp(((e.clientX - rect.left) * canvas.width) / rect.width, canvas.width),
    y: clamp(((e.clientY - rect.top) * canvas.height) / rect.height, canvas.height),
  };
}

// Delphi: Image1MouseUp. Left button (tap): next view mode; right button (long press):
// the zoom window moves there. With Inspect on, either button selects the cell.
function worldClick(e) {
  if ((e.button !== 0 && e.button !== 2) || !lastStatus?.ready) return;
  live.send({ type: 'click', ...picturePoint(e), button: e.button === 2 ? 'right' : 'left' });
}

viewSelect.addEventListener('change', () => {
  live.send({ type: 'view', view_type: 'world', subtype: Number(viewSelect.value) });
  viewSelect.blur();
});
$('zoom-close').addEventListener('click', () => {
  zoomWindowOpen = false; // full screen does not record it
  storageSet('zoomWindowOpen', 'false');
  if (zoomFull) setZoomFull(false);
  else sendZoom({ open: false });
});
$('zoom-open').addEventListener('click', () => sendZoom({ open: true }));
// Follow: the zoom window moves with the selected cell; moving the window ends it
$('zoom-follow').addEventListener('click', () => sendZoom({ follow: !me?.view?.zoom.follow }));

// Pointer events, not mouse ones: a finger that scrolls the page cancels its pointer, so
// scrolling over the picture is not a click.
const worldLongPressed = longPress(canvas, worldClick);
canvas.addEventListener('pointerup', (e) => {
  if (!worldLongPressed()) worldClick(e);
});
canvas.addEventListener('contextmenu', (e) => e.preventDefault());

// Drag the frame to move the zoom window (sent at most every 100 ms while dragging).
// A click on it without dragging counts as a click on the world, a long press too.
let zoomSendTimer = null;
const boxLongPressed = longPress(zoomBox, worldClick);
zoomBox.addEventListener('pointerdown', (e) => {
  const z = me?.view?.zoom;
  if (!z || e.button !== 0) return;
  zoomBox.setPointerCapture(e.pointerId);
  zoomDrag = { startX: e.clientX, startY: e.clientY, x0: z.x0, y0: z.y0, moved: false };
  e.preventDefault();
});
zoomBox.addEventListener('pointermove', (e) => {
  if (!zoomDrag) return;
  const rect = canvas.getBoundingClientRect();
  const w = info?.world.width ?? 1458;
  const h = info?.world.height ?? 844;
  const z = me.view.zoom;
  const dx = Math.round(((e.clientX - zoomDrag.startX) * w) / rect.width);
  const dy = Math.round(((e.clientY - zoomDrag.startY) * h) / rect.height);
  if (!zoomDrag.moved && Math.abs(dx) + Math.abs(dy) < 2) return;
  zoomDrag.moved = true;
  zoomDrag.to = {
    x0: Math.min(Math.max(zoomDrag.x0 + dx, 0), w - z.w),
    y0: Math.min(Math.max(zoomDrag.y0 + dy, 0), h - z.h),
  };
  placeZoomBox(zoomDrag.to.x0, zoomDrag.to.y0);
  zoomSendTimer ??= setTimeout(() => {
    zoomSendTimer = null;
    if (zoomDrag?.to) sendZoom(zoomDrag.to);
  }, 100);
});
zoomBox.addEventListener('pointerup', (e) => {
  const drag = zoomDrag;
  zoomDrag = null;
  if (!drag) return;
  if (drag.moved) sendZoom(drag.to);
  else if (!boxLongPressed()) worldClick(e);
});
zoomBox.addEventListener('pointercancel', () => { zoomDrag = null; });
zoomBox.addEventListener('mouseup', (e) => { if (e.button === 2) worldClick(e); });
zoomBox.addEventListener('contextmenu', (e) => e.preventDefault());

// Arrow keys move the zoom window: one cell, or 8 with Shift.
document.addEventListener('keydown', (e) => {
  const z = me?.view?.zoom;
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  if (!d || !z?.open || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.target.closest?.('input, select, textarea, dialog[open]')) return;
  const step = e.shiftKey ? 8 : 1;
  sendZoom({ x0: z.x0 + d[0] * step, y0: z.y0 + d[1] * step });
  e.preventDefault();
});

// Window cell (0-based column, row) under a pointer event in the zoom window.
function zoomCellAt(e, z) {
  const rect = zoomCanvas.getBoundingClientRect();
  const cell = rect.width / z.w; // square cells; the last row may be cut
  const to = (v, cells) => Math.min(Math.max(Math.floor(v / cell), 0), cells - 1);
  return [to(e.clientX - rect.left, z.w), to(e.clientY - rect.top, z.h)];
}

// A click in the zoom window selects the cell there (Delphi: DoMouseAction when zoomed).
zoomCanvas.addEventListener('click', (e) => {
  const z = me?.view?.zoom;
  if (zoomNoClick) {
    zoomNoClick = false;
    return;
  }
  if (!lastStatus?.ready || !z) return;
  const [i, j] = zoomCellAt(e, z);
  live.send({ type: 'zoom_click', x: i * ZOOM_CELL_PX + 5, y: j * ZOOM_CELL_PX + 5 });
});

// Right click (long press) in the zoom window: cells twice as large, or back to the usual
// size, centred on the cell under the pointer (not in Delphi). The window keeps its size on
// the page; the server works out the new number of columns and rows the same way.
function zoomRightClick(e) {
  const z = me?.view?.zoom;
  if (!lastStatus?.ready || !z) return;
  if (zoomFull) { // full screen: the wheel sizes the cells; right click centres here
    const [i, j] = zoomCellAt(e, z);
    sendZoom({ x0: z.x0 + i - Math.floor(z.w / 2), y0: z.y0 + j - Math.floor(z.h / 2) });
    return;
  }
  setZoomScale(z.scale === 2 ? 1 : 2, e, z);
}

// Cells `scale` times the usual size, centred on the cell under `e`.
function setZoomScale(scale, e, z) {
  if ((z.scale || 1) === scale) return;
  const [i, j] = zoomCellAt(e, z);
  const cols = Math.floor((z.w * (z.scale || 1)) / scale);
  const rows = Math.floor((z.h * (z.scale || 1)) / scale);
  sendZoom({ scale, x0: z.x0 + i - Math.floor(cols / 2), y0: z.y0 + j - Math.floor(rows / 2) });
}

zoomCanvas.addEventListener('contextmenu', (e) => {
  e.preventDefault();
  if (!touchContextMenu()) zoomRightClick(e);
});

initViewModes().catch(() => { /* retried below once the server is up */ });

// --- Current Cell: Inspect button, side panel, details window ------------------------

const inspectBtn = document.querySelector('[data-control="cellinfo"]');
const worldHint = $('world-hint');

function renderInspect(ready, on) {
  inspectBtn.disabled = !ready;
  inspectBtn.setAttribute('aria-pressed', String(Boolean(on)));
  canvas.classList.toggle('inspecting', Boolean(on));
  worldHint.textContent = on
    ? `${TOUCH ? 'Tap' : 'Click'} a cell to inspect it`
    : TOUCH
      ? 'Tap: next view · Long press: zoom here · Drag the frame to move the zoom'
      : 'Left click: next view · Right click: zoom here · Arrow keys move the zoom';
}

// Delphi: MCoPShadowButton7 (a toggle button)
inspectBtn.addEventListener('click', () => {
  live.send({ type: 'inspect', on: inspectBtn.getAttribute('aria-pressed') !== 'true' });
});

// 24 gene chips, created once and updated in place (keeps hover and selection).
let selectedGene = null;
let lastGenes = [];
const geneChips = Array.from({ length: 24 }, (_, i) => {
  const chip = document.createElement('button');
  chip.type = 'button';
  chip.className = 'dna-gene';
  const num = document.createElement('small');
  num.textContent = String(i + 1);
  chip.append(num, document.createElement('b'));
  chip.addEventListener('click', () => {
    selectedGene = selectedGene === i ? null : i;
    renderGeneDetail(selectedGene);
  });
  chip.addEventListener('mouseenter', () => renderGeneDetail(i));
  chip.addEventListener('mouseleave', () => renderGeneDetail(selectedGene));
  $('dna-grid').append(chip);
  return chip;
});

function renderGeneDetail(index) {
  const box = $('dna-detail');
  const gene = index == null ? null : lastGenes[index];
  if (!gene) {
    box.innerHTML = '<p class="empty">Point at a gene to see what it does.</p>';
    return;
  }
  const title = document.createElement('b');
  title.textContent = `${gene.n}. ${gene.name} = ${gene.value}`;
  box.replaceChildren(title, gene.text || '—');
}

function setBar(id, { value, max }) {
  const pct = max > 0 ? Math.min(Math.max(value / max, 0), 1) * 100 : 0;
  $(id).style.width = `${pct}%`;
  $(`${id}-text`).textContent = `${value} / ${max}`;
}

function renderCell(info) {
  // full screen shows the panel over the zoom while a cell is selected (styles.css); first,
  // so the enlarged cell below gets its size
  document.body.classList.toggle('has-cell', Boolean(info));
  $('cell-empty').hidden = Boolean(info);
  $('cell-info').hidden = !info;
  $('cell-actions').hidden = !info;
  $('cell-coords').textContent = info ? `(${info.x}, ${info.y})` : '';
  if (!info) return;
  const { env, cell } = info;
  // the panel follows its cell (track.py); once it has died, it keeps its last state
  const dead = Boolean(info.track?.dead);
  renderTrack($('cell-track'), info.track);
  $('cell-info').classList.toggle('is-dead', dead);
  $('env-co').textContent = env.co;
  $('env-o').textContent = env.o;
  $('env-biod').textContent = env.biod;
  $('env-light').textContent = env.light;
  $('env-temp').textContent = env.temp;
  $('env-light-box').style.background = env.light_color;
  $('env-temp-box').style.background = env.temp_color;
  $('cell-free').hidden = Boolean(cell);
  $('cell-live').hidden = !cell;
  $('cell-details').disabled = !cell;
  if (!cell) {
    cellView.clear();
    lastCellView = null;
    return;
  }
  if (cell.view.cells !== lastCellView?.cells || cell.view.header.x0 !== lastCellView?.header.x0
      || cell.view.header.y0 !== lastCellView?.header.y0) {
    lastCellView = cell.view;
    const bytes = Uint8Array.from(atob(cell.view.cells), (ch) => ch.charCodeAt(0));
    cellView.update(cell.view.header, bytes);
    if (document.hidden || dead) cellView.stop();
  }
  $('cell-age').textContent = cell.age;
  $('cell-mass').textContent = cell.mass;
  $('cell-energy').textContent = cell.energy;
  $('cell-evo').textContent = cell.evo;
  setBar('bar-adult', cell.adulthood);
  setBar('bar-health', cell.health);
  lastGenes = cell.dna;
  cell.dna.forEach((gene, i) => {
    const chip = geneChips[i];
    chip.className = `dna-gene dna-${gene.group}${gene.dim ? ' dim' : ''}${selectedGene === i ? ' is-selected' : ''}`;
    chip.lastChild.textContent = gene.value;
    chip.title = gene.text ? `${gene.name}: ${gene.text}` : gene.name;
  });
  if (!geneChips.some((chip) => chip.matches(':hover'))) renderGeneDetail(selectedGene);
}

// What has become of the followed cell (divided, infected, died), in `node`.
function renderTrack(node, track) {
  node.hidden = !track?.note;
  node.textContent = track?.note ?? '';
  node.classList.toggle('is-dead', Boolean(track?.dead));
}

$('cell-close').addEventListener('click', () => live.send({ type: 'deselect' }));

// Details window: the Current Cell Info (cellform.py), five tabs of blocks (picture,
// fields, flags, bars, ledger, modules). While open it follows the cell as the panel does
// (track.py): it reloads when the panel changes, at most once a second, keeping its tab,
// scroll and pictures. Its pictures are drawn like the zoom (cells2.js) and run only
// while their tab shows.
const cellDialog = $('cell-dialog');
const CELL_DIALOG_REFRESH_MS = 1000;
let cellTab = 0;
let cellTabs = null; // { buttons, panels, titles } of the shown details
let cellPictures = []; // [{ view, data, fig, panel, items, fresh }] of the shown details
let cellPicturePool = null; // while the details are rebuilt: the old pictures, reused
let cellDetailsText = null; // the details shown, as JSON: an unchanged reload does nothing
let cellDetailsDead = false; // they are the last state of a cell that has died: still
let cellDialogTimer = null;
let cellDialogAt = 0;
const SVG_NS = 'http://www.w3.org/2000/svg';
// The colours of the swatches: what the cell is drawn with (cells2.js), and for what it
// does not show, the temperature and the Shock (the shock resistance modules' colour)
const SWATCH = { ...PART_RGB, temp: [255, 140, 60], shock: [170, 120, 255] };
const ANATOMY_NARROW_PX = 560; // narrower: the labels below the picture, numbered

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

// A colour square (round: a module): [r, g, b], a SWATCH name or a CSS colour; none: empty
function swatch(color, round = false) {
  const named = typeof color === 'string' ? SWATCH[color] : null;
  const rgb = Array.isArray(color) ? color : named;
  const css = rgb ? `rgb(${rgb.join(', ')})` : color;
  const span = el('span', round ? 'swatch swatch-round' : 'swatch');
  if (css) span.style.background = css;
  else span.classList.add('swatch-none');
  return span;
}

// All tabs are built at once and stacked (.tab-stack), so the window keeps one size.
// `update`: the same window with newer details: the tab and the scroll stay, and so do
// the pictures (their packets change).
function renderCellDialog(details, update = false) {
  const titles = details.tabs.map((tab) => tab.title).join('\n');
  update = update && cellDialog.open && cellTabs?.titles === titles;
  const scroll = $('cell-dialog-body').scrollTop;
  if (update) cellPicturePool = cellPictures;
  else stopCellPictures();
  cellPictures = [];
  cellDetailsDead = Boolean(details.track?.dead);
  $('cell-dialog-title').textContent = `${details.title} (${details.x}, ${details.y})`;
  renderTrack($('cell-dialog-track'), details.track);
  cellTab = Math.min(cellTab, details.tabs.length - 1);
  const buttons = details.tabs.map((tab, i) => {
    const btn = el('button', '', tab.title);
    btn.type = 'button';
    btn.setAttribute('role', 'tab');
    btn.addEventListener('click', () => selectCellTab(i));
    return btn;
  });
  const panels = details.tabs.map((tab) => {
    const panel = el('div', 'cell-tab');
    panel.setAttribute('role', 'tabpanel');
    for (const block of tab.blocks) {
      const node = CELL_BLOCKS[block.type]?.(block, panel);
      if (node) panel.append(node);
    }
    return panel;
  });
  const stack = el('div', 'tab-stack');
  stack.append(...panels);
  for (const p of cellPicturePool ?? []) p.view.stop(); // no longer there
  cellPicturePool = null;
  $('cell-tabs').replaceChildren(...buttons);
  $('cell-dialog-body').replaceChildren(stack);
  cellTabs = { buttons, panels, titles };
  selectCellTab(cellTab, update ? scroll : 0);
  if (update) startCellPictures();
}

function selectCellTab(index, scroll = 0) {
  cellTab = index;
  cellTabs.buttons.forEach((btn, i) => btn.setAttribute('aria-selected', String(i === index)));
  cellTabs.panels.forEach((panel, i) => panel.classList.toggle('tab-off', i !== index));
  $('cell-dialog-body').scrollTop = scroll;
  runCellPictures();
}

// The cell enlarged; with labels (the Modules tab), upright and still, its parts named on
// both sides with lines to them.
function cellPicture(block, panel) {
  const labelled = Boolean(block.labels);
  const old = cellPicturePool?.shift();
  if (old && Boolean(old.data.labels) === labelled) {
    old.fresh = old.data.view.cells !== block.view.cells
      || old.data.view.header.x0 !== block.view.header.x0
      || old.data.view.header.y0 !== block.view.header.y0
      || JSON.stringify(old.data.labels) !== JSON.stringify(block.labels);
    old.data = block;
    old.panel = panel;
    cellPictures.push(old);
    return old.fig;
  }
  if (old) old.view.stop();
  const fig = el('figure', labelled ? 'cell-figure cell-anatomy' : 'cell-figure');
  const canvas = el('canvas', 'cell-big');
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', labelled ? 'The cell with its parts named' : 'The cell, enlarged');
  if (labelled) {
    const pic = el('div', 'anatomy-pic');
    pic.append(canvas);
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.classList.add('anatomy-lines');
    svg.setAttribute('aria-hidden', 'true');
    fig.append(el('ol', 'anatomy-list anatomy-left'), pic, el('ol', 'anatomy-list anatomy-right'), svg);
  } else {
    fig.append(canvas);
  }
  const view = new CellsView(canvas);
  view.anatomy = labelled;
  if (info) view.setPalette(info.colors);
  cellPictures.push({ view, data: block, fig, panel, items: [], fresh: true });
  return fig;
}

// After the window opens (the canvases have their sizes) or its details change: the new
// packets, then the labels.
function startCellPictures() {
  for (const p of cellPictures) {
    if (!p.fresh) continue;
    p.fresh = false;
    const { header, cells } = p.data.view;
    p.view.update(header, Uint8Array.from(atob(cells), (ch) => ch.charCodeAt(0)));
    if (p.data.labels) layoutAnatomy(p);
  }
  runCellPictures();
}

// Only the pictures of the tab shown are drawn, and none of a cell that has died.
function runCellPictures() {
  for (const p of cellPictures) {
    if (!p.view.packet) continue;
    if (cellDetailsDead || p.panel.classList.contains('tab-off') || !cellDialog.open) p.view.stop();
    else p.view.start();
  }
}

function stopCellPictures() {
  for (const p of cellPictures) p.view.stop();
  cellPictures = [];
}

// The labels of the parts the picture shows (CellsView.anatomyParts): those on its left
// half on the left, the others on the right, each side from the top down, numbered.
function layoutAnatomy(p) {
  const [left, , right] = p.fig.children;
  const half = p.view.canvas.clientWidth / 2;
  const parts = p.view.anatomyParts().filter((q) => p.data.labels[q.key]);
  const sides = [parts.filter((q) => q.x < half), parts.filter((q) => q.x >= half)];
  let n = 0;
  p.items = [];
  sides.forEach((side, s) => {
    side.sort((a, b) => a.y - b.y);
    const list = s ? right : left;
    list.replaceChildren(...side.map((q) => {
      n += 1;
      const li = el('li');
      li.append(el('span', 'anatomy-num', String(n)), el('span', '', p.data.labels[q.key]));
      p.items.push({ ...q, n, li, left: !s });
      return li;
    }));
  });
  drawAnatomyLines(p);
}

// Lines from the labels to the parts; narrow: numbered dots on the parts instead.
function drawAnatomyLines(p) {
  const { fig } = p;
  const svg = fig.lastChild;
  fig.classList.toggle('narrow', fig.clientWidth < ANATOMY_NARROW_PX);
  const narrow = fig.classList.contains('narrow');
  const fr = fig.getBoundingClientRect();
  const cr = p.view.canvas.getBoundingClientRect();
  svg.setAttribute('width', String(fr.width));
  svg.setAttribute('height', String(fr.height));
  svg.setAttribute('viewBox', `0 0 ${fr.width} ${fr.height}`);
  const shapes = [];
  const add = (tag, attrs, text) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    if (text) node.textContent = text;
    shapes.push(node);
  };
  for (const q of p.items) {
    const px = cr.left - fr.left + q.x;
    const py = cr.top - fr.top + q.y;
    if (narrow) {
      add('circle', { cx: px, cy: py, r: 7, class: 'anatomy-dot' });
      add('text', { x: px, y: py + 3.5, class: 'anatomy-dot-num' }, String(q.n));
      continue;
    }
    const lr = q.li.getBoundingClientRect();
    const ax = (q.left ? lr.right + 4 : lr.left - 4) - fr.left;
    const ay = lr.top + lr.height / 2 - fr.top;
    const bx = ax + (q.left ? 10 : -10);
    add('path', { d: `M${ax},${ay} H${bx} L${px},${py}`, class: 'anatomy-line' });
    add('circle', { cx: px, cy: py, r: 2.5, class: 'anatomy-point' });
  }
  svg.replaceChildren(...shapes);
}

const anatomyResize = new ResizeObserver(() => {
  for (const p of cellPictures) if (p.data.labels && p.items.length) drawAnatomyLines(p);
});
anatomyResize.observe($('cell-dialog-body'));

function cellFields(block) {
  const section = el('section', 'cell-group');
  if (block.title) section.append(el('h4', '', block.title));
  const dl = el('dl', 'cell-fields');
  for (const f of block.fields) {
    const dt = el('dt', f.dim ? 'dim' : '', f.label);
    const dd = el('dd', f.dim ? 'dim' : '');
    if (f.swatch) dd.append(swatch(f.swatch));
    dd.append(f.value || '—');
    if (f.note) dd.append(el('small', 'cell-note', f.note));
    dl.append(dt, dd);
  }
  section.append(dl);
  return section;
}

function cellFlags(block) {
  const section = el('section', 'cell-group');
  if (block.title) section.append(el('h4', '', block.title));
  const flags = el('div', 'cell-flags');
  flags.append(...block.flags.map((fl) => el('span', fl.on ? 'on' : '', `${fl.on ? '✓' : '✕'} ${fl.label}`)));
  section.append(flags);
  return section;
}

function cellBars(block) {
  const box = el('div', 'cell-bars');
  for (const b of block.bars) {
    const row = el('div', 'bar-row');
    const bar = el('div', `bar bar-${b.kind}`);
    const fill = el('i');
    fill.style.width = `${b.max > 0 ? Math.min(Math.max(b.value / b.max, 0), 1) * 100 : 0}%`;
    bar.append(fill);
    row.append(el('span', '', b.label), bar, el('small', '', `${b.value} / ${b.max}`));
    box.append(row);
  }
  return box;
}

const signed = (v) => (v > 0 ? `+${v}` : String(v));

// Energy balance: income above, expenses below; the rows that are not paid or got every
// turn (an event, or not here now) grey, outside the balance.
function cellLedger(block) {
  const box = el('div', 'ledger');
  const section = (title, rows) => {
    const sec = el('section', 'cell-group');
    sec.append(el('h4', '', title));
    if (!rows.length) sec.append(el('p', 'empty', 'Nothing.'));
    for (const r of rows) {
      const row = el('div', `ledger-row ledger-${r.kind}`);
      const label = el('span', 'ledger-label', r.label);
      if (r.gene) label.append(el('small', 'ledger-gene', `gene ${r.gene}`));
      row.append(label, el('span', 'ledger-amount', r.amount));
      if (r.note) row.append(el('small', 'ledger-note', r.note));
      sec.append(row);
    }
    return sec;
  };
  const t = block.total;
  const sum = el('section', 'ledger-total');
  const line = (label, value, cls = '') => {
    const row = el('div', `ledger-row ${cls}`);
    row.append(el('span', 'ledger-label', label), el('span', 'ledger-amount', value));
    return row;
  };
  sum.append(
    line('Income every turn', signed(t.income)),
    line('Expenses every turn', signed(t.expenses)),
    line('Balance per turn now', signed(t.net), t.net >= 0 ? 'ledger-plus' : 'ledger-minus'),
    line('Energy now', `${t.energy} of ${t.cap}`),
  );
  box.append(section('Income', block.income), section('Expenses', block.expenses), sum,
    el('p', 'cell-note ledger-legend', 'Grey: not every turn, outside the balance: when '
      + 'something happens (a move, a message, a birth, an attack, a chance), or not here now.'));
  return box;
}

// a module's colour, as the cell is drawn: the adult and child modules from /api/info, the
// all-time modules by kind (cells2.js); the emergency module is not drawn
function moduleRgb(m) {
  if (!m.id || m.kind === 'emergency') return null;
  if (m.kind === 'alltime') return alltimeRgb(m.id);
  return info?.colors?.module?.[m.id] || null;
}

function cellModules(block) {
  const list = el('ul', 'module-list');
  for (const m of block.modules) {
    const li = el('li', m.active ? 'module-item' : 'module-item off');
    const body = el('div');
    const head = el('div', 'module-head');
    head.append(el('b', '', m.short), el('small', '', `${m.title} · gene ${m.gene} = ${m.id}`));
    body.append(head);
    if (m.text) body.append(el('p', '', m.text));
    if (m.note) body.append(el('small', 'cell-note', m.note));
    li.append(swatch(moduleRgb(m), true), body);
    list.append(li);
  }
  return list;
}

const CELL_BLOCKS = {
  picture: cellPicture,
  fields: cellFields,
  flags: cellFlags,
  bars: cellBars,
  ledger: cellLedger,
  modules: cellModules,
};

async function openCellDialog() {
  let details;
  try {
    details = await api.cellDetails();
  } catch (e) {
    messageBox('Current Cell Info', 'The selected point has no living cell right now.');
    return;
  }
  cellDetailsText = JSON.stringify(details);
  cellDialogAt = performance.now();
  renderCellDialog(details);
  if (!cellDialog.open) cellDialog.showModal();
  startCellPictures();
}

// The panel has changed: reload the open window, at most once a second.
function liveCellDialog() {
  if (!cellDialog.open || cellDialogTimer) return;
  const wait = Math.max(0, cellDialogAt + CELL_DIALOG_REFRESH_MS - performance.now());
  cellDialogTimer = setTimeout(reloadCellDialog, wait);
}

async function reloadCellDialog() {
  cellDialogTimer = null;
  if (!cellDialog.open) return;
  cellDialogAt = performance.now();
  let details;
  try {
    details = await api.cellDetails();
  } catch (e) {
    return; // no cell at the selected point now: the window keeps what it shows
  }
  const text = JSON.stringify(details);
  if (!cellDialog.open || text === cellDetailsText) return;
  cellDetailsText = text;
  renderCellDialog(details, true);
}

$('cell-details').addEventListener('click', openCellDialog);
$('cell-dialog-close').addEventListener('click', () => cellDialog.close());
cellDialog.addEventListener('close', () => {
  clearTimeout(cellDialogTimer);
  cellDialogTimer = null;
  cellDetailsText = null;
  stopCellPictures();
});

// --- Settings window (Delphi: ParamsForm, "World settings") -------------------------
// Built once from the server's layout. Apply sends every field as shown, like Delphi's
// CollectData, so what the window shows is what the world gets.

const settingsDialog = $('settings-dialog');
let settingsForm = null; // { tabButtons, panels, controls: Map key -> control }
let settingsTab = 0;

function buildControl(field) {
  const id = `set-${field.key}`;
  if (field.type === 'check') {
    // `invert`: the box means the opposite of the value ("Disable all diffusion")
    const row = document.createElement('label');
    row.className = 'settings-check';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.id = id;
    row.append(input, field.label);
    const inv = Boolean(field.invert);
    return { field, row, input, get: () => input.checked !== inv, set: (v) => { input.checked = v !== inv; } };
  }
  const row = document.createElement('div');
  row.className = 'settings-row';
  const label = document.createElement('label');
  label.htmlFor = id;
  label.textContent = field.label;
  row.append(label);
  if (field.type === 'choice') {
    const input = document.createElement('select');
    input.id = id;
    input.append(...field.options.map((o) => new Option(o.label, String(o.value))));
    row.append(input);
    return { field, row, input, get: () => Number(input.value), set: (v) => { input.value = String(v); } };
  }
  // A slider; `values` maps its positions to values (Diffusion ratio: 0.001, 0.01 ... 0.05)
  const input = document.createElement('input');
  input.type = 'range';
  input.id = id;
  Object.assign(input, { min: field.min, max: field.max, step: field.step });
  const output = document.createElement('output');
  output.htmlFor = id;
  const get = () => (field.values ? field.values[Number(input.value)] : Number(input.value));
  input.addEventListener('input', () => { output.textContent = String(get()); });
  row.append(input, output);
  const set = (v) => {
    input.value = String(field.values ? field.values.indexOf(v) : v);
    output.textContent = String(v);
  };
  return { field, row, input, get, set };
}

function buildSettings(tabs) {
  const controls = new Map();
  const tabButtons = tabs.map((tab, i) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.setAttribute('role', 'tab');
    btn.textContent = tab.title;
    btn.addEventListener('click', () => selectSettingsTab(i));
    return btn;
  });
  const panels = tabs.map((tab) => {
    const panel = document.createElement('div');
    panel.setAttribute('role', 'tabpanel');
    for (const group of tab.groups) {
      const section = document.createElement('section');
      section.className = 'settings-group';
      if (group.title) {
        const h = document.createElement('h4');
        h.textContent = group.title;
        section.append(h);
      }
      const box = document.createElement('div');
      box.className = group.fields.every((f) => f.type === 'check') ? 'settings-checks' : 'settings-rows';
      for (const field of group.fields) {
        const control = buildControl(field);
        controls.set(field.key, control);
        box.append(control.row);
      }
      section.append(box);
      panel.append(section);
    }
    return panel;
  });
  const stack = document.createElement('div');
  stack.className = 'tab-stack'; // one size for all tabs
  stack.append(...panels);
  $('settings-tabs').replaceChildren(...tabButtons);
  $('settings-body').replaceChildren(stack);
  return { tabButtons, panels, controls };
}

function selectSettingsTab(index) {
  settingsTab = index;
  settingsForm.tabButtons.forEach((btn, i) => btn.setAttribute('aria-selected', String(i === index)));
  settingsForm.panels.forEach((panel, i) => panel.classList.toggle('tab-off', i !== index));
  $('settings-body').scrollTop = 0;
}

// Fields enabled (or, with `hide`, shown) only while another field has given values.
function updateSettingsState() {
  const { controls } = settingsForm;
  for (const c of controls.values()) {
    const when = c.field.when;
    const on = !when || when.values.includes(controls.get(when.key).get());
    c.input.disabled = !on || Boolean(c.field.readonly);
    c.row.classList.toggle('is-disabled', c.input.disabled);
    if (c.field.hide) c.row.hidden = !on;
  }
}

function setSettingsValues(values) {
  for (const [key, control] of settingsForm.controls) {
    if (key in values) control.set(values[key]);
  }
  updateSettingsState();
}

function collectSettings() {
  const values = {};
  for (const [key, control] of settingsForm.controls) {
    if (!control.field.readonly) values[key] = control.get();
  }
  return values;
}

async function openSettings() {
  const data = await api.settings();
  settingsForm ??= buildSettings(data.tabs);
  setSettingsValues(data.values);
  selectSettingsTab(settingsTab);
  $('settings-note').textContent = '';
  if (!settingsDialog.open) settingsDialog.showModal();
}

async function saveSettings(restart) {
  try {
    const st = await api.saveSettings(collectSettings(), restart);
    setSettingsValues(st.settings);
    renderStatus(st);
    $('settings-note').textContent = st.message;
  } catch (e) {
    if (e.status === 401) {
      settingsDialog.close();
      askPassword(true);
    } else {
      messageBox('World settings', e.message);
    }
  }
}

$('settings-body').addEventListener('input', () => {
  updateSettingsState();
  $('settings-note').textContent = '';
});
$('settings-apply').addEventListener('click', () => saveSettings(false));
$('settings-restart').addEventListener('click', () => saveSettings(true));
$('settings-close').addEventListener('click', () => settingsDialog.close());

const live = connectLive({
  hello: () => ({ restore: helloState(), show: showState() }),
  onOpen() {
    liveOpen = true;
    setConnection(true);
    live.send({ type: 'visible', on: !document.hidden });
    live.send({ type: 'zoom', vis: 'v2' }); // a view restored from an older page may say v1
  },
  onClose() {
    liveOpen = false;
    setConnection(false);
  },
  onMessage,
  onPicture,
  onBytes: (kind, n) => net?.onBytes(kind, n),
});

initRole();
