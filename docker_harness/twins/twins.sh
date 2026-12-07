#!/bin/bash
# twins.sh -- start and stop the digital-twin pool on demand (nothing starts at boot).
#
#   twins.sh start [COUNT] [FIRST] [--sut SUT_ID:VERSION] [--coverage]
#                                    start COUNT twins (default 16) numbered FIRST.. (default 1),
#                                    running that SUT version (default: the workspace install)
#   twins.sh stop                    stop every running twin
#   twins.sh status                  list running twins, how long they have been up, and RAM
#
# Twin N runs ifarlab_digital_twin.launch.py (simulation only) in ROS_DOMAIN_ID
# 10+N and GZ_PARTITION twinN, as the systemd user unit twin@N. The unit has no
# [Install] section, so it cannot be enabled: twins run only after "start".
# Measured 2026-11-04: ~2.4 GB RAM per twin; 20 twins ran under load with
# 10.5 GB still free (RTF >= 0.93).
set -e
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
GB_PER_TWIN=2.5   # what a twin takes, rounded up
GB_RESERVE=8      # left free for the desktop and the test containers

install_unit() {
    mkdir -p "$UNIT_DIR"
    if ! cmp -s "$HERE/twin@.service" "$UNIT_DIR/twin@.service"; then
        cp "$HERE/twin@.service" "$UNIT_DIR/twin@.service"
        systemctl --user daemon-reload
        echo "installed $UNIT_DIR/twin@.service"
    fi
}

# Numbers of twins started by hand (twin_start.sh / nohup), read from the
# GZ_PARTITION of their ros2 launch processes. They are not systemd units.
by_hand() {
    local p
    for p in $(pgrep -f "ros2 launch my_robot_cell_control ifarlab_digital_twin"); do
        [[ "$(cat /proc/$p/cgroup 2>/dev/null)" == *"/twin@"* ]] && continue
        tr '\0' '\n' < /proc/$p/environ 2>/dev/null | sed -nE 's/^GZ_PARTITION=twin([0-9]+)$/\1/p'
    done | sort -n
}

running() {
    systemctl --user list-units 'twin@*.service' --state=active --plain --no-legend \
        | sed -nE 's/^twin@([0-9]+)\.service.*/\1/p' | sort -n
}

case "${1:-}" in
start)
    shift
    sut_arg=""
    cov_arg=0
    pos=()
    while (( $# )); do
        case "$1" in
            --sut) sut_arg="${2:-}"; shift 2 ;;
            --coverage) cov_arg=1; shift ;;
            *) pos+=("$1"); shift ;;
        esac
    done
    count="${pos[0]:-16}"
    first="${pos[1]:-1}"
    [[ "$count" =~ ^[0-9]+$ && "$first" =~ ^[0-9]+$ && $count -ge 1 && $first -ge 1 ]] \
        || { echo "usage: twins.sh start [COUNT] [FIRST]" >&2; exit 64; }
    last=$((first + count - 1))
    (( last <= 50 )) || { echo "twin numbers go up to 50" >&2; exit 64; }

    # A twin started by hand with the same number uses the same domain and
    # Gazebo partition and would clash with the unit.
    clash=$(by_hand | grep -Fx -f <(seq "$first" "$last") || true)
    if [[ -n "$clash" ]]; then
        echo "twins $(echo $clash) were started by hand and are still running; stop them first:" >&2
        echo "  pkill -INT -f ifarlab_digital_twin.launch.py" >&2
        exit 1
    fi

    new=0
    for n in $(seq "$first" "$last"); do
        systemctl --user is-active -q "twin@$n.service" || new=$((new + 1))
    done
    avail=$(awk '/MemAvailable/ {printf "%.1f", $2 / 1048576}' /proc/meminfo)
    need=$(awk -v n="$new" -v g="$GB_PER_TWIN" -v r="$GB_RESERVE" 'BEGIN {printf "%.1f", n * g + r}')
    if awk -v a="$avail" -v b="$need" 'BEGIN {exit !(a < b)}'; then
        echo "not enough memory: $new new twins need ~$need GB (incl. $GB_RESERVE GB reserve), $avail GB available" >&2
        exit 1
    fi

    install_unit
    ENV_DIR="${STLC_TWIN_ENV_DIR:-$HOME/.config/stlc}"
    mkdir -p "$ENV_DIR"
    if [[ -n "$sut_arg" ]]; then
        sid="${sut_arg%%:*}"; ver="${sut_arg#*:}"
        inst="$(cd "$HERE/.." && python3 -c 'import sys; from stlc_trace import config, sut_install
m = sut_install.installed(config.load(), sys.argv[1], sys.argv[2]); print(m["install"] if m else "")' "$sid" "$ver")"
        [[ -n "$inst" ]] || { echo "SUT $sid $ver is not installed (python3 -m stlc_trace sut-install $ver)" >&2; exit 1; }
    fi
    for n in $(seq "$first" "$last"); do
        : > "$ENV_DIR/twin$n.env"
        if [[ -n "$sut_arg" ]]; then
            printf 'STLC_SUT_ID=%q\nSTLC_SUT_VERSION=%q\nSTLC_SUT_INSTALL=%q\n' "$sid" "$ver" "$inst" >> "$ENV_DIR/twin$n.env"
        fi
        (( cov_arg )) && echo "STLC_COVERAGE=1" >> "$ENV_DIR/twin$n.env"
        systemctl --user start "twin@$n.service"
    done
    echo "started twin $first..$last; they are ready in ~40 s (check: twins.sh status)"
    ;;
stop)
    ids=$(running)
    if [[ -z "$ids" ]]; then
        echo "no twins running"
        for u in $(systemctl --user list-units 'stlc-dispatcher-*.service' --state=active --plain --no-legend | awk '{print $1}'); do
            systemctl --user stop "$u" && echo "stopped $u"
        done
        systemctl --user reset-failed 'twin@*.service' 2>/dev/null || true
        exit 0
    fi
    for n in $ids; do systemctl --user stop --no-block "twin@$n.service"; done
    # Wait until none is left, stopping ones included (each gets up to 30 s
    # for a clean SIGINT shutdown before systemd kills it).
    for _ in $(seq 1 40); do
        systemctl --user list-units 'twin@*.service' --state=active,activating,deactivating \
            --plain --no-legend | grep -q . || break
        sleep 1
    done
    for n in $ids; do systemctl --user reset-failed "twin@$n.service" 2>/dev/null || true; done
    echo "stopped twins: $(echo $ids)"
    # without twins a run dispatcher has nothing to do: stop it too (it would exit when idle anyway)
    for u in $(systemctl --user list-units 'stlc-dispatcher-*.service' --state=active --plain --no-legend | awk '{print $1}'); do
        systemctl --user stop "$u" && echo "stopped $u"
    done
    ;;
status)
    ids=$(running)
    if [[ -z "$ids" ]]; then
        echo "no twins running"
    else
        now=$(awk '{printf "%d", $1}' /proc/uptime)
        printf "%-8s %-7s %-10s %-9s %s\n" twin domain up RAM SUT
        for n in $ids; do
            since=$(systemctl --user show -p ActiveEnterTimestampMonotonic --value "twin@$n.service")
            mem=$(systemctl --user show -p MemoryCurrent --value "twin@$n.service")
            sutv=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print((d["sut_id"]+" "+d["sut_version"]) if d.get("sut_version") else "workspace")' \
                   "${XDG_RUNTIME_DIR:-/tmp}/stlc/twin$n.json" 2>/dev/null || echo "?")
            printf "%-8s %-7s %-10s %-9s %s\n" "twin$n" "$((10 + n))" "$((now - since / 1000000))s" "$((mem / 1048576)) MB" "$sutv"
        done
    fi
    hand=$(by_hand)
    [[ -n "$hand" ]] && echo "started by hand (not managed by twins.sh, invisible to run_test.sh): twin $(echo $hand)"
    awk '/MemAvailable/ {printf "memory available: %.1f GB\n", $2 / 1048576}' /proc/meminfo
    ;;
*)
    sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'
    exit 64
    ;;
esac
