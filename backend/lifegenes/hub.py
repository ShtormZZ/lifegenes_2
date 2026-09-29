"""WebSocket hub: pushes the status, the statistics, the client's own view and its
pictures to every open page.

Each browser tab keeps one WebSocket, /ws?client=<id> (the id of its engine.Client, the
same one REST calls send as X-Client-Id). The page's first message is `hello`.

Server -> page:
- text {"type": "status", ...}: the shared status, serialized once per tick for all;
- text {"type": "stats", "stats": {...}}: Global Info, when it changes;
- text {"type": "me", "view", "inspect", "message", "cell"}: this client's own state
  (`view` is render.View.state(): the world view mode and the zoom window);
- text {"type": "error", "message"}: a request of this client failed;
- text {"type": "new_id"}: another page is connected with this id (a duplicated tab
  copies sessionStorage): the page should take a new id and connect again;
- binary: a picture. uint32 LE length of a JSON header ({kind, mode, fmt, count, its}),
  the header, then the image bytes. `kind` is "world" (the world picture) or "zoom" (the
  zoom window: v1, `count` animation frames stacked vertically; v2, fmt "cells": the cell
  records of zoom2.CELL_DTYPE, `w` x `h` with the border, header {x0, y0, w, h, stride,
  sun}; `sun`: the light of each row, `h` values).

Messages are compressed when the browser agrees (permessage-deflate, on by default in
uvicorn): the zoom's cell records shrink several times, the pictures (WebP) hardly.

Page -> server (JSON): hello {restore}, ack {kind} (picture drawn), interval {ms},
visible {on}, view {view_type, subtype}, click {x, y, button} (on the world picture),
zoom {open, mode, x0, y0, vis, cols, rows, scale} (each optional), zoom_click {x, y},
inspect {on}, deselect.

Flow control, for each kind of picture: one in flight. The next one goes after the ack,
no sooner than the client's interval, and it is always the newest: versions in between
are skipped, so a slow client gets fewer pictures and delays nobody. Pictures are drawn
and encoded in worker threads, one task per kind, so a zoom series does not hold up the
world picture; one loop sends everything. JSON messages are coalesced the same way
(only the latest status/stats/me waits to be sent). Everything that takes the
simulation lock runs in worker threads, so the event loop never waits for an iteration.
"""
import asyncio
import json
import logging
import struct
import time

from fastapi import WebSocket, WebSocketDisconnect

from .render import ZOOM, ZOOM_COLS, ZOOM_ROWS, PicH, PicW

log = logging.getLogger(__name__)

TICK_S = 0.25                 # status, messages and the selected cell
DEFAULT_INTERVAL_S = 0.5      # between pictures, until the page says otherwise
MIN_INTERVAL_S = 0.05
MAX_INTERVAL_S = 10.0
ACK_TIMEOUT_S = 5.0           # a picture never acknowledged no longer blocks the next
HELLO_TIMEOUT_S = 5.0
KINDS = ("world", "zoom")


def picture_message(meta, data):
    header = json.dumps(meta).encode()
    return struct.pack("<I", len(header)) + header + data


class Stream:
    """One kind of picture of a session."""

    def __init__(self, kind):
        self.kind = kind
        self.acked = True
        self.last_key = None          # of the last picture made
        self.sent_at = 0.0
        self.task = None              # making the next picture
        self.ready = None             # a picture made and not sent yet


class Session:
    """One open page."""

    def __init__(self, hub, ws, cid):
        self.hub = hub
        self.engine = hub.engine
        self.ws = ws
        self.cid = cid
        self.client = self.engine.client(cid)
        self.wake = asyncio.Event()
        self.visible = True
        self.interval = DEFAULT_INTERVAL_S
        self.streams = {k: Stream(k) for k in KINDS}
        self.out = {}                 # "status" / "stats" / "me" -> text waiting to be sent
        self.sent_me = None
        self.cell = None              # the selected cell as last computed
        self.cell_key = None          # (world serial, view serial) it was computed for

    # --- outgoing ----------------------------------------------------------------------

    def queue_me(self):
        c = self.client
        v = c.view
        me = json.dumps({"type": "me", "view": v.state() if self.engine.ready else None,
                         "inspect": v.inspect, "message": self.engine.message_for(c),
                         "cell": self.cell})
        if me != self.sent_me:
            self.out["me"] = me
            self.wake.set()

    def set_cell(self, cell, key):
        self.cell = cell
        self.cell_key = key

    async def send_loop(self):
        while True:
            self.wake.clear()
            for kind in ("status", "stats", "me"):
                text = self.out.pop(kind, None)
                if text is not None:
                    await self.ws.send_text(text)
                    if kind == "me":
                        self.sent_me = text
            timeout = None
            for s in self.streams.values():
                if s.ready is not None and not self.visible:
                    s.ready = None            # hidden meanwhile: send a new one on return
                    s.last_key = None
                if s.ready is not None:
                    msg, s.ready = s.ready, None
                    s.acked = False
                    s.sent_at = time.monotonic()
                    await self.ws.send_bytes(msg)
                wait = self._schedule(s)
                if wait is not None:
                    timeout = wait if timeout is None else min(timeout, wait)
            try:
                await asyncio.wait_for(self.wake.wait(), timeout)
            except TimeoutError:
                pass

    def _schedule(self, s):
        """Start making the next picture of stream `s` if it is due. Returns the seconds
        until it may be, or None to wait for a change."""
        now = time.monotonic()
        if not s.acked:
            if now - s.sent_at < ACK_TIMEOUT_S:
                return s.sent_at + ACK_TIMEOUT_S - now
            s.acked = True
        if not (self.visible and self.engine.ready) or s.task is not None or s.ready is not None:
            return None
        delay = s.sent_at + self.interval - now
        if delay > 0:
            return delay
        key = self.engine.frame_key(self.cid, s.kind)
        if key is not None and key != s.last_key:
            s.task = asyncio.create_task(self._make(s))
        return None

    async def _make(self, s):
        try:
            packet = await asyncio.to_thread(self.engine.frame_packet, self.cid, s.kind)
            if packet is not None and packet[0] != s.last_key:
                key, meta, data = packet
                s.last_key = key
                s.ready = self.hub.picture(key, meta, data)
        except Exception:
            log.exception("picture %s for %s", s.kind, self.cid)
        finally:
            s.task = None
            self.wake.set()

    # --- incoming ----------------------------------------------------------------------

    async def handle(self, msg):
        kind = msg.get("type")
        e = self.engine
        if kind == "ack":
            s = self.streams.get(msg.get("kind", "world"))
            if s is None:
                raise ValueError(f"no picture kind {msg.get('kind')}")
            s.acked = True
            self.wake.set()
        elif kind == "interval":
            self.interval = min(max(float(msg["ms"]) / 1000, MIN_INTERVAL_S), MAX_INTERVAL_S)
            self.wake.set()
        elif kind == "visible":
            self.visible = bool(msg["on"])
            await asyncio.to_thread(e.set_watching, self.cid, self.visible)
            self.wake.set()
        elif kind in ("view", "click", "zoom", "zoom_click", "inspect", "deselect"):
            if not e.ready:
                raise ValueError("simulation is starting")
            if kind == "view":
                st = await asyncio.to_thread(e.set_view, self.cid, str(msg["view_type"]),
                                             int(msg["subtype"]))
            elif kind == "click":
                x, y, button = int(msg["x"]), int(msg["y"]), msg["button"]
                if not (0 <= x < PicW and 0 <= y < PicH and button in ("left", "right")):
                    raise ValueError(f"bad click: {x}, {y}, {button}")
                st = await asyncio.to_thread(e.view_click, self.cid, x, y, button)
            elif kind == "zoom":
                conv = {"open": bool, "mode": int, "x0": int, "y0": int, "vis": str, "rows": int,
                        "scale": int, "cols": int}
                args = {k: f(msg[k]) for k, f in conv.items() if msg.get(k) is not None}
                st = await asyncio.to_thread(e.set_zoom, self.cid, **args)
            elif kind == "zoom_click":
                x, y = int(msg["x"]), int(msg["y"])
                if not (0 <= x < ZOOM_COLS[1] * ZOOM and 0 <= y < ZOOM_ROWS[1] * ZOOM):
                    raise ValueError(f"bad zoom click: {x}, {y}")
                st = await asyncio.to_thread(e.zoom_click, self.cid, x, y)
            elif kind == "inspect":
                st = await asyncio.to_thread(e.set_inspect, self.cid, bool(msg["on"]))
            else:
                st = await asyncio.to_thread(e.clear_cell, self.cid)
            self.set_cell(st.get("cell"), (e.world_serial, self.client.view.serial))
            self.queue_me()
        else:
            raise ValueError(f"unknown message: {kind}")

    async def hello(self):
        """The page's first message: brings back its view if the server forgot it."""
        text = await asyncio.wait_for(self.ws.receive_text(), HELLO_TIMEOUT_S)
        msg = json.loads(text)
        if msg.get("type") != "hello":
            raise ValueError("expected hello")
        await asyncio.to_thread(self.engine.restore, self.cid, msg.get("restore") or {})

    async def run(self):
        if self.client.connections:
            await self.ws.send_text(json.dumps({"type": "new_id"}))
            return
        self.client.connections += 1
        try:
            await self._run()
        finally:
            self.client.connections -= 1
            self.client.watching = False
            for s in self.streams.values():
                if s.task is not None:
                    s.task.cancel()

    async def _run(self):
        await self.hello()
        e = self.engine
        await asyncio.to_thread(e.set_watching, self.cid, True)
        if e.ready:
            key = (e.world_serial, self.client.view.serial)
            _, _, cells = await asyncio.to_thread(e.tick, None, [self.cid], False)
            self.set_cell(cells[self.cid], key)
        hub = self.hub
        if hub.status_text:
            self.out["status"] = hub.status_text
        if hub.stats_text:
            self.out["stats"] = hub.stats_text
        self.queue_me()
        sender = asyncio.create_task(self.send_loop())
        try:
            while True:
                receiver = asyncio.ensure_future(self.ws.receive_text())
                done, _ = await asyncio.wait({receiver, sender}, return_when=asyncio.FIRST_COMPLETED)
                if sender in done:
                    receiver.cancel()
                    sender.result()           # a send failed: the page is gone
                    return
                try:
                    await self.handle(json.loads(receiver.result()))
                except (ValueError, KeyError, TypeError) as err:
                    await self.ws.send_text(json.dumps({"type": "error", "message": str(err)}))
        finally:
            sender.cancel()


class Hub:
    def __init__(self, engine, frontend_version=lambda: None):
        self.engine = engine
        self._frontend_version = frontend_version
        self.sessions = set()
        self.status_text = None
        self.stats_text = None
        self._stats_version = None
        self._pictures = {}           # (kind, mode) -> (key, message): shared world views
        self._loop = None
        self._task = None

    def start(self):
        self._loop = asyncio.get_running_loop()
        self.engine.add_listener(self._notify)
        self._task = asyncio.create_task(self._ticker())

    async def stop(self):
        if self._task:
            self._task.cancel()

    async def serve(self, ws: WebSocket, cid):
        session = Session(self, ws, cid)
        self.sessions.add(session)
        try:
            await session.run()
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, json.JSONDecodeError):
            pass
        except RuntimeError as err:       # sending on a closed socket
            log.debug("session %s: %s", cid, err)
        finally:
            self.sessions.discard(session)

    def picture(self, key, meta, data):
        """The message for a picture. World views are the same for everybody who watches
        that mode, so their message is built once per version."""
        if meta["kind"] != "world":
            return picture_message(meta, data)
        slot = (meta["kind"], meta["mode"], meta["fmt"])
        cached = self._pictures.get(slot)
        if cached is None or cached[0] != key:
            cached = (key, picture_message(meta, data))
            self._pictures[slot] = cached
        return cached[1]

    # --- change notifications from the engine threads -----------------------------------

    def _notify(self):
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._wake_all)
        except RuntimeError:          # the loop is shutting down
            pass

    def _wake_all(self):
        for s in self.sessions:
            s.wake.set()

    # --- status tick -----------------------------------------------------------------

    async def _ticker(self):
        while True:
            try:
                await self._tick()
            except Exception:
                log.exception("hub tick failed")
            await asyncio.sleep(TICK_S)

    async def _tick(self):
        e = self.engine
        serial = e.world_serial
        need = {}
        for s in self.sessions:
            v = s.client.view
            key = (serial, v.serial)
            if key != s.cell_key:
                need[s] = key
        cids = [s.cid for s in need if s.client.view.cell_on]
        st, stats, cells = await asyncio.to_thread(e.tick, self._stats_version, cids)
        st["frontend_version"] = self._frontend_version()
        text = json.dumps({"type": "status", **st})
        sessions = list(self.sessions)
        if text != self.status_text:
            self.status_text = text
            for s in sessions:
                s.out["status"] = text
        if stats is not None:
            self._stats_version = stats["version"]
            self.stats_text = json.dumps({"type": "stats", "stats": stats})
            for s in sessions:
                s.out["stats"] = self.stats_text
        for s, key in need.items():
            if s in self.sessions:
                s.set_cell(cells.get(s.cid), key)
        for s in sessions:
            s.queue_me()
            s.wake.set()
