// Zoom window v2: the cells are drawn here, in the browser, from the records the server
// sends (backend zoom2.py: CELL_DTYPE, row by row, the window with a 1-cell border),
// and animated with requestAnimationFrame between packets. Not in Delphi; the page shows
// only this look (Delphi's frames, v1, are drawn by the server for its tools).
//
// What a cell shows:
//   size - mass (1 tiny, 10 medium, 20 the largest);  colour - food type, muted; an
//     omnivore: its main food's, and its extra food's on the smaller part, about a third
//     of the body at the bottom right;
//   brightness - energy (almost black without it), for the body and everything inside;
//   membrane - thin while young, thick when adult; redder as health (Life / Mass) drops;
//     coloured by chemical protection (DNA[6]): CO yellow, O blue, BIOD magenta, CO+O
//     yellow and blue segments, everything white; pale for a partial protection, bright
//     with a glow for a full one (200);
//   small spikes all round the membrane - protection against predators (bone) or viruses
//     (teal), both: in turn; from the child module while young (1, 2), from the adult
//     modules once adult (3, 26): a child module's protection ends at adulthood;
//   thin white tentacles all round, waving slowly - a collective module (child 15, 16
//     while young; adult 37, 38, 39, 42, 63, 64, 70, 71 once adult);
//   reddish grey cracks bending from the membrane to the centre - more, longer and less
//     transparent as health drops;
//   inside - the child module (young cell) or up to two adult modules; they drift a little
//     while the cell stands still;
//   two small circles at the top - the all-time modules (DNA[8], DNA[9]), when present;
//   eyes - small circles on the membrane, one per sensor that is not disabled (from mass
//     4): 1 at the bottom, 2 at the bottom left and right (90° apart), 3 at 120°, 4 at 90°;
//   weapons in front, out of the membrane: a predator (and a small predator) two red
//     mandibles, a parasite one red spike; smaller at the side of their adult module: the
//     killer (35) mandibles, the parasite (57) and the energy vampire (48) a red spike,
//     the poisons (19, 20) and the guard (71) a green spike, the scavengers (55, 56) three
//     small spikes; as bright as the body (energy);
//   the inside, the eyes and the weapons turn where the cell goes (Delphi's cellv): the
//   cell is drawn going down (eyes in front, the all-time modules at its back); going left
//   it turns 90° clockwise, right 90° counter-clockwise, up 180°. Without a move it stays
//   turned as it was; a newborn faces away from its parent. A cell that attacked without
//   moving turns to its victim first, then strikes with the weapon it attacked with (the
//   food's attack is shown before a module's);
//   growth - the size goes from one mass to the next over the time between packets;
//   red dots in random places - it was attacked (5) or hit this time (10);  tail - it moved (points where it came from, wiggles);
//   glow - it sent a message;  and short animations of moving, birth (with a light trail
//   from the parent), attack, infection and death. The events of a packet do not all start
//   at once: each cell's a little later or sooner, and one lasts at least ~0.6 s even when
//   the packets come faster (no flashing over the whole window several times a second).

// CELL_DTYPE byte offsets
const STRIDE_DEFAULT = 20;
const O_FLAGS = 0; const O_FOOD = 1; const O_MASS = 2; const O_LIFE = 3; const O_ENERGY = 4;
const O_MOD0 = 6; const O_MOD1 = 7; const O_MOD2 = 8; const O_EV = 10;
const O_DIR1 = 11; const O_DIR2 = 12; const O_KIND = 13; const O_R = 14;
const O_PROT = 17; const O_AT1 = 18; const O_AT2 = 19; const O_FACE = 20; const O_SENSORS = 21;

export const F = { ALIVE: 1, NEW: 2, MATURE: 4, ATTACKED: 8, VIRUS: 16, LOWLIFE: 32, MEMORY: 64, OLD: 128 };
export const EV = { MOVE: 1, BORN: 2, ATTACK: 4, HIT: 8, INFECT: 16, INFECTED: 32, MSG: 64, DIED: 128 };
// Delphi's pos: 1 up, 2 down, 3 left, 4 right
const DIRS = [[0, 0], [0, -1], [0, 1], [-1, 0], [1, 0]];
// how the inside of a cell is turned for each direction (drawn going down; canvas
// angles are clockwise): up 180°, down 0, left 90° clockwise, right 90° counter-clockwise
const FACE_ANGLE = [0, Math.PI, 0, Math.PI / 2, -Math.PI / 2];
const OPPOSITE = [0, 2, 1, 4, 3];

// Delphi BIOCOLOR_* (food types 0..6), the omnivores 7..12 (2026-10-17) and the Doomsday
// viruses (13, Delphi's 7); /api/info sends the same tables
const FOOD_RGB = [[20, 200, 20], [180, 200, 20], [20, 160, 250], [220, 20, 20],
  [150, 20, 20], [160, 30, 250], [220, 90, 20], [20, 200, 80], [120, 200, 20], [20, 83, 250],
  [233, 30, 250], [20, 237, 250], [87, 30, 250], [0, 40, 20]];
const FOOD_VIRUS = 13;
// The omnivores 7..12: [main food, extra food] (constants.OMNI_MAIN, OMNI_EXTRA); /api/info
// sends the same table (user decision, 2026-10-17)
const OMNI_FIRST = 7;
const OMNI_FOODS = [[0, 5], [1, 2], [2, 5], [5, 2], [2, 1], [5, 0]];
// The extra food's part of an omnivore: beyond a chord this far from the centre (radii), ~31 %
const EXTRA_CUT = 0.3;
const VIRUS_RGB = [0, 220, 190];

// Chemical protection (DNA[6], LifeThreads Iteration): what from, and whether it is full
// (Def* = 200) or a few points over BioDef. 0 and values over 10: none.
const P_CO = [255, 225, 40];
const P_O = [40, 125, 255];
const P_BIOD = [255, 70, 235];
const P_ALL = [250, 250, 255];
const PROTECTION = [null,
  [[P_CO], false], [[P_O], false], [[P_CO, P_O], false], [[P_BIOD], false], [[P_ALL], false],
  [[P_CO], true], [[P_O], true], [[P_CO, P_O], true], [[P_BIOD], true], [[P_ALL], true]];
const DAMAGE_RGB = [235, 45, 35];
const DAMAGE_LINE_RGB = '95, 40, 42'; // the health lines: reddish grey

// Weapons: what an attack was made with (zoom2.py W_*, the attack kind) and what a cell
// carries: its food type, main size, or an adult module, smaller.
const W = { EAT: 1, BITE: 2, POISON: 3, KILLER: 4, SCAVENGER: 5, PARASITE: 6 };
const MOD_WEAPON = { 19: W.POISON, 20: W.POISON, 71: W.POISON, 35: W.KILLER,
  55: W.SCAVENGER, 56: W.SCAVENGER, 48: W.PARASITE, 57: W.PARASITE };
const WEAPON_RED = [200, 18, 22];
const WEAPON_GREEN = [70, 215, 45];
const WEAPON_BONE = [235, 220, 185];
const WEAPON = { // [shape, colour, size]
  [W.EAT]: ['mandibles', WEAPON_RED, 1],
  [W.BITE]: ['spike', WEAPON_RED, 1],
  [W.POISON]: ['spike', WEAPON_GREEN, 0.9],
  [W.KILLER]: ['mandibles', WEAPON_RED, 0.9],
  [W.SCAVENGER]: ['spikes', WEAPON_BONE, 0.9],
  [W.PARASITE]: ['spike', WEAPON_RED, 0.9],
};
// the burst where the blow lands
const STRIKE_RGB = { [W.EAT]: [230, 95, 75], [W.BITE]: [230, 125, 80], [W.POISON]: [95, 210, 100],
  [W.KILLER]: [230, 95, 75], [W.SCAVENGER]: [225, 205, 165], [W.PARASITE]: [230, 125, 80] };

// The weapons of cell c, each {w, at}: `at` - where on the front, radians from its middle
// (positive: the left side of a cell going down, where gene 14's module is drawn). The
// food's weapon is in the middle, a module's at its side; a virus has none.
function weaponsOf(c) {
  const list = [];
  if (c.flags & F.VIRUS) return list;
  const food = c.food === 3 || c.food === 6 ? W.EAT : c.food === 4 ? W.BITE : 0;
  if (food) list.push({ w: food, slot: 0, at: 0 });
  if (c.flags & F.MATURE) {
    const w1 = MOD_WEAPON[c.mods[1]];
    const w2 = c.mods[2] !== c.mods[1] ? MOD_WEAPON[c.mods[2]] : undefined;
    const side = food ? 0.9 : (w1 && w2 ? 0.5 : 0);
    if (w1) list.push({ w: w1, slot: 1, at: side });
    if (w2) list.push({ w: w2, slot: 2, at: -side });
  }
  return list;
}

// Protection shown as spikes round the membrane (helpers.DNA_IsAntiPredator,
// DNA_IsAntiVirus): against predators (and poison), child module 1 or adult module 3;
// against viruses, child module 2 or adult module 26. A child module works only while the
// cell is young (user decision, 2026-10-14).
const ARMOR = { PREDATOR: 1, VIRUS: 2 };
const ARMOR_RGB = { [ARMOR.PREDATOR]: [235, 220, 185], [ARMOR.VIRUS]: VIRUS_RGB };
const ARMOR_SPIKES = 14;

function armorOf(c) {
  if (c.flags & F.VIRUS) return 0;
  const has = (m) => (c.flags & F.MATURE ? c.mods[1] === m || c.mods[2] === m : false);
  const child = c.flags & F.MATURE ? 0 : c.mods[0];
  return (has(3) || child === 1 ? ARMOR.PREDATOR : 0) | (has(26) || child === 2 ? ARMOR.VIRUS : 0);
}

// Collective modules, shown as tentacles (life._has_collective_module and the child
// modules 15, 16); as with protection, a child module counts only while the cell is young
// (user decision, 2026-10-14).
const COLLECTIVE_ADULT = new Set([37, 38, 39, 42, 63, 64, 70, 71]);
const COLLECTIVE_CHILD = new Set([15, 16]);
const TENTACLES = 9;
const TENTACLE_RGB = [240, 242, 245];

function collectiveOf(c) {
  if (c.flags & F.VIRUS) return false;
  if (c.flags & F.MATURE) return COLLECTIVE_ADULT.has(c.mods[1]) || COLLECTIVE_ADULT.has(c.mods[2]);
  return COLLECTIVE_CHILD.has(c.mods[0]);
}

// All-time modules (DNA[8], DNA[9]; cellinfo._alltime_module_text), a colour per kind
export function alltimeRgb(v) {
  if (v >= 1 && v <= 20) return [255, 210, 60];    // extra lifetime
  if (v === 21 || v === 22) return [255, 90, 120]; // rapid healing
  if (v >= 23 && v <= 32) return [255, 150, 50];   // energy accumulation before birth
  if (v >= 33 && v <= 38) return [120, 255, 90];   // rapid reproduction
  if (v >= 39 && v <= 41) return [60, 230, 190];   // mature mass reduction
  if (v >= 42 && v <= 45) return [170, 120, 255];  // shock resistance
  if (v >= 46 && v <= 50) return [90, 200, 255];   // movement discount
  if (v >= 51 && v <= 53) return [225, 225, 225];  // mutation resistance
  if (v >= 54 && v <= 58) return [210, 160, 100];  // mass maintenance discount
  if (v >= 59 && v <= 62) return [245, 130, 245];  // energy accumulation (with memory)
  if (v === 63) return [0, 255, 255];              // free sensors
  if (v === 64) return [150, 110, 70];             // cuckoo
  return null;
}

// The colours of what the cell shows, for the legends of the Current Cell Info window
export const PART_RGB = { co: P_CO, o: P_O, biod: P_BIOD, all: P_ALL,
  predator: ARMOR_RGB[ARMOR.PREDATOR], virus: VIRUS_RGB, poison: WEAPON_GREEN };

const mix = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
const dim = (rgb, k) => rgb.map((v) => Math.round(v * k));
const rgba = ([r, g, b], a = 1) => `rgba(${r}, ${g}, ${b}, ${a})`;

// Animation lengths follow the tempo: the time between packets, measured (the page's
// interval, or more when the world is slower). A move takes all of it, so the cells go
// on moving until the next packet instead of jumping and standing still. The rest take a
// share of it, up to a limit.
const PERIOD_MS = 500;      // until measured
const PERIOD_MIN_MS = 80;
const PERIOD_MAX_MS = 2000;
const PERIOD_GAP_MS = 3000; // a longer gap is a pause, not the tempo
const PERIOD_WEIGHT = 0.3;  // of the newest gap in the average
const ANIM_SHARE = 0.95;    // the animations end a little before the next packet
const TEMPO = { // [share of the time, limit ms]
  move: [1, Infinity],
  turn: [0.6, 800],
  grow: [1, Infinity], // a cell that grows packet after packet grows on without stops
};
// Events (birth, attack, infection, hit, message, death) do not start with the packet all
// together: each cell's starts up to `jitter` later (half the time between packets, within
// JITTER), so a packet does not flash over the whole window at once. An event lasts at
// least its least length, even when the packets come faster: then it goes on over the
// next packets and does not start again while it lasts. Hits, attack marks, infected
// membranes and messages last on while they keep coming, fading in and out.
const JITTER = [250, 700];
const FX = { // [share of the time between packets, least ms, most ms]
  aim: [0.35, 250, 450], // an attacker turns to its victim, then strikes
  birth: [0.8, 600, 900],
  trail: [1, 800, 1600], // the light trail of a birth
  attack: [0.7, 600, 700],
  strike: [1, 700, 1000],
  infect: [0.95, 600, 1000],
  death: [0.95, 700, 1000],
};
const HIT_MS = 1400;   // red dots after the last hit
const MARK_MS = 800;   // ... after the attack flag
const FADE_IN_MS = 250;
const FADE_OUT_MS = 700;
const DOTS_MS = 1100;  // the red dots move to new places this often, each cell at its own time
const GLOW_MS = 1500;  // the glow after the last message
const MAX_CANVAS_PX = 16e6;

// Background: the substances (0..40 per channel) plus white sunlight, up to +30% of white
// at light 12 and more; no light, no change.
const SUN_FULL = 12;
const SUN_WHITE = 0.3 * 255;

function lengths(period) {
  const d = period * ANIM_SHARE;
  const len = Object.fromEntries(Object.entries(TEMPO).map(([k, [share, max]]) => [k, Math.min(d * share, max)]));
  for (const [k, [share, least, most]] of Object.entries(FX)) len[k] = clamp(d * share, least, most);
  len.jitter = clamp(d * 0.5, JITTER[0], JITTER[1]);
  return len;
}

// A cell as it stood, without its events: a dying cell looks so until it dies (`angle`,
// `size`: how it was drawn, carry).
function standing(c, angle, size) {
  return { ...c, ev: 0, from: undefined, fx: {}, ghost: undefined, angle, angle0: angle,
    turnFrom: 0, turnLen: 1, wasStill: true, mass0: size };
}

// eyes: where they sit on the membrane, clockwise from the bottom, by the number of sensors
const EYES = [[], [0], [-45, 45], [0, 120, 240], [-45, 45, 135, 225]]
  .map((list) => list.map((deg) => [-Math.sin(deg * Math.PI / 180), Math.cos(deg * Math.PI / 180)]));
const EYE_RGB = [235, 240, 225];
const EYES_FROM_MASS = 4;
// body lightness without energy and with the most of it
const L_MIN = 0.07;
const L_MAX = 0.57;
const MEMORY_RGB = [245, 130, 245];
// modules drift inside a cell standing still: this far (of the radius), coming back in
const DRIFT = 0.07;
const DRIFT_IN_MS = 700;
const TRAIL_RGB = '215, 212, 195'; // the trail of a birth

const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const easeOut = (p) => 1 - (1 - p) ** 3;
// moves and turns: soft at both ends, but not to a stop, so a cell that moves packet
// after packet only slows down a little between them
const easeMove = (p) => 0.3 * p + 0.7 * (0.5 - 0.5 * Math.cos(Math.PI * p));
const easeOutBack = (p) => { const c = 1.7; return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2; };

function rgbToHsl([r, g, b]) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b); const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  let h;
  if (max === r) h = (g - b) / d + (g < b ? 6 : 0);
  else if (max === g) h = (b - r) / d + 2;
  else h = (r - g) / d + 4;
  return [h * 60, s, l];
}

const hsl = (h, s, l, a = 1) => `hsla(${h.toFixed(1)}, ${(s * 100).toFixed(1)}%, ${(l * 100).toFixed(1)}%, ${a})`;

// The body's fill: lit from the top left, darker to the membrane (L: its lightness).
function bodyGradient(g, m, rq, h, s, L) {
  const grad = g.createRadialGradient(m - rq * 0.35, m - rq * 0.4, rq * 0.1, m, m, rq);
  grad.addColorStop(0, hsl(h, s, Math.min(L * 1.35 + 0.06, 0.9)));
  grad.addColorStop(0.65, hsl(h, s, L));
  grad.addColorStop(1, hsl(h, s * 0.9, Math.max(L - 0.1, 0.03)));
  return grad;
}

// A small deterministic hash: the same cell keeps the same cracks, dots and phase.
function hash(x, y, k = 0) {
  let n = (x * 374761393 + y * 668265263 + k * 2147483647) | 0;
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
}

export class CellsView {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.bg = document.createElement('canvas');
    this.bgCtx = this.bg.getContext('2d');
    this.sprites = new Map();
    this.cells = [];
    this.packet = null;
    this.t0 = 0;
    this.serial = 0; // packets so far
    this.selected = null;
    this.running = false;
    this.food = FOOD_RGB.map(rgbToHsl);
    this.omni = OMNI_FOODS;
    this.modules = null;
    this.frameMs = 0; // measured drawing time, for the lab page
    this.detail = false; // Current Cell Info: fit the selected cell inside its frame
    // the cell upright (going down), its modules still and not breathing: for the labelled
    // picture of the Current Cell Info window (anatomyParts)
    this.anatomy = false;
    this.period = PERIOD_MS; // between packets, ms: the average of the measured gaps
    this.lastAt = 0; // when the last packet came
    this.len = lengths(this.period); // animation lengths of the current packet
    this.resize();
  }

  // The expected time between packets, ms (the page's interval): measuring starts from it.
  setPeriod(ms) {
    this.period = clamp(ms, PERIOD_MIN_MS, PERIOD_MAX_MS);
    this.lastAt = 0; // the gap before the next packet was under the old one
  }

  // colours from /api/info: { food: [[r, g, b] x 14], module: [[r, g, b] ...],
  // omni: [[main, extra] x 6] }
  setPalette(colors) {
    if (colors?.food) this.food = colors.food.map(rgbToHsl);
    if (colors?.module) this.modules = colors.module;
    if (colors?.omni) this.omni = colors.omni;
    this.sprites.clear();
  }

  // Canvas pixels: 2-3 per CSS pixel, fewer for a full screen zoom that would pass
  // MAX_CANVAS_PX (each frame copies the whole canvas).
  resize() {
    const w = Math.round(this.canvas.clientWidth || 384);
    const h = Math.round(this.canvas.clientHeight || w);
    const most = Math.sqrt(MAX_CANVAS_PX / (w * h));
    const ratio = Math.max(1, Math.min(clamp(Math.max(2, window.devicePixelRatio || 1), 2, 3), most));
    const cw = Math.round(w * ratio);
    const ch = Math.round(h * ratio);
    if (this.canvas.width !== cw || this.canvas.height !== ch) {
      this.canvas.width = cw;
      this.canvas.height = ch;
      this.sprites.clear();
    }
  }

  // The selected cell, in world coordinates ({x, y}) or null.
  setSelected(sel) {
    this.selected = sel ? { x: sel.x, y: sel.y } : null;
  }

  // A packet: header {x0, y0, w, h, stride, sun}, bytes: w x h records, row by row;
  // sun: the light of each row (h values), none: dark. `now`: when it is shown (a little
  // earlier when the page was busy: its animations keep their beat, playout.js).
  update(header, bytes, now = performance.now()) {
    this.resize();
    const moved = this.packet && (this.packet.x0 !== header.x0 || this.packet.y0 !== header.y0);
    const gap = now - this.lastAt;
    if (this.lastAt && gap < PERIOD_GAP_MS) {
      this.period += (clamp(gap, PERIOD_MIN_MS, PERIOD_MAX_MS) - this.period) * PERIOD_WEIGHT;
    }
    this.lastAt = now;
    const carry = this.carry(now);
    this.packet = header;
    this.t0 = now;
    this.len = lengths(this.period);
    this.serial = (this.serial + 1) | 0; // new random places for the red dots
    this.animate = !moved; // after the window moved, no slides from the old places
    const stride = header.stride || STRIDE_DEFAULT;
    const { w, h } = header;
    // background: one pixel per cell, scaled up smoothly
    if (this.bg.width !== w || this.bg.height !== h) {
      this.bg.width = w;
      this.bg.height = h;
    }
    const img = this.bgCtx.createImageData(w, h);
    const light = Array.from({ length: h }, (_, ly) =>
      Math.round(SUN_WHITE * clamp((header.sun?.[ly] || 0) / SUN_FULL, 0, 1)));
    const cells = [];
    for (let i = 0; i < w * h; i += 1) {
      const o = i * stride;
      const white = light[(i - (i % w)) / w];
      img.data[i * 4] = bytes[o + O_R] + white;
      img.data[i * 4 + 1] = bytes[o + O_R + 1] + white;
      img.data[i * 4 + 2] = bytes[o + O_R + 2] + white;
      img.data[i * 4 + 3] = 255;
      const flags = bytes[o + O_FLAGS];
      const ev = bytes[o + O_EV];
      if (!(flags & F.ALIVE) && !(flags & F.NEW) && !(ev & EV.DIED)) continue;
      const lx = i % w;
      const ly = (i - lx) / w;
      // In Details the border contributes to the background only.
      if (this.detail && (lx !== 1 || ly !== 1)) continue;
      const c = {
        lx, ly, flags, ev,
        food: bytes[o + O_FOOD],
        mass: bytes[o + O_MASS],
        life: bytes[o + O_LIFE],
        energy: bytes[o + O_ENERGY] | (bytes[o + O_ENERGY + 1] << 8),
        mods: [bytes[o + O_MOD0], bytes[o + O_MOD1], bytes[o + O_MOD2]],
        moveDir: bytes[o + O_DIR1] & 15,
        parentDir: bytes[o + O_DIR1] >> 4,
        attackDir: bytes[o + O_DIR2] & 15,
        infectDir: bytes[o + O_DIR2] >> 4,
        attackKind: bytes[o + O_KIND] & 15,
        deathKind: bytes[o + O_KIND] >> 4,
        prot: stride > O_PROT ? bytes[o + O_PROT] : 0,
        at: stride > O_AT2 ? [bytes[o + O_AT1], bytes[o + O_AT2]] : [0, 0],
        sensors: stride > O_SENSORS ? Math.min(bytes[o + O_SENSORS], 4) : 0,
        seed: hash(header.x0 + lx, header.y0 + ly),
      };
      // the labelled picture: the cell at full size, so its modules and eyes show
      if (this.anatomy && c.mass < 20) {
        c.life = Math.round((c.life * 20) / Math.max(c.mass, 1));
        c.mass = 20;
      }
      c.weapons = weaponsOf(c);
      c.collective = collectiveOf(c);
      const moving = c.ev & EV.MOVE && c.moveDir;
      const [dx, dy] = moving ? DIRS[c.moveDir] : [0, 0];
      // how the cell was drawn a moment ago, where it was in the last packet
      const before = carry.get(`${header.x0 + lx - dx},${header.y0 + ly - dy}`);
      c.wasStill = before ? before.still : true;
      // grows (or shrinks) from the size it is drawn with; a newborn has its own animation
      if (before && !(ev & EV.BORN)) c.mass0 = before.size;
      c.fx = this.effects(c, before, now);
      this.turn(c, stride > O_FACE ? bytes[o + O_FACE] : 0, before);
      // where it slides from, in cells: the last move, and the rest of the last slide
      // when this packet came before it ended
      if (flags & F.ALIVE && !(ev & EV.BORN)) {
        const fx = -dx + (before ? before.dx : 0);
        const fy = -dy + (before ? before.dy : 0);
        if (fx || fy) c.from = [fx, fy];
      }
      cells.push(c);
    }
    this.bgCtx.putImageData(img, 0, 0);
    if (this.animate) {
      this.landings(cells);
      // deaths of the last packets still going on stay (none of them in this one)
      const died = new Set(cells.filter((c) => c.fx.death).map((c) => `${c.lx},${c.ly}`));
      for (const o of this.cells) {
        if (!(o.flags & F.ALIVE) && o.fx?.death?.end > now && !died.has(`${o.lx},${o.ly}`)) cells.push(o);
      }
    }
    this.cells = cells;
    this.start();
  }

  // The events of cell c as effects with their own times (ms, like performance.now()): those
  // of this packet, starting up to len.jitter late, and those of the cell's last packet
  // still going on (`before`: carry). An effect going on does not start again; the lasting
  // ones (hit, infected, message) last on. Births, attacks, infections and deaths only
  // while animating (not after the window moved).
  effects(c, before, now) {
    const fx = {};
    const len = this.len;
    const at = this.animate
      ? now + hash(this.packet.x0 + c.lx, this.packet.y0 + c.ly, this.serial) * len.jitter : now;
    const fresh = (e) => ({ ...e, serial: this.serial });
    if (this.animate) {
      if (before?.fx && !(c.ev & EV.BORN)) {
        for (const [k, e] of Object.entries(before.fx)) if (e.end > now) fx[k] = e;
      }
      if (c.ev & EV.BORN && !fx.born) {
        fx.born = fresh({ at, end: at + len.birth, dir: c.parentDir });
        fx.trail = fresh({ at, end: at + len.trail, dir: c.parentDir });
      }
      if (c.ev & EV.ATTACK && c.attackDir && !fx.attack) {
        fx.attack = fresh({ at, blow: at, end: at + len.attack, strikeEnd: at + len.strike,
          dir: c.attackDir, kind: c.attackKind, aim: !(c.ev & EV.MOVE) });
      }
      if (c.ev & EV.INFECT && c.infectDir && !fx.infect) {
        fx.infect = fresh({ at, end: at + len.infect, dir: c.infectDir });
      }
      if (c.ev & EV.DIED && !fx.death) {
        fx.death = fresh({ at, end: at + len.death, kind: c.deathKind });
        if (before?.cell) c.ghost = standing(before.cell, before.angle, before.size);
      }
    } else if (before?.fx) { // the lasting ones go on
      for (const k of ['hit', 'infected', 'msg']) if (before.fx[k]?.end > now) fx[k] = before.fx[k];
    }
    // lasting: a new one extends one going on (a copy: that one is the last packet's)
    const last = (k, ms, extra = {}) => {
      const e = fx[k];
      fx[k] = e ? { ...e, ...extra, end: Math.max(e.end, at + ms) } : fresh({ at, end: at + ms, ...extra });
    };
    const hit = Boolean(c.ev & EV.HIT);
    if (hit || c.flags & F.ATTACKED) last('hit', hit ? HIT_MS : MARK_MS, { strong: hit || Boolean(fx.hit?.strong) });
    if (c.ev & EV.INFECTED) last('infected', HIT_MS);
    if (c.ev & EV.MSG && c.flags & F.ALIVE) last('msg', GLOW_MS);
    return fx;
  }

  // A victim is hit, killed or infected when the blow (or the infection) reaches it, not at
  // its own time: its new effects move there.
  landings(cells) {
    const at = new Map(cells.map((c) => [`${c.lx},${c.ly}`, c]));
    const land = (c, dir, t, kinds) => {
      const [dx, dy] = DIRS[dir];
      const v = at.get(`${c.lx + dx},${c.ly + dy}`);
      for (const k of kinds) {
        const e = v?.fx[k];
        if (e?.serial !== this.serial) continue;
        const d = e.end - e.at;
        e.at = t;
        e.end = t + d;
      }
    };
    for (const c of cells) {
      const a = c.fx.attack;
      if (a?.serial === this.serial) land(c, a.dir, a.blow, ['hit', 'death']);
      const f = c.fx.infect;
      if (f?.serial === this.serial) land(c, f.dir, f.at + (f.end - f.at) * 0.6, ['infected']);
    }
  }

  // How each living cell of the current packet is drawn at `now`, by its world "x,y":
  // {dx, dy} - how far it still has to slide (cells), angle - how it is turned, target -
  // where it turns to, size - the mass its size is drawn for (sizeAt).
  carry(now) {
    const out = new Map();
    const pk = this.packet;
    if (!pk) return out;
    const age = now - this.t0;
    for (const c of this.cells) {
      if (!(c.flags & F.ALIVE)) continue;
      const [dx, dy] = this.animate ? this.slide(c, age, now) : [0, 0];
      out.set(`${pk.x0 + c.lx},${pk.y0 + c.ly}`, { dx, dy, angle: this.angleAt(c, age),
        target: c.angle, size: this.sizeAt(c, age), still: !(c.ev & EV.MOVE), cell: c, fx: c.fx });
    }
    return out;
  }

  // How far from its place the cell is drawn, in cells: sliding in from where it was
  // (c.from), or a newborn from its parent.
  slide(c, age, now) {
    const born = c.fx.born;
    if (born && !c.from) {
      if (!born.dir) return [0, 0];
      const q = 0.55 * (1 - easeOut(clamp((now - born.at) / (born.end - born.at), 0, 1)));
      const [dx, dy] = DIRS[born.dir];
      return [dx * q, dy * q];
    }
    if (!c.from) return [0, 0];
    const q = 1 - easeMove(clamp(age / this.len.move, 0, 1));
    return [c.from[0] * q, c.from[1] * q];
  }

  angleAt(c, age) {
    const t = age - (c.turnFrom || 0);
    const p = this.animate ? easeMove(clamp(t / (c.turnLen || this.len.turn), 0, 1)) : 1;
    return c.angle0 + (c.angle - c.angle0) * p;
  }

  // The mass the cell's size is drawn for (1..20, larger look the same): from the size it
  // was drawn with when the packet came (c.mass0) to its mass, evenly over the time
  // between packets (user decision, 2026-10-14).
  sizeAt(c, age) {
    const m = clamp(c.mass, 1, 20);
    if (c.mass0 === undefined || !this.animate) return m;
    return c.mass0 + (m - c.mass0) * clamp(age / this.len.grow, 0, 1);
  }

  // Where the cell is turned (c.angle) and where it turns from (c.angle0): to its victim
  // while it attacks without moving; else the direction of its planned or made move, or
  // of the move since the last packet; none: as it was turned (user decision, 2026-10-14;
  // Delphi turned it back down). A newborn turns from away from its parent; it does not
  // take the angle of a cell that was at its place. Nothing known (it came into the
  // window): turned already, or going down without a move. `before`: how it was drawn at
  // its last place (carry). An attacker turns when its attack starts and strikes after
  // the turn (fx.attack.blow); c.turnFrom: when the turn starts, ms after the packet.
  turn(c, face, before) {
    if (this.anatomy) {
      c.angle = 0;
      c.angle0 = 0;
      c.turnFrom = 0;
      c.turnLen = 1;
      return;
    }
    const a = c.fx.attack;
    const aim = Boolean(a?.aim && !(c.ev & EV.MOVE));
    let dir = face >= 1 && face <= 4 ? face : (c.ev & EV.MOVE ? c.moveDir : 0);
    if (aim) dir = a.dir;
    const born = Boolean(c.ev & EV.BORN);
    const last = born ? undefined : before;
    const away = born ? OPPOSITE[c.parentDir] || 0 : 0; // 0: going down
    const was = last ? last.target : FACE_ANGLE[away];
    c.angle = dir ? FACE_ANGLE[dir] : was;
    c.angle0 = last ? last.angle : born ? was : c.angle;
    // the short way round (a half turn goes clockwise)
    let d = c.angle - c.angle0;
    while (d > Math.PI + 1e-6) d -= 2 * Math.PI;
    while (d <= -Math.PI + 1e-6) d += 2 * Math.PI;
    c.angle0 = c.angle - d;
    c.turnFrom = 0;
    c.turnLen = this.len.turn;
    if (!aim) return;
    if (a.serial === this.serial) { // a new attack: turn, then strike
      c.turnFrom = a.at - this.t0;
      c.turnLen = this.len.aim;
      if (Math.abs(d) > 1e-3) {
        a.blow = a.at + this.len.aim;
        a.end = a.blow + this.len.attack;
        a.strikeEnd = a.blow + this.len.strike;
      }
    } else if (a.blow > this.t0) { // still turning: on until the blow
      c.turnLen = a.blow - this.t0;
    }
  }

  // How far the attack of cell c has gone (0..1) at `now`; null: no attack, or it is
  // not struck yet (still turning to its victim).
  attackP(c, now) {
    const a = c.fx.attack;
    if (!a || !this.animate || now < a.blow || now >= a.end) return null;
    return clamp((now - a.blow) / (a.end - a.blow), 0, 1);
  }

  start() {
    if (this.running) return;
    this.running = true;
    const loop = (now) => {
      if (!this.running) return;
      this.draw(now);
      this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  stop() {
    this.running = false;
    cancelAnimationFrame(this.raf);
  }

  clear() {
    this.stop();
    this.cells = [];
    this.packet = null;
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  // --- drawing -----------------------------------------------------------------------

  draw(now) {
    const start = performance.now();
    const { ctx, canvas, packet } = this;
    if (!packet) return;
    const inner = packet.w - 2;
    const step = canvas.width / inner; // distance between cell centres in canvas pixels
    const S = this.detail && this.cells.length ? this.detailSize(this.cells[0], step) : step;
    const age = now - this.t0;
    ctx.save();
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    // square cells from the top; the last row may be cut by the canvas
    ctx.drawImage(this.bg, 1, 1, inner, packet.h - 2, 0, 0, canvas.width, (packet.h - 2) * step);

    // cell centre of window cell (lx, ly); lx, ly = 1 is the first inside the border
    const cx = (lx) => (lx - 0.5) * step;
    const cy = (ly) => (ly - 0.5) * step;

    // under the cells: glows and birth trails
    for (const c of this.cells) {
      if (!(c.flags & F.ALIVE)) continue;
      if (c.fx.msg) this.drawGlow(c, cx(c.lx), cy(c.ly), S, now);
      if (c.fx.trail) this.drawBirthTrail(c, cx(c.lx), cy(c.ly), S, now);
    }
    for (const c of this.cells) {
      if (!(c.flags & F.ALIVE)) { // as it stood until it dies, then the death
        if (c.ghost && now < c.fx.death.at) this.drawCell(c.ghost, cx(c.lx), cy(c.ly), S, 1, age, now);
        else this.drawDeath(c, cx(c.lx), cy(c.ly), S, now);
        continue;
      }
      const born = c.fx.born;
      if (born && now < born.at) continue; // not born yet
      let x = cx(c.lx);
      let y = cy(c.ly);
      let scale = 1;
      if (this.animate) {
        const [sx, sy] = this.slide(c, age, now);
        x += sx * S;
        y += sy * S;
        if (born) scale = 0.15 + 0.85 * easeOutBack(clamp((now - born.at) / (born.end - born.at), 0, 1));
        const p = this.attackP(c, now);
        if (p !== null) {
          const [dx, dy] = DIRS[c.fx.attack.dir];
          const lunge = Math.sin(Math.PI * p) * S * 0.24;
          x += dx * lunge;
          y += dy * lunge;
        }
      }
      this.drawCell(c, x, y, S, scale, age, now);
    }
    // over the cells: what attacks and infections do to the neighbour
    if (this.animate) {
      for (const c of this.cells) {
        if (!(c.flags & F.ALIVE)) continue;
        if (c.fx.attack) this.drawStrike(c, cx(c.lx), cy(c.ly), S, now);
        if (c.fx.infect) this.drawInfection(c, cx(c.lx), cy(c.ly), S, now);
      }
    }
    this.drawSelection(S, now);
    ctx.restore();
    this.frameMs = performance.now() - start;
  }

  // mass 1: tiny, 10: medium, 20 and more: the largest (m: the mass from sizeAt)
  bodyRadius(m, S) {
    return S * (0.07 + 0.41 * ((clamp(m, 1, 20) - 1) / 19) ** 0.85);
  }

  // Keep a margin around the eyes and membrane, allowing for breathing in Current
  // condition. Long weapons and tentacles need more room. Small cells keep their size.
  detailSize(c, frame) {
    const r = this.bodyRadius(c.mass, 1) * (this.anatomy ? 1 : 1.035);
    let reach = r * 1.2;
    if (armorOf(c)) reach = Math.max(reach, r * 1.16 + 0.065);
    if (c.collective) reach = Math.max(reach, r * 1.38 + 0.065);
    if (c.weapons.length) reach = Math.max(reach, r * 1.5 + 0.065);
    return frame * Math.min(1, 0.45 / reach);
  }

  // The food whose colour the body has: an omnivore's main food, else its own.
  colorFood(c) {
    const pair = this.omni[c.food - OMNI_FIRST];
    return pair ? pair[0] : Math.min(c.food, FOOD_VIRUS);
  }

  // colour of the body: food hue, muted; lightness from energy
  bodyColor(c) {
    const virus = c.flags & F.VIRUS;
    const [h, s0] = virus ? rgbToHsl(VIRUS_RGB) : this.food[this.colorFood(c)];
    let s = s0 * (c.food === FOOD_VIRUS ? 0.3 : 0.55);
    if (c.flags & F.OLD) s *= 0.55;
    const e = clamp(c.energy / 260, 0, 1);
    const l = L_MIN + (L_MAX - L_MIN) * e ** 0.7; // no energy: almost black
    return [h, s, l];
  }

  // An omnivore's extra food: [hue, saturation] of the smaller part, muted as the body;
  // null for the others (and for an omnivore that is a virus: the virus look).
  extraColor(c) {
    const pair = this.omni[c.food - OMNI_FIRST];
    if (!pair || c.flags & F.VIRUS) return null;
    const [h, s0] = this.food[pair[1]];
    return [h, s0 * 0.55 * (c.flags & F.OLD ? 0.55 : 1)];
  }

  // How bright the inside is (modules, eyes, nucleus): as bright as the body, 1 at the
  // most energy, L_MIN / L_MAX (almost black) without it.
  brightness(c) {
    return this.bodyColor(c)[2] / L_MAX;
  }

  // The body with its membrane, pre-drawn once per look (colour, size, damage) and then
  // only copied: drawing ~1000 gradients and rings per frame would not fit in a frame.
  // make = false: only one drawn already, else undefined.
  sprite(c, r0, S, damage, infected, make = true) {
    const virus = Boolean(c.flags & F.VIRUS);
    const adult = Boolean(c.flags & F.MATURE);
    const [h, s, l] = this.bodyColor(c);
    const lq = Math.round(l * 30);
    const rq = Math.max(1, Math.round(r0 * 2) / 2);
    const dq = Math.round(damage * 10);
    const variant = dq > 0 && !virus ? Math.floor(c.seed * 4) : 0; // turns the health lines
    const prot = !virus && PROTECTION[c.prot] ? c.prot : 0;
    const armor = armorOf(c);
    const extra = this.extraColor(c);
    const ex = extra ? `${Math.round(extra[0])}:${Math.round(extra[1] * 20)}` : '';
    const key = `${Math.round(h)}|${Math.round(s * 20)}|${lq}|${rq}|${virus ? 1 : 0}|${dq}|${infected ? 1 : 0}|${adult ? 1 : 0}|${variant}|${prot}|${armor}|${ex}`;
    let sp = this.sprites.get(key);
    if (sp || !make) return sp;
    const lw = adult ? Math.max(1.5, S * 0.085) : Math.max(0.8, S * 0.03); // young: thin
    const glow = prot && PROTECTION[prot][1] ? Math.max(2, S * 0.09) : 0;  // full protection
    const spike = armor ? Math.max(1.2, rq * 0.16 + S * 0.02) : 0;         // out of the membrane
    const size = Math.ceil(rq * 2 + lw + 4 + Math.max(glow, spike) * 2);
    const cv = document.createElement('canvas');
    cv.width = size;
    cv.height = size;
    const g = cv.getContext('2d');
    const m = size / 2;
    const L = lq / 30;
    if (armor) this.armorSpikes(g, m, rq + lw / 2 + spike, rq * 0.85, armor, L);
    g.fillStyle = bodyGradient(g, m, rq, h, s, L);
    g.beginPath();
    if (virus) {
      const n = 9;
      for (let i = 0; i <= n * 2; i += 1) {
        const a = (i / (n * 2)) * Math.PI * 2;
        const rr = i % 2 ? rq * 0.72 : rq;
        g.lineTo(m + Math.cos(a) * rr, m + Math.sin(a) * rr);
      }
      g.fill();
    } else {
      g.arc(m, m, rq, 0, Math.PI * 2);
      g.fill();
      if (extra) this.extraPart(g, m, rq, extra, L);
      // health: cracks from the membrane towards the centre
      const d = dq / 10;
      if (dq > 0) this.damageLines(g, m, m, rq, S, d, variant);
      g.lineWidth = lw;
      if (prot && !infected) {
        this.protectedMembrane(g, m, rq, S, prot, d, glow, L);
      } else {
        // membrane: its own colour when healthy, redder with damage; teal when infected
        const mh = infected ? 170 : h + (0 - h) * d;
        const ms = infected ? 0.75 : s + (0.85 - s) * d;
        const ml = Math.min(L + 0.2, 0.8) * (1 - d) + 0.5 * d;
        g.strokeStyle = hsl(mh, ms, ml, 0.95);
        g.beginPath();
        g.arc(m, m, rq, 0, Math.PI * 2);
        g.stroke();
      }
    }
    sp = { canvas: cv, size };
    if (this.sprites.size > 6000) this.sprites.clear();
    this.sprites.set(key, sp);
    return sp;
  }

  // An omnivore's extra food: its colour beyond a chord at EXTRA_CUT radii from the centre,
  // towards the bottom right (the highlight at the top left stays the main food's), with a
  // thin darker line between the two parts (user decision, 2026-10-17).
  extraPart(g, m, rq, [h, s], L) {
    const u = Math.SQRT1_2;
    const px = m + rq * EXTRA_CUT * u; // the chord's middle
    const py = px;
    const R = rq * 2;
    g.save();
    g.beginPath();
    g.arc(m, m, rq, 0, Math.PI * 2);
    g.clip();
    g.fillStyle = bodyGradient(g, m, rq, h, s, L);
    g.beginPath();
    g.moveTo(px + R * u, py - R * u);
    g.lineTo(px - R * u, py + R * u);
    g.lineTo(px, py + 2 * R * u);
    g.lineTo(px + 2 * R * u, py);
    g.closePath();
    g.fill();
    g.strokeStyle = hsl(h, s, Math.max(L - 0.12, 0.03), 0.6);
    g.lineWidth = Math.max(0.6, rq * 0.06);
    g.beginPath();
    g.moveTo(px + R * u, py - R * u);
    g.lineTo(px - R * u, py + R * u);
    g.stroke();
    g.restore();
  }

  // Protection (armorOf): small spikes all round, from under the body (base at radius
  // `inner`) out to `outer`; bone against predators, teal against viruses, both in turn;
  // darker with less energy, as the protective membrane (L: the body's lightness).
  armorSpikes(g, m, outer, inner, armor, L) {
    const kinds = [ARMOR.PREDATOR, ARMOR.VIRUS].filter((k) => armor & k);
    const light = Math.min(0.45 + 0.55 * (L / L_MAX), 1);
    const half = (Math.PI / ARMOR_SPIKES) * 0.42; // half the base, radians
    for (let i = 0; i < ARMOR_SPIKES; i += 1) {
      const a = ((i + 0.5) / ARMOR_SPIKES) * Math.PI * 2;
      g.fillStyle = rgba(dim(ARMOR_RGB[kinds[i % kinds.length]], light), 0.95);
      g.beginPath();
      g.moveTo(m + Math.cos(a - half) * inner, m + Math.sin(a - half) * inner);
      g.lineTo(m + Math.cos(a) * outer, m + Math.sin(a) * outer);
      g.lineTo(m + Math.cos(a + half) * inner, m + Math.sin(a + half) * inner);
      g.closePath();
      g.fill();
    }
  }

  // The membrane of a cell with chemical protection: the colour of what it protects from
  // (two substances: alternating segments), pale for a partial protection, bright with a
  // glow for a full one; redder with damage like any membrane. Darker with less energy,
  // half as much as the body (L: the body's lightness): 1 at the most, ~0.56 without it.
  protectedMembrane(g, m, rq, S, prot, d, glow, L) {
    const [colors, full] = PROTECTION[prot];
    const light = Math.min(0.5 + 0.5 * (L / L_MAX), 1);
    const seg = colors.length > 1 ? 8 : 1;
    for (let i = 0; i < seg; i += 1) {
      let rgb = colors[i % colors.length];
      if (!full) rgb = mix(rgb, [120, 120, 125], 0.45);
      rgb = dim(mix(rgb, DAMAGE_RGB, d), light);
      g.strokeStyle = rgba(rgb, full ? 1 : 0.9);
      if (glow) {
        g.shadowColor = rgba(rgb, 0.9);
        g.shadowBlur = glow;
      }
      g.beginPath();
      if (seg === 1) g.arc(m, m, rq, 0, Math.PI * 2);
      else g.arc(m, m, rq, (i / seg) * Math.PI * 2 - Math.PI / 2, ((i + 1) / seg) * Math.PI * 2 - Math.PI / 2);
      g.stroke();
    }
    g.shadowBlur = 0;
    g.shadowColor = 'transparent';
  }

  // A soft halo (message), pre-drawn per size; its strength is the alpha it is drawn with.
  glowSprite(r) {
    const rq = Math.max(1, Math.round(r));
    const key = `glow|${rq}`;
    let sp = this.sprites.get(key);
    if (sp) return sp;
    const size = Math.ceil(rq * 4.4);
    const cv = document.createElement('canvas');
    cv.width = size;
    cv.height = size;
    const g = cv.getContext('2d');
    const m = size / 2;
    const grad = g.createRadialGradient(m, m, rq * 0.8, m, m, rq * 2.1);
    grad.addColorStop(0, 'rgba(190, 235, 255, 1)');
    grad.addColorStop(1, 'rgba(190, 235, 255, 0)');
    g.fillStyle = grad;
    g.fillRect(0, 0, size, size);
    sp = { canvas: cv, size };
    this.sprites.set(key, sp);
    return sp;
  }

  drawCell(c, x, y, S, scale, age, now) {
    const { ctx } = this;
    const virus = Boolean(c.flags & F.VIRUS);
    const breathe = this.anatomy ? 1 : 1 + 0.035 * Math.sin(now / 520 + c.seed * 6.283);
    const m = this.sizeAt(c, age);
    const r0 = this.bodyRadius(m, S);
    const k = scale * breathe;
    const r = r0 * k;
    if (r < 0.5) return;
    const damage = 1 - clamp(c.life / Math.max(c.mass, 1), 0, 1);
    const inf = c.fx.infected;
    const infected = Boolean(inf && now >= inf.at && now < inf.end);

    // tail: where the cell came from, wiggling
    if (c.ev & EV.MOVE && c.moveDir && scale > 0.6) {
      const [h, s, l] = this.bodyColor(c);
      this.drawTail(c, x, y, r, S, now, h, s, l);
    }

    // weapons, under the body: only what sticks out of the membrane shows
    if (c.weapons.length) {
      const angle = this.angleAt(c, age);
      ctx.save();
      ctx.translate(x, y);
      if (angle) ctx.rotate(angle);
      this.drawWeapons(c, r, S, this.brightness(c), age, now);
      ctx.restore();
    }

    // collective: tentacles, under the body like the weapons
    if (c.collective && r > S * 0.12) this.drawTentacles(c, x, y, r, S, now);

    // body and membrane, scaled to the size while the cell grows: the sprite of the whole
    // mass nearest when there is one, else of its mass (drawing one for each mass on the
    // way made the cache fill about twice as fast)
    let rs = this.bodyRadius(Math.round(m), S);
    const rm = this.bodyRadius(c.mass, S);
    let sp = rs !== rm ? this.sprite(c, rs, S, damage, infected, false) : undefined;
    if (!sp) {
      rs = rm;
      sp = this.sprite(c, rs, S, damage, infected);
    }
    const size = sp.size * k * (r0 / rs);
    if (virus) {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(now / 1800 + c.seed * 6.283);
      ctx.drawImage(sp.canvas, -size / 2, -size / 2, size, size);
      ctx.restore();
    } else {
      ctx.drawImage(sp.canvas, x - size / 2, y - size / 2, size, size);
    }

    // the inside and the eyes, turned where the cell goes
    const inside = r > S * 0.15 && (c.mods.some(Boolean) || c.at.some(Boolean) || c.flags & F.MEMORY);
    const eyes = c.sensors > 0 && m >= EYES_FROM_MASS;
    if (inside || eyes) {
      const angle = this.angleAt(c, age);
      if (angle) {
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(angle);
      }
      const ix = angle ? 0 : x;
      const iy = angle ? 0 : y;
      const light = this.brightness(c);
      // modules: the child module of a young cell, or the adult modules
      if (inside) this.drawModules(c, ix, iy, r, S, light, this.drift(c, age), now);
      if (eyes) this.drawEyes(c, ix, iy, r, S, light);

      // memory: a small nucleus
      if (inside && c.flags & F.MEMORY && r > S * 0.24) {
        ctx.fillStyle = rgba(dim(MEMORY_RGB, light), 0.9);
        ctx.beginPath();
        ctx.arc(ix, iy - r * 0.28, Math.max(0.8, r * 0.12), 0, Math.PI * 2);
        ctx.fill();
      }
      if (angle) ctx.restore();
    }

    // attacked: red dots in random places over the body, 10 when it was hit, 5 for the
    // attack flag; fading in and out, to new places every DOTS_MS (each cell at its time)
    const hit = c.fx.hit;
    if (hit && now >= hit.at && now < hit.end) {
      const a = (hit.strong ? 0.85 : 0.6) * Math.min(1, (now - hit.at) / FADE_IN_MS, (hit.end - now) / FADE_OUT_MS);
      const n = hit.strong ? 10 : 5;
      const dot = Math.max(0.9, S * 0.045);
      const k0 = Math.floor(now / DOTS_MS + c.seed) * 64;
      ctx.fillStyle = `rgba(255, 45, 45, ${a})`;
      ctx.beginPath();
      for (let i = 0; i < n; i += 1) {
        const ang = hash(c.lx, c.ly, k0 + i * 2) * Math.PI * 2;
        const d = Math.sqrt(hash(c.lx, c.ly, k0 + i * 2 + 1)) * r * 0.92; // even over the disc
        const px = x + Math.cos(ang) * d;
        const py = y + Math.sin(ang) * d;
        ctx.moveTo(px + dot, py);
        ctx.arc(px, py, dot, 0, Math.PI * 2);
      }
      ctx.fill();
    }
  }

  // A collective cell: thin white tentacles all round, from under the membrane, each
  // bending to and fro at its own phase; as bright as the body (energy). One path.
  drawTentacles(c, x, y, r, S, now) {
    const { ctx } = this;
    const len = r * 0.38 + S * 0.05;
    const turn = c.seed * 6.283;
    ctx.beginPath();
    for (let i = 0; i < TENTACLES; i += 1) {
      const a = turn + (i / TENTACLES) * Math.PI * 2;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const wave = Math.sin(now / 700 + turn + i * 1.9) * len * 0.45;
      const r0 = r * 0.9;
      ctx.moveTo(x + ca * r0, y + sa * r0);
      ctx.quadraticCurveTo(x + ca * (r + len * 0.5) - sa * wave, y + sa * (r + len * 0.5) + ca * wave,
        x + ca * (r + len) + sa * wave * 0.5, y + sa * (r + len) - ca * wave * 0.5);
    }
    ctx.lineCap = 'round';
    ctx.lineWidth = Math.max(0.6, S * 0.018);
    ctx.strokeStyle = rgba(dim(TENTACLE_RGB, this.brightness(c)), 0.8);
    ctx.stroke();
  }

  drawTail(c, x, y, r, S, now, h, s, l) {
    const { ctx } = this;
    const [dx, dy] = DIRS[c.moveDir];
    const bx = -dx; // back: where the cell came from
    const by = -dy;
    const px = -by; // perpendicular
    const py = bx;
    const len = r * 0.8 + S * 0.22;
    const wig = Math.sin(now / 95 + c.seed * 6.283) * r * 0.45;
    const x0 = x + bx * r * 0.85;
    const y0 = y + by * r * 0.85;
    const x2 = x0 + bx * len + px * wig * 0.6;
    const y2 = y0 + by * len + py * wig * 0.6;
    const x1 = x0 + bx * len * 0.5 - px * wig;
    const y1 = y0 + by * len * 0.5 - py * wig;
    ctx.lineCap = 'round';
    ctx.strokeStyle = hsl(h, s, Math.min(l + 0.12, 0.75), 0.9);
    ctx.lineWidth = Math.max(1, S * 0.075);
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.quadraticCurveTo(x1, y1, x2, y2);
    ctx.stroke();
  }

  // Health lines (into a sprite): reddish grey cracks bending from the membrane towards
  // the centre; the less health (d = 0..1), the more of them, and the longer and less
  // transparent they are. `variant` turns, jitters and bends them.
  damageLines(g, x, y, r, S, d, variant) {
    const n = Math.round(3 + 11 * d);
    const inner = r * (0.8 - 0.68 * d); // where the lines end: nearer the centre
    const turn = (variant / 4 + 0.13) * Math.PI * 2;
    g.strokeStyle = `rgba(${DAMAGE_LINE_RGB}, ${0.14 + 0.46 * d})`;
    g.lineWidth = Math.max(0.7, S * (0.016 + 0.02 * d));
    g.lineCap = 'round';
    g.beginPath();
    for (let i = 0; i < n; i += 1) {
      const a = turn + ((i + (hash(variant, i, 40) - 0.5) * 0.5) / n) * Math.PI * 2;
      const end = inner * (0.85 + 0.3 * hash(variant, i, 60));
      const bend = (hash(variant, i, 80) - 0.5) * 0.9; // radians the middle turns aside
      const mid = (r * 0.93 + end) / 2;
      g.moveTo(x + Math.cos(a) * r * 0.93, y + Math.sin(a) * r * 0.93);
      g.quadraticCurveTo(x + Math.cos(a + bend) * mid, y + Math.sin(a + bend) * mid,
        x + Math.cos(a) * end, y + Math.sin(a) * end);
    }
    g.stroke();
  }

  // the colour of module `id`, `light` times as bright (1: as it is)
  moduleColor(id, alpha = 1, light = 1) {
    const rgb = this.modules?.[id];
    if (!rgb) return hsl((id * 47) % 360, 0.6, 0.6 * light, alpha);
    return rgba(dim(rgb, light), alpha);
  }

  // How much the modules drift (0..1): not while the cell moves; after it stops, the
  // drift comes back gradually.
  drift(c, age) {
    if (this.anatomy || c.ev & EV.MOVE) return 0;
    return c.wasStill || !this.animate ? 1 : easeOut(clamp(age / DRIFT_IN_MS, 0, 1));
  }

  // The modules, each drifting slowly around its place (`drift` 0..1, at `now`).
  drawModules(c, x, y, r, S, light = 1, drift = 0, now = 0) {
    const { ctx } = this;
    const mr = Math.max(1, r * 0.22);
    const at = (k, ox, oy) => {
      if (!drift) return [x + ox * r, y + oy * r];
      const ph = c.seed * 40 + k * 2.3;
      return [x + (ox + DRIFT * drift * Math.sin(now / 950 + ph)) * r,
        y + (oy + DRIFT * drift * Math.cos(now / 1230 + ph * 1.7)) * r];
    };
    const dots = [];
    if (c.flags & F.MATURE) {
      if (c.mods[1]) dots.push([c.mods[1], -0.38, 0.22, false]);
      if (c.mods[2]) dots.push([c.mods[2], 0.38, 0.22, false]);
    } else if (c.mods[0]) {
      dots.push([c.mods[0], 0, 0.25, true]);
    }
    for (const [k, [id, ox, oy, child]] of dots.entries()) {
      const [mx, my] = at(k, ox, oy);
      ctx.beginPath();
      ctx.arc(mx, my, mr, 0, Math.PI * 2);
      if (child) {
        ctx.lineWidth = Math.max(0.8, S * 0.03);
        ctx.strokeStyle = this.moduleColor(id, 0.9, light);
        ctx.stroke();
      } else {
        ctx.fillStyle = this.moduleColor(id, 0.95, light);
        ctx.fill();
        ctx.lineWidth = Math.max(0.6, S * 0.015);
        ctx.strokeStyle = 'rgba(0, 0, 0, 0.35)';
        ctx.stroke();
      }
    }
    // all-time modules: two smaller circles at the top, each only when present
    const ar = Math.max(0.9, r * 0.17);
    for (let k = 0; k < 2; k += 1) {
      const rgb = alltimeRgb(c.at[k]);
      if (!rgb) continue;
      const [ax, ay] = at(k + 2, k ? 0.3 : -0.3, -0.5);
      ctx.beginPath();
      ctx.arc(ax, ay, ar, 0, Math.PI * 2);
      ctx.fillStyle = rgba(dim(rgb, light), 0.95);
      ctx.fill();
      ctx.lineWidth = Math.max(0.6, S * 0.015);
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.45)';
      ctx.stroke();
    }
  }

  // The weapons of cell c (c.weapons), drawn going down around (0, 0), `light` times as
  // bright. The one it attacked with strikes: the mandibles open wide and snap shut, a
  // spike thrusts out and back.
  drawWeapons(c, r, S, light, age, now) {
    const { ctx } = this;
    const p = this.attackP(c, now);
    for (const { w, at } of c.weapons) {
      const [shape, rgb, size] = WEAPON[w];
      const L = (S * 0.05 + r * 0.5) * size; // how far it sticks out
      const act = p !== null && w === c.fx.attack.kind ? p : null;
      const thrust = act === null ? 1 : 1 + 0.8 * Math.sin(Math.PI * act);
      ctx.save();
      ctx.rotate(at);
      ctx.fillStyle = rgba(dim(rgb, light), 1);
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.55)';
      ctx.lineWidth = Math.max(0.6, S * 0.016);
      ctx.lineJoin = 'round';
      if (shape === 'mandibles') {
        this.mandibles(r, L, act, now, c.seed);
      } else if (shape === 'spike') {
        this.spike(r, L * thrust, L * 0.6);
      } else { // three small spikes
        for (const k of [-1, 0, 1]) {
          ctx.save();
          ctx.rotate(k * 0.45);
          this.spike(r, L * 0.8 * thrust, L * 0.45);
          ctx.restore();
        }
      }
      ctx.restore();
    }
  }

  // One spike from inside the body out to `len` past the membrane, pointing down.
  spike(r, len, width) {
    const { ctx } = this;
    const y0 = r * 0.88;
    ctx.beginPath();
    ctx.moveTo(-width / 2, y0);
    ctx.lineTo(0, r + len);
    ctx.lineTo(width / 2, y0);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // Two mandibles curving towards each other at the front. `act`: the attack (0..1),
  // null: they only twitch a little.
  mandibles(r, L, act, now, seed) {
    const { ctx } = this;
    let open = 0.06 * Math.sin(now / 260 + seed * 6.283);
    if (act !== null) {
      if (act < 0.45) open = 0.55 * easeOut(act / 0.45);            // open wide
      else if (act < 0.7) open = 0.55 - 0.75 * ((act - 0.45) / 0.25); // snap shut
      else open = -0.2 * (1 - (act - 0.7) / 0.3);                      // and let go
    }
    const w = L * 0.5;
    const y0 = r * 0.85;
    for (const s of [1, -1]) { // 1: the left one; its inner side is towards +x
      ctx.save();
      ctx.rotate(s * (0.42 + open));
      ctx.beginPath();
      ctx.moveTo(-s * w / 2, y0);
      ctx.quadraticCurveTo(-s * w * 0.7, r + L * 0.8, s * L * 0.5, r + L * 0.95); // outer edge
      ctx.quadraticCurveTo(s * w * 0.15, r + L * 0.45, s * w / 2, y0);           // inner edge
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }

  // Eyes: a small light circle on the membrane per sensor, the cell drawn going down.
  drawEyes(c, x, y, r, S, light = 1) {
    const { ctx } = this;
    const er = Math.max(0.9, S * 0.045, r * 0.19);
    ctx.fillStyle = rgba(dim(EYE_RGB, light), 0.95);
    ctx.beginPath();
    for (const [ex, ey] of EYES[c.sensors]) {
      const px = x + ex * r;
      const py = y + ey * r;
      ctx.moveTo(px + er, py);
      ctx.arc(px, py, er, 0, Math.PI * 2);
    }
    ctx.fill();
    ctx.lineWidth = Math.max(0.6, S * 0.015);
    ctx.strokeStyle = 'rgba(0, 0, 0, 0.45)';
    ctx.stroke();
  }

  // A message: a soft glow, fading in and out, pulsing slowly (about once in 3 s).
  drawGlow(c, x, y, S, now) {
    const e = c.fx.msg;
    if (now < e.at || now >= e.end) return;
    const { ctx } = this;
    const a = Math.min(1, (now - e.at) / FADE_IN_MS, (e.end - now) / (FADE_OUT_MS * 1.5));
    const pulse = 0.85 + 0.15 * Math.sin(now / 450 + c.seed * 6.283);
    const sp = this.glowSprite(this.bodyRadius(this.sizeAt(c, now - this.t0), S));
    ctx.globalAlpha = 0.42 * a * pulse;
    ctx.drawImage(sp.canvas, x - sp.size / 2, y - sp.size / 2);
    ctx.globalAlpha = 1;
  }

  // A newborn: a light trail from where it came from (the parent), fading.
  drawBirthTrail(c, x, y, S, now) {
    const e = c.fx.trail;
    if (now < e.at || now >= e.end) return;
    const p = (now - e.at) / (e.end - e.at);
    const { ctx } = this;
    const a = 0.38 * (1 - p) ** 1.5; // faint: a birth is common
    if (!e.dir) { // the parent is not known: a light ring where it appears
      ctx.strokeStyle = `rgba(${TRAIL_RGB}, ${a})`;
      ctx.lineWidth = Math.max(1, S * 0.06);
      ctx.beginPath();
      ctx.arc(x, y, S * (0.2 + 0.25 * easeOut(p)), 0, Math.PI * 2);
      ctx.stroke();
      return;
    }
    const [dx, dy] = DIRS[e.dir];
    const px = x + dx * S * 0.85;
    const py = y + dy * S * 0.85;
    const grad = ctx.createLinearGradient(px, py, x, y);
    grad.addColorStop(0, `rgba(${TRAIL_RGB}, 0)`);
    grad.addColorStop(1, `rgba(${TRAIL_RGB}, ${a})`);
    ctx.strokeStyle = grad;
    ctx.lineCap = 'round';
    ctx.lineWidth = Math.max(1.5, S * 0.2 * (1 - 0.5 * p));
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.lineTo(x, y);
    ctx.stroke();
  }

  // Where the blow lands, from the moment it is struck (after the attacker's turn).
  drawStrike(c, x, y, S, now) {
    const e = c.fx.attack;
    if (now < e.blow || now >= e.strikeEnd) return;
    const p = (now - e.blow) / (e.strikeEnd - e.blow);
    const { ctx } = this;
    const [dx, dy] = DIRS[e.dir];
    const tx = x + dx * S * 0.62;
    const ty = y + dy * S * 0.62;
    const color = STRIKE_RGB[e.kind] || STRIKE_RGB[W.EAT];
    const a = 0.75 * (1 - p) ** 1.2;
    const rad = S * (0.12 + 0.3 * easeOut(p));
    ctx.strokeStyle = `rgba(${color[0]}, ${color[1]}, ${color[2]}, ${a})`;
    ctx.lineWidth = Math.max(1, S * 0.06);
    // a burst where the blow lands: three short strokes fanning out
    for (let k = -1; k <= 1; k += 1) {
      const ang = Math.atan2(dy, dx) + k * 0.6;
      ctx.beginPath();
      ctx.moveTo(tx + Math.cos(ang) * rad * 0.35, ty + Math.sin(ang) * rad * 0.35);
      ctx.lineTo(tx + Math.cos(ang) * rad, ty + Math.sin(ang) * rad);
      ctx.stroke();
    }
    if (e.kind === W.POISON) { // droplets
      ctx.fillStyle = `rgba(95, 210, 100, ${a})`;
      for (let k = 0; k < 3; k += 1) {
        const ang = hash(c.lx, c.ly, 50 + k) * Math.PI * 2;
        ctx.beginPath();
        ctx.arc(tx + Math.cos(ang) * rad * 0.7, ty + Math.sin(ang) * rad * 0.7, Math.max(0.8, S * 0.05), 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  drawInfection(c, x, y, S, now) {
    const e = c.fx.infect;
    if (now < e.at || now >= e.end) return;
    const p = (now - e.at) / (e.end - e.at);
    const { ctx } = this;
    const [dx, dy] = DIRS[e.dir];
    const q = easeOut(p);
    const bx = x + dx * S * q;
    const by = y + dy * S * q;
    const a = 0.75 * (1 - p * 0.7);
    const g = ctx.createRadialGradient(bx, by, 0, bx, by, S * 0.3);
    g.addColorStop(0, `rgba(60, 255, 220, ${a})`);
    g.addColorStop(1, 'rgba(60, 255, 220, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(bx, by, S * 0.3, 0, Math.PI * 2);
    ctx.fill();
  }

  drawDeath(c, x, y, S, now) {
    const e = c.fx.death;
    if (!e || now < e.at || now >= e.end) return;
    const p = (now - e.at) / (e.end - e.at);
    const { ctx } = this;
    const [h, s] = this.food[this.colorFood(c)];
    const col = e.kind === 2 ? 'rgba(225, 80, 70,' : e.kind === 1 ? null : 'rgba(150, 150, 185,';
    const a = 0.6 * (1 - p) ** 2;
    const rr = S * (0.15 + 0.4 * easeOut(p));
    ctx.strokeStyle = col ? `${col} ${a})` : hsl(h, s * 0.6, 0.55, a);
    ctx.lineWidth = Math.max(1, S * 0.05);
    ctx.beginPath();
    ctx.arc(x, y, rr, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = ctx.strokeStyle;
    for (let k = 0; k < 6; k += 1) {
      const ang = (k / 6 + c.seed) * Math.PI * 2;
      ctx.beginPath();
      ctx.arc(x + Math.cos(ang) * rr * 1.2, y + Math.sin(ang) * rr * 1.2, Math.max(0.7, S * 0.04), 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // Where the parts of the first cell inside the border are drawn (anatomy mode: upright,
  // still), in CSS pixels of the canvas: [{key, x, y}] for those it shows. Keys: body,
  // extra (an omnivore's extra food), membrane (chemical protection), armor, tentacles,
  // child, mod1, mod2 (modules), at1, at2 (all-time modules), memory, eyes, weapon0..2
  // (the food's and the adult modules' weapons). The places follow drawCell and its parts.
  anatomyParts() {
    const pk = this.packet;
    const c = this.cells.find((o) => o.lx === 1 && o.ly === 1 && o.flags & F.ALIVE);
    if (!pk || !c) return [];
    const frame = this.canvas.width / (pk.w - 2);
    const S = this.detail ? this.detailSize(c, frame) : frame;
    const css = this.canvas.clientWidth / this.canvas.width;
    const x = 0.5 * frame;
    const y = 0.5 * frame;
    const r = this.bodyRadius(clamp(c.mass, 1, 20), S);
    const virus = Boolean(c.flags & F.VIRUS);
    const parts = [];
    const put = (key, ox, oy) => parts.push({ key, x: (x + ox) * css, y: (y + oy) * css });
    put('body', -0.62 * r, -0.15 * r);
    if (this.extraColor(c)) put('extra', 0.62 * r, 0.55 * r);
    if (!virus && PROTECTION[c.prot]) put('membrane', 0.71 * r, -0.71 * r);
    const adult = Boolean(c.flags & F.MATURE);
    const lw = adult ? Math.max(1.5, S * 0.085) : Math.max(0.8, S * 0.03);
    if (armorOf(c)) {
      const a = (7.5 / ARMOR_SPIKES) * Math.PI * 2; // a spike at the left
      const out = r + lw / 2 + Math.max(1.2, r * 0.16 + S * 0.02) * 0.7;
      put('armor', Math.cos(a) * out, Math.sin(a) * out);
    }
    if (c.collective && r > S * 0.12) {
      const a = c.seed * 6.283;
      const out = r + (r * 0.38 + S * 0.05) * 0.8;
      put('tentacles', Math.cos(a) * out, Math.sin(a) * out);
    }
    if (r > S * 0.15) {
      if (adult) {
        if (c.mods[1]) put('mod1', -0.38 * r, 0.22 * r);
        if (c.mods[2]) put('mod2', 0.38 * r, 0.22 * r);
      } else if (c.mods[0]) {
        put('child', 0, 0.25 * r);
      }
      if (alltimeRgb(c.at[0])) put('at1', -0.3 * r, -0.5 * r);
      if (alltimeRgb(c.at[1])) put('at2', 0.3 * r, -0.5 * r);
      if (c.flags & F.MEMORY && r > S * 0.24) put('memory', 0, -0.28 * r);
    }
    if (c.sensors > 0 && clamp(c.mass, 1, 20) >= EYES_FROM_MASS) {
      const [ex, ey] = EYES[c.sensors][0];
      put('eyes', ex * r, ey * r);
    }
    for (const { w, slot, at } of c.weapons) {
      const d = r + (S * 0.05 + r * 0.5) * WEAPON[w][2] * 0.7;
      put(`weapon${slot}`, -Math.sin(at) * d, Math.cos(at) * d);
    }
    return parts;
  }

  drawSelection(S, now) {
    const sel = this.selected;
    const pk = this.packet;
    if (!sel || !pk) return;
    const lx = sel.x - pk.x0;
    const ly = sel.y - pk.y0;
    if (lx < 1 || ly < 1 || lx > pk.w - 2 || ly > pk.h - 2) return;
    const { ctx } = this;
    ctx.save();
    ctx.setLineDash([S * 0.14, S * 0.1]);
    ctx.lineDashOffset = -now / 40;
    ctx.lineWidth = Math.max(1, S * 0.05);
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.95)';
    ctx.beginPath();
    ctx.arc((lx - 0.5) * S, (ly - 0.5) * S, S * 0.56, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }
}
