// Smooth play of the zoom packets (user decision, 2026-10-14). The network brings them
// unevenly, and the cells would hurry and stop in turn: each packet is shown at the time
// the server took its window (`at` in its header, the server's clock) plus a delay the
// same for all, a little more than the latest packets took to come, so that they are in
// time (one that takes longer than all of them is shown when it comes). The delay grows
// at once when it has to and shrinks gradually (a sudden change would be a short step;
// the page coming up late at first is soon forgotten); it is at most twice the time
// between packets (under SYNC a packet is ready when its iteration ends, and iterations of
// a full world vary by about that much) and MOST_MS. A packet of another window (moved
// or resized) is shown at once and the older ones are dropped, so that dragging the zoom
// does not lag. The zoom is that much behind the world picture and the stats; nobody
// notices. A packet that came in time but is shown after it (the page was busy drawing)
// is shown as of its time, so the animations keep the beat; one that came late, as of
// when it came.

const SPREAD_OF = 40;     // packets the travel times are looked at over
const MARGIN_MS = 15;
const MOST_MS = 1000;
const RESERVE = 2;        // the delay is at most this many times between packets
// the delay shrinks per packet by this share of what it has too much, at least SHRINK of
// the time between packets
const SHRINK_SHARE = 0.1;
const SHRINK = 0.02;
const GAP_WEIGHT = 0.3;   // of the newest gap in the average time between packets
const MOST_QUEUED = 8;    // more are shown at once, oldest first

export class Playout {
  // show(header, bytes, when): draws a packet as of `when` (performance.now())
  constructor(show) {
    this.show = show;
    this.queue = [];      // { due, header, bytes }, in order
    this.travel = [];     // the page's clock at arrival minus `at`, of the last packets
    this.offset = null;   // a packet is shown at `at` + offset (the page's clock)
    this.gap = 0;         // between packets by `at`, ms, averaged
    this.lastAt = null;
    this.lastDue = 0;
    this.shownAt = 0;     // as of when the last packet was shown
    this.where = null;    // the window of the last packet
    this.timer = 0;
    this.delay = 0;       // how much later than the quickest packet they are shown, ms
  }

  push(header, bytes) {
    const now = performance.now();
    const where = `${header.x0},${header.y0},${header.w},${header.h}`;
    const moved = where !== this.where;
    this.where = where;
    if (header.at == null) { // no time to play it by
      this.flush();
      this.shownAt = now;
      this.show(header, bytes, now);
      return;
    }
    if (this.lastAt !== null && header.at > this.lastAt) {
      const g = header.at - this.lastAt;
      this.gap = this.gap ? this.gap + (g - this.gap) * GAP_WEIGHT : g;
    }
    this.lastAt = header.at;
    const travel = now - header.at;
    this.travel.push(travel);
    if (this.travel.length > SPREAD_OF) this.travel.shift();
    const quickest = Math.min(...this.travel);
    const most = quickest + Math.min(this.gap ? this.gap * RESERVE : MOST_MS, MOST_MS);
    const want = Math.min(Math.max(...this.travel), most) + MARGIN_MS;
    if (this.offset === null || want > this.offset) {
      this.offset = want; // later: at once
    } else if (this.offset > want) { // sooner: gradually
      const less = Math.max((this.offset - want) * SHRINK_SHARE, this.gap * SHRINK);
      this.offset = Math.max(want, this.offset - less);
    }
    this.delay = this.offset - quickest;
    if (moved) { // another window: at once, the older ones are of no use
      this.drop();
      this.lastDue = now;
      this.shownAt = now;
      this.show(header, bytes, now);
      return;
    }
    const due = Math.max(header.at + this.offset, this.lastDue);
    this.lastDue = due;
    this.queue.push({ due: Math.max(due, now), header, bytes }); // came late: as of now
    while (this.queue.length > MOST_QUEUED) this.showFirst();
    this.release();
  }

  // Forget everything (the page hid, the zoom closed): the next packet comes at once.
  clear() {
    this.drop();
    this.where = null;
    this.lastAt = null;
  }

  // the packets that are due, then wait for the next one
  release() {
    clearTimeout(this.timer);
    const now = performance.now() + 2;
    while (this.queue.length && this.queue[0].due <= now) this.showFirst();
    if (this.queue.length) this.timer = setTimeout(() => this.release(), this.queue[0].due - now);
  }

  // the oldest packet, as of its time, even if the page was too busy to show it then
  showFirst() {
    const { due, header, bytes } = this.queue.shift();
    this.shownAt = Math.max(Math.min(due, performance.now()), this.shownAt); // never before the last
    this.show(header, bytes, this.shownAt);
  }

  flush() {
    clearTimeout(this.timer);
    while (this.queue.length) this.showFirst();
  }

  drop() {
    clearTimeout(this.timer);
    this.queue = [];
  }
}
