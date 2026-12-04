#!/usr/bin/env bash
# Start Nav2's lifecycle nodes a few seconds after they are created (run by nav.launch.py).
#
# The two lifecycle managers run with autostart: False. With autostart, a manager calls change_state
# on each node within a second of creating its service clients. Under heavy load (seen on WSL with
# software rendering, 2 launches out of 3) Fast DDS drops the reply because it has not matched the
# client yet ("failed to send response to /<node>/change_state"), and the Humble lifecycle manager
# waits for it forever. Asking the managers to start a few seconds later gives discovery time to
# settle. If a manager still does not bring its nodes up, the remaining transitions are made here,
# node by node. As in calibrate_base.sh, every ros2 call has a timeout and its effect is checked.
set -u
SETTLE=5   # s between the managers appearing and the start-up request
LOCALIZATION="map_server amcl"
NAVIGATION="controller_server smoother_server planner_server behavior_server bt_navigator waypoint_follower velocity_smoother"

state() {  # active | inactive | unconfigured | ... (empty if the node does not answer)
  timeout 15 ros2 lifecycle get "/$1" 2>/dev/null | awk '{print $1}'
}

all_active() {
  for n in "$@"; do [ "$(state "$n")" = active ] || return 1; done
}

manager_active() {
  timeout 15 ros2 service call "/$1/is_active" std_srvs/srv/Trigger 2>/dev/null | grep -q "success=True"
}

transition() {  # node transition target_state
  for _ in 1 2 3 4 5; do
    [ "$(state "$1")" = "$3" ] && return 0
    timeout 20 ros2 lifecycle set "/$1" "$2" >/dev/null 2>&1
  done
  [ "$(state "$1")" = "$3" ]
}

start() {  # manager node...
  local manager=$1; shift
  until timeout 15 ros2 service list 2>/dev/null | grep -q "^/$manager/manage_nodes$"; do sleep 1; done
  sleep $SETTLE
  # STARTUP = 0. The reply can be lost too, so the call runs in the background and the effect is checked.
  timeout 60 ros2 service call "/$manager/manage_nodes" nav2_msgs/srv/ManageLifecycleNodes "{command: 0}" >/dev/null 2>&1 &
  local call=$!
  local deadline=$((SECONDS + 60))
  while [ $SECONDS -lt $deadline ]; do
    if manager_active "$manager"; then
      kill $call 2>/dev/null
      echo "[start_nav2] $manager: $* active"
      return 0
    fi
    sleep 2
  done
  kill $call 2>/dev/null
  echo "[start_nav2] $manager did not finish the start-up: making the transitions here" >&2
  for t in configure:inactive activate:active; do
    for n in "$@"; do
      transition "$n" "${t%:*}" "${t#*:}" || { echo "[start_nav2] could not ${t%:*} $n" >&2; return 1; }
    done
  done
  all_active "$@" && echo "[start_nav2] $*: active (without $manager)"
}

start lifecycle_manager_localization $LOCALIZATION || exit 1
start lifecycle_manager_navigation $NAVIGATION || exit 1
