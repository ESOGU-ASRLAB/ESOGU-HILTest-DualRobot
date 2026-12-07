#!/bin/bash
# twin_sut.sh N SUT_ID VERSION | N workspace -- make twin N run a SUT version.
#
# Writes ~/.config/stlc/twinN.env and restarts twin@N (only if it runs something else),
# then waits until it has been up HARNESS_MIN_UPTIME s. The caller must hold the twin's
# lock (/run/lock/stlc-twinN.lock) so no test lands on it meanwhile. The SUT version
# must be installed (python3 -m stlc_trace sut-install VERSION).
# The whole body is a function that is called on the last line: bash parses it completely
# before running it, so editing this file can never break a run that is already going.
main() {
set -e
N="$1"; SID="$2"; VER="${3:-}"
[[ "$N" =~ ^[0-9]+$ ]] || { echo "usage: twin_sut.sh N SUT_ID VERSION | N workspace" >&2; exit 64; }
ENV_DIR="${STLC_TWIN_ENV_DIR:-$HOME/.config/stlc}"
STATE="${XDG_RUNTIME_DIR:-/tmp}/stlc/twin$N.json"
HARNESS_DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
mkdir -p "$ENV_DIR"
if [[ "$SID" == workspace ]]; then
    want_ver=""
    rm -f "$ENV_DIR/twin$N.env"
else
    inst="$(cd "$HARNESS_DIR" && python3 -c 'import sys; from stlc_trace import config, sut_install
m = sut_install.installed(config.load(), sys.argv[1], sys.argv[2]); print(m["install"] if m else "")' "$SID" "$VER")"
    [[ -n "$inst" ]] || { echo "SUT $SID $VER is not installed" >&2; exit 3; }
    want_ver="$VER"
    printf 'STLC_SUT_ID=%q\nSTLC_SUT_VERSION=%q\nSTLC_SUT_INSTALL=%q\n' "$SID" "$VER" "$inst" > "$ENV_DIR/twin$N.env.tmp"
    grep -q '^STLC_COVERAGE=1' "$ENV_DIR/twin$N.env" 2>/dev/null && echo "STLC_COVERAGE=1" >> "$ENV_DIR/twin$N.env.tmp"
    mv "$ENV_DIR/twin$N.env.tmp" "$ENV_DIR/twin$N.env"
fi
cur="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("sut_version",""))' "$STATE" 2>/dev/null || true)"
if [[ "$cur" == "$want_ver" ]] && systemctl --user is-active -q "twin@$N.service"; then
    exit 0
fi
echo "[harness] twin $N: SUT '${cur:-workspace}' -> '${want_ver:-workspace}', restarting" >&2
systemctl --user restart "twin@$N.service"
for _ in $(seq 1 90); do
    if [[ "$(systemctl --user is-active "twin@$N.service")" == active ]]; then
        since=$(systemctl --user show -p ActiveEnterTimestampMonotonic --value "twin@$N.service")
        now=$(awk '{printf "%d", $1 * 1000000}' /proc/uptime)
        (( (now - since) / 1000000 >= ${HARNESS_MIN_UPTIME:-60} )) && exit 0
    fi
    sleep 2
done
echo "[harness] twin $N did not come back" >&2
exit 3
}

main "$@"
exit $?
