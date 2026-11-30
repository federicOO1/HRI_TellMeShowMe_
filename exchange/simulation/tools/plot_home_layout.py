#!/usr/bin/env python3
"""Draw a top view of worlds/home.world (figure for the report).

    python3 tools/plot_home_layout.py worlds/home.world ../../docs/figures/home_layout.png

Needs matplotlib. Reads the generated SDF, so it stays in sync with generate_home_world.py.
"""
import sys, xml.etree.ElementTree as ET
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle, FancyArrowPatch
root = ET.parse(sys.argv[1]).getroot()
fig, ax = plt.subplots(figsize=(11, 6.6))
def col(m):
    d = m.find(".//visual/material/diffuse")
    return [float(v) for v in d.text.split()[:3]] if d is not None else (0.5,0.5,0.5)
labels = {}
for m in root.iter("model"):
    name = m.get("name")
    if name == "ground_plane": continue
    px, py = [float(v) for v in m.find("pose").text.split()[:2]]
    for vis in m.iter("visual"):
        g = vis.find("geometry")
        off = vis.find("pose")
        ox, oy = ([float(v) for v in off.text.split()[:2]] if off is not None else (0, 0))
        c = col(m)
        box, cyl, sph = g.find("box"), g.find("cylinder"), g.find("sphere")
        if box is not None:
            sx, sy, _ = [float(v) for v in box.find("size").text.split()]
            ax.add_patch(Rectangle((px+ox-sx/2, py+oy-sy/2), sx, sy, color=c, ec="k", lw=0.4))
        elif cyl is not None:
            ax.add_patch(Circle((px+ox, py+oy), float(cyl.find("radius").text), color=c, ec="k", lw=0.4))
        elif sph is not None and name not in ("nonna","luca","walking_person"):
            ax.add_patch(Circle((px+ox, py+oy), float(sph.find("radius").text), color=c))
    labels[name] = (px, py)
txt = {"kitchen_table": ("table", 0, -0.55), "kitchen_counter": ("counter", 0, -0.45),
       "armchair": ("armchair", 0.75, 0.4), "nonna": ("Nonna", 0.45, -0.1), "luca": ("Luca", 0.5, 0),
       "walking_person": ("walking\nperson", 0.55, 0.25), "dock": ("TIAGo\n(dock)", 0, -0.75)}
for k, (t, dx, dy) in txt.items():
    x, y = labels[k]; ax.text(x+dx, y+dy, t, ha="center", va="center", fontsize=9, weight="bold")
small = {"blue_mug":"blue mug","red_mug":"red mug","teapot":"teapot","bowl":"bowl","knife":"knife",
         "tray":"tray","pill_box":"pill box","cookie_jar":"cookies"}
for k, t in small.items():
    x, y = labels[k]; ax.annotate(t, (x, y), xytext=(x-0.9 if k in("blue_mug","red_mug","knife") else x+0.05, y+0.12 if k!="knife" else y-0.25)
                                  if k != "cookie_jar" else (x+0.15, y-0.3),
                                  fontsize=7, arrowprops=dict(arrowstyle="-", lw=0.4))
ax.add_patch(Circle((0,0), 0.27, fill=False, ec="#1f4e9c", lw=2))
ax.add_patch(FancyArrowPatch((1.0,-2.2),(1.0,2.2), arrowstyle="<->", mutation_scale=12, ls="--", color="0.3"))
ax.add_patch(FancyArrowPatch((0.3,0),(3.95,0.0), arrowstyle="->", mutation_scale=12, color="#1f4e9c", lw=1.2, connectionstyle="arc3,rad=-0.15"))
ax.text(-0.5, -2.6, "LIVING ROOM", fontsize=12, color="0.35"); ax.text(4.3, -2.6, "KITCHEN", fontsize=12, color="0.35")
ax.text(2.15, 0.75, "door\n1.2 m", fontsize=7, color="0.3")
ax.set_xlim(-3.3, 8.3); ax.set_ylim(-3.3, 3.3); ax.set_aspect("equal"); ax.grid(alpha=0.2)
ax.set_xlabel("x [m]"); ax.set_ylabel("y [m]"); ax.set_title("home.world: top view")
fig.tight_layout(); fig.savefig(sys.argv[2], dpi=110)
