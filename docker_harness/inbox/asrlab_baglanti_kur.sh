#!/bin/bash
# asrlab_baglanti_kur.sh -- set up the SSH link with ASRLab in one go (2026-11-25).
#
#   inbox/asrlab_baglanti_kur.sh --asrlab-key FILE.pub --inbox-host HOST --inbox-port PORT \
#       --inbox-user USER --inbox-dir /ABS/DIR --host-fingerprint SHA256:... [--dry-run]
#
# Inputs (from ASRLab):
#   --asrlab-key        ASRLab's public key for SUBMITTING to IFARLAB (ssh-ed25519 / ecdsa / rsa .pub)
#   --inbox-host/-port  ASRLab's SSH server that holds the result inbox
#   --inbox-user        the restricted (internal-sftp) account there that accepts IFARLAB's key
#   --inbox-dir         absolute path of the result inbox in that account
#   --host-fingerprint  SHA256 fingerprint of ASRLab's SSH host key (as ssh-keygen -lf prints it)
#
# Steps:
#   1  stlc account: copy the key to ~/stlc_keys/asrlab_submit.pub, inbox/open_stlc_account.sh --apply
#      (ASRLab IP 192.168.3.90, inbox/stlc_account.env), then twins/install_inbox_watch.sh   [sudo]
#   2  ~/stlc_runs/stlc_trace.json: delivery.host/port/user/remote_dir filled (a dated backup copy first)
#   3  ASRLab host key pinned in ~/.ssh/known_hosts ONLY if its fingerprint equals --host-fingerprint;
#      otherwise stop. StrictHostKeyChecking=no is never used.
#   4  with IFARLAB's delivery key: one file written INTO the inbox must succeed; writing outside
#      it (parent directory, /) must fail
#   5  python3 -m stlc_trace preflight
# --dry-run: validate the inputs and print every command; change nothing, contact nobody.
# Exit: 0 done, 2 bad input, 4 fingerprint mismatch, 5 write test failed, other = step failed.
main() {
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
H="$(dirname "$HERE")"
CFG="$HOME/stlc_runs/stlc_trace.json"
DKEY="$HOME/.ssh/stlc_delivery_ed25519"
KEYDST="${STLC_KEYDST:-$HOME/stlc_keys/asrlab_submit.pub}"   # STLC_KEYDST: tests only
DRY=0; ONLY_KEY=0; AKEY=""; IHOST=""; IPORT=""; IUSER=""; IDIR=""; FP=""
while (( $# )); do
    case "$1" in
        --asrlab-key) AKEY="$2"; shift 2;; --inbox-host) IHOST="$2"; shift 2;;
        --inbox-port) IPORT="$2"; shift 2;; --inbox-user) IUSER="$2"; shift 2;;
        --inbox-dir) IDIR="$2"; shift 2;; --host-fingerprint) FP="$2"; shift 2;;
        --dry-run) DRY=1; shift;;
        --only-copy-key) ONLY_KEY=1; shift;;   # tests: run only the key copy of step 1
        -h|--help) sed -n '2,27p' "$0"; return 0;;
        *) echo "unknown argument: $1" >&2; return 2;;
    esac
done
bad() { echo "INPUT ERROR: $*" >&2; exit 2; }
[[ -f "$AKEY" ]] || bad "--asrlab-key file missing: '$AKEY'"
AFP="$(ssh-keygen -lf "$AKEY" 2>/dev/null)" || bad "$AKEY is not an SSH public key"
grep -qE '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) ' "$AKEY" || bad "$AKEY: unsupported key type"
[[ "$IHOST" =~ ^[A-Za-z0-9._-]+$ ]] || bad "--inbox-host '$IHOST'"
[[ "$IPORT" =~ ^[0-9]+$ ]] && (( IPORT >= 1 && IPORT <= 65535 )) || bad "--inbox-port '$IPORT'"
[[ "$IUSER" =~ ^[a-z_][a-z0-9_.-]*$ ]] || bad "--inbox-user '$IUSER'"
[[ "$IDIR" == /* && "$IDIR" != *..* ]] || bad "--inbox-dir must be an absolute path without '..': '$IDIR'"
[[ "$FP" =~ ^SHA256:[A-Za-z0-9+/]{43}$ ]] || bad "--host-fingerprint must look like SHA256:<43 base64 chars>: '$FP'"
[[ $ONLY_KEY == 1 || -f "$DKEY" ]] || bad "IFARLAB delivery key $DKEY missing"
. "$HERE/stlc_account.env"
KH="$IHOST"; [[ "$IPORT" != 22 ]] && KH="[$IHOST]:$IPORT"
SSHOPT=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes -o ConnectTimeout=15 -i "$DKEY")

echo "== ASRLab link setup ($([[ $DRY == 1 ]] && echo DRY RUN: nothing is changed, nobody is contacted || echo APPLY))"
echo "   ASRLab submit key : $AKEY  ($AFP)"
echo "   ASRLab IP (stlc)  : $ASRLAB_IP"
echo "   result inbox      : $IUSER@$IHOST:$IPORT  $IDIR"
echo "   expected host key : $FP"
echo "== steps that need sudo (step 1 only): groupadd stlcin; useradd stlc; usermod -aG stlcin $USER;"
echo "   install -d /var/lib/stlc/inbox{,/incoming}; setfacl (inbox ACLs for $USER); install stlc_submit to"
echo "   /usr/local/lib/stlc; write /var/lib/stlc/.ssh/authorized_keys; write /etc/ssh/sshd_config.d/stlc.conf;"
echo "   sshd -t; systemctl reload ssh. Steps 2-5 run as $USER without sudo."
step() { echo; echo "-- step $1: $2"; }
copy_key() {
    # --asrlab-key may already BE the target file (e.g. the key was put straight into
    # ~/stlc_keys/asrlab_submit.pub): install would stop with "same file", so the copy is skipped
    if [[ -e "$KEYDST" && "$AKEY" -ef "$KEYDST" ]]; then
        echo "   key is already $KEYDST (same file): copy skipped"
        return 0
    fi
    if [[ -e "$KEYDST" ]] && ! cmp -s "$AKEY" "$KEYDST"; then
        echo "   STOP: $KEYDST exists with another key; remove it by hand if it is really to be replaced" >&2; exit 3
    fi
    if [[ -e "$KEYDST" ]]; then
        echo "   $KEYDST already holds the same key: copy skipped"
        return 0
    fi
    run mkdir -p "$(dirname "$KEYDST")"
    if [[ $DRY == 1 ]]; then
        echo "   would run: install -m 644 $AKEY $KEYDST (through a temporary file in $(dirname "$KEYDST"))"
    else
        local tmp; tmp="$(mktemp "$(dirname "$KEYDST")/.asrlab_key.XXXXXX")"
        cat "$AKEY" > "$tmp" && chmod 644 "$tmp" && mv -n "$tmp" "$KEYDST" && echo "   + copied $AKEY -> $KEYDST"
        rm -f "$tmp"
    fi
}
run() { if [[ $DRY == 1 ]]; then echo "   would run: $*"; else echo "   + $*"; "$@"; fi; }

step 1 "open the stlc account for ASRLab ($ASRLAB_IP) [sudo]"
copy_key
[[ $ONLY_KEY == 1 ]] && return 0
if [[ $DRY == 1 ]]; then
    echo "   would run: $HERE/open_stlc_account.sh --apply   (setup_stlc_account.sh $ASRLAB_IP $KEYDST --apply)"
    echo "   it would (sudo): create group stlcin and system user stlc (home /var/lib/stlc, key only), add $USER"
    echo "   to stlcin, create /var/lib/stlc/inbox/incoming (2770 stlc:stlcin) + ACLs for $USER, install"
    echo "   /usr/local/lib/stlc/stlc_submit, write /var/lib/stlc/.ssh/authorized_keys:"
    echo "     command=\"/usr/local/lib/stlc/stlc_submit\",restrict,from=\"$ASRLAB_IP\" $(cut -d' ' -f1,2 "$AKEY" | cut -c1-40)… asrlab-submit"
    echo "   and /etc/ssh/sshd_config.d/stlc.conf (Match User stlc: ForceCommand stlc_submit, no password,"
    echo "   no forwarding, no TTY), then sshd -t and systemctl reload ssh"
else
    "$HERE/open_stlc_account.sh" --apply
fi
run "$H/twins/install_inbox_watch.sh"

step 2 "delivery fields in $CFG"
UPD=(python3 - "$CFG" "$IHOST" "$IPORT" "$IUSER" "$IDIR")
if [[ $DRY == 1 ]]; then
    echo "   would copy $CFG to $CFG.bak-<time> and set delivery.host=$IHOST port=$IPORT user=$IUSER remote_dir=$IDIR"
    echo "   (identity_file stays ~/.ssh/stlc_delivery_ed25519; sftp_mode stays true)"
else
    cp -p "$CFG" "$CFG.bak-$(date +%Y%m%d_%H%M%S)"
    "${UPD[@]}" <<'PY'
import json, sys
p, host, port, user, d = sys.argv[1:6]
c = json.load(open(p))
c["delivery"].update(host=host, port=int(port), user=user, remote_dir=d)
json.dump(c, open(p, "w"), indent=1, ensure_ascii=False)
print("   delivery:", {k: c["delivery"][k] for k in ("host", "port", "user", "remote_dir", "identity_file")})
PY
fi

step 3 "pin ASRLab's host key (only if its fingerprint is $FP)"
if [[ $DRY == 1 ]]; then
    echo "   would run: ssh-keyscan -T 10 -p $IPORT -t ed25519,ecdsa,rsa $IHOST  (into a temporary file)"
    echo "   would compare every scanned key's SHA256 fingerprint with $FP; no match -> STOP (exit 4)"
    echo "   would append ONLY the matching key to ~/.ssh/known_hosts as '$KH <type> <key>' (unless already there)"
else
    T="$(mktemp)"; trap 'rm -f "$T"' RETURN
    ssh-keyscan -T 10 -p "$IPORT" -t ed25519,ecdsa,rsa "$IHOST" 2>/dev/null > "$T" || true
    [[ -s "$T" ]] || { echo "   STOP: no host key received from $IHOST:$IPORT" >&2; exit 4; }
    LINE=""
    while IFS= read -r l; do
        [[ -z "$l" || "$l" == \#* ]] && continue
        f="$(ssh-keygen -lf - <<<"$l" | awk '{print $2}')"
        echo "   scanned: $(awk '{print $2}' <<<"$l") $f"
        [[ "$f" == "$FP" ]] && LINE="$l"
    done < "$T"
    [[ -n "$LINE" ]] || { echo "   STOP: no scanned host key has fingerprint $FP -- not pinned" >&2; exit 4; }
    if ssh-keygen -F "$KH" >/dev/null 2>&1 && ssh-keygen -F "$KH" | grep -qF "$(awk '{print $3}' <<<"$LINE")"; then
        echo "   already in ~/.ssh/known_hosts"
    else
        echo "$LINE" >> "$HOME/.ssh/known_hosts"; echo "   pinned in ~/.ssh/known_hosts: $(awk '{print $1, $2}' <<<"$LINE")"
    fi
fi

step 4 "write test with IFARLAB's delivery key"
NAME="IFARLAB_baglanti_testi_$(date +%Y%m%d_%H%M%S).txt"
if [[ $DRY == 1 ]]; then
    echo "   would write a small file $NAME and run (sftp, BatchMode, StrictHostKeyChecking=yes):"
    echo "     put $NAME $IDIR/$NAME            -> must SUCCEED"
    echo "     put $NAME $IDIR/../$NAME         -> must FAIL (outside the inbox)"
    echo "     put $NAME /$NAME                 -> must FAIL (outside the inbox)"
    echo "     rm  $IDIR/$NAME                  -> clean up (a refusal is only noted)"
else
    L="$(mktemp -d)"; echo "IFARLAB -> ASRLab connection test $(date -Is); safe to delete" > "$L/$NAME"
    sf() { printf '%s\n' "$1" | sftp -b - -P "$IPORT" "${SSHOPT[@]}" "$IUSER@$IHOST" >/dev/null 2>&1; }
    if sf "put $L/$NAME $IDIR/$NAME"; then echo "   inside the inbox: written (OK)"
    else echo "   STOP: could not write into $IDIR" >&2; rm -rf "$L"; exit 5; fi
    for out in "$IDIR/../$NAME" "/$NAME"; do
        if sf "put $L/$NAME $out"; then echo "   STOP: writing OUTSIDE the inbox succeeded ($out): the account is not restricted" >&2
            rm -rf "$L"; exit 5
        else echo "   outside the inbox ($out): refused (OK)"; fi
    done
    sf "rm $IDIR/$NAME" && echo "   test file removed" || echo "   test file left in the inbox (rm refused): $NAME"
    rm -rf "$L"
fi

step 5 "trace preflight"
if [[ $DRY == 1 ]]; then
    echo "   would run: (cd $H && python3 -m stlc_trace preflight)"
    echo "   expected afterwards: rows 7 (delivery) and 8 (stlc account) OK"
else
    (cd "$H" && env -u STLC_TRACE_CONFIG python3 -m stlc_trace preflight) || true
fi
echo; echo "== done$([[ $DRY == 1 ]] && echo ' (dry run: nothing was changed)')"
}
main "$@"
exit $?
