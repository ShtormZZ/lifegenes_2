// Admin: the traffic this page receives and how fast the server answers, for the
// Performance card. A point every NET_POINT_MS for the last NET_CAPACITY points (30 min),
// kept in this tab only (user decisions, 2026-10-07).
//
// Traffic: the WebSocket messages as the page gets them, unpacked (the browser does not
// tell their compressed size: the WebP pictures hardly shrink, the zoom, stats and status
// do 3-5 times), and the HTTP answers as they came over the network (Resource Timing).
// Response time: a ping over the WebSocket every PING_MS, answered after whatever the
// server is sending at the time; and the delay of each picture from the server sending it
// to the page drawing it, on the server's clock as the pings estimate it.

export const NET_POINT_MS = 5000;
export const NET_CAPACITY = 360;
const PING_MS = 2000;
const PING_LOST_MS = 30000;   // a ping without a pong by then is forgotten
const CLOCK_SAMPLES = 16;     // pongs kept to estimate the server's clock

export const TRAFFIC_KINDS = ['world', 'zoom', 'stats', 'other', 'http'];

const now = () => performance.timeOrigin + performance.now(); // ms since the epoch

function median(values) {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

// send(msg): sends over the WebSocket; onPoint(): called after each new point.
export function createNetStats({ send, onPoint }) {
  const bytes = new Map(TRAFFIC_KINDS.map((k) => [k, 0]));
  let total = 0;                // bytes since the start
  const startedAt = now();
  let pointAt = performance.now();
  let rtts = [];                // of this point
  let delays = [];
  const pending = new Map();    // ping id -> performance.now() when sent
  let nextId = 1;
  const clock = [];             // [{ rtt, offset }]: offset = server clock - ours
  const hist = { traffic: [], latency: [], capacity: NET_CAPACITY, every: NET_POINT_MS };

  const add = (kind, n) => {
    bytes.set(kind, bytes.get(kind) + n);
    total += n;
  };

  // the offset of the pong that came back fastest: its halves were the most even
  const offset = () => {
    let best = null;
    for (const c of clock) if (!best || c.rtt < best.rtt) best = c;
    return best?.offset ?? null;
  };

  const push = (rows, row) => {
    rows.push(row);
    if (rows.length > NET_CAPACITY) rows.shift();
  };

  function point() {
    const t = performance.now();
    const secs = Math.max((t - pointAt) / 1000, 0.001);
    pointAt = t;
    push(hist.traffic, TRAFFIC_KINDS.map((k) => bytes.get(k) / 1024 / secs));
    for (const k of TRAFFIC_KINDS) bytes.set(k, 0);
    push(hist.latency, [median(rtts), rtts.length ? Math.max(...rtts) : null, median(delays)]);
    rtts = [];
    delays = [];
    for (const [id, sent] of pending) if (t - sent > PING_LOST_MS) pending.delete(id);
    performance.clearResourceTimings(); // the observer has them; the buffer holds ~250
    onPoint?.();
  }

  function ping() {
    if (document.hidden) return;
    const id = nextId++;
    pending.set(id, performance.now());
    send({ type: 'ping', id });
  }

  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) add('http', e.transferSize || 0);
  }).observe({ type: 'resource' });
  setInterval(point, NET_POINT_MS);
  setInterval(ping, PING_MS);

  return {
    hist,
    totalBytes: () => total,
    since: () => startedAt,
    // a WebSocket message of `kind` ('world', 'zoom', 'stats', 'other') of `n` bytes
    onBytes(kind, n) {
      add(TRAFFIC_KINDS.includes(kind) ? kind : 'other', n);
    },
    onPong(msg) {
      const sent = pending.get(msg.id);
      if (sent == null) return;
      pending.delete(msg.id);
      const rtt = performance.now() - sent;
      rtts.push(rtt);
      // the server's clock was msg.t about half way back
      clock.push({ rtt, offset: msg.t - (now() - rtt / 2) });
      if (clock.length > CLOCK_SAMPLES) clock.shift();
    },
    // a picture the server sent at its time `t` is drawn now
    pictureShown(t) {
      const off = offset();
      if (t == null || off == null) return;
      delays.push(Math.max(0, now() - (t - off)));
    },
  };
}
