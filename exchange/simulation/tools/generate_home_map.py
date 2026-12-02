#!/usr/bin/env python3
"""Generate maps/home.pgm and maps/home.yaml: the occupancy map of worlds/home.world, from its geometry.

Run from exchange/simulation, after generate_home_world.py:   python3 tools/generate_home_map.py

Why not SLAM: in Gazebo the TIAGo base slips when it turns in place (wheel odometry reports ~30 % more
rotation than the robot makes), and slam_toolbox maps of this flat came out with doubled and phantom
walls. The world is known exactly, so the map is drawn from it and can never drift out of sync.

What is occupied: every collision shape of the static models the base could hit (walls, table,
counter, armchair). The whole table top is occupied, not only the legs the laser sees, so Nav2 never
plans under the table, where the torso would hit it. People are left out (the costmaps see them with
the laser), and so are the graspable objects (they move) and the dock (no collision).
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from pathlib import Path

SIM = Path(__file__).resolve().parent.parent
WORLD = SIM / "worlds" / "home.world"
PGM, YAML = SIM / "maps" / "home.pgm", SIM / "maps" / "home.yaml"

RESOLUTION = 0.05
ORIGIN = (-3.5, -3.5)          # bottom-left corner of the map, world frame
SIZE = (240, 140)              # cells: 12 m x 7 m around the 11 m x 6 m flat
OCCUPIED, FREE, UNKNOWN = 0, 254, 205   # map_saver's trinary values
PEOPLE = ("nonna", "luca", "walking_person")


def _floats(text):
    return [float(v) for v in text.split()]


def footprints(world=WORLD):
    """(kind, x, y, size) of every collision shape that belongs in the map, in the world frame."""
    out = []
    for model in ET.parse(world).getroot().iter("model"):
        name = model.get("name")
        static = model.find("static")
        if name == "ground_plane" or name in PEOPLE or static is None or static.text.strip() != "1":
            continue
        mx, my, _, _, _, myaw = _floats(model.find("pose").text)
        if abs(myaw) > 1e-9:
            raise NotImplementedError(f"{name}: rotated models are not supported by the map generator")
        for col in model.iter("collision"):
            off = col.find("pose")
            ox, oy = _floats(off.text)[:2] if off is not None else (0.0, 0.0)
            geom = col.find("geometry")
            if (box := geom.find("box")) is not None:
                sx, sy, _ = _floats(box.find("size").text)
                out.append(("box", mx + ox, my + oy, (sx, sy)))
            elif (cyl := geom.find("cylinder")) is not None:
                out.append(("circle", mx + ox, my + oy, (float(cyl.find("radius").text),)))
    return out


def _interior(world=WORLD):
    """Inner faces of the outer walls: cells inside are free unless occupied."""
    walls = {m.get("name"): m for m in ET.parse(world).getroot().iter("model")}

    def face(name, axis, sign):
        pose = _floats(walls[name].find("pose").text)
        size = _floats(walls[name].find(".//collision/geometry/box/size").text)
        return pose[axis] + sign * size[axis] / 2

    return (face("wall_west", 0, +1), face("wall_east", 0, -1),
            face("wall_south", 1, +1), face("wall_north", 1, -1))


def _overlaps(shape, x0, x1, y0, y1, eps=1e-6):
    """Shape overlaps the cell (touching an edge does not count, up to float noise)."""
    kind, x, y, size = shape
    if kind == "box":
        return (x - size[0] / 2 < x1 - eps and x0 + eps < x + size[0] / 2
                and y - size[1] / 2 < y1 - eps and y0 + eps < y + size[1] / 2)
    dx = max(x0 - x, 0.0, x - x1)
    dy = max(y0 - y, 0.0, y - y1)
    return math.hypot(dx, dy) < size[0] - eps


def build_map(world=WORLD) -> tuple[bytes, str]:
    shapes = footprints(world)
    ix0, ix1, iy0, iy1 = _interior(world)
    w, h = SIZE
    rows = []
    for row in range(h):                      # PGM rows go from the top (max y) down
        y0 = ORIGIN[1] + (h - 1 - row) * RESOLUTION
        y1 = y0 + RESOLUTION
        line = bytearray()
        for col in range(w):
            x0 = ORIGIN[0] + col * RESOLUTION
            x1 = x0 + RESOLUTION
            if any(_overlaps(s, x0, x1, y0, y1) for s in shapes):
                line.append(OCCUPIED)
            elif ix0 <= (x0 + x1) / 2 <= ix1 and iy0 <= (y0 + y1) / 2 <= iy1:
                line.append(FREE)
            else:
                line.append(UNKNOWN)
        rows.append(bytes(line))
    pgm = f"P5\n# generated from home.world by tools/generate_home_map.py\n{w} {h}\n255\n".encode() + b"".join(rows)
    yaml = (f"image: {PGM.name}\nmode: trinary\nresolution: {RESOLUTION}\n"
            f"origin: [{ORIGIN[0]}, {ORIGIN[1]}, 0]\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.25\n")
    return pgm, yaml


def main() -> None:
    pgm, yaml = build_map()
    PGM.write_bytes(pgm)
    YAML.write_text(yaml)
    print(f"wrote {PGM} and {YAML}")


if __name__ == "__main__":
    main()
