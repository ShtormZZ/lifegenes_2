"""World view pictures for all clients: drawn in a background thread, encoded once.

After each iteration the simulation thread hands over a snapshot of the world
(`WorldFrames.submit`, called under the engine lock). The render thread draws all world
view modes from it (render.VisualizeAll) while the simulation runs on. If the render
thread is still busy with the previous snapshot, the iteration is skipped for the
pictures (docs/PLAN2.md, decision 5). The latest state is never lost: a skipped submit is marked
pending, and when the render thread is done it asks the engine for a fresh snapshot
(`refresh`), which the engine gives unless its next iteration will do it anyway.

The pictures are scaled down and encoded lazily, once per mode and version, whoever asks.
"""
import logging
import threading
import time

import numpy as np

from .constants import EnvX, EnvY
from .render import (FRAMES_SHAPE, PicH, PicW, SNAP_DTYPE, Downsample, ExtractRows,
                     DEFAULT_QUALITY, ExtractSnapshot, VisualizeAll, to_png, to_webp)

log = logging.getLogger(__name__)

ENCODERS = {"webp": to_webp, "png": to_png}


class WorldFrames:
    def __init__(self, refresh, on_drawn=None, perf=None):
        """`refresh()` runs in the render thread after a submit was skipped while it was
        busy; it should submit the current world unless the next iteration will.
        `on_drawn()` runs in the render thread after each new version of the pictures.
        `perf` (perf.Perf) gets the time of each drawing."""
        self._refresh = refresh
        self._on_drawn = on_drawn
        self._perf = perf
        self.pics = np.zeros(FRAMES_SHAPE, np.uint8)  # one pixel per cell, [mode, x, y]
        self.version = 0              # of `pics`; 0 until the first snapshot is drawn
        self.its = 0                  # the iteration `pics` show
        self._snap = np.zeros((EnvX + 1, EnvY + 1), SNAP_DTYPE)
        self._rows = np.zeros((EnvY + 1, 2), np.float32)   # light, temperature
        self._snap_evo = 0
        self._snap_its = 0
        self._cond = threading.Condition()   # guards the snapshot handover and `version`
        self._busy = False            # a snapshot waits for the render thread or is drawn
        self._pending = False         # a submit was skipped while busy
        self._stop = False
        self._pics_lock = threading.Lock()   # drawing vs reading `pics`
        self._cache = {}              # (mode, fmt) -> (version, its, bytes)
        self._cache_locks = {}        # (mode, fmt) -> Lock: one encoding per key at a time
        self._cache_guard = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="lifegenes-render", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self, timeout=5):
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        self._thread.join(timeout)

    def submit(self, world, evolution_max):
        """Hand over the world as it is now. The caller holds the engine lock, so the
        world is between iterations. Returns False if the render thread was busy."""
        with self._cond:
            if self._busy:
                self._pending = True
                return False
            ExtractSnapshot(self._snap, world.BioMass, world.EnvO, world.EnvCO, world.EnvBI)
            ExtractRows(self._rows, world.envp)
            self._snap_evo = int(evolution_max)
            self._snap_its = int(world.Its)
            self._busy = True
            self._pending = False
            self._cond.notify_all()
            return True

    def wait(self, version, timeout):
        """Wait until the pictures are newer than `version`. Returns False on timeout."""
        with self._cond:
            return self._cond.wait_for(lambda: self.version > version or self._stop, timeout)

    def picture(self, mode, fmt="webp", quality=DEFAULT_QUALITY):
        """(version, its, encoded bytes) of world view `mode`, scaled down to the picture
        size; a WebP at `quality` (render.WEBP_LEVELS). Encoded once per version and
        quality; later calls get the cached bytes."""
        key = (mode, fmt, quality if fmt == "webp" else None)
        with self._cache_guard:
            lock = self._cache_locks.setdefault(key, threading.Lock())
        with lock:
            cached = self._cache.get(key)
            if cached is not None and cached[0] == self.version:
                return cached
            small = np.empty((PicH, PicW, 3), np.uint8)
            with self._pics_lock:
                Downsample(self.pics[mode], small)
                version, its = self.version, self.its
            data = to_webp(small, quality) if fmt == "webp" else ENCODERS[fmt](small)
            cached = (version, its, data)
            self._cache[key] = cached
            return cached

    def _run(self):
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._busy or self._stop)
                if self._stop:
                    return
            try:
                with self._pics_lock:
                    t = time.perf_counter()
                    VisualizeAll(self.pics, self._snap, self._rows, self._snap_evo)
                    if self._perf is not None:
                        self._perf.add_draw(time.perf_counter() - t)
                    self.its = self._snap_its
                    self.version += 1
            except Exception:
                log.exception("world view rendering failed")
            with self._cond:
                self._busy = False
                pending = self._pending
                self._pending = False
                self._cond.notify_all()
            if self._on_drawn is not None:
                self._on_drawn()
            if pending:
                self._refresh()
