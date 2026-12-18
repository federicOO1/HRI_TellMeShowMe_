"""Showing the scene graph: text for the tablet (/graph), marker specs for RViz, a 3D figure for the report.

Colours by state: seen green, remembered grey, the map (known) blue. The marker specs are plain data so
they are tested without ROS; hrai_social/ros/scene.py turns them into a visualization_msgs/MarkerArray.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from hrai_social.scene.graph import HOUSE, ROBOT, Node, SceneGraph
from hrai_social.scene.world_file import Vec3

COLORS = {
    "seen": (0.2, 0.9, 0.3, 0.9),
    "remembered": (0.6, 0.6, 0.6, 0.7),
    "known": (0.3, 0.5, 1.0, 0.8),
}
EDGE_COLOR = (0.9, 0.9, 0.9, 0.5)
LABEL_LIFT = 0.15   # m, a label floats this much above its node


def _relations(graph: SceneGraph, node_id: str, skip: tuple[str, ...] = ("in_room",)) -> str:
    return ", ".join(f"{e.relation} {e.target}" for e in graph.edges_of(node_id) if e.relation not in skip)


def _state(n: Node) -> str:
    return f"remembered ({n.last_seen})" if n.state == "remembered" else n.state


def graph_lines(graph: SceneGraph) -> list[str]:
    """The graph as an indented tree: rooms, their places, what is on each place, the people near it."""
    lines = ["house"]
    rooms = [e.source for e in graph.edges if e.relation == "in_room" and e.target == HOUSE]
    things = [n for n in graph.nodes.values() if n.kind in ("object", "person")]
    placed: set[str] = set()
    for room in rooms:
        doors = [e.target for e in graph.edges_of(room) if e.relation == "door"]
        lines.append(f"  {room}" + (f"  door to {', '.join(doors)}" if doors else ""))
        places = [e.source for e in graph.edges if e.relation == "in_room" and e.target == room
                  and graph.nodes[e.source].kind == "place"]
        for place in places:
            lines.append(f"    {place}")
            for n in things:
                rels = {(e.relation, e.target) for e in graph.edges_of(n.id)}
                if ("on", place) in rels or ("near", place) in rels:
                    placed.add(n.id)
                    lines.append(f"      {n.id}  {_state(n)}  {_relations(graph, n.id)}")
        if any(e.source == ROBOT and e.target == room for e in graph.edges):
            lines.append("    robot")
    for n in things:                      # held, in a container, or near nothing
        if n.id not in placed:
            lines.append(f"  {n.id}  {_state(n)}  {_relations(graph, n.id)}")
    return lines


@dataclass(frozen=True)
class MarkerSpec:
    id: int
    kind: str                                   # sphere | line | text
    points: tuple[Vec3, ...]
    color: tuple[float, float, float, float]
    text: str = ""


def marker_specs(graph: SceneGraph) -> list[MarkerSpec]:
    specs: list[MarkerSpec] = []
    positioned = {i: n for i, n in graph.nodes.items() if n.position is not None}
    for n in positioned.values():
        color = COLORS.get(n.state, COLORS["known"])
        p = n.position
        specs.append(MarkerSpec(len(specs), "sphere", (p,), color))
        specs.append(MarkerSpec(len(specs), "text", ((p[0], p[1], p[2] + LABEL_LIFT),), color, n.id))
    for e in graph.edges:
        if e.source in positioned and e.target in positioned:
            specs.append(MarkerSpec(len(specs), "line",
                                    (positioned[e.source].position, positioned[e.target].position),
                                    EDGE_COLOR, e.relation))
    return specs


def draw(graph: SceneGraph, path: Path | str) -> None:
    """A 3D figure of the graph (PNG or PDF, by the file's extension)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(9, 6))
    ax = fig.add_subplot(projection="3d")
    for spec in marker_specs(graph):
        xs, ys, zs = zip(*spec.points)
        if spec.kind == "sphere":
            ax.scatter(xs, ys, zs, color=spec.color[:3], s=40)
        elif spec.kind == "line":
            ax.plot(xs, ys, zs, color=(0.5, 0.5, 0.5), linewidth=0.8)
        else:
            ax.text(xs[0], ys[0], zs[0], spec.text, fontsize=7)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    ax.set_zlabel("z (m)")
    ax.set_title("Scene graph: seen (green), remembered (grey), map (blue)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
