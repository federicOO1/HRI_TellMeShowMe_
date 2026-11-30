import pytest

from hrai_social.knowledge import RuleLayer
from hrai_social.robot_api import MockRobot
from hrai_social.scenario import build_norms, build_users, build_world


@pytest.fixture
def users():
    return build_users()


@pytest.fixture
def world():
    return build_world()


@pytest.fixture
def robot(world):
    return MockRobot(world, seed=0)


@pytest.fixture
def rules(users):
    return RuleLayer(users, build_norms())
