"""The scene graph: a 3D representation of what the robot perceives (house, rooms, places, objects, people).

Version A: ground-truth poses filtered by what the head camera can see (no image processing), with what
the robot saw before remembered. Pure Python: the ROS side is hrai_social/ros/scene.py.
"""
from hrai_social.scene.camera import Camera
from hrai_social.scene.graph import Edge, Node, SceneGraph, SceneTracker
from hrai_social.scene.poses import MockPoses, PoseSource
from hrai_social.scene.render import MarkerSpec, draw, graph_lines, marker_specs
from hrai_social.scene.world_file import Box, Model, Vec3, default_world_path, load_world, walls

__all__ = ["Box", "Camera", "Edge", "MarkerSpec", "MockPoses", "Model", "Node", "PoseSource", "SceneGraph",
           "SceneTracker", "Vec3", "default_world_path", "draw", "graph_lines", "load_world", "marker_specs",
           "walls"]
