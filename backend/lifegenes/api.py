"""HTTP API and static frontend.

Run: uvicorn lifegenes.api:app --reload

`/` is the page for everybody: watching the world, its own view and zoom, cell info.
`/admin` is the same page with the controls, after signing in (auth.py); the endpoints
that change the world (commands, Auto restart, settings, Refresh and Quality for every
page) and the DNA statistics (/dna.html) require that sign-in.
"""
import asyncio
import hashlib
from contextlib import asynccontextmanager
from math import prod
from pathlib import Path
from typing import Any, Literal

import numpy as np

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, auth, dnastats
from .constants import (BIOCOLOR_B, BIOCOLOR_G, BIOCOLOR_R, DNAMax, DNAVar, MODCOLOR_B,
                        MODCOLOR_G, MODCOLOR_R, EnvX, EnvY, OMNI_EXTRA, OMNI_MAIN)
from .engine import COMMANDS, Engine
from .hub import Hub
from .render import PicH, PicW, WORLD_MODES, ZOOM_MODES
from .settings import SCHEMA
from .stats import PERIODS
from .winfix import patch_proactor

patch_proactor()

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

# Delphi: Unit1.pas, TForm1.N13Click
ABOUT_TEXT = "LifeGenes 1.01 Beta - Written by ShtormZ (sergey83@gmail.com) Website: lifegenes.ucoz.ru"


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = Engine()
    engine.start()
    hub = Hub(engine, frontend_version)
    hub.start()
    app.state.engine = engine
    app.state.hub = hub
    app.state.admin = auth.Admin.from_env()
    yield
    await hub.stop()
    engine.shutdown()


app = FastAPI(title="LifeGenes", lifespan=lifespan)
# Compressed HTTP answers: a graph history was ~100 KB of JSON, the scripts too (2026-10-07).
# The WebSocket compresses its own messages (permessage-deflate).
app.add_middleware(GZipMiddleware, minimum_size=1000)


class RevalidatingStaticFiles(StaticFiles):
    """Static files that browsers must revalidate on every load (cheap 304 via ETag),
    so a new frontend version shows up without a hard refresh."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def frontend_version():
    """Changes whenever a frontend file is added, removed or modified."""
    digest = hashlib.sha1()
    for f in sorted(FRONTEND_DIR.iterdir()):
        if f.is_file():
            st = f.stat()
            digest.update(f"{f.name}:{st.st_size}:{st.st_mtime_ns};".encode())
    return digest.hexdigest()[:12]


def _engine(request: Request) -> Engine:
    return request.app.state.engine


def _ready_engine(request: Request) -> Engine:
    engine = _engine(request)
    if not engine.ready:
        raise HTTPException(503, engine.error or "simulation is starting")
    return engine


def _cid(request: Request) -> str:
    """Id of the client (a browser tab): each has its own view of the shared world. Sent
    as the X-Client-Id header (or `client` query parameter); tools may omit it."""
    cid = request.headers.get("x-client-id") or request.query_params.get("client") or "default"
    return cid[:64]


def is_admin(request: Request) -> bool:
    return request.app.state.admin.valid(request.cookies.get(auth.COOKIE))


def require_admin(request: Request):
    """Endpoints that change the world: only for a signed-in admin."""
    if not is_admin(request):
        raise HTTPException(401, "admin sign-in required")


ADMIN = [Depends(require_admin)]


@app.get("/admin", include_in_schema=False)
def admin_page():
    """The page with the controls; it asks for the password if not signed in."""
    return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/me")
def me(request: Request):
    """Whether this browser is signed in as admin, and whether signing in is possible."""
    return {"admin": is_admin(request), "admin_enabled": request.app.state.admin.enabled}


class Login(BaseModel):
    password: str


@app.post("/api/login")
async def login(body: Login, request: Request, response: Response):
    """Sign in as admin: sets the session cookie. A wrong password is answered after a
    pause, which makes guessing slow."""
    admin = request.app.state.admin
    if not admin.enabled:
        raise HTTPException(403, "signing in is disabled on this server")
    if not admin.check_password(body.password):
        await asyncio.sleep(auth.FAIL_DELAY_S)
        raise HTTPException(401, "wrong password")
    response.set_cookie(auth.COOKIE, admin.token(), max_age=auth.TTL_S, httponly=True,
                        samesite="strict", secure=request.url.scheme == "https")
    return {"admin": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, httponly=True, samesite="strict")
    return {"admin": False}


@app.websocket("/ws")
async def ws(websocket: WebSocket, client: str = "default"):
    """The page's live connection: status, statistics, its own view and its pictures are
    pushed here; view changes come back. Protocol: hub.py."""
    await websocket.accept()
    await websocket.app.state.hub.serve(websocket, client[:64])


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/info")
def info():
    colors = {"food": np.stack([BIOCOLOR_R, BIOCOLOR_G, BIOCOLOR_B], 1).tolist(),
              "module": np.stack([MODCOLOR_R, MODCOLOR_G, MODCOLOR_B], 1).tolist(),
              # the omnivores 7..12: [main food, extra food], for their two colours in the zoom
              "omni": np.stack([OMNI_MAIN, OMNI_EXTRA], 1).tolist()}
    return {"world": {"width": EnvX, "height": EnvY}, "picture": {"width": PicW, "height": PicH},
            "colors": colors,
            "dna_genes": DNAMax, "about": f"{ABOUT_TEXT}\n\nWeb port {__version__}",
            "version": __version__}


@app.get("/api/info/species")
def species():
    """Help > Number of unique species. Delphi: Unit1.pas, TForm1.N4Click."""
    combinations = prod(int(v) for v in DNAVar[1:DNAMax + 1]) // 4
    return {"combinations": str(combinations),
            "text": f"Maximum number of unique DNA combinations: {combinations}"}


@app.get("/api/status")
def status(request: Request, stats_version: int | None = None):
    """Engine state, counters and indicators. Includes the full `stats` block (Global Info
    pages + graph history) only when `stats_version` differs from the server's.
    `frontend_version` lets an open page notice that the frontend files changed."""
    st = _engine(request).status(_cid(request), stats_version, stats=True)
    st["frontend_version"] = frontend_version()
    return st


@app.get("/api/stats/history/{period}")
def stats_history(period: int, request: Request):
    """A graph history of Global Info (`stats.PERIODS`): `periods` in the stats block says
    when each one has new points."""
    if not 0 <= period < len(PERIODS):
        raise HTTPException(404, f"unknown period: {period}")
    return _ready_engine(request).stats_history(period)


@app.post("/api/control/{name}", dependencies=ADMIN)
def control(name: str, request: Request):
    """Toolbar buttons: start, pause, step, restart, doomsday."""
    if name not in COMMANDS:
        raise HTTPException(404, f"unknown command: {name}")
    engine = _ready_engine(request)
    engine.command(name)
    return engine.status(_cid(request))


class Toggle(BaseModel):
    on: bool


@app.put("/api/autorestart", dependencies=ADMIN)
def autorestart(body: Toggle, request: Request):
    """Biology > Auto restart."""
    engine = _engine(request)
    engine.set_autorestart(body.on)
    return engine.status(_cid(request))


class Refresh(BaseModel):
    interval_ms: int | None = None
    sync: int | None = None


@app.put("/api/refresh", dependencies=ADMIN)
def refresh(body: Refresh, request: Request):
    """Refresh for every page (user decision, 2026-10-17): the time between pictures
    (`interval_ms`), or SYNC: the world at most `sync` iterations per second
    (engine.SYNC_FPS) and the zoom packet of every iteration for every page; 0 ends it."""
    engine = _engine(request)
    try:
        engine.set_refresh(body.interval_ms, body.sync)
    except ValueError as err:
        raise HTTPException(422, str(err)) from None
    return engine.status(_cid(request))


class Quality(BaseModel):
    level: str


@app.put("/api/quality", dependencies=ADMIN)
def quality(body: Quality, request: Request):
    """Quality of the world picture for every page: medium, high or best
    (render.WEBP_LEVELS; user decision, 2026-10-16)."""
    engine = _engine(request)
    try:
        engine.set_quality(body.level)
    except ValueError as err:
        raise HTTPException(422, str(err)) from None
    return engine.status(_cid(request))


@app.get("/api/frame")
def frame(request: Request, kind: Literal["world", "zoom"] = "world",
          format: Literal["webp", "png"] = "webp",
          mode: int | None = Query(None, ge=0, lt=len(WORLD_MODES))):
    """The client's world picture (or world view `mode`), or its zoom window:
    `X-Frame-Count` animation frames stacked vertically (Delphi plays them one after
    another for each iteration). In `format`, lossy WebP by default. 404 while the zoom
    window is closed. The page gets its pictures over the WebSocket; this is for tools."""
    got = _ready_engine(request).frame(_cid(request), format, kind, mode)
    if got is None:
        raise HTTPException(404, "the zoom window is closed")
    data, fmt, count, its = got
    media = "application/octet-stream" if fmt == "cells" else f"image/{fmt}"
    return Response(data, media_type=media,
                    headers={"Cache-Control": "no-store", "X-Frame-Count": str(count),
                             "X-Its": str(its)})


@app.get("/api/cell")
def cell(request: Request):
    """The Current Cell panel: substances, light and temperature at the selected point and,
    if a cell lives there, its state and 24 genes with descriptions. Delphi: ShowBioInfo.
    The same data comes with every /api/status as `cell`."""
    data = _ready_engine(request).status(_cid(request)).get("cell")
    if data is None:
        raise HTTPException(404, "no cell selected")
    return data


@app.get("/api/cell/details")
def cell_details(request: Request):
    """The Current Cell Info window (Delphi: CellInfoForm): tabs of labelled fields."""
    data = _ready_engine(request).cell_details(_cid(request))
    if data is None:
        raise HTTPException(404, "no live cell selected")
    return data


@app.get("/api/dna-stats", dependencies=ADMIN)
def dna_stats(request: Request, food: str = "all", stage: str = "all"):
    """DNA statistics of the living cells, for balance analysis (page /dna.html): per gene
    value the share of cells and their mean energy, mass, age and share of adults. A
    snapshot on every call; `food` (all or a food type) and `stage` (all, young, adult)
    select the cells."""
    if food != "all" and not (food.isdigit() and int(food) in dnastats.FOOD_NAMES):
        raise HTTPException(422, f"no food type {food}")
    if stage not in dnastats.STAGES:
        raise HTTPException(422, f"no stage {stage}")
    return _ready_engine(request).dna_stats(food, stage)


@app.get("/api/perf", dependencies=ADMIN)
def perf(request: Request, since: int | None = None):
    """Where the time of an iteration goes (perf.py): ms per iteration of each phase and
    the render thread's ms per drawing, one point per 50 iterations. With `since`, the
    version the page has, only {"version"} comes back until there is a new point."""
    return _engine(request).perf.to_json(since)


@app.get("/api/view")
def view_modes():
    """Names of the view modes, in click order."""
    return {"world": list(WORLD_MODES), "zoom": list(ZOOM_MODES)}


@app.get("/api/settings")
def get_settings(request: Request):
    """Biology > Settings: the window layout (tabs, groups, controls with their ranges) and
    the current values. Delphi: ParamsForm.pas, TForm3.FormShow."""
    return {"tabs": SCHEMA, "values": _ready_engine(request).settings()}


@app.put("/api/settings", dependencies=ADMIN)
def put_settings(changes: dict[str, Any], request: Request, restart: bool = False):
    """Apply the changed fields ("Apply settings"); `restart=true` also starts a new world
    with these parameters ("Restart world"). Returns the status with the new `settings`."""
    engine = _ready_engine(request)
    try:
        st = engine.apply_settings(changes, restart, cid=_cid(request))
    except ValueError as e:
        raise HTTPException(422, str(e))
    st["settings"] = engine.settings()
    return st


# Mounted last so /api routes take precedence.
app.mount("/", RevalidatingStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
