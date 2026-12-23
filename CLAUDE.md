# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

LifeGenes is an artificial-life simulator: a Python (Numba) backend and a JS web frontend. It started as a port of the Delphi program LifeUltraLite and became an independent descendant on 2026-09-28 (user decision). Its code, balance and features are its own now. Nothing reads the Delphi sources, and changes don't need to match or cite them.

`readme.md` introduces the simulator, local setup, controls and license. Keep it and `Changelog.md` in English. `Changelog.md` lists changes by version (newest first) and is the record of every user-visible, logic or balance change. The version itself is in `backend/lifegenes/VERSION` (a text file, so bumping it doesn't recompile Numba), and the page shows it next to the logo and in About. Add each change to the top section, and bump `VERSION` when starting a new section: `test_changelog_matches_version` checks that they match. `docs/TODO.md` collects ideas. `/dna.html` (`dnastats.py`, `/api/dna-stats`) is a static per-gene statistics page for balance analysis.

History, kept for reference only: `spec.md` and `spec2.md` are the port's original tasks, `docs/PLAN.md` and `docs/PLAN2.md` their plans (stages 0–16), and `docs/delphi-bugs.md` the closed list of how the port differed from Delphi up to 2026-09-28.

## Commands

The virtualenv uses Python 3.12 (`py -3.12`). On Windows, call `.venv/Scripts/python` directly.

```
py -3.12 -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # setup
.venv/Scripts/python -m pytest                                     # all tests
.venv/Scripts/python -m pytest backend/tests/test_helpers.py -k decision   # single test
.venv/Scripts/python -m uvicorn lifegenes.api:app --reload         # server + frontend at http://localhost:8000
LIFEGENES_ADMIN_PASSWORD=... .venv/Scripts/python -m uvicorn lifegenes.api:app --host 0.0.0.0   # LAN; / to watch, /admin for the controls
.venv/Scripts/python backend/tools/snapshot.py out.png --its 800 --view 1   # PNG of a world view mode (--zoom X,Y for zoom)
```

The first run after changing any file in `backend/lifegenes/` recompiles for ~30 s (`Iteration` is large). Later runs load from the Numba cache in `backend/.numba_cache/<hash of the package sources>` (set up in `lifegenes/__init__.py`). Don't rely on Numba's own per-file cache check: it misses changes in called functions, so a caller would keep running a stale callee.

## Code conventions

- Simulation code is `@njit` (Numba). Cells live in one NumPy structured array, `BioMass` (dtype `BIO_DTYPE`, shape `[EnvX+1, EnvY+1]`). World parameters are the record `envp[0]` (dtype `ENVP_DTYPE`). The world is 1458×844 cells; the world picture is 729×422, each pixel averaging 2×2 cells (`render.SCALE`, `Downsample`).
- Names keep the Pascal spelling they were ported with (`BioMass`, `EnvP.BIOMatureAge`, `DNA_HaveAdultModule`, `Enrgy`). New code follows the names around it. Existing `# Delphi: <file>` and `Delphi bug #N` comments are history: leave them, but new code doesn't need them.
- Indices are 1-based: index 0 is padding. On the grid, index 0 is also the "off-world" value that `GetY` returns and the neighbour queries reject. X wraps around; Y does not.
- Passing `BioMass[x, y]` gives a view (it changes the cell). For a by-value copy (`Bio` in `Iteration`), copy the record into a separate 1-element buffer.
- Numba cannot nest `bool` arrays, so boolean array fields are stored as `uint8`.
- Integer widths are part of the model (`int16`/`uint8`/`uint16`/`float32`): overflow wraps, with no range checks. Mask byte results with `& 0xFF`.
- Use `pascal.pas_div`, `pas_mod`, `pas_trunc`, `pas_round` (banker's rounding) and `pas_random` instead of Python's `//`, `%`, `int()`, `round()` and `random`.
- Every local of `Iteration` is set for each cell before it is read: nothing carries over from the previous cell (Pascal's locals could; the port kept that until 2026-10-01). An `if`/`elif` chain that sets a local ends in `else` for the largest gene value, so Numba sees it set on every path.
- A call to a jitted function that takes arrays updates their reference counts atomically, on entry and on every `return` (~70 ns for 4 arrays). In code that runs per cell, pass values instead of arrays where a value will do (the sensors in `life.py` took 40 % of the life phase before 2026-10-01). LLVM inlines small helpers on its own, so splitting or merging them changes nothing; measure before optimizing.
- Constants and byte tables (`constants.py`) are ordinary code: edit them directly.
- The jitted RNG (`pascal.seed_rng`) is process-wide, not per `Simulation`.
- The world is shared and the view is per client (`render.View`, keyed by the `X-Client-Id` header). All 8 world view modes are drawn at once in a render thread (`frames.WorldFrames`) from a snapshot the engine hands over after each iteration, one pixel per cell, x-major like the world (`render.FRAMES_SHAPE`). Only that thread runs `parallel=True` code, so the code doesn't depend on which Numba threading layer is installed. Pages get the status, stats, their own view and pictures over a WebSocket (`hub.py`, `/ws`): the world picture and the stats only while the page shows them (`show`; full screen hides both), the stats as new graph points after the first message (`stats.to_json(since)`), and without the graphs while the page's Graphs list is folded (`show {graphs}`; folded by default). The world picture is a WebP at the Quality the admin chose for all pages (`PUT /api/quality`, `engine.set_quality`; `render.WEBP_LEVELS`: medium q80, high q95, best lossless), encoded once per version. World commands, settings and cell details stay on REST. The page's zoom window (24 cells of 16 px across, as many rows as the world picture is high: `zoom {cols, rows}`; right click there toggles `zoom {scale: 2}`, 12 cells of 32 px; full screen, where the page starts, on the logo; Fullscreen toggle or F: as many cells of 24–64 px as fit, mouse wheel for the size, within `render.ZOOM_MAX_CELLS`; on touch screens a long press is the right click and a pinch the wheel) shows only v2: cell records and events from `zoom2.py`, drawn and animated by `frontend/cells2.js` (tune the look on `/v2-lab.html`), each packet played at the server's time it was taken (`at`) plus a small delay that evens out the network (`frontend/playout.js`). v1 (frames drawn by the server) stays for the tools. Refresh is the admin's for every page (`PUT /api/refresh`, `engine.set_refresh`; the others see it, disabled): the time between pictures, or SYNC 2/4/8 fps: the world runs at most that many iterations a second and every page gets the zoom packet of every iteration, until the admin ends it. Commands, Auto restart, Refresh, Quality, saving settings and the DNA statistics (`/dna.html`, `/api/dna-stats`) need the admin cookie (`auth.py`, password from `LIFEGENES_ADMIN_PASSWORD`; unset = watch-only server).
- Logic and balance changes: describe each one in `Changelog.md`, add a test for the new behaviour, and mark the code with a short comment and the date of the decision (e.g. `(user decision, 2026-09-28)`) where the reason isn't obvious. Undefined behaviour gets a deterministic choice.
- The Current Cell panel and gene descriptions (`cellinfo.py`) and the five Details tabs (`cellform.py`) must match `Iteration`. Update them together with the logic. `_Decoded` models a cell's turn and `test_energy_balance_matches_iteration` compares its Energy balance with `Iteration` for random lone cells.
- Current Cell follows the selection after each iteration. `track.py` relies on `NextMovie` (`0xF0 | direction`) for moves and `Actions` 61–64 for children of division. Preserve these marks. Follow (`zoom {follow}`) moves the zoom window with the cell. On death, `View.cell_dead` keeps the last state for the panel and future openings of Details.
- Current Cell Info (Details) fetches one snapshot per opening, including its iteration (`its`). All five tabs keep that snapshot while the panel follows the cell. Draw both canvases at least once, even for a dead cell or a hidden tab. Only the visible Current condition picture of a live snapshot animates.

### Iteration model

`Simulation._step` runs one iteration over 4 quadrants of the grid, one after another, as jitted phases called from Python so each is timed:
1. Reset all quadrants (`_reset`), then the life phase (`_life`: `Iteration` with a random `turn` (1–4) that sets the scan order).
2. The move phase (`_move`: `LifeMove` with a random `turn_m`), then diffusion (`DiffuseChem`, `DiffuseLoop`) and seasons (`ReCalcEnv`) in `_environment`.

Then the cell count is summed and `Its` is incremented. The quadrant split and scan order affect results. Per-quadrant state (`Napr`) lives in `napr[q]`. Global Info text and graphs are sampled every 50 iterations (`stats.DoStat`); each graph has three histories (`stats.PERIODS`: a point per sample, and means over 250 and 2 500 iterations), the first in the stats block, the others from `GET /api/stats/history/{k}`. The phase times (`Simulation.timings`), with the engine's own (zoom events, handover to the render thread, lock wait) and the render thread's, go to `perf.py`: one point per 50 iterations, shown to the admin as the Performance card (`GET /api/perf`), next to the page's own Traffic and Response time graphs (`frontend/netstats.js`: WebSocket bytes as received, HTTP from Resource Timing, `ping`/`pong`, picture delay by the `t` in picture headers). Measure there, or with a cut-down copy of `Iteration` in a scratch dir, before optimizing.
