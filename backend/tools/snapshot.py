"""Save a PNG of a simulated world in one of the Delphi view modes.

    python backend/tools/snapshot.py OUT.png [--its 500] [--seed 1] [--restarts 0]
                                             [--view 1] [--zoom X,Y [--zoom-mode 0]]

--view picks the world view mode (0 Environment .. 7 Sensor usage, see render.WORLD_MODES).
--zoom X,Y saves the zoom window (24 x 28 cells, v1) centred on picture pixel (X, Y), like a
right click; the last frame of the animation.
"""
import argparse

import numpy as np
from PIL import Image

from lifegenes.constants import EnvX, EnvY
from lifegenes.render import (PicH, PicW, SNAP_DTYPE, WORLD_MODES, Downsample,
                              ExtractRows, ExtractSnapshot, View, VisualizeSmall)
from lifegenes.simulation import Simulation
from lifegenes.stats import F_EVO_MAX


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--its", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--restarts", type=int, default=0, help="reset this many times first (random parameters)")
    ap.add_argument("--view", type=int, default=1, help=f"world view mode 0..{len(WORLD_MODES) - 1}")
    ap.add_argument("--zoom", help="X,Y: the zoom window around this picture pixel")
    ap.add_argument("--zoom-mode", type=int, default=0, help="0 fast, 1 slow, 2 super slow motion")
    args = ap.parse_args()
    sim = Simulation(seed=args.seed)
    for _ in range(args.restarts):
        sim.reset_board()
    w = sim.world
    snap = np.zeros((EnvX + 1, EnvY + 1), SNAP_DTYPE)
    rows = np.zeros((EnvY + 1, 2), np.float32)
    world_pic = np.zeros((EnvX, EnvY, 3), np.uint8)
    # the world view keeps trails of the last iterations, so draw after each of them
    for _ in range(args.its):
        sim.iterate(1)
        ExtractSnapshot(snap, w.BioMass, w.EnvO, w.EnvCO, w.EnvBI)
        ExtractRows(rows, w.envp)
        VisualizeSmall(world_pic, snap, rows, args.view, int(sim.stats.cur[F_EVO_MAX]))
    if args.zoom:
        v = View()
        x, y = (int(c) for c in args.zoom.split(","))
        v.click(x, y, "right")
        v.set_zoom(mode=args.zoom_mode)
        img = Image.fromarray(v.zoom_frames(v.zoom_slice(w))[-1], "RGB")
        name = v.zoom_name
    else:
        pic = np.zeros((PicH, PicW, 3), np.uint8)
        Downsample(world_pic, pic)
        img = Image.fromarray(pic, "RGB").resize((PicW * 2, PicH * 2), Image.NEAREST)
        name = WORLD_MODES[args.view]
    img.save(args.out)
    print(f"its={w.Its} cells={sim.CurBio} view={name} -> {args.out}")


if __name__ == "__main__":
    main()
