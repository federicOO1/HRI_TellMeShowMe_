"""The social layer on ROS 2: the only part of hrai_social that imports rclpy.

- robot.py   RosRobot, the RobotAPI backend on the simulated TIAGo (Nav2, MoveIt, head);
- node.py    the ROS node: utterances in, the dialogue manager, replies out;
- tablet.py  a terminal to type what people say and read what the robot answers.

They need ROS 2 Humble and the `simulation` package (exchange/simulation) on the Python path.
"""
