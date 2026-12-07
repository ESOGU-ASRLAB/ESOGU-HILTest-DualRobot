#!/bin/bash
# open_stlc_account.sh [--apply] -- open the restricted account `stlc` for ASRLab (INT-04) with
# the values of stlc_account.env (ASRLab IP 192.168.3.90; key file ASRLAB_PUBKEY_FILE).
#   no argument   check the inputs and print what setup_stlc_account.sh would do
#   --apply       open the account (sudo). Approved by the user on 2026-11-25 for when the key
#                 exists. Without the key file it refuses and changes nothing.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/stlc_account.env"
if [[ ! -f "$ASRLAB_PUBKEY_FILE" ]]; then
    echo "WAITING: ASRLab's public key is not here yet ($ASRLAB_PUBKEY_FILE). The account stays closed."
    echo "When it arrives: put it there, then run: $0 --apply"
    exit 3
fi
exec "$HERE/setup_stlc_account.sh" "$ASRLAB_IP" "$ASRLAB_PUBKEY_FILE" ${1:+"$1"}
