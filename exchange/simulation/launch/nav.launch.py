import math
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, OpaqueFunction, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

# Map (in maps/) and initial pose (x, y, yaw) of the robot for each world. TIAGo spawns at the
# origin of home.world, so the map built there has its frame on the world frame.
WORLDS = {
    'home': ('home.yaml', 0.0, 0.0, 0.0),
    'house': ('map.yaml', 9.151, -6.340, 2.204),
}


def _world(context):
    name = LaunchConfiguration('world_name').perform(context)
    if name not in WORLDS:
        raise RuntimeError(f"no map for world '{name}' (known: {', '.join(WORLDS)}): add it to WORLDS in nav.launch.py")
    return WORLDS[name]


def _resolved_map(maps_dir, yaml_name):
    """Copy of the map yaml with an absolute image path, for map_server."""
    lines = []
    with open(os.path.join(maps_dir, yaml_name)) as f:
        for line in f:
            if line.startswith('image:'):
                image = line.split(':', 1)[1].strip()
                if not os.path.isabs(image):
                    line = f'image: {os.path.join(maps_dir, image)}\n'
            lines.append(line)
    out = os.path.join('/tmp', os.path.splitext(yaml_name)[0] + '_resolved.yaml')
    with open(out, 'w') as f:
        f.writelines(lines)
    return out


def _localization(context, pkg_sim, nav_params):
    yaml_name, x, y, yaw = _world(context)
    map_server = Node(
        package='nav2_map_server',
        executable='map_server',
        name='map_server',
        output='screen',
        parameters=[
            {'yaml_filename': _resolved_map(os.path.join(pkg_sim, 'maps'), yaml_name)},
            {'use_sim_time': True},
        ],
    )
    amcl = Node(
        package='nav2_amcl',
        executable='amcl',
        name='amcl',
        output='screen',
        parameters=[nav_params, {'initial_pose.x': x, 'initial_pose.y': y, 'initial_pose.yaw': yaw}],
    )
    return [map_server, amcl]


def _initial_pose(context):
    _, x, y, yaw = _world(context)
    return [
        ExecuteProcess(
            cmd=[
                "ros2", "topic", "pub", "--once",
                "/initialpose",
                "geometry_msgs/msg/PoseWithCovarianceStamped",
                (
                    '{"header": {"frame_id": "map"}, "pose": {"pose": {'
                    f'"position": {{"x": {x}, "y": {y}, "z": 0.0}}, '
                    f'"orientation": {{"x": 0.0, "y": 0.0, "z": {round(math.sin(yaw / 2), 6)}, "w": {round(math.cos(yaw / 2), 6)}}}'
                    '}, "covariance": [0.25,0,0,0,0,0, 0,0.25,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0.068]}}'
                ),
            ],
            output="screen",
        )
    ]


def generate_launch_description():
    world_name_arg = DeclareLaunchArgument(
        'world_name',
        default_value='house',
        description=f"Gazebo world name (file in simulation/worlds, without .world): {', '.join(WORLDS)}",
    )
    pkg_sim = get_package_share_directory('simulation')
    pkg_tiago_gazebo = get_package_share_directory('tiago_gazebo')

    my_models_path = os.path.join(pkg_sim, 'models')
    existing = os.environ.get('GAZEBO_MODEL_PATH', '')
    os.environ['GAZEBO_MODEL_PATH'] = (existing + ':' + my_models_path) if existing else my_models_path

    nav_params = os.path.join(pkg_sim, 'config', 'nav2_params_scan_raw.yaml')
    rviz_config = os.path.join(pkg_sim, 'config', 'mapping.rviz')

    tiago = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(pkg_tiago_gazebo, 'launch', 'tiago_gazebo.launch.py')
        ),
        launch_arguments={
            'is_public_sim': 'True',
            'world_name': LaunchConfiguration('world_name'),
            'moveit': 'True',
            'rviz': 'False',
            'navigation': 'False',
            'tuck_arm': 'True',
        }.items(),
    )

    # Wheel odometry calibration of the simulated base (see scripts/calibrate_base.sh).
    calibrate_base = ExecuteProcess(cmd=['bash', os.path.join(pkg_sim, 'scripts', 'calibrate_base.sh')], output='screen')

    # Keeps a grasped object in the gripper (simulation/object_attacher.py).
    object_attacher = Node(package='simulation', executable='object_attacher', name='object_attacher', output='screen')

    localization = OpaqueFunction(function=_localization, kwargs={'pkg_sim': pkg_sim, 'nav_params': nav_params})

    # The lifecycle managers do not start their nodes themselves: scripts/start_nav2.sh asks them a few
    # seconds later, because under load a lost service reply can block a manager forever.
    start_nav2 = ExecuteProcess(cmd=['bash', os.path.join(pkg_sim, 'scripts', 'start_nav2.sh')], output='screen')

    lifecycle_manager = Node(
        package='nav2_lifecycle_manager',
        executable='lifecycle_manager',
        name='lifecycle_manager_localization',
        output='screen',
        parameters=[
            {'use_sim_time': True},
            {'autostart': False},
            {'node_names': ['map_server', 'amcl']},
        ],
    )

    controller_server = Node(
        package='nav2_controller',
        executable='controller_server',
        name='controller_server',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
        remappings=[('cmd_vel', 'cmd_vel_nav')],
    )

    smoother_server = Node(
        package='nav2_smoother',
        executable='smoother_server',
        name='smoother_server',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
    )

    planner_server = Node(
        package='nav2_planner',
        executable='planner_server',
        name='planner_server',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
    )

    behavior_server = Node(
        package='nav2_behaviors',
        executable='behavior_server',
        name='behavior_server',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
    )

    bt_navigator = Node(
        package='nav2_bt_navigator',
        executable='bt_navigator',
        name='bt_navigator',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
    )

    waypoint_follower = Node(
        package='nav2_waypoint_follower',
        executable='waypoint_follower',
        name='waypoint_follower',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
    )

    velocity_smoother = Node(
        package='nav2_velocity_smoother',
        executable='velocity_smoother',
        name='velocity_smoother',
        output='screen',
        parameters=[nav_params, {'use_sim_time': True}],
        remappings=[('cmd_vel', 'cmd_vel_nav'), ('cmd_vel_smoothed', 'cmd_vel')],
    )

    navigation_lifecycle_manager = Node(
        package='nav2_lifecycle_manager',
        executable='lifecycle_manager',
        name='lifecycle_manager_navigation',
        output='screen',
        parameters=[
            {'use_sim_time': True},
            {'autostart': False},
            {'node_names': [
                'controller_server',
                'smoother_server',
                'planner_server',
                'behavior_server',
                'bt_navigator',
                'waypoint_follower',
                'velocity_smoother',
            ]},
        ],
    )

    nav2_nodes = TimerAction(
        period=15.0,
        actions=[
            localization,
            lifecycle_manager,
            controller_server,
            smoother_server,
            planner_server,
            behavior_server,
            bt_navigator,
            waypoint_follower,
            velocity_smoother,
            navigation_lifecycle_manager,
            start_nav2,
        ],
    )

    rviz = TimerAction(
        period=20.0,
        actions=[
            Node(
                package='rviz2',
                executable='rviz2',
                name='rviz2',
                arguments=['-d', rviz_config],
                parameters=[{'use_sim_time': True}],
                output='screen',
            )
        ],
    )

    initial_pose = TimerAction(period=25.0, actions=[OpaqueFunction(function=_initial_pose)])

    return LaunchDescription([
        world_name_arg,
        tiago,
        calibrate_base,
        object_attacher,
        nav2_nodes,
        rviz,
        initial_pose,
    ])
