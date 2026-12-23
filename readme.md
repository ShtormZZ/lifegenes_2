# LifeGenes

LifeGenes is an artificial life simulator for exploring how cooperation, competition and symbiosis evolve. Watch a population spread across a changing world, then follow a single cell to see how its genes help it survive.

![Cells of different sizes and colors, some with spikes or tentacles, in the LifeGenes zoom view](docs/images/cells.png)

Each cell has **24 genes**. They determine how it feeds, moves, senses its surroundings and reproduces. A cell can remember a food shortage, signal to neighbors or share energy with relatives. Offspring inherit genes with occasional mutations. Over many generations, these small differences can change which groups thrive.

## Run locally

Use Python 3.12 and run these commands from the repository root. Choose your own admin password. The first launch may take a minute while Numba compiles the simulation.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:LIFEGENES_ADMIN_PASSWORD = Read-Host "Local admin password"
.\.venv\Scripts\python.exe -m uvicorn lifegenes.api:app
```

**Linux or macOS (Bash)**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
read -rsp "Local admin password: " LIFEGENES_ADMIN_PASSWORD
export LIFEGENES_ADMIN_PASSWORD
.venv/bin/python -m uvicorn lifegenes.api:app
```

Open [the admin page](http://127.0.0.1:8000/admin), sign in and click **Start**. The world starts paused. Open [the viewer](http://127.0.0.1:8000/) in another tab to watch the same world with independent camera controls.

## Explore the world

Press **F** to switch between full-screen zoom and the world map. Right-click the map to explore a region, then drag to pan. On a touch screen, long-press for right-click and pinch to zoom.

![The 1,458 × 844 world colored by food type and mass, with a close-up of the marked area on the right](docs/images/world.png)

- **Find a colony.** Switch to **Biology view (genome)**. Cells with the same combination of feeding, reproduction, metabolism and module genes share a color.
- **Follow a cell.** Click it in the zoom window and turn on **Follow**. Open **Details** to inspect its modules, decisions and energy budget at the iteration shown in the title. Reopen it for a fresh snapshot.
- **Run an experiment.** In **Settings → Biology (3)**, enable **Disable messages**. Cells still pay to send signals, but neighbors stop receiving them. Watch **Global Info → Graphs → Messages** to compare senders and receivers. Statistics update every 50 iterations.

<details>
<summary>Inside a cell — the Modules tab</summary>

![Current Cell Info labels the cell's membrane, sensor, chemical resistance and lifespan modules](docs/images/details.png)

</details>

## Hosting and development

One Python process runs the shared world in memory. FastAPI streams updates over WebSocket and the browser draws individual cells. Run a single Uvicorn worker. Without `LIFEGENES_ADMIN_PASSWORD`, the server allows viewing only. Set a persistent `LIFEGENES_SECRET` to keep sign-ins across restarts. Use HTTPS when exposing the service beyond localhost.

To run the tests, activate the virtual environment and run `python -m pytest`. The [simulation loop](backend/lifegenes/simulation.py), [cell behavior](backend/lifegenes/life.py) and [browser renderer](frontend/cells2.js) are good starting points for exploring the code.

LifeGenes began as a port of the Delphi program LifeUltraLite and has evolved independently since September 2026. See the [changelog](Changelog.md) for rule changes, balance experiments and release history.

## License

Copyright © 2026 Sergey Inyutin. Licensed under the [GNU Affero General Public License, version 3 only](LICENSE) (`AGPL-3.0-only`).
