from __future__ import annotations

from hrai_social.models import (
    Expertise,
    GraspType,
    Place,
    User,
    Verbosity,
    WorldObject,
    WorldState,
)

NONNA = "nonna"
LUCA = "luca"


def build_users() -> dict[str, User]:
    nonna = User(
        user_id=NONNA,
        name="Nonna Rosa",
        age=78,
        trust=0.3,
        expertise=Expertise.NOVICE,
        verbosity=Verbosity.HIGH,
        preferences={"mug": "blue_mug", "tea_time": "16:00"},
    )
    luca = User(
        user_id=LUCA,
        name="Luca",
        age=10,
        trust=0.8,
        expertise=Expertise.NOVICE,
        verbosity=Verbosity.LOW,
        forbidden_properties={"sharp"},
        protected_routine_owners={NONNA},
    )
    return {u.user_id: u for u in (nonna, luca)}


def build_world() -> WorldState:
    places = {
        p.name: p
        for p in (
            Place("kitchen_table", "kitchen"),
            Place("kitchen_counter", "kitchen"),
            Place("armchair", "living_room"),
            Place("corridor", "corridor"),
            Place("dock", "living_room"),
        )
    }
    objects = {
        o.name: o
        for o in (
            WorldObject("blue_mug", "mug", "kitchen_table", owner=NONNA,
                        grasps=(GraspType.SIDE, GraspType.HANDLE, GraspType.TOP)),
            WorldObject("red_mug", "mug", "kitchen_table",
                        grasps=(GraspType.SIDE, GraspType.HANDLE, GraspType.TOP)),
            WorldObject("teapot", "teapot", "kitchen_table", properties={"hot"},
                        grasps=(GraspType.HANDLE, GraspType.TOP)),
            WorldObject("bowl", "bowl", "kitchen_table",
                        grasps=(GraspType.SIDE, GraspType.TOP)),
            WorldObject("knife", "knife", "kitchen_table", properties={"sharp"},
                        grasps=(GraspType.TOP,)),
            WorldObject("tray", "tray", "kitchen_counter",
                        grasps=(GraspType.SIDE,), is_container=True),
        )
    }
    people = {NONNA: "armchair", LUCA: "kitchen_table"}
    return WorldState(places=places, objects=objects, people=people, robot_place="dock")
