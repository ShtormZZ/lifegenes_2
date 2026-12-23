"""WebSocket hub: pushes the status, the statistics, the client's own view and its
pictures to every open page.

Each browser tab keeps one WebSocket, /ws?client=<id> (the id of its engine.Client, the
same one REST calls send as X-Client-Id). The page's first message is `hello`.

Server -> page:
- text {"type": "status", ...}: the shared status, serialized once per tick for all;
- text {"type": "stats", "stats": {...}}: Global Info, when it changes, while the page
  shows it. The first one carries the whole first graph history (`graphs`); later ones
  only its new points (`append`, after history version `since`, see stats.to_json).
  While the page's graphs are folded, the pages only, with neither;
- text {"type": "me", "view", "inspect", "message", "cell"}: this client's own state
  (`view` is render.View.state(): the world view mode and the zoom window);
- text {"type": "error", "message"}: a request of this client failed;
- text {"type": "new_id"}: another page is connected with this id (a duplicated tab
  copies sessionStorage): the page should take a new id and connect again;
- text {"type": "pong", "id", "t"}: the answer to a ping, `t` the server's clock (ms
  since the epoch) when it went;
- binary: a picture. uint32 LE length of a JSON header ({kind, mode, fmt, count, its, t};
  `t`: the server's clock when it went, as in pong; the world picture also `quality`,
  the admin's choice for all: engine.set_quality),
  the header, then the image bytes. `kind` is "world" (the world picture) or "zoom" (the
  zoom window: v1, `count` animation frames stacked vertically; v2, fmt "cells": the cell
  records of zoom2.CELL_DTYPE, `w` x `h` with the border, header {x0, y0, w, h, stride,
  sun, at}; `sun`: the light of each row, `h` values; `at`: the server's clock when the
  window was taken from the world, by which the page plays the packets).

Messages are compressed when the browser agrees (permessage-deflate, on by default in
uvicorn): the zoom's cell records shrink several times, the pictures (WebP) hardly.

Page -> server (JSON): hello {restore, show}, ack {kind} (picture drawn), visible {on}, show {world, stats, graphs} (each optional: what the page shows now; all
until it says otherwise; full screen zoom hides the world and the stats, the folded Graphs
list the graphs (user decision, 2026-10-16)), stats_full (the page could not add the new
points: send it everything again), view {view_type, subtype}, click {x, y, button} (on the
world picture), zoom {open, mode, x0, y0, vis, cols, rows, scale} (each optional),
zoom_click {x, y}, inspect {on}, deselect, ping {id} (the admin's Performance card:
the response time; the pong waits behind whatever is being sent, as any answer would).

Flow control, for each kind of picture: one in flight. The next one goes after the ack,
no sooner than the Refresh interval (engine.frame_interval_ms), and it is always the newest: versions in between
are skipped, so a slow client gets fewer pictures and delays nobody. Pictures are drawn
and encoded in worker threads, one task per kind, so a zoom series does not hold up the
world picture; one loop sends everything. JSON messages are coalesced the same way
(only the latest status/stats/me waits to be sent; the stats waiting are always made
from what the page was last sent). The world picture and the stats go only to a page
that shows them: hidden, they cost ~200 KB/s for nothing (2026-10-07), and nobody
watching the world spares the drawing (engine.set_watching). Everything that takes the
simulation lock runs in worker threads, so the event loop never waits for an iteration.

Refresh (the admin's choice for every page, PUT /api/refresh; engine.set_refresh): the
time between pictures, or SYNC: while the world runs, the zoom packets are the ones the
engine made after each iteration, all of them in order, sent as they come without waiting
for acks; the usual ones only while it stands. The pages only show it (2026-10-17; each
page chose its own interval, and an admin's page its own SYNC, before).
"""
import asyncio
import json
import logging
import struct
import time

from fastapi import WebSocket, WebSocketDisconnect

from .engine import server_ms
from .render import ZOOM, ZOOM_COLS, ZOOM_ROWS, PicH, PicW

log = logging.getLogger(__name__)

TICK_S = 0.25                 # status, messages and the selected cell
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
        self.ready = None             # (key, meta, data) of a picture made and not sent yet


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
        self.show_world = True        # the page shows the world picture
        self.show_stats = True        # ... and Global Info
        self.show_graphs = True       # ... with its graphs
        self.streams = {k: Stream(k) for k in KINDS}
        self.out = {}                 # "status" / "me" -> text waiting to be sent
        self.stats_out = None         # (text, first history version) waiting to be sent
        self.stats_version = None     # of the stats sent or waiting
        self.stats_history = None     # the first history version the page has
        self.pongs = []               # ids of the pings to answer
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

    def shows(self, kind):
        """Whether the page shows pictures of `kind` now."""
        return self.visible and (kind != "world" or self.show_world)

    def wants_stats(self):
        return self.visible and self.show_stats

    def stats_key(self):
        """(first history version the page has, graphs): which stats.to_json it gets."""
        return (self.stats_history, True) if self.show_graphs else (None, False)

    def _stats_again(self):
        """Make the page's stats again with the next tick (what it shows has changed)."""
        self.stats_out = None
        self.stats_version = None
        self.wake.set()

    def queue_stats(self, version, text, history):
        self.stats_out = (text, history)
        self.stats_version = version
        self.wake.set()

    async def _send_stats(self):
        out, self.stats_out = self.stats_out, None
        if out is None:
            return
        if not self.wants_stats():
            self.stats_version = None         # hidden meanwhile: made again on return
            return
        text, history = out
        await self.ws.send_text(text)
        self.stats_history = history

    async def send_loop(self):
        while True:
            self.wake.clear()
            pongs, self.pongs = self.pongs, []
            for pid in pongs:
                await self.ws.send_text(json.dumps({"type": "pong", "id": pid, "t": server_ms()}))
            text = self.out.pop("status", None)
            if text is not None:
                await self.ws.send_text(text)
            await self._send_stats()
            text = self.out.pop("me", None)
            if text is not None:
                await self.ws.send_text(text)
                self.sent_me = text
            await self._send_sync()
            timeout = None
            for s in self.streams.values():
                if s.ready is not None and not self.shows(s.kind):
                    s.ready = None            # hidden meanwhile: send a new one on return
                    s.last_key = None
                if s.ready is not None:
                    (_, meta, data), s.ready = s.ready, None
                    s.acked = False
                    s.sent_at = time.monotonic()
                    # built per page for its `t`: a copy of the bytes, microseconds
                    await self.ws.send_bytes(picture_message({**meta, "t": server_ms()}, data))
                wait = self._schedule(s)
                if wait is not None:
                    timeout = wait if timeout is None else min(timeout, wait)
            try:
                await asyncio.wait_for(self.wake.wait(), timeout)
            except TimeoutError:
                pass

    async def _send_sync(self):
        """SYNC: the zoom packets of the iterations, every one in order, as soon as they
        are made and without waiting for acks: the page plays them at their pace. A packet
        made the usual way (while the world stands) and not newer than one sent here is
        dropped: that one shows the same or later."""
        q = self.client.sync_packets
        if not q:
            return
        if not self.shows("zoom"):
            q.clear()                         # hidden: nothing to play
            return
        s = self.streams["zoom"]
        while q:
            key, meta, data = q.popleft()
            s.last_key = key
            s.sent_at = time.monotonic()
            await self.ws.send_bytes(picture_message({**meta, "t": server_ms()}, data))
            if s.ready is not None and (s.ready[0] == key or s.ready[1].get("at", 0) <= meta["at"]):
                s.ready = None

    def _schedule(self, s):
        """Start making the next picture of stream `s` if it is due. Returns the seconds
        until it may be, or None to wait for a change."""
        if s.kind == "zoom" and self.engine.sync_fps and self.engine.running:
            return None                       # SYNC: the iterations' own packets (_send_sync)
        now = time.monotonic()
        if not s.acked:
            if now - s.sent_at < ACK_TIMEOUT_S:
                return s.sent_at + ACK_TIMEOUT_S - now
            s.acked = True
        if not (self.shows(s.kind) and self.engine.ready) or s.task is not None or s.ready is not None:
            return None
        delay = s.sent_at + self.engine.frame_interval_ms / 1000 - now
        if delay > 0:
            return delay
        key = self.engine.frame_key(self.cid, s.kind, self.engine.quality)
        if key is not None and key != s.last_key:
            s.task = asyncio.create_task(self._make(s))
        return None

    async def _make(self, s):
        try:
            packet = await asyncio.to_thread(self.engine.frame_packet, self.cid, s.kind,
                                             quality=self.engine.quality)
            if packet is not None and packet[0] != s.last_key:
                s.last_key = packet[0]
                s.ready = packet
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
        elif kind == "visible":
            self.visible = bool(msg["on"])
            await self._update_watching()
        elif kind == "show":
            if msg.get("world") is not None:
                world = bool(msg["world"])
                if world and not self.show_world:
                    self.streams["world"].sent_at = 0.0     # shown again: a picture at once
                self.show_world = world
            if msg.get("stats") is not None:
                self.show_stats = bool(msg["stats"])
            if msg.get("graphs") is not None and bool(msg["graphs"]) != self.show_graphs:
                self.show_graphs = bool(msg["graphs"])
                self._stats_again()               # unfolded: the graphs at once
            await self._update_watching()
        elif kind == "ping":
            self.pongs.append(int(msg["id"]))
            self.wake.set()
        elif kind == "stats_full":
            self.stats_out = None
            self.stats_version = None
            self.stats_history = None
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
                        "scale": int, "cols": int, "follow": bool}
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

    async def _update_watching(self):
        await asyncio.to_thread(self.engine.set_watching, self.cid, self.shows("world"))
        self.wake.set()

    async def hello(self):
        """The page's first message: brings back its view if the server forgot it."""
        text = await asyncio.wait_for(self.ws.receive_text(), HELLO_TIMEOUT_S)
        msg = json.loads(text)
        if msg.get("type") != "hello":
            raise ValueError("expected hello")
        show = msg.get("show") or {}      # a page that starts in full screen: no world picture
        self.show_world = bool(show.get("world", True))
        self.show_stats = bool(show.get("stats", True))
        self.show_graphs = bool(show.get("graphs", True))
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
            if not self.client.connections:
                self.client.sync_packets.clear()      # nobody to play them
            for s in self.streams.values():
                if s.task is not None:
                    s.task.cancel()

    async def _run(self):
        await self.hello()
        e = self.engine
        await self._update_watching()
        if e.ready:
            key = (e.world_serial, self.client.view.serial)
            _, cells, _ = await asyncio.to_thread(e.tick, [self.cid])
            self.set_cell(cells[self.cid], key)
        if self.hub.status_text:
            self.out["status"] = self.hub.status_text
        self.queue_me()                   # the stats follow with the next tick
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
        sessions = list(self.sessions)
        wants = {(s.stats_version, *s.stats_key()) for s in sessions if s.wants_stats()}
        st, cells, stats = await asyncio.to_thread(e.tick, cids, wants)
        st["frontend_version"] = self._frontend_version()
        text = json.dumps({"type": "status", **st})
        if text != self.status_text:
            self.status_text = text
            for s in sessions:
                s.out["status"] = text
        # one text for all the pages that have the same history (most of them)
        texts = {key: json.dumps({"type": "stats", "stats": js}) for key, js in stats.items()}
        for s in sessions:
            key = s.stats_key()
            if s.wants_stats() and s.stats_version != st.get("stats_version") and key in stats:
                js = stats[key]
                # without the graphs the page keeps no history: unfolded, it gets it all
                history = js["periods"][0]["version"] if key[1] else None
                s.queue_stats(js["version"], texts[key], history)
        for s, key in need.items():
            if s in self.sessions:
                s.set_cell(cells.get(s.cid), key)
        for s in sessions:
            s.queue_me()
            s.wake.set()
