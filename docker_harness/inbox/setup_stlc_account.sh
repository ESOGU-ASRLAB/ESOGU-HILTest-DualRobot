#!/bin/bash
# setup_stlc_account.sh -- create the restricted submission account `stlc` (INT-04).
#
#   setup_stlc_account.sh ASRLAB_IP PUBKEY_FILE            # prints what it would do
#   setup_stlc_account.sh ASRLAB_IP PUBKEY_FILE --apply    # does it (sudo)
#
# The account can only run stlc_submit (authorized_keys command= + restrict + from=, and
# a ForceCommand in sshd): it writes a submission into /var/lib/stlc/inbox/incoming and
# nothing else. No shell, no scp/sftp, no forwarding, no TTY, key only. The IFARLAB user
# reads the inbox through the stlcin group. Undo: --remove.
set -euo pipefail
IP="${1:?ASRLab IP}"
KEY="${2:?public key file of ASRLab}"
MODE="${3:-}"
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
OWNER="${SUDO_USER:-$USER}"
run() { if [[ "$MODE" == --apply ]]; then echo "+ $*"; sudo "$@"; else echo "would run: $*"; fi; }

[[ "$IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "bad IP $IP" >&2; exit 2; }
grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) ' "$KEY" || { echo "$KEY is not a public key" >&2; exit 2; }

if [[ "$MODE" == --remove ]]; then
    MODE=--apply
    run rm -f /etc/ssh/sshd_config.d/stlc.conf
    run systemctl reload ssh
    run userdel -r stlc
    run groupdel stlcin
    exit 0
fi

run groupadd -f stlcin
run useradd --system --create-home --home-dir /var/lib/stlc --shell /bin/sh --gid stlcin stlc
run usermod -aG stlcin "$OWNER"
run install -d -o stlc -g stlcin -m 2770 /var/lib/stlc/inbox /var/lib/stlc/inbox/incoming
# the IFARLAB user reads and moves the submissions NOW, without logging in again for the new group
# (its running systemd --user manager, which watches the inbox, keeps its old groups): ACLs
run setfacl -m "u:$OWNER:x" /var/lib/stlc
run setfacl -m "u:$OWNER:rwx" -m "d:u:$OWNER:rwx" /var/lib/stlc/inbox /var/lib/stlc/inbox/incoming
run install -d -o root -g root -m 755 /usr/local/lib/stlc
run install -o root -g root -m 755 "$HERE/stlc_submit" /usr/local/lib/stlc/stlc_submit
# the schema stlc_submit checks mutant requests against (missing = every mutant request refused)
run install -o root -g root -m 644 "$HERE/../contracts/schemas/mutant_request.schema.json" /usr/local/lib/stlc/mutant_request.schema.json
run install -d -o stlc -g stlcin -m 700 /var/lib/stlc/.ssh
line="command=\"/usr/local/lib/stlc/stlc_submit\",restrict,from=\"$IP\" $(cut -d' ' -f1,2 "$KEY") asrlab-submit"
if [[ "$MODE" == --apply ]]; then
    echo "$line" | sudo tee /var/lib/stlc/.ssh/authorized_keys >/dev/null
    sudo chown stlc:stlcin /var/lib/stlc/.ssh/authorized_keys
    sudo chmod 600 /var/lib/stlc/.ssh/authorized_keys
else
    echo "would write /var/lib/stlc/.ssh/authorized_keys: $line"
fi
conf="Match User stlc
    ForceCommand /usr/local/lib/stlc/stlc_submit
    PasswordAuthentication no
    AllowTcpForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTTY no
    PermitTunnel no"
if [[ "$MODE" == --apply ]]; then
    echo "$conf" | sudo tee /etc/ssh/sshd_config.d/stlc.conf >/dev/null
    sudo sshd -t
    sudo systemctl reload ssh
else
    echo "would write /etc/ssh/sshd_config.d/stlc.conf:"; echo "$conf" | sed 's/^/    /'
fi
echo "inbox for the dispatcher: /var/lib/stlc/inbox/incoming (set \"submit_inbox\" in ~/stlc_runs/stlc_trace.json)"
