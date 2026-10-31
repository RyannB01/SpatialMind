#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$HOME/.cache/spatialmind"
export GZ_PARTITION=spatialmind-gazebo
export QT_QPA_PLATFORM=xcb
# Only one project-launched desktop per Linux account; never kill another world.
exec flock --nonblock --conflict-exit-code 73 "$HOME/.cache/spatialmind/gazebo.lock" gz sim "$@"
