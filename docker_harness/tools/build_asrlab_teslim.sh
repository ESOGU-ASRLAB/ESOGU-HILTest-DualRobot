#!/bin/bash
# build_asrlab_teslim.sh [OUT] -- the handover folder for ASRLab (default ~/stlc_runs/asrlab_teslim_20261125).
# Copies (no links): the current contract package, the approved robot contract, the SUT packages that
# may be delivered (sut_dist/TESLIM.json -> deliver; never 1.2.0), the QCR set, the mutant schemas +
# MUTANT_SEMA.md, IFARLAB's delivery public key, the SSH facts, the joint test guide and
# ASRLAB_ICIN_OKU.md; then SHA256SUMS over every file and `sha256sum -c`. Refuses an existing folder.
set -euo pipefail
H="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
OUT="${1:-$HOME/stlc_runs/asrlab_teslim_20261125}"
R="$HOME/stlc_runs"
[[ -e "$OUT" ]] && { echo "exists: $OUT (a handover folder is never rewritten)" >&2; exit 1; }
PKG="$(ls "$R"/contracts_dist/ifarlab-stlc-contracts-*.tar | sort -V | tail -1)"
mkdir -p "$OUT"
cp -p "$PKG" "$OUT/"
cp -p "$H/robot_capabilities.json" "$OUT/"
python3 - "$R/sut_dist/TESLIM.json" <<'PY' | while read -r f; do cp -p "$R/sut_dist/$f" "$OUT/"; done
import json, sys
for x in json.load(open(sys.argv[1]))["deliver"]:
    assert "-1.2.0." not in x["package"], "1.2.0 is never delivered"
    print(x["package"])
PY
cp -p "$R/requirements.json" "$OUT/requirements.json"
cp -p "$H/contracts/schemas/mutant_request.schema.json" "$H/contracts/schemas/mutant_result.schema.json" \
      "$H/contracts/MUTANT_SEMA.md" "$OUT/"
cp -p "$H/inbox/ifarlab_stlc_delivery_ed25519.pub" "$H/inbox/IFARLAB_SSH_BILGILERI.md" "$OUT/"
cp -p "$H/ORTAK_TEST_KILAVUZU.md" "$H/tools/asrlab_teslim/ASRLAB_ICIN_OKU.md" "$OUT/"
[[ -z "$(ls "$OUT" | grep -- '-1\.2\.0\.')" ]] || { echo "1.2.0 found in $OUT" >&2; exit 1; }
(cd "$OUT" && sha256sum $(ls | grep -v '^SHA256SUMS$' | sort) > SHA256SUMS && sha256sum -c SHA256SUMS)
echo "SHA256SUMS sha256: $(sha256sum "$OUT/SHA256SUMS" | cut -d' ' -f1)"
du -sh "$OUT"
