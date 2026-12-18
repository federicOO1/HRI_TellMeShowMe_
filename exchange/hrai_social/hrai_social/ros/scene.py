"""The scene graph in the simulation: Gazebo's poses and the real head as a PoseSource, and RViz markers.

  /hri/scene_graph    visualization_msgs/MarkerArray   the graph (hrai_social/scene/): spheres for the
                                                       nodes (seen green, remembered grey, map blue),
                                                       their names, lines for the relations

Ground truth, as HRI-5 allows for the simulator: positions come from /model_states and the camera from
the head link and the head joints; what the camera sees is decided in hrai_social/scene/camera.py.
"""
from __future__ import annotations

from visualization_msgs.msg import Marker, MarkerArray

from hrai_social.scene.camera import Camera
from hrai_social.scene.render import MarkerSpec
from hrai_social.scene.world_file import Vec3
from simulation.grasps import q_yaw
from simulation.manipulation import HEAD_LINK

SCENE_GRAPH = "/hri/scene_graph"
FRAME = "map"
NAMESPACE = "scene_graph"
EXTRA_PEOPLE = ("walking_person",)   # in Gazebo only, not in the world model
HEAD_HEIGHT = 1.2                    # m, before the head link's pose has arrived


class RosPoses:
    def __init__(self, robot) -> None:   # robot: hrai_social.ros.robot.RosRobot
        self.robot = robot

    def camera(self) -> Camera:
        man = self.robot.man
        base = man.gz.get("tiago")
        joints = man.arm.joints
        pan, tilt = joints.get("head_1_joint", 0.0), joints.get("head_2_joint", -0.3)
        yaw = (q_yaw(base.orientation) if base else 0.0) + pan
        head = man.links.get(HEAD_LINK)
        if head is not None:
            eye = head.position
        elif base is not None:
            eye = (base.position[0], base.position[1], HEAD_HEIGHT)
        else:
            eye = (0.0, 0.0, HEAD_HEIGHT)
        return Camera(tuple(eye), yaw, tilt)  # type: ignore[arg-type]

    def positions(self) -> dict[str, Vec3]:
        gz, world = self.robot.man.gz, self.robot.world
        out: dict[str, Vec3] = {}
        if "tiago" in gz:
            out["robot"] = tuple(gz["tiago"].position)  # type: ignore[assignment]
        for name in (*world.objects, *world.people, *EXTRA_PEOPLE):
            if name in gz:
                out[name] = tuple(gz[name].position)  # type: ignore[assignment]
        return out


def to_markers(specs: list[MarkerSpec], stamp) -> MarkerArray:
    arr = MarkerArray()
    arr.markers.append(Marker(action=Marker.DELETEALL))
    kinds = {"sphere": Marker.SPHERE, "line": Marker.LINE_LIST, "text": Marker.TEXT_VIEW_FACING}
    for spec in specs:
        mk = Marker(id=spec.id, type=kinds[spec.kind], action=Marker.ADD, ns=NAMESPACE)
        mk.header.frame_id, mk.header.stamp = FRAME, stamp
        mk.pose.orientation.w = 1.0
        mk.color.r, mk.color.g, mk.color.b, mk.color.a = spec.color
        if spec.kind == "sphere":
            mk.pose.position.x, mk.pose.position.y, mk.pose.position.z = spec.points[0]
            mk.scale.x = mk.scale.y = mk.scale.z = 0.12
        elif spec.kind == "text":
            mk.pose.position.x, mk.pose.position.y, mk.pose.position.z = spec.points[0]
            mk.scale.z = 0.1
            mk.text = spec.text
        else:
            mk.scale.x = 0.01
            for x, y, z in spec.points:
                p = type(mk.pose.position)()
                p.x, p.y, p.z = x, y, z
                mk.points.append(p)
        arr.markers.append(mk)
    return arr
