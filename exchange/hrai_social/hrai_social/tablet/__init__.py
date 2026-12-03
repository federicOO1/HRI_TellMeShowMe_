"""The robot's tablet: a console to talk to the robot, with a user view and an inner-state view.

Run with `python -m hrai_social.tablet` (see `__main__.py`).
"""
from hrai_social.tablet.session import TabletSession, TurnRecord
from hrai_social.tablet.views import Style, inner_view, tablet_view
from hrai_social.tablet.voice import Voice

__all__ = ["TabletSession", "TurnRecord", "Style", "inner_view", "tablet_view", "Voice"]
