#!/bin/bash
# run_case.sh RUN_ID TWIN -- run ONE queued test case run on a twin the caller has locked.
#
# The caller holds /run/lock/stlc-twinN.lock for the whole call (test + reset + archiving).
# Records the robot evidence outside the container, runs the harness container against the
# twin's ROS domain with only this run's test function (--stlc-only), then measures,
# decides and archives (stlc_trace finalize). Exit code = the harness container's.
# The whole body is a function that is called on the last line: bash parses it completely
# before running it, so editing this file can never break a run that is already going.
main() {
RUN_ID="$1"
twin="$2"
if [[ ! "$RUN_ID" =~ ^R-[0-9]{8}-[0-9]{4}$ || ! "$twin" =~ ^[0-9]+$ ]]; then
    echo "usage: run_case.sh RUN_ID TWIN" >&2
    exit 64
fi
IMAGE="${HARNESS_IMAGE:-ros2-exec-harness:0.3.2}"
CPUSET="${HARNESS_CPUSET:-}"
HARNESS_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
set +u
source /opt/ros/humble/setup.bash
[[ -f "$HOME/colcon_ws/install/setup.bash" ]] && source "$HOME/colcon_ws/install/setup.bash"
trace() { (cd "$HARNESS_DIR" && python3 -m stlc_trace "$@"); }
now_iso() { date +%Y-%m-%dT%H:%M:%S.%3N%:z; }
trap '' HUP

eval "$(trace run-info "$RUN_ID")" || { echo "[harness] unknown run $RUN_ID" >&2; exit 64; }
started="$(now_iso)"
name="stlc-twin$twin-$RUN_ID"
log="$RUN_WORK/harness.log"
echo "[harness] run=$RUN_ID test_case=${TEST_CASE_ID:--} twin=$twin domain=$((10 + twin)) container=$name" >&2

# Pre-run check (Gorev 4): the twin runs the run's SUT version, that install is unchanged,
# and the twin_config of that SUT version matches what the twin loads. If the twin runs
# another SUT version it is switched (we hold its lock). Otherwise the run does not start
# and is recorded INCONCLUSIVE (infrastructure).
export HARNESS_IMAGE="$IMAGE"
eval "$(trace preflight "$RUN_ID" "$twin" --image "$IMAGE")"
if [[ "$PREFLIGHT" == switch ]]; then
    echo "[harness] $PROBLEMS" >&2
    "$HARNESS_DIR/twins/twin_sut.sh" "$twin" "$WANT_SUT_ID" "$WANT_SUT_VERSION" || true
    eval "$(trace preflight "$RUN_ID" "$twin" --image "$IMAGE")"
fi
if [[ "$PREFLIGHT" != ok ]]; then
    echo "[harness] run $RUN_ID not started: $PROBLEMS" >&2
    trace finalize "$RUN_ID" --twin "$twin" --image "$IMAGE" --started "$started" --finished "$(now_iso)" \
        --mode "$MODE"
    exit 3
fi

trace evidence-start "$RUN_ID" "$twin"

out="$RUN_WORK/out"
mkdir -p "$out" && chmod 777 "$out"
extra=()
pp_arg=()
if grep -qE '^(async def test_|def test_|class Test)' "$CODE"; then
    img_pp="$(docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$IMAGE" | sed -n 's/^PYTHONPATH=//p')"
    pp_arg=(-e "PYTHONPATH=/harness_trace${img_pp:+:$img_pp}"
            -v "$HARNESS_DIR/stlc_trace/harness_plugin":/harness_trace:ro
            -e STLC_TIMING_OUT=/harness_out/timing.json)
    extra=(-p stlc_timing --junitxml=/harness_out/junit.xml -o junit_family=xunit2)
    [[ -n "$FUNCTION" ]] && extra+=(--stlc-only "$FUNCTION")
fi
cpuset_arg=()
[[ -n "$CPUSET" ]] && cpuset_arg=(--cpuset-cpus "$CPUSET")

stop_test() { docker kill --signal=SIGINT "$name" >/dev/null 2>&1; }
trap stop_test INT TERM

# Twin watch (decision 10): the first moment the twin's unit is no longer the active
# process it was at the start. finalize compares it with the end of the test window:
# down during the test -> INCONCLUSIVE; down only during the reset -> reset problem (FAIL).
inv0="$(systemctl --user show -p InvocationID --value "twin@$twin.service")"
trace cov-mark "$twin" "$RUN_ID"      # coverage context = this run (twin in coverage mode only)
(
    while sleep 1; do
        st="$(systemctl --user show -p ActiveState --value "twin@$twin.service")"
        inv="$(systemctl --user show -p InvocationID --value "twin@$twin.service")"
        if [[ "$st" != active || "$inv" != "$inv0" ]]; then
            date +%s.%N > "$RUN_WORK/twin_down_at"
            break
        fi
    done
) &
watch_pid=$!

docker run --rm --name "$name" "${cpuset_arg[@]}" \
    --network host --ipc=host \
    -e FASTDDS_BUILTIN_TRANSPORTS=UDPv4 \
    -e ROS_DOMAIN_ID=$((10 + twin)) \
    -e HARNESS_RUN_TIMEOUT="${HARNESS_RUN_TIMEOUT:-600}" \
    -v "$CODE":/harness_ws/generated_script.py:ro \
    -v "$out":/harness_out \
    "${pp_arg[@]}" \
    "$IMAGE" python3 /harness_ws/generated_script.py "${extra[@]}" 2>&1 | tee -p "$log"
rc=${PIPESTATUS[0]}
kill "$watch_pid" 2>/dev/null; wait "$watch_pid" 2>/dev/null
trace cov-mark "$twin" "idle-after-$RUN_ID"
trap - INT TERM
finished="$(now_iso)"

trace finalize "$RUN_ID" --exit "$rc" --twin "$twin" --container "$name" --image "$IMAGE" \
    --started "$started" --finished "$finished" --mode "$MODE" \
    --twin-down-at "$(cat "$RUN_WORK/twin_down_at" 2>/dev/null)"

# The reset could not bring the arm home or the twin is down: restart the twin while the
# caller still holds its lock, so no test lands on it before it is back.
runlog="$(cd "$HARNESS_DIR" && python3 -c 'from stlc_trace import config; import os,sys; print(os.path.join(config.load()["runs_root"], sys.argv[1], "harness.log"))' "$RUN_ID")"
if grep -qE '^\[harness\] reset: status=(failed|stack_down|timeout)' "$runlog" 2>/dev/null; then
    echo "[harness] twin $twin not usable after reset; restarting it" >&2
    systemctl --user restart "twin@$twin.service"
    for _ in $(seq 1 60); do
        if [[ "$(systemctl --user is-active "twin@$twin.service")" == active ]]; then
            since=$(systemctl --user show -p ActiveEnterTimestampMonotonic --value "twin@$twin.service")
            now=$(awk '{printf "%d", $1 * 1000000}' /proc/uptime)
            (( (now - since) / 1000000 >= ${HARNESS_MIN_UPTIME:-60} )) && break
        fi
        sleep 2
    done
fi
exit "$rc"
}

main "$@"
exit $?
