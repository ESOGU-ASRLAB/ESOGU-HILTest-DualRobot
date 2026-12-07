#!/bin/bash
# twin_start.sh N -- start digital twin N (1..50) headless, simulation only.
#
# Every twin uses the same /sim names, so twins are kept apart by ROS domain
# (DDS) and Gazebo partition (gz-transport). Twin N lives in ROS_DOMAIN_ID 10+N
# and GZ_PARTITION twinN; a harness container reaches it with -e ROS_DOMAIN_ID.
# The real robot stack stays in domain 0 and never sees the twins.
set -e
N="$1"
if ! [[ "$N" =~ ^[0-9]+$ ]] || (( N < 1 || N > 50 )); then
    echo "usage: twin_start.sh N   (N = 1..50)" >&2
    exit 2
fi

source /opt/ros/humble/setup.bash
source /home/ifarlab/colcon_ws/install/setup.bash

# Which SUT version this twin runs (task doc Gorev 4). twinN.env (written by
# twin_sut.sh / twins.sh start --sut) names a registered, installed SUT version:
#   STLC_SUT_ID=IFARLAB-QC STLC_SUT_VERSION=1.0.0 STLC_SUT_INSTALL=~/stlc_runs/sut/.../install
# Its install overlays the workspace. Without the file the twin runs the workspace
# install as before (SUT "workspace", unversioned).
ENV_DIR="${STLC_TWIN_ENV_DIR:-$HOME/.config/stlc}"
STLC_SUT_ID="" STLC_SUT_VERSION="" STLC_SUT_INSTALL=""
[[ -f "$ENV_DIR/twin$N.env" ]] && source "$ENV_DIR/twin$N.env"
if [[ -n "$STLC_SUT_INSTALL" ]]; then
    [[ -f "$STLC_SUT_INSTALL/setup.bash" ]] || { echo "SUT install $STLC_SUT_INSTALL missing" >&2; exit 3; }
    source "$STLC_SUT_INSTALL/setup.bash"
    install_root="$STLC_SUT_INSTALL"
else
    install_root=/home/ifarlab/colcon_ws/install
fi
world="$install_root/mobile_manipulator_description/share/mobile_manipulator_description/worlds/ifarlab.sdf"

export ROS_DOMAIN_ID=$((10 + N))
export GZ_PARTITION="twin$N"
export ROS_LOG_DIR="${TWIN_LOG_ROOT:-$HOME/.ros/twins}/twin$N"
mkdir -p "$ROS_LOG_DIR"

# What this twin process runs, for the run records (env.json) and the pre-run check.
STATE_DIR="${XDG_RUNTIME_DIR:-/tmp}/stlc"
mkdir -p "$STATE_DIR"

# Coverage mode (EXE-06; twinN.env STLC_COVERAGE=1): every Python process of the twin runs
# coverage.py over the SUT's IFARLAB Python packages; run_case.sh switches the coverage
# context to the run_id around each test (stlc_trace/twin_cov/sitecustomize.py).
cov_dir=""
if [[ "${STLC_COVERAGE:-0}" == 1 ]]; then
    HARNESS_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
    cov_dir="$STATE_DIR/cov/twin$N"
    rm -rf "$cov_dir"
    mkdir -p "$cov_dir/pids"
    pkgs="$(cd "$HARNESS_DIR" && python3 -c 'from stlc_trace import config; print(" ".join(config.DEFAULTS["sut"]["coverage_packages"]))')"
    {
        echo "[run]"
        echo "parallel = True"
        echo "data_file = $cov_dir/.coverage"
        echo "source ="
        for p in $pkgs; do echo "    $install_root/$p"; done
    } > "$cov_dir/coveragerc"
    echo twin_start > "$cov_dir/context"
    export COVERAGE_PROCESS_START="$cov_dir/coveragerc" STLC_COV_DIR="$cov_dir"
    export PYTHONPATH="$HARNESS_DIR/stlc_trace/twin_cov${PYTHONPATH:+:$PYTHONPATH}"
fi
printf '{"twin": %d, "invocation_id": "%s", "pid": %d, "started_at": "%s", "sut_id": "%s", "sut_version": "%s", "install_root": "%s", "world_file": "%s", "gz_seed": null, "coverage_dir": "%s"}\n' \
    "$N" "${INVOCATION_ID:-}" "$$" "$(date +%Y-%m-%dT%H:%M:%S%:z)" "$STLC_SUT_ID" "$STLC_SUT_VERSION" \
    "$install_root" "$world" "$cov_dir" > "$STATE_DIR/twin$N.json.tmp"
mv "$STATE_DIR/twin$N.json.tmp" "$STATE_DIR/twin$N.json"

# Simulation only: ifarlab_digital_twin.launch.py starts Gazebo, the /sim
# controllers and the /sim move_group, nothing of the real robot.
exec ros2 launch my_robot_cell_control ifarlab_digital_twin.launch.py \
    gazebo_gui:=false launch_rviz:=false gz_verbosity:=1 world_file:="$world"
