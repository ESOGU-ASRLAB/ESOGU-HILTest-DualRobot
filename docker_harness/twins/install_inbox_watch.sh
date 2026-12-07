#!/bin/bash
# install_inbox_watch.sh [--remove] -- install and enable the user path unit stlc-inbox.path: when a
# complete submission (NAME.ready) appears in /var/lib/stlc/inbox/incoming, stlc-inbox.service starts
# the dispatcher of the PRODUCTION root (~/stlc_runs/stlc_trace.json, "submit_inbox"), which admits
# and queues it. Run by inbox/asrlab_baglanti_kur.sh right after the stlc account is opened.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
D="$HOME/.config/systemd/user"
if [[ "${1:-}" == --remove ]]; then
    systemctl --user disable --now stlc-inbox.path 2>/dev/null || true
    rm -f "$D/stlc-inbox.path" "$D/stlc-inbox.service"; systemctl --user daemon-reload; echo removed; exit 0
fi
mkdir -p "$D"
cp "$HERE/stlc-inbox.path" "$HERE/stlc-inbox.service" "$D/"
systemctl --user daemon-reload
systemctl --user enable --now stlc-inbox.path
systemctl --user is-active stlc-inbox.path
