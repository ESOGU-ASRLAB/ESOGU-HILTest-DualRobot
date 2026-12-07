#!/bin/bash
# stlc_backup.sh [LABEL] -- back up to ~/stlc_backups/stlc_YYYYMMDD_HHMM[_LABEL].tgz:
#   docker_harness, user_interface (.git included)
#   stlc_runs/.ids/ids.sqlite      the machine-wide id registry, copied with SQLite's online
#                                  backup API (a consistent snapshot even while it is in use)
#   stlc_runs/<production root>    ~/stlc_runs/runs, submissions, rejected, outbox, records,
#                                  requirements, twin_config, sut/*/*/{sut_release.json,*.src.tar.gz},
#                                  requirements.json, stlc_trace.json (whatever exists); the
#                                  production queue.sqlite / index.sqlite also via the backup API.
#                                  SUT build products (src/ build/ install/) are rebuildable: left out.
# Writes the sha256 next to the archive and tests it: unpack, git log of both repos, and the
# id counters of the unpacked registry compared with the live one. Never deletes an older backup.
set -euo pipefail
SRC="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
RUNS="$HOME/stlc_runs"
OUT="$HOME/stlc_backups"; mkdir -p "$OUT"
NAME="stlc_$(date +%Y%m%d_%H%M)${1:+_$1}.tgz"
[[ -e "$OUT/$NAME" ]] && { echo "exists: $OUT/$NAME" >&2; exit 1; }
STAGE="$(mktemp -d)"; T="$(mktemp -d)"; trap 'rm -rf "$STAGE" "$T"' EXIT
mkdir -p "$STAGE/stlc_runs"
python3 - "$RUNS" "$STAGE/stlc_runs" <<'PY'
import os, sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
for rel in (".ids/ids.sqlite", "queue.sqlite", "index.sqlite"):
    p = os.path.join(src, rel)
    if os.path.exists(p):
        os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
        s, d = sqlite3.connect(p), sqlite3.connect(os.path.join(dst, rel))
        s.backup(d)
        d.close(); s.close()
PY
PROD=()
for n in runs submissions rejected outbox records requirements twin_config requirements.json stlc_trace.json; do
    [[ -e "$RUNS/$n" ]] && PROD+=("stlc_runs/$n")
done
SUTF=()
if [[ -d "$RUNS/sut" ]]; then
    while IFS= read -r f; do SUTF+=("${f#$HOME/}"); done < <(find "$RUNS/sut" -mindepth 3 -maxdepth 3 \( -name sut_release.json -o -name '*.src.tar.gz' -o -name install.json \) | sort)
fi
ARGS=(-C "$SRC" docker_harness user_interface -C "$STAGE" stlc_runs)
if (( ${#PROD[@]} )); then ARGS+=(--exclude=stlc_runs/runs/.work -C "$HOME" "${PROD[@]}"); fi
if (( ${#SUTF[@]} )); then ARGS+=(-C "$HOME" "${SUTF[@]}"); fi
tar czf "$OUT/$NAME" "${ARGS[@]}"
(cd "$OUT" && sha256sum "$NAME" > "$NAME.sha256" && sha256sum -c "$NAME.sha256" >/dev/null)
tar xzf "$OUT/$NAME" -C "$T"
for r in docker_harness user_interface; do
    echo "$r: $(git -C "$T/$r" log --oneline -1) ($(git -C "$T/$r" status --short | wc -l) uncommitted)"
done
echo "production root in backup: ${PROD[*]:-(none yet)}; SUT store files: ${#SUTF[@]}"
if [[ -f "$RUNS/.ids/ids.sqlite" ]]; then
    python3 - "$RUNS/.ids/ids.sqlite" "$T/stlc_runs/.ids/ids.sqlite" <<'PY'
import sqlite3, sys
q = "SELECT kind, day, MAX(num), COUNT(*) FROM ids GROUP BY kind, day ORDER BY kind, day"
live = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True).execute(q).fetchall()
copy = sqlite3.connect(sys.argv[2]).execute(q).fetchall()
print("id registry in backup: %d counters, %s" % (len(copy), "same as live" if copy == live else "DIFFERS from live"))
for kind, day, mx, n in copy:
    print("  %-10s %-10s max %04d (%d ids)" % (kind, day, mx, n))
sys.exit(0 if copy == live else 1)
PY
fi
echo "$OUT/$NAME $(cut -d' ' -f1 "$OUT/$NAME.sha256")"
