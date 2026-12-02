#!/usr/bin/env bash
# Calibrate the wheel odometry of the simulated TIAGo base (run by sim.launch.py and nav.launch.py).
#
# In Gazebo the base slips: uncalibrated, the odometry reports ~30 % more rotation and ~7 % more
# distance than the robot makes (measured against /ground_truth_odom with tools/odom_check.py), which
# makes Nav2 stop 30-50 cm and up to 25 deg away from its goals and spoils SLAM maps. The multipliers
# below bring both errors under 2 %. They also scale the wheel speeds commanded from /cmd_vel, so the
# base follows Nav2 better.
#
#   radius multiplier     = 1 / 1.073            (translation over-estimate)
#   separation multiplier = 1.305 * 0.932 = 1.216 (rotation over-estimate, after the radius fix)
#
# Under load the ros2 CLI sometimes never gets a service reply (the call itself went through), so every
# call has a timeout and its effect is checked, with retries.
set -u
C=mobile_base_controller
SEPARATION=1.216
RADIUS=0.932
TRIES=5

state() {  # active | inactive | ... (empty if the controller manager does not answer)
  timeout 20 ros2 control list_controllers 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' \
    | awk -v c="$C" '$1 == c {print $NF}'
}

param_is() {
  timeout 20 ros2 param get /$C "$1" 2>/dev/null | grep -q "value is: $2\$"
}

set_param() {
  for _ in $(seq $TRIES); do
    timeout 20 ros2 param set /$C "$1" "$2" >/dev/null 2>&1
    param_is "$1" "$2" && return 0
  done
  echo "[calibrate_base] could not set $1" >&2
  return 1
}

until [ "$(state)" = active ]; do sleep 2; done
set_param wheel_separation_multiplier $SEPARATION &&
set_param left_wheel_radius_multiplier $RADIUS &&
set_param right_wheel_radius_multiplier $RADIUS || exit 1

# The controller reads the multipliers when it is configured: deactivate, reconfigure, activate.
for _ in $(seq $TRIES); do
  [ "$(state)" = active ] && timeout 20 ros2 control set_controller_state $C inactive >/dev/null 2>&1
  [ "$(state)" = inactive ] || continue
  timeout 30 ros2 service call /controller_manager/configure_controller \
    controller_manager_msgs/srv/ConfigureController "{name: $C}" 2>/dev/null | grep -q "ok=True" || continue
  timeout 20 ros2 control set_controller_state $C active >/dev/null 2>&1
  if [ "$(state)" = active ]; then
    echo "[calibrate_base] $C: wheel_separation_multiplier=$SEPARATION, wheel_radius_multiplier=$RADIUS"
    exit 0
  fi
done
echo "[calibrate_base] could not reconfigure $C" >&2
exit 1
