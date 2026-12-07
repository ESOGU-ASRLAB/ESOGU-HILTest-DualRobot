#!/bin/bash
# install_golden_timer.sh -- install and enable the user timer stlc-golden.timer (daily 08:30).
# --remove disables and removes it. The timer only runs golden_daily.sh, which never starts twins.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
D="$HOME/.config/systemd/user"
if [[ "${1:-}" == --remove ]]; then
    systemctl --user disable --now stlc-golden.timer 2>/dev/null || true
    rm -f "$D/stlc-golden.timer" "$D/stlc-golden.service"; systemctl --user daemon-reload; echo removed; exit 0
fi
mkdir -p "$D"
cp "$HERE/stlc-golden.service" "$HERE/stlc-golden.timer" "$D/"
systemctl --user daemon-reload
systemctl --user enable --now stlc-golden.timer
systemctl --user list-timers stlc-golden.timer --no-pager
