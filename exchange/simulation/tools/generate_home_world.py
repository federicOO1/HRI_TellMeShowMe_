#!/usr/bin/env python3
"""Generate worlds/home.world: a small furnished flat for the Tell Me, Show Me demo.

Run from exchange/simulation:   python3 tools/generate_home_world.py

Layout (metres, world frame; TIAGo spawns at the origin, in the living room, facing +x):

    y
    3 +---------------------------+---------------------------------+
      | armchair (Nonna)          |               counter           |
      |                           |                                 |
      |     LIVING ROOM           D       KITCHEN     table         |
    0 |          (robot dock)     D (door)           (Luca)         |
      |   <-- walking person -->  |                                 |
      |                           |                                 |
   -3 +---------------------------+---------------------------------+
     -3                           2                                 8   x

Everything is made of simple shapes, so the world needs no external models.
The only element that moves by itself is `walking_person`, a kinematic model moved by the
person_walker node (exchange/simulation/simulation/person_walker.py) via
/set_entity_state, so that the base laser sees it and Nav2 must avoid it. Nonna and Luca
are kinematic too: the tablet's /move puts them elsewhere the same way, and Gazebo's window
does not redraw a static model that was moved.
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "worlds" / "home.world"

WALL_H = 2.5
WALL_T = 0.15
DOOR_HALF = 0.6  # door 1.2 m wide: TIAGo (r = 0.27 m) plus inflation fits

WALL = (0.95, 0.92, 0.85)
WOOD = (0.55, 0.38, 0.22)
COUNTER = (0.85, 0.85, 0.82)
FABRIC = (0.45, 0.30, 0.45)


def _rgba(c):
    return f"{c[0]} {c[1]} {c[2]} 1"


def _material(color):
    return f"<material><ambient>{_rgba(color)}</ambient><diffuse>{_rgba(color)}</diffuse></material>"


def _geom(shape, size):
    if shape == "box":
        return f"<box><size>{size[0]} {size[1]} {size[2]}</size></box>"
    if shape == "cylinder":
        return f"<cylinder><radius>{size[0]}</radius><length>{size[1]}</length></cylinder>"
    if shape == "sphere":
        return f"<sphere><radius>{size[0]}</radius></sphere>"
    raise ValueError(shape)


def _part(name, shape, size, color, pose=(0, 0, 0)):
    p = f"{pose[0]} {pose[1]} {pose[2]} 0 0 0"
    g = _geom(shape, size)
    return (f"<collision name='{name}_c'><pose>{p}</pose><geometry>{g}</geometry></collision>"
            f"<visual name='{name}_v'><pose>{p}</pose><geometry>{g}</geometry>{_material(color)}</visual>")


def static_model(name, pose, parts):
    body = "".join(_part(*p) for p in parts)
    x, y, z, yaw = pose
    return (f"<model name='{name}'><static>1</static><pose>{x} {y} {z} 0 0 {yaw}</pose>"
            f"<link name='link'>{body}</link></model>")


def object_model(name, pose, parts, mass=0.2):
    """Graspable object: dynamic, light, with a small inertia."""
    body = "".join(_part(*p) for p in parts)
    x, y, z = pose
    i = mass * 0.001
    return (f"<model name='{name}'><pose>{x} {y} {z} 0 0 0</pose><link name='link'>"
            f"<inertial><mass>{mass}</mass><inertia><ixx>{i}</ixx><iyy>{i}</iyy><izz>{i}</izz>"
            f"<ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia></inertial>{body}</link></model>")


def person_model(name, pose, color, height=1.7, kinematic=False):
    """A person as a body cylinder and a head: visible to the laser at 0.1-0.3 m height."""
    x, y = pose
    body_h = height - 0.25
    parts = [
        ("body", "cylinder", (0.22, body_h), color, (0, 0, body_h / 2)),
        ("head", "sphere", (0.11,), (0.93, 0.80, 0.69), (0, 0, body_h + 0.12)),
    ]
    body = "".join(_part(*p) for p in parts)
    static = "0" if kinematic else "1"
    link_extra = "<kinematic>1</kinematic><gravity>0</gravity>" if kinematic else ""
    return (f"<model name='{name}'><static>{static}</static><pose>{x} {y} 0 0 0 0</pose>"
            f"<link name='link'>{link_extra}{body}</link></model>")


def walls():
    w = []
    # outer walls
    w.append(static_model("wall_north", (2.5, 3, WALL_H / 2, 0), [("w", "box", (11, WALL_T, WALL_H), WALL)]))
    w.append(static_model("wall_south", (2.5, -3, WALL_H / 2, 0), [("w", "box", (11, WALL_T, WALL_H), WALL)]))
    w.append(static_model("wall_west", (-3, 0, WALL_H / 2, 0), [("w", "box", (WALL_T, 6, WALL_H), WALL)]))
    w.append(static_model("wall_east", (8, 0, WALL_H / 2, 0), [("w", "box", (WALL_T, 6, WALL_H), WALL)]))
    # interior wall at x = 2 with a door centred on y = 0
    seg = 3 - DOOR_HALF
    w.append(static_model("wall_mid_n", (2, DOOR_HALF + seg / 2, WALL_H / 2, 0),
                          [("w", "box", (WALL_T, seg, WALL_H), WALL)]))
    w.append(static_model("wall_mid_s", (2, -DOOR_HALF - seg / 2, WALL_H / 2, 0),
                          [("w", "box", (WALL_T, seg, WALL_H), WALL)]))
    return w


TABLE = (5.0, 0.0)      # kitchen table centre, top at z = 0.75
TABLE_TOP = 0.75
COUNTER_C = (5.0, 2.6)  # counter along the north wall, top at z = 0.90
COUNTER_TOP = 0.90


def furniture():
    leg = ("leg", "box", (0.05, 0.05, TABLE_TOP - 0.03), WOOD)
    table_parts = [("top", "box", (1.2, 0.8, 0.03), WOOD, (0, 0, TABLE_TOP - 0.015))]
    for i, (dx, dy) in enumerate(((0.55, 0.35), (-0.55, 0.35), (0.55, -0.35), (-0.55, -0.35))):
        table_parts.append((f"leg{i}", *leg[1:], (dx, dy, (TABLE_TOP - 0.03) / 2)))
    return [
        static_model("kitchen_table", (*TABLE, 0, 0), table_parts),
        static_model("kitchen_counter", (*COUNTER_C, 0, 0),
                     [("block", "box", (2.0, 0.6, COUNTER_TOP), COUNTER, (0, 0, COUNTER_TOP / 2))]),
        static_model("armchair", (-2.2, 2.1, 0, 0), [
            ("seat", "box", (0.8, 0.8, 0.45), FABRIC, (0, 0, 0.225)),
            ("back", "box", (0.8, 0.15, 0.5), FABRIC, (0, 0.33, 0.7)),
        ]),
        # Visual-only marker of the charging dock (no collision: the robot sits on it).
        "<model name='dock'><static>1</static><pose>0 0 0.005 0 0 0</pose><link name='link'>"
        "<visual name='v'><geometry><box><size>0.6 0.6 0.01</size></box></geometry>"
        f"{_material((0.2, 0.5, 0.8))}</visual></link></model>",
    ]


def objects():
    tx, ty = TABLE
    cx, cy = COUNTER_C
    z = TABLE_TOP
    zc = COUNTER_TOP
    blue, red, white = (0.15, 0.3, 0.85), (0.85, 0.15, 0.15), (0.95, 0.95, 0.95)

    def mug(color):
        return [("cup", "cylinder", (0.04, 0.10), color, (0, 0, 0.05)),
                ("handle", "box", (0.02, 0.012, 0.06), color, (-0.05, 0, 0.05))]

    return [
        # Kitchen table (west edge at x = 4.4, the side the robot approaches from)
        object_model("blue_mug", (tx - 0.4, ty + 0.15, z), mug(blue)),
        object_model("red_mug", (tx - 0.4, ty - 0.15, z), mug(red)),
        # The knob on the lid is what a top grasp holds: the pot is wider than the open gripper (9 cm).
        object_model("teapot", (tx - 0.3, ty + 0.3, z), [
            ("pot", "cylinder", (0.07, 0.14), white, (0, 0, 0.07)),
            ("handle", "box", (0.02, 0.015, 0.08), white, (-0.085, 0, 0.08)),
            ("knob", "cylinder", (0.015, 0.03), white, (0, 0, 0.155)),
        ], mass=0.4),
        # Small bowl (8 cm, so that the gripper closes around it from the side) between the two mugs, in
        # the front row: further from the edge, the wrist hits the table top in a side grasp.
        object_model("bowl", (tx - 0.45, ty, z),
                     [("bowl", "cylinder", (0.04, 0.05), (0.95, 0.8, 0.2), (0, 0, 0.025))]),
        object_model("knife", (tx - 0.35, ty - 0.33, z),
                     [("blade", "box", (0.2, 0.02, 0.01), (0.7, 0.7, 0.72), (0, 0, 0.005))], mass=0.05),
        # Kitchen counter. The tray has a rim: the gripper pinches it from above, and what is put on the
        # tray stays on it. Its right rim is almost straight ahead of the robot (further left, out of reach).
        object_model("tray", (cx - 0.25, cy - 0.1, zc), [
            ("tray", "box", (0.4, 0.3, 0.01), WOOD, (0, 0, 0.005)),
            ("rim_front", "box", (0.4, 0.01, 0.04), WOOD, (0, -0.145, 0.03)),
            ("rim_back", "box", (0.4, 0.01, 0.04), WOOD, (0, 0.145, 0.03)),
            ("rim_left", "box", (0.01, 0.28, 0.04), WOOD, (-0.195, 0, 0.03)),
            ("rim_right", "box", (0.01, 0.28, 0.04), WOOD, (0.195, 0, 0.03)),
        ], mass=0.3),
        object_model("pill_box", (cx + 0.15, cy - 0.1, zc),
                     [("box", "box", (0.08, 0.05, 0.03), white, (0, 0, 0.015))], mass=0.05),
        # 8 cm wide, so that the gripper closes around it.
        object_model("cookie_jar", (cx + 0.5, cy - 0.1, zc),
                     [("jar", "cylinder", (0.04, 0.15), (0.9, 0.55, 0.2), (0, 0, 0.075))], mass=0.3),
    ]


def people():
    return [
        # Nonna sits in front of the armchair (shorter model). Luca stands at the south side
        # of the table, within handover distance of the robot's table pose.
        person_model("nonna", (-2.2, 1.45), (0.5, 0.2, 0.5), height=1.25, kinematic=True),
        person_model("luca", (4.55, -0.75), (0.2, 0.6, 0.3), height=1.35, kinematic=True),
        # Walks back and forth across the living room, between the dock and the door.
        person_model("walking_person", (1.0, -2.2), (0.3, 0.3, 0.3), kinematic=True),
    ]


HEADER = """<?xml version='1.0'?>
<sdf version='1.7'>
  <world name='home'>
    <!-- GENERATED by tools/generate_home_world.py: edit the script, not this file. -->
    <light name='sun' type='directional'>
      <cast_shadows>1</cast_shadows>
      <pose>0 0 10 0 0 0</pose>
      <diffuse>0.8 0.8 0.8 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.5 0.1 -0.9</direction>
    </light>
    <gravity>0 0 -9.81</gravity>
    <!-- Provides /set_entity_state, used by person_walker to move walking_person. -->
    <plugin name='gazebo_ros_state' filename='libgazebo_ros_state.so'>
      <ros><namespace>/</namespace></ros>
      <update_rate>20</update_rate>
    </plugin>
    <!-- Provides /set_link_properties, used by object_attacher to switch off the gravity of a held object. -->
    <plugin name='gazebo_ros_properties' filename='libgazebo_ros_properties.so'>
      <ros><namespace>/</namespace></ros>
    </plugin>
    <physics type='ode'>
      <max_step_size>0.001</max_step_size>
      <real_time_factor>1</real_time_factor>
      <real_time_update_rate>1000</real_time_update_rate>
    </physics>
    <scene>
      <ambient>0.5 0.5 0.5 1</ambient>
      <background>0.7 0.7 0.7 1</background>
      <shadows>1</shadows>
    </scene>
    <model name='ground_plane'>
      <static>1</static>
      <link name='link'>
        <collision name='collision'><geometry><plane><normal>0 0 1</normal><size>40 40</size></plane></geometry>
          <surface><friction><ode><mu>100</mu><mu2>50</mu2></ode></friction></surface></collision>
        <visual name='visual'><cast_shadows>0</cast_shadows>
          <geometry><plane><normal>0 0 1</normal><size>40 40</size></plane></geometry>
          <material><ambient>0.6 0.6 0.6 1</ambient><diffuse>0.6 0.6 0.6 1</diffuse></material></visual>
      </link>
    </model>
"""

FOOTER = """    <gui fullscreen='0'>
      <camera name='user_camera'>
        <pose>2.5 -9 9 0 0.75 1.5708</pose>
        <view_controller>orbit</view_controller>
      </camera>
    </gui>
  </world>
</sdf>
"""


def build_xml() -> str:
    models = walls() + furniture() + objects() + people()
    return HEADER + "".join(f"    {m}\n" for m in models) + FOOTER


def main() -> None:
    OUT.write_text(build_xml())
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
