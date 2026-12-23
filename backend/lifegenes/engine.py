"""Background simulation loop with the controls of the Delphi main form.

Delphi: Unit1.pas, TForm1.WorkFlow and the toolbar handlers (MCoPShadowButton1..4, 11,
Autorestart1Click, Image1MouseUp), and the Settings window buttons (ParamsForm.pas). Commands are queued and applied between iterations,
where Delphi calls Application.ProcessMessages. The jitted simulation releases the GIL, so
the HTTP server stays responsive while the world runs.

The world is shared; the view is per client (`Client`, keyed by the id the browser sends):
view mode, zoom window, Inspect and the selected cell. The world view pictures are drawn
for all clients at once by `frames.WorldFrames`.

Refresh (set_refresh, the admin's choice for every page): the time between pictures, or
SYNC: the world runs at most SYNC_FPS iterations per second, and every page gets the zoom
packet of every iteration (Client.sync_packets), not one collecting the events of several.
"""
import logging
import threading
import time
from collections import deque

from .constants import EnvX, EnvY
from . import dnastats, track
from .cellform import cell_info_form
from .cellinfo import cell_at, show_bio_info, zoom_cell_at
from .environment import CoolDown, ReCalcDNAConsts, ReCalcEnv
from .frames import ENCODERS, WorldFrames
from .perf import Perf
from .render import DEFAULT_QUALITY, WEBP_LEVELS, View, warm_up_render
from .zoom2 import CELL_DTYPE
from .settings import apply_settings, read_settings, validate
from .simulation import Simulation

log = logging.getLogger(__name__)

COMMANDS = ("start", "pause", "step", "restart", "doomsday")

# Season icon index as in Delphi's ImageList2 (reconstructed from ReCalcEnv).
# Restart the world after: Doomsday this many iterations before the restart (user
# decision, 2026-10-27)
DOOMSDAY_BEFORE_RESTART = 2000
# ... and from this many before it, light and temperature -1 every COOL_DOWN_EVERY
COOL_DOWN_BEFORE_RESTART = 1000
COOL_DOWN_EVERY = 100
SEASON_NAMES = {0: "winter", 1: "spring", 2: "summer", 3: "autumn"}

# The world view is drawn after every iteration only while someone watches: a frame was
# requested within this many seconds. Otherwise drawing it would cost CPU for nobody.
WATCH_TIMEOUT_S = 5.0

# How long a frame request waits for pictures that were out of date (nobody watched).
STALE_WAIT_S = 2.0

# A client that has not been heard of for this long is forgotten.
CLIENT_TTL_S = 3600.0

# SYNC, the cinema mode (user decision, 2026-10-14): the world runs at one of these paces
# (iterations per second, or slower when an iteration takes longer) and the pages get the
# zoom packet of every iteration, for smooth videos. Since 2026-10-17 the admin sets it for
# every page and it stays until the admin ends it (it was an admin's page's own, ending
# with that page).
SYNC_FPS = (2, 4, 8)
# Refresh: the time between pictures, ms, for every page (the admin's choice, 2026-10-17;
# each page chose its own before)
FRAME_INTERVAL_MS = 500
FRAME_INTERVAL_RANGE_MS = (50, 10000)
# Packets of iterations a SYNC page has not been sent yet; the oldest are dropped.
SYNC_QUEUE = 24


def _epoch():
    """The epoch on the monotonic clock. time.time() steps by ~16 ms on Windows (Python
    3.12), which made the beat of SYNC packets uneven by as much (2026-10-14): taken just as
    it steps, the offset is right to a fraction of a ms."""
    t = time.time()
    while (now := time.time()) == t:
        pass
    return now - time.monotonic()


_EPOCH = _epoch()


def server_ms(mono=None):
    """The server's clock for pongs and pictures: ms since the epoch, steady to a
    fraction of a ms; `mono`: a time.monotonic() value instead of now."""
    return round(((time.monotonic() if mono is None else mono) + _EPOCH) * 1000, 1)


def cells_packet(v, sl, events, sun, its, at, sel=None):
    """(meta, bytes) of a v2 zoom packet of View `v` from what was taken under the lock:
    zoom_slice, take_events, zoom_sun, the iteration and when (`at`, server_ms: the page
    plays the packets by it), and the selected cell then (`sel`: (x, y), None: none; the
    page marks it with the packet, so the mark goes with the followed cell)."""
    data = v.cells_packet(sl, events)
    W = sl[0][0]
    meta = {"kind": "zoom", "vis": "v2", "fmt": "cells", "count": 1, "its": its, "at": at,
            "x0": sl[2], "y0": sl[3], "w": W.shape[0], "h": W.shape[1],
            "stride": CELL_DTYPE.itemsize, "sun": sun,
            "sel": None if sel is None else {"x": sel[0], "y": sel[1]}}
    return meta, data


def _selection(v):
    """(x, y) of View `v`'s selected cell, None without one."""
    return (v.cell_x, v.cell_y) if v.cell_on else None


def _track_state(v):
    """How View `v` follows its selection (track.py): {"following": a living cell,
    "dead": it has died and its last state is shown, "note": what has become of it}."""
    note = v.cell_note
    return {"following": v.cell_track, "dead": v.cell_dead is not None,
            "note": note and note["text"], "kind": note and note["kind"]}


def hint_message(its, message):
    """Label7 hints for new users. Delphi: Unit1.pas, TForm1.WorkFlow."""
    if 50 < its < 250:
        message = "Right click on image - zoom"
    if 150 < its < 450:
        message = "Left click - change visualization"
    if its % 1000 == 0:
        message = ""
    return message


class Client:
    """One viewer: its View, plus what the engine keeps for it."""

    def __init__(self):
        self.view = View()
        self.lock = threading.Lock()     # one zoom render at a time
        self.zoom_cache = None           # (key, bytes, meta)
        self.message = ""                # Label7 caption of this client's own clicks
        self.message_at = 0.0
        self.seen = time.monotonic()
        self.watching = False            # has a live connection and shows the world picture
        self.fresh = True                # created, and not yet restored or connected
        self.connections = 0             # open WebSockets (hub.Session): at most one
        self.sync_packets = deque(maxlen=SYNC_QUEUE)  # SYNC: (key, meta, bytes) per iteration

    def say(self, text):
        self.message = text
        self.message_at = time.monotonic()


class Engine:
    def __init__(self, seed=None):
        self.seed = seed
        self.sim = None
        self.ready = False
        self.error = None
        self.running = False
        self.autorestart = True       # Biology > Auto restart is checked by default
        self._message = ""
        self._message_at = 0.0
        self.message = "Loading simulation…"
        self.speed = 0.0              # iterations per second
        self._w_reset = False
        self._season = None           # Delphi SeasVis
        self._doom_end = 0            # the Doomsday button: Its its cooling down ends at
        self._lock = threading.Lock()         # guards self.sim
        self._cond = threading.Condition()    # guards the command queue
        self._commands = deque()
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="lifegenes-engine", daemon=True)
        self._speed_its = 0
        self._speed_t = time.monotonic()
        self.quality = DEFAULT_QUALITY    # of the world picture: set_quality
        self.frame_interval_ms = FRAME_INTERVAL_MS   # Refresh: set_refresh
        self.sync_fps = 0                 # SYNC pace (SYNC_FPS), 0: off; set_refresh
        self._listeners = []
        self.perf = Perf()                    # where the time goes, for the admin (/api/perf)
        self._its_done = 0                    # iterations run, for perf
        self.frames = WorldFrames(self._refresh_frames, on_drawn=self._emit, perf=self.perf)
        self._frames_stale = True             # the world changed since the last snapshot
        self._world_serial = 0                # bumps whenever the world changes
        self._dna_stats = None                # (world serial, food, stage), statistics
        self._last_frame_request = 0.0
        self._clients = {}
        self._clients_lock = threading.Lock()
        self._next_at = None                  # SYNC: when the next iteration is due (monotonic)

    # --- lifecycle -------------------------------------------------------------------

    def start(self):
        self.frames.start()
        self._thread.start()

    def shutdown(self, timeout=5):
        with self._cond:
            self._stop = True
            self._cond.notify()
        self._thread.join(timeout)
        self.frames.stop(timeout)

    def wait_ready(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.ready and self.error is None:
            if deadline is not None and time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        return self.ready

    # --- change notifications ---------------------------------------------------------

    def add_listener(self, fn):
        """Call `fn()` (from the engine or render thread, no locks held) after the world
        or its pictures change."""
        self._listeners.append(fn)

    def _emit(self):
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                log.exception("listener failed")

    # --- messages and clients --------------------------------------------------------

    @property
    def message(self):
        """Label7: the world's message (Run, Pause, hints...)."""
        return self._message

    @message.setter
    def message(self, text):
        if text != self._message:
            self._message = text
            self._message_at = time.monotonic()

    def client(self, cid):
        """The client with id `cid`, created on first use. Forgets idle clients."""
        now = time.monotonic()
        with self._clients_lock:
            c = self._clients.get(cid)
            if c is None:
                for old in [k for k, v in self._clients.items()
                            if now - v.seen > CLIENT_TTL_S and not v.connections]:
                    del self._clients[old]
                c = self._clients[cid] = Client()
            c.seen = now
            return c

    # --- API -------------------------------------------------------------------------

    def command(self, name, timeout=10):
        """Queue a command and wait until the loop has applied it (so the caller's next
        status/frame already reflects it). Returns False on timeout."""
        if name not in COMMANDS:
            raise ValueError(f"unknown command: {name}")
        return self._submit(name, None, timeout)

    def _submit(self, name, arg, timeout):
        done = threading.Event()
        with self._cond:
            self._commands.append((name, arg, done))
            self._cond.notify()
        return done.wait(timeout)

    def settings(self):
        """Values of the Settings window fields (Delphi: TForm3.FormShow)."""
        with self._lock:
            return read_settings(self.sim.world.envp)

    def apply_settings(self, changes, restart=False, timeout=10, cid=None):
        """Settings window buttons: "Apply settings" (BitBtn2) or, with `restart`, "Restart
        world" (BitBtn1). `changes` holds the changed fields; raises ValueError if invalid."""
        changes = validate(changes)
        self._submit("settings", (changes, restart), timeout)
        return self.status(cid)

    def set_autorestart(self, on):
        self.autorestart = bool(on)

    def set_quality(self, level):
        """Quality of the world picture for every page (render.WEBP_LEVELS), the admin's
        choice (user decision, 2026-10-16). Raises ValueError for an unknown level."""
        if level not in WEBP_LEVELS:
            raise ValueError(f"no picture quality {level}")
        self.quality = level
        self._emit()                  # the pages get a picture of the new quality

    def set_refresh(self, interval_ms=None, sync=None):
        """Refresh for every page, the admin's choice (user decision, 2026-10-17): the time
        between pictures (`interval_ms`, FRAME_INTERVAL_RANGE_MS), and SYNC (`sync`: a pace
        of SYNC_FPS, or 0 to end it). None keeps one as it is. Raises ValueError for any
        other value, changing neither."""
        if sync is not None:
            sync = int(sync)
            if sync and sync not in SYNC_FPS:
                raise ValueError(f"SYNC pace must be one of {SYNC_FPS}")
        if interval_ms is not None:
            interval_ms = int(interval_ms)
            lo, hi = FRAME_INTERVAL_RANGE_MS
            if not lo <= interval_ms <= hi:
                raise ValueError(f"the time between pictures must be {lo} to {hi} ms")
            self.frame_interval_ms = interval_ms
        if sync is not None and sync != self.sync_fps:
            self.sync_fps = sync
            for c in list(self._clients.values()):
                c.sync_packets.clear()
            with self._cond:
                self._cond.notify()       # the loop may be waiting for the old pace
        self._emit()                      # the pages go by the new pace

    def message_for(self, c):
        """Label7 as client `c` sees it: its own click caption or the world's message,
        whichever is newer."""
        return c.message if c.message_at > self._message_at else self.message

    @property
    def world_serial(self):
        """Bumps whenever the world changes."""
        return self._world_serial

    def _base_status(self):
        return {"ready": self.ready, "error": self.error, "running": self.running,
                "autorestart": self.autorestart, "speed": round(self.speed, 1),
                "sync": self.sync_fps, "interval": self.frame_interval_ms, "quality": self.quality, "its": 0, "cells": 0, "indicators": {}}

    def _fill_world(self, st):
        """The shared part of the status that needs the world. Caller holds the lock."""
        w = self.sim.world
        P = w.envp[0]
        st["its"] = int(w.Its)
        st["cells"] = int(self.sim.CurBio)
        st["indicators"] = {
            "season": SEASON_NAMES.get(self._season) if P["isSeason"] else None,
            "flow": bool(P["Flow"]),
            "no_viruses": not bool(P["isViruses"]),
            "gravity": bool(P["Gravity"] > 0),
            "no_predators": not bool(P["DNAFoodTypeOn"][3]),
            "no_messages": bool(P["NoMessages"]),
            "restart_after": int(P["RestartAfter"]),
            "errors": bool(self.sim.errors_warning),
        }
        st["stats_version"] = self.sim.stats.version

    def _cell(self, c):
        """The Current Cell panel of client `c`, None without a selection: the followed
        cell, or its last state once it has died (track.py). Caller holds the lock."""
        v = c.view
        if not v.cell_on:
            return None
        if v.cell_dead is not None:
            info = dict(v.cell_dead[0])
        else:
            info = show_bio_info(self.sim.world, v.cell_x, v.cell_y)
        if info is not None:
            info["track"] = _track_state(v)
        return info

    def status(self, cid=None, stats_version=None, stats=False):
        """Engine state, and the view and selected cell of client `cid`. With `stats`, the
        `stats` block (Global Info pages and graph history) is added when the client's
        `stats_version` is outdated, to keep frequent polls small. The page gets the stats
        over the WebSocket: the answers to its commands leave them out (2026-10-07: each
        click carried ~260 KB, and built them under the lock)."""
        c = self.client(cid)
        st = self._base_status()
        st["message"] = self.message_for(c)
        st["inspect"] = c.view.inspect
        if not self.ready:
            return st
        with self._lock:
            self._fill_world(st)
            st["view"] = c.view.state()
            st["cell"] = self._cell(c)
            if stats and stats_version != self.sim.stats.version:
                st["stats"] = self.sim.stats.to_json()
        return st

    def stats_history(self, k):
        """Graph history `k` (stats.PERIODS) with its points."""
        with self._lock:
            return self.sim.stats.history_json(k)

    def tick(self, cids, stats_wants=()):
        """What the WebSocket hub pushes, taken under one lock: the shared status,
        {cid: selected cell}, and the stats for the pages that show them. `stats_wants`
        holds a (stats version, first history version, graphs) triple for each such page:
        the version it has, the history it has (None: none) and whether it shows the
        graphs. Returns (status, cells, {(history version, graphs): stats.to_json(history
        version, graphs)}) with the stats for every page whose version is not current."""
        st = self._base_status()
        if not self.ready:
            return st, {}, {}
        with self._lock:
            self._fill_world(st)
            cells = {cid: self._cell(self.client(cid)) for cid in cids}
            stats = {}
            for known, since, graphs in stats_wants:
                if known != self.sim.stats.version and (since, graphs) not in stats:
                    stats[since, graphs] = self.sim.stats.to_json(since, graphs)
        return st, cells, stats

    def frame(self, cid=None, fmt="webp", kind="world", mode=None):
        """(bytes, format, frame count, its) of client `cid`'s world picture (or world
        view `mode`) or zoom series (see frame_packet), None if there is none. A request
        for the world picture marks it as watched for WATCH_TIMEOUT_S."""
        if kind == "world":
            self._last_frame_request = time.monotonic()
        packet = self.frame_packet(cid, kind, fmt, mode)
        if packet is None:
            return None
        _, meta, data = packet
        return data, meta["fmt"], meta["count"], meta["its"]

    def frame_key(self, cid, kind="world", quality=DEFAULT_QUALITY):
        """Changes whenever client `cid`'s picture of `kind` does; None for a closed zoom.
        `quality`: of the world picture (render.WEBP_LEVELS)."""
        v = self.client(cid).view
        if kind == "world":
            return ("world", v.world_mode, self.frames.version, quality)
        if not v.zoom_on:
            return None
        return ("zoom", self._world_serial, v.zoom_serial)

    def frame_packet(self, cid, kind="world", fmt="webp", mode=None, quality=DEFAULT_QUALITY):
        """(key, meta, bytes) of client `cid`'s picture of `kind`, None until the world is
        ready or while the zoom is closed.

        "world": the world view mode of the client, shared by everybody and encoded once
        per version and `quality` (render.WEBP_LEVELS). "zoom": the client's own zoom series, its frames stacked vertically;
        the same series is served until the world or the zoom changes, so a repeated
        request does not advance the animation. Only the copy of the window is taken under
        the lock; drawing and encoding run without it."""
        if not self.ready:
            return None
        c = self.client(cid)
        v = c.view
        if kind == "world":
            mode = v.world_mode if mode is None else mode
            if self._frames_stale:
                # Nobody watched, so the pictures lag behind the world: draw it now.
                version = self.frames.version
                self.touch_frames(force=True)
                self.frames.wait(version, STALE_WAIT_S)
            version, its, data = self.frames.picture(mode, fmt, quality)
            meta = {"kind": "world", "mode": mode, "fmt": fmt, "count": 1, "its": its,
                    "quality": quality}
            return ("world", mode, version, quality), meta, data
        if not v.zoom_on:
            return None
        with c.lock:
            v2 = v.zoom_vis == "v2"
            key = ("zoom", self._world_serial, v.zoom_serial, "cells" if v2 else fmt)
            if c.zoom_cache is None or c.zoom_cache[0] != key:
                with self._lock:
                    key = ("zoom", self._world_serial, v.zoom_serial, "cells" if v2 else fmt)
                    sl = v.zoom_slice(self.sim.world)
                    events = v.take_events() if v2 else None
                    sun = v.zoom_sun(self.sim.world) if v2 else None
                    its = int(self.sim.world.Its)
                    at = server_ms()
                    sel = _selection(v)
                if v2:
                    meta, data = cells_packet(v, sl, events, sun, its, at, sel)
                else:
                    frames = v.zoom_frames(sl)
                    data = ENCODERS[fmt](frames)
                    meta = {"kind": "zoom", "vis": "v1", "mode": v.zoom_mode, "fmt": fmt,
                            "count": len(frames), "its": its}
                c.zoom_cache = (key, data, meta)
            key, data, meta = c.zoom_cache
        return key, meta, data

    def set_watching(self, cid, on):
        """A client with a live connection shows the page (True) or hid it (False)."""
        self.client(cid).watching = bool(on)
        self.touch_frames()

    def touch_frames(self, force=False):
        """Draw the world view now if it is out of date and someone watches it (or
        `force`): it is not drawn after iterations nobody watches."""
        if self.ready and self._frames_stale and (force or self._watched()):
            with self._lock:
                if self._frames_stale:
                    self._visualize()

    def view_click(self, cid, x, y, button):
        """Mouse click on the world picture at pixel (x, y). With Inspect on, any button
        selects the cell under the pointer (DoMouseAction); otherwise the left button
        picks the next world view mode and the right one moves the zoom window there.
        Delphi: Image1MouseUp."""
        c = self.client(cid)
        v = c.view
        with self._lock:
            if v.inspect:
                caption = "Cell info"
                cx, cy = cell_at(v, x, y, self.sim.world.BioMass)
                if 0 < cx <= EnvX and 0 < cy <= EnvY:
                    self._select(v, cx, cy)
            else:
                caption = v.click(x, y, button)
        if caption:
            c.say(caption)
        return self.status(cid)

    def zoom_click(self, cid, x, y):
        """Click on the zoom window at pixel (x, y): selects the cell there, with or
        without Inspect (Delphi: DoMouseAction in zoom mode)."""
        c = self.client(cid)
        cx, cy = zoom_cell_at(c.view, x, y)
        if 0 < cx <= EnvX and 0 < cy <= EnvY:
            with self._lock:
                self._select(c.view, cx, cy)
            c.say("Cell info")
        return self.status(cid)

    def set_zoom(self, cid, open=None, mode=None, x0=None, y0=None, vis=None, rows=None,
                 scale=None, cols=None, follow=None):
        """Open, close, pick the mode, look, size (cols, rows) or cell size (scale) of, or
        move client `cid`'s zoom window; `follow`: it moves with the selected cell."""
        c = self.client(cid)
        caption = c.view.set_zoom(open, mode, x0, y0, vis, rows, scale, cols, follow)
        if caption:
            c.say(caption)
        return self.status(cid)

    def set_inspect(self, cid, on):
        """Inspect button. Delphi: MCoPShadowButton7Click."""
        c = self.client(cid)
        c.view.inspect = bool(on)
        c.say("Click on the image for cell info" if on else "")
        return self.status(cid)

    def clear_cell(self, cid):
        """Close the Current Cell panel: no cell selected. Delphi: MCoPShadowButton6Click."""
        v = self.client(cid).view
        v.select(None, None)
        track.stop(v)
        return self.status(cid)

    def _select(self, v, x, y):
        """Select world cell (x, y) in View `v` and follow the cell there. Caller holds the
        lock."""
        v.select(x, y)
        track.start(v, self.sim.world)
        v.follow_zoom()

    def cell_details(self, cid):
        """The Current Cell Info window (Delphi: CellInfoForm) of the followed cell, or its
        last state once it has died; None without a cell."""
        if not self.ready:
            return None
        v = self.client(cid).view
        with self._lock:
            if not v.cell_on:
                return None
            if v.cell_dead is not None:
                form = v.cell_dead[1] and dict(v.cell_dead[1])
            else:
                form = cell_info_form(self.sim.world, v.cell_x, v.cell_y)
            if form is not None:
                form["track"] = _track_state(v)
            return form

    def dna_stats(self, food="all", stage="all"):
        """DNA statistics of the living cells (dnastats.compute), None before the world is
        ready. Only the copy is taken under the lock; the counting runs outside it."""
        if not self.ready:
            return None
        with self._lock:
            key = (self._world_serial, food, stage)
            cached = self._dna_stats
            if cached is not None and cached[0] == key:
                return cached[1]
            snap = dnastats.snapshot(self.sim.world)
        data = dnastats.compute(snap, food, stage)
        self._dna_stats = (key, data)
        return data

    def set_view(self, cid, view_type, subtype):
        """Pick a mode from a list: a world view mode, or a zoom mode (opens the zoom)."""
        c = self.client(cid)
        c.say(c.view.set_mode(view_type, subtype))
        return self.status(cid)

    def restore(self, cid, state):
        """A page that reconnects to a server which has forgotten it (a restart) brings
        back its view: {"view": View.state(), "inspect", "cell": {x, y}}. Ignored for a
        client the server still knows. Returns whether it was applied."""
        c = self.client(cid)
        if not c.fresh:
            return False
        c.fresh = False
        v = c.view
        view = state.get("view") or {}
        try:
            if "world" in view:
                try:
                    v.set_world_mode(int(view["world"]["mode"]))
                except ValueError:  # a mode removed since (2026-10-05): the first one
                    pass
            z = view.get("zoom")
            if z:
                v2 = z.get("vis") == "v2"
                v.set_zoom(bool(z["open"]), int(z["mode"]), int(z["x0"]), int(z["y0"]),
                           z.get("vis"), z.get("h") if v2 else None,
                           int(z.get("scale") or 1) if v2 else None)
            v.inspect = bool(state.get("inspect"))
            cell = state.get("cell")
            if cell and 0 < int(cell["x"]) <= EnvX and 0 < int(cell["y"]) <= EnvY:
                v.select(int(cell["x"]), int(cell["y"]))
                if self.ready:
                    with self._lock:
                        track.start(v, self.sim.world)
            if z and z.get("follow"):
                v.set_zoom(follow=True)
        except (ValueError, TypeError, KeyError):
            pass
        return True

    # --- world view pictures ---------------------------------------------------------

    def _visualize(self):
        """Hand the world to the render thread. Delphi calls Visualize after every
        iteration (and when paused, after clicks). Caller holds the lock."""
        self.frames.submit(self.sim.world)
        self._frames_stale = False

    def _refresh_frames(self):
        """The render thread skipped a snapshot while busy. While running, the next
        iteration hands over a new one; when stopped, hand over the world now."""
        if not self.running and self.ready:
            with self._lock:
                self._visualize()

    def _world_changed(self):
        """The world changed outside an iteration (restart, Doomsday, settings, Step,
        Pause). Caller holds the lock."""
        self._world_serial += 1
        if self._watched():
            self._visualize()
        else:
            self._frames_stale = True

    def _watched(self):
        """Someone looks at the world view: a connected client that shows its page, or a
        request for the world picture within WATCH_TIMEOUT_S."""
        if time.monotonic() - self._last_frame_request < WATCH_TIMEOUT_S:
            return True
        return any(c.watching for c in list(self._clients.values()))

    # --- loop ------------------------------------------------------------------------

    def _run(self):
        try:
            # The first call compiles the jitted code (~35 s, then cached). Warm up on a
            # throwaway world so the real one starts at iteration 0 with the logo intact;
            # the pictures too, so the first client does not wait for their compilation.
            warm = Simulation(seed=self.seed)
            warm.iterate(1)
            warm_up_render(warm.world)
            self.sim = Simulation(seed=self.seed)
        except Exception as e:  # surfaced through status()
            self.error = f"{type(e).__name__}: {e}"
            self.message = "Simulation failed to start"
            raise
        self.message = ""
        self.ready = True

        while True:
            with self._cond:
                while not self._commands and not self._stop:
                    if not self.running:
                        self._cond.wait()
                        continue
                    rest = self._rest()
                    if rest <= 0:
                        break
                    self._cond.wait(rest)     # SYNC: until the next iteration is due
                if self._stop:
                    return
                commands = list(self._commands)
                self._commands.clear()
            t = time.perf_counter()
            its = self._its_done
            for name, arg, done in commands:
                try:
                    self._apply(name, arg)
                finally:
                    done.set()
            if self.running and self._rest() <= 0:
                self._iteration(at=server_ms(self._beat()))
            self._update_speed()
            self._emit()
            if self._its_done > its:
                timings = self.sim.timings.copy()
                self.sim.timings[:] = 0
                self.perf.iterations(self._its_done - its, timings, time.perf_counter() - t)

    def _apply(self, name, arg=None):
        sim = self.sim
        if name == "start":
            if not self.running:
                with self._lock:
                    if sim.CurBio == 0 and not self._w_reset:  # WorkFlow: empty world -> new one
                        self._reset_board()
                        self._world_changed()
                self.running = True
                self.message = "Run"
                self._reset_speed()
        elif name == "pause":
            if self.running:
                self.running = False
                self.message = "Pause"
                self.speed = 0.0
                self._after_run()
        elif name == "step":
            if not self.running:
                self.message = "Step"
                self._iteration()
                self._after_run()
        elif name == "restart":
            sim.random_par_do = True   # MCoPShadowButton4Click: a world with random parameters
            self._restart()
        elif name == "doomsday":
            self.message = "DOOMSDAY"
            with self._lock:
                sim.doomsday()
                # then the world cools down as before Restart the world after, with no
                # restart at the end (user decision, 2026-10-27)
                self._doom_end = int(sim.world.Its) + DOOMSDAY_BEFORE_RESTART
                self._world_changed()
        elif name == "settings":
            changes, restart = arg
            with self._lock:
                apply_settings(sim.world.envp, changes)   # TForm3.CollectData
                if restart:
                    sim.random_par_do = False  # BitBtn1Click: keep these parameters
                else:
                    ReCalcEnv(sim.world.envp)  # BitBtn2Click
                    ReCalcDNAConsts(sim.world.envp)
                    self._world_changed()
            if restart:
                self._restart()
            else:
                self.message = "Changes accepted"

    def _restart(self):
        self.message = "World restarted"
        if self.running:
            self._w_reset = True   # applied after the current iteration, as in WorkFlow
        else:
            with self._lock:
                self._reset_board()
                self._season = None
                self._world_changed()  # show the new world (Delphi waits for Start)

    def _reset_board(self):
        """A new world: the selections are points again. Caller holds the lock."""
        self.sim.reset_board()
        self._doom_end = 0
        for c in list(self._clients.values()):
            track.stop(c.view)

    def _follow_cells(self):
        """The selected cells move with their cells (track.py). Caller holds the lock."""
        w = self.sim.world
        for c in list(self._clients.values()):
            track.follow(c.view, w, self._last_state)

    def _last_state(self, x, y):
        """(panel, window) of the cell at (x, y): what stays shown once it has died."""
        w = self.sim.world
        return show_bio_info(w, x, y), cell_info_form(w, x, y)

    def _iteration(self, at=None):
        """One iteration; `at`: when it was due (server_ms), for its SYNC packets."""
        sim = self.sim
        perf = self.perf
        at = server_ms() if at is None else at
        t = time.perf_counter()
        with self._lock:
            t1 = time.perf_counter()
            perf.add("lock", t1 - t)       # waited for the hub, the zoom or a cell request
            sim.iterate(1)
            t2 = time.perf_counter()
            self._follow_cells()
            self._collect_events()
            perf.add("zoom", time.perf_counter() - t2)
            self.message = hint_message(int(sim.world.Its), self.message)
            self._track_season()
            if self._w_reset:
                self._reset_board()
                self._w_reset = False
                self._season = None
            elif sim.CurBio == 0 and self.autorestart:
                self._reset_board()
                self._season = None
            elif 0 < sim.world.envp[0]["RestartAfter"] <= sim.world.Its:
                # Settings > Restart the world after: a new world with random parameters
                # (user decision, 2026-10-27)
                its = int(sim.world.Its)
                sim.random_par_do = True
                self._reset_board()
                self._season = None
                self.message = f"World restarted after {its:,} iterations".replace(",", " ")
            elif sim.world.Its == sim.world.envp[0]["RestartAfter"] - DOOMSDAY_BEFORE_RESTART:
                sim.doomsday()
                self.message = "DOOMSDAY"
            elif self._cooling_down():
                CoolDown(sim.world.envp)
                self.message = "The world is cooling down"
            t3 = time.perf_counter()
            self._world_changed()
            t4 = time.perf_counter()
            perf.add("handover", t4 - t3)
            self._sync_packets(at)
            perf.add("zoom", time.perf_counter() - t4)
        self._speed_its += 1
        self._its_done += 1

    def _cooling_down(self):
        """Whether this iteration lowers light and temperature: at 1000, 900, ... 100
        iterations before Restart the world after, or before the end the Doomsday button
        set (2000 iterations after it)."""
        w = self.sim.world
        for end in (int(w.envp[0]["RestartAfter"]), self._doom_end):
            left = end - int(w.Its)
            if 0 < left <= COOL_DOWN_BEFORE_RESTART and left % COOL_DOWN_EVERY == 0:
                return True
        return False

    def _collect_events(self):
        """v2 zoom windows: note what happened in them in this iteration."""
        for c in list(self._clients.values()):
            v = c.view
            if c.connections and v.zoom_on and v.zoom_vis == "v2":
                v.accumulate(self.sim.world)

    def _sync_packets(self, at):
        """SYNC: the zoom packet of this iteration for each page with a zoom window, queued
        in the order of the iterations for the hub to send them all. `at`: when the
        iteration was due, so that the packets go by the beat. After _world_changed, so
        that its key is the one frame_packet would give. Caller holds the lock."""
        w = self.sim.world
        for c in list(self._clients.values()):
            v = c.view
            if not (self.sync_fps and c.connections and v.zoom_on and v.zoom_vis == "v2"):
                continue
            key = ("zoom", self._world_serial, v.zoom_serial, "cells")
            meta, data = cells_packet(v, v.zoom_slice(w), v.take_events(), v.zoom_sun(w),
                                      int(w.Its), at, _selection(v))
            c.sync_packets.append((key, meta, data))

    def _rest(self):
        """Seconds until the next iteration is due: under SYNC, a beat of 1 / fps; 0 when
        it is due, or without SYNC."""
        if self._next_at is None or not self.sync_fps:
            return 0
        return self._next_at - time.monotonic()

    def _beat(self):
        """An iteration begins: when it was due (monotonic), and under SYNC when the next
        one is. The beat stays steady; an iteration that begins late (the one before took
        longer than the beat, or the pace was just set) starts it again from now, without
        hurrying to catch up."""
        now = time.monotonic()
        fps = self.sync_fps
        if not fps:
            self._next_at = None
            return now
        period = 1 / fps
        due = self._next_at
        base = due if due is not None and now - due < period / 4 else now
        self._next_at = base + period
        return base

    def _after_run(self):
        """WorkFlow draws once more after its loop ends (Pause, Step). The last iteration
        may have been skipped by a busy render thread; this hands it over again."""
        with self._lock:
            if self._watched():
                self._visualize()

    def _track_season(self):
        """Season icon switching from TForm1.ReCalcEnv."""
        P = self.sim.world.envp[0]
        if not P["isSeason"] or P["SeasonIts"] <= 0:
            return
        p = P["SeasonCurr"] / P["SeasonIts"]
        if P["SeasonType"]:
            if p > 0.75:
                self._season = 2
            elif 0.25 < p < 0.75:
                self._season = 1
        else:
            if p > 0.75:
                self._season = 0
            elif 0.25 < p < 0.75:
                self._season = 3

    def _reset_speed(self):
        self._speed_its = 0
        self._speed_t = time.monotonic()

    def _update_speed(self):
        dt = time.monotonic() - self._speed_t
        if dt >= 0.5:
            if self.running:
                self.speed = self._speed_its / dt
            self._reset_speed()
