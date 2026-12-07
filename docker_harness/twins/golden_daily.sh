#!/bin/bash
# golden_daily.sh -- the daily golden run (TWN-03), started by the user timer stlc-golden.timer.
#
# It NEVER starts the twin pool: it reads which twin@N units are active. With no twin running
# the golden run is skipped and the skip is recorded. Otherwise every running twin gets one
# golden run of REF_001 (stlc_trace golden run --twins <those>). Every outcome is one line in
#     ~/stlc_runs/twin_health/daily.jsonl      {"at", "action": run|skipped|failed, ...}
#
# Settings (optional): ~/.config/stlc/golden.env
#     STLC_TRACE_CONFIG   archive holding the admitted REF_001 code used for golden runs
#                         (default: ~/stlc_runs/stlc_trace.json, the production root)
#     GOLDEN_SUT          SUT version the golden runs use (default 1.0.0; same twin_config as 1.2.0)
#     GOLDEN_TIMEOUT      seconds (default 1800)
main() {
set -u
HERE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
[[ -f "$HOME/.config/stlc/golden.env" ]] && . "$HOME/.config/stlc/golden.env"
export STLC_TRACE_CONFIG="${STLC_TRACE_CONFIG:-$HOME/stlc_runs/stlc_trace.json}"
SUT="${GOLDEN_SUT:-1.0.0}"
LOG="$HOME/stlc_runs/twin_health/daily.jsonl"
mkdir -p "$(dirname "$LOG")"
record() { python3 -c 'import json,sys,datetime; d=dict(json.loads(sys.argv[1]), at=datetime.datetime.now().astimezone().isoformat(timespec="seconds")); print(json.dumps(d, sort_keys=True))' "$1" >> "$LOG"; }
TWINS="$(systemctl --user list-units 'twin@*.service' --state=active --plain --no-legend | sed -nE 's/^twin@([0-9]+)\.service.*/\1/p' | sort -n | paste -sd, -)"
if [[ -z "$TWINS" ]]; then
    record '{"action": "skipped", "reason": "twin pool is off (no active twin@N unit); the timer never starts it"}'
    echo "golden: skipped, twin pool is off"
    return 0
fi
OUT="$(cd "$HERE" && python3 -m stlc_trace golden run --twins "$TWINS" --sut "$SUT" --timeout "${GOLDEN_TIMEOUT:-1800}" 2>&1)"
RC=$?
echo "$OUT"
GOLDEN_OUT="$OUT" python3 - "$LOG" "$TWINS" "$SUT" "$RC" "$STLC_TRACE_CONFIG" <<'PY'
import datetime, json, os, re, sys
log, twins, sut, rc, cfg = sys.argv[1:6]
text = os.environ.get("GOLDEN_OUT", "")
runs = [{"twin": int(m.group(1)), "run_id": m.group(2), "result": m.group(3)}
        for m in re.finditer(r"^twin (\d+)\s+(R-\d{8}-\d{4})\s+(OK|QUARANTINED|-)", text, re.M)]
doc = {"action": "run" if rc == "0" else "failed", "twins": twins, "sut": sut, "config": cfg, "exit_code": int(rc),
       "runs": runs, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
if rc != "0":
    doc["output_tail"] = text[-600:]
open(log, "a").write(json.dumps(doc, sort_keys=True) + "\n")
PY
return $RC
}
main "$@"
exit $?
