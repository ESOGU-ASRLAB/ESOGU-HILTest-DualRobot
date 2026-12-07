#!/bin/bash
# run_test.sh <file.py> -- STLC Manager's entry point on IFARLAB (transition path).
#
#   ssh ifarlab "~/colcon_ws/src/docker_harness/twins/run_test.sh ~/stlc_runs/<file>.py"
#
# <submission_id>__<test_case_id>[+N]__<short_name>.py with <same>.manifest.json next to it:
# admission check first (REJECTED = not run, exit 65, <submission_id>__REJECTED.result.tar),
# then the file is split into its test cases; every test case is one run with its own
# run_id, twin and container (decision 10), put into the persistent queue. The dispatcher
# (started here on demand) runs the queue on all free healthy twins in parallel.
# exec-<uuid>.py without manifest (legacy): one run of the whole file, "no manifest".
#
# This script waits for its runs and prints the [harness] run= / verdict lines. Exit code,
# for information only (the binding result is verdict.json in the result package): 0 when
# every run's container exited 0, otherwise the first non-zero one (pytest 1/2/5, 124 run
# time limit, 130 operator); 3 = no twin is running or the runs were still queued after
# HARNESS_WAIT seconds (they stay queued; their packages follow); 64 = bad arguments;
# 65 = REJECTED. The same submission sent again is not run again (INT-05).
# The whole body is a function that is called on the last line: bash parses it completely
# before running it, so editing this file can never break a run that is already going.
main() {
FILE="$1"
if [[ -z "$FILE" || ! -f "$FILE" || "$FILE" != *.py ]]; then
    echo "usage: run_test.sh <existing file.py>" >&2
    exit 64
fi
FILE="$(readlink -f "$FILE")"
WAIT="${HARNESS_WAIT:-3600}"
HARNESS_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
export HARNESS_MIN_UPTIME="${HARNESS_MIN_UPTIME:-60}"

set +u
source /opt/ros/humble/setup.bash
[[ -f "$HOME/colcon_ws/install/setup.bash" ]] && source "$HOME/colcon_ws/install/setup.bash"
trace() { (cd "$HARNESS_DIR" && python3 -m stlc_trace "$@"); }
trap '' HUP

if ! sub="$(trace submit "$FILE")"; then
    echo "[harness] submission intake failed; not running $FILE" >&2
    exit 64
fi
eval "$sub"
if [[ "$MODE" == rejected ]]; then
    echo "[harness] REJECTED, details: $REJECT_DIR/admission.json" >&2
    exit 65
fi

rc_wait=0
if [[ -n "$NEW_RUN_IDS" ]]; then
    if ! systemctl --user list-units 'twin@*.service' --state=active --plain --no-legend | grep -q .; then
        echo "[harness] no twin is running (twins.sh start); runs stay queued: $NEW_RUN_IDS" >&2
        exit 3
    fi
    trace dispatcher-start >/dev/null
    trace wait $NEW_RUN_IDS --timeout "$WAIT"
    rc_wait=$?
fi
# runs of an earlier send of the same submission: their verdict lines
for RUN_ID in $RUN_IDS; do
    [[ " $NEW_RUN_IDS " == *" $RUN_ID "* ]] || trace summary "$RUN_ID"
done
(( rc_wait == 3 )) && exit 3
exit "$(trace exit-code $RUN_IDS)"
}

main "$@"
exit $?
