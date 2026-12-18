"""home.world as the scene graph needs it: where each model is, its shapes as boxes, and the walls.

The world is made of simple shapes (exchange/simulation/tools/generate_home_world.py), none rotated
within its model, so every collision shape becomes an axis-aligned box in the world frame (a cylinder
or a sphere becomes its bounding box). The map frame is the world frame: the robot spawns at the origin.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Box:
    center: Vec3
    size: Vec3

    @property
    def lo(self) -> Vec3:
        return tuple(c - s / 2 for c, s in zip(self.center, self.size))  # type: ignore[return-value]

    @property
    def hi(self) -> Vec3:
        return tuple(c + s / 2 for c, s in zip(self.center, self.size))  # type: ignore[return-value]


@dataclass(frozen=True)
class Model:
    name: str
    position: Vec3
    boxes: tuple[Box, ...] = ()

    @property
    def top(self) -> float:
        return max((b.hi[2] for b in self.boxes), default=self.position[2])


def default_world_path() -> Path:
    """exchange/simulation/worlds/home.world, next to this package in the source tree."""
    import hrai_social
    return Path(hrai_social.__file__).resolve().parents[2] / "simulation" / "worlds" / "home.world"


def _floats(text: str | None, n: int = 3) -> list[float]:
    values = [float(v) for v in (text or "").split()]
    return (values + [0.0] * n)[:n]


def _box(geometry: ET.Element, center: Vec3) -> Box | None:
    if (box := geometry.find("box")) is not None:
        return Box(center, tuple(_floats(box.findtext("size"))))  # type: ignore[arg-type]
    if (cyl := geometry.find("cylinder")) is not None:
        r, length = float(cyl.findtext("radius")), float(cyl.findtext("length"))
        return Box(center, (2 * r, 2 * r, length))
    if (sph := geometry.find("sphere")) is not None:
        r = float(sph.findtext("radius"))
        return Box(center, (2 * r, 2 * r, 2 * r))
    return None


def load_world(path: Path | str) -> dict[str, Model]:
    root = ET.parse(path).getroot()
    models: dict[str, Model] = {}
    for m in root.iter("model"):
        name = m.get("name")
        if not name or name == "ground_plane":
            continue
        mx, my, mz = _floats(m.findtext("pose"))
        boxes = []
        for col in m.iter("collision"):
            ox, oy, oz = _floats(col.findtext("pose"))
            geometry = col.find("geometry")
            if geometry is not None and (b := _box(geometry, (mx + ox, my + oy, mz + oz))) is not None:
                boxes.append(b)
        models[name] = Model(name, (mx, my, mz), tuple(boxes))
    return models


def walls(models: dict[str, Model]) -> list[Box]:
    return [b for name, m in models.items() if name.startswith("wall_") for b in m.boxes]
