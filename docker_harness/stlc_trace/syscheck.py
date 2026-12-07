"""System pre-check before a joint test (`python3 -m stlc_trace preflight`, no arguments; 2026-11-25).

One table, one row per item; every item that is not ready is FAIL (red) with its reason:
  1 twin pool and health        2 golden runs valid today      3 approved contract sha256
  4 twin_config records verify  5 id registry                  6 production root ready
  7 delivery configuration      8 stlc account                 9 registered SUT versions
 10 current QCR set
Exit 0 only when no row is FAIL. WARN = usable but worth a look. Reads only: it never starts
twins, never builds, never sends anything.
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import tarfile

from . import archive

OK, WARN, FAIL = "OK", "WARN", "FAIL"
EXPECTED_SUT = ("1.0.0", "1.1.0")          # the versions ASRLab gets (1.2.0 is never delivered, 2026-11-25)
SUT_DIST = os.path.join(os.path.expanduser("~"), "stlc_runs", "sut_dist")
NOT_DELIVERED = ("1.2.0",)


def _sh(cmd, timeout=10):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout).stdout.decode()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def running_twins():
    from . import dispatcher
    return dispatcher.running_twins()


def check_pool(cfg):
    from . import dispatcher, golden, runenv
    twins = running_twins()
    if not twins:
        return FAIL, "twin pool is off (no active twin@N unit): start it with twins/twins.sh start 16 1 --sut IFARLAB-QC:1.2.0"
    unhealthy = [n for n in twins if not dispatcher.healthy(n, 60)]
    quarantined = [n for n in twins if golden.quarantined(cfg, n)]
    suts = {}
    for n in twins:
        st = runenv.twin_state(n) or {}
        suts.setdefault(st.get("sut_version") or "unknown", []).append(n)
    detail = "%d twin(s) running (%s); SUT: %s" % (len(twins), _ranges(twins),
                                                   "; ".join("%s on %s" % (v, _ranges(t)) for v, t in sorted(suts.items())))
    if quarantined:
        return FAIL, detail + "; QUARANTINED: %s (no job until a golden run passes)" % _ranges(quarantined)
    if unhealthy:
        return WARN, detail + "; not ready yet (< 60 s up or inactive): %s" % _ranges(unhealthy)
    return OK, detail


def check_golden(cfg):
    from . import golden, runenv, twin_config as tcfg, sut as sut_mod
    ref = golden.reference(cfg)
    if ref is None:
        return FAIL, "no golden reference (golden reference --from RUN ...)"
    twins = running_twins()
    if not twins:
        return FAIL, "no twin running: golden runs cannot be checked"
    today = archive.now_iso()[:10]
    bad = []
    for n in twins:
        st = golden.twin_status(cfg, n) or {}
        if st.get("state") != "ok" or st.get("date") != today:
            bad.append("twin %d: %s" % (n, "no golden run today" if st.get("date") != today else st.get("state")))
            continue
        ev = golden._read(os.path.join(golden.health_root(cfg), "golden", st["golden_run_id"] + ".json")) or {}
        tw = runenv.twin_state(n) or {}
        want = None
        if tw.get("sut_version"):
            reg = sut_mod.get(cfg, tw.get("sut_id") or cfg["sut"]["sut_id"], tw["sut_version"])
            doc = tcfg.current_for(cfg, {"sut_id": tw.get("sut_id") or cfg["sut"]["sut_id"], "version": tw["sut_version"],
                                         "source_sha256": (reg or {}).get("source_sha256")})
            want = (doc or {}).get("twin_config_sha256")
        if want and ev.get("twin_config_sha256") != want:
            bad.append("twin %d: golden run %s used twin_config %s, the twin runs %s" % (
                n, st["golden_run_id"], (ev.get("twin_config_sha256") or "?")[:12], want[:12]))
    if bad:
        return FAIL, "; ".join(bad) + " (run: golden run --twins ... --sut 1.2.0)"
    return OK, "%s: every running twin (%d) has a passing golden run today with its current twin_config" % (
        ref["reference_id"], len(twins))


def check_contract(cfg):
    p = cfg["contract_path"]
    try:
        with open(p, "rb") as f:
            raw = f.read()
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as e:
        return FAIL, "%s unreadable: %s" % (p, e)
    sha = hashlib.sha256(raw).hexdigest()
    appr = (doc.get("meta") or {}).get("approval") or {}
    if not appr.get("approved"):
        return FAIL, "%s… not approved (meta.approval.approved false)" % sha[:16]
    dist = os.path.join(os.path.expanduser("~"), "stlc_runs", "contracts_dist")
    pkgs = sorted((x for x in os.listdir(dist) if x.endswith(".tar")), key=_pkg_key) if os.path.isdir(dist) else []
    if not pkgs:
        return FAIL, "sha256 %s; no contract package in %s" % (sha, dist)
    latest = pkgs[-1]
    try:
        with tarfile.open(os.path.join(dist, latest)) as t:
            meta = json.load(t.extractfile("package.json"))
    except (OSError, KeyError, ValueError) as e:
        return FAIL, "%s unreadable: %s" % (latest, e)
    in_pkg = (meta.get("robot_contract") or {}).get("sha256")
    if in_pkg != sha:
        return FAIL, "sha256 %s… but %s carries %s" % (sha[:16], latest, (in_pkg or "no robot contract")[:16])
    return OK, "sha256 %s, approved %s by %s; same as in %s" % (sha, appr.get("approved_at"), appr.get("approved_by"),
                                                               latest)


def check_twin_config(cfg):
    from . import sut as sut_mod, sut_install, twin_config as tcfg
    rows, bad = [], []
    for doc in sut_mod.list_versions(cfg):
        if (doc.get("kind") or "release") != "release":
            continue
        ref = {"sut_id": doc["sut_id"], "version": doc["version"], "source_sha256": doc["source_sha256"]}
        tc = tcfg.current_for(cfg, ref)
        meta = sut_install.installed(cfg, doc["sut_id"], doc["version"])
        if tc is None:
            bad.append("%s: no twin_config" % doc["version"])
            continue
        probs = tcfg.verify(cfg, tc, (meta or {}).get("install"))
        if probs:
            bad.append("%s: %s %s" % (doc["version"], tc["twin_config_version"], "; ".join(probs)[:120]))
        else:
            rows.append("%s→%s (%s…)" % (doc["version"], tc["twin_config_version"], tc["twin_config_sha256"][:12]))
    if bad:
        return FAIL, "; ".join(bad)
    if not rows:
        return FAIL, "no registered release has a twin_config (%s)" % tcfg.root(cfg)
    return OK, "verified: " + ", ".join(rows)


def check_ids(cfg):
    from . import ids
    p = ids.registry_path()
    if not os.path.exists(p):
        return FAIL, "registry %s missing (python3 -m stlc_trace ids seed)" % p
    try:
        db = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
        integ = db.execute("PRAGMA integrity_check").fetchone()[0]
        seeded = db.execute("SELECT v FROM meta WHERE k = 'seeded'").fetchone()
        known = {r[0] for r in db.execute("SELECT id FROM ids")}
        n = len(known)
    except sqlite3.Error as e:
        return FAIL, "registry %s: %s" % (p, e)
    if integ != "ok" or not seeded:
        return FAIL, "registry %s: integrity %s, seeded %s" % (p, integ, bool(seeded))
    missing = []
    for _label, folder in ids.known_roots():
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            if ids.parse(name) and name.split("__")[0] not in known:
                missing.append(name.split("__")[0])
    if missing:
        return FAIL, "%d id(s) in archive folders are not in the registry (e.g. %s): run ids seed" % (
            len(missing), ", ".join(sorted(missing)[:3]))
    return OK, "%s: %d ids, integrity ok, every id of the %d known folders recorded" % (p, n, len(ids.known_roots()))


def check_production(cfg):
    from . import delivery
    if not delivery.is_production(cfg):
        return FAIL, "this config is not the production root (%s != %s)" % (cfg["runs_root"],
                                                                           delivery.production_runs_root())
    bad = []
    for k in ("runs_root", "submissions_root", "rejected_root", "outbox"):
        if not os.path.isdir(cfg[k]) or not os.access(cfg[k], os.W_OK):
            bad.append("%s %s not a writable folder" % (k, cfg[k]))
    st = os.statvfs(cfg["runs_root"]) if os.path.isdir(cfg["runs_root"]) else None
    free_gb = st.f_bavail * st.f_frsize / 1e9 if st else 0
    if free_gb < 20:
        bad.append("only %.0f GB free" % free_gb)
    if bad:
        return FAIL, "; ".join(bad)
    n = len([x for x in os.listdir(cfg["runs_root"]) if archive.RUN_ID_RE.match(x)])
    return OK, "%s (%d run(s) so far), %.0f GB free, config %s" % (cfg["runs_root"], n, free_gb,
                                                                 cfg.get("_config_path") or "defaults")


def check_delivery(cfg):
    from . import delivery
    d = cfg["delivery"]
    key = os.path.expanduser(d.get("identity_file") or "")
    bad = []
    if not key or not os.path.exists(key):
        bad.append("delivery key %s missing" % (key or "(identity_file not set)"))
    elif oct(os.stat(key).st_mode & 0o777) != "0o600":
        bad.append("delivery key %s is not mode 600" % key)
    if not delivery.configured(cfg):
        bad.append("ASRLab inbox address not given yet (host %s, remote_dir %s): packages wait in %s" % (
            d.get("host"), d.get("remote_dir"), cfg["outbox"]))
    else:
        kh = _sh(["ssh-keygen", "-F", d["host"]])
        if not kh.strip():
            bad.append("no known_hosts entry for %s (verify ASRLab's host key fingerprint first)" % d["host"])
    if bad:
        return FAIL, "; ".join(bad)
    return OK, "scp -s to %s@%s:%s with %s" % (d.get("user"), d["host"], d["remote_dir"], key)


def check_account(cfg):
    have = bool(_sh(["getent", "passwd", "stlc"]).strip())
    envp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "inbox", "stlc_account.env")
    vals = {}
    if os.path.exists(envp):
        for line in open(envp, encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                vals[k] = os.path.expandvars(v)
    keyf = vals.get("ASRLAB_PUBKEY_FILE", "")
    if have:
        probs = []
        if not cfg.get("submit_inbox"):
            probs.append("submit_inbox not set in the production config")
        if _sh(["systemctl", "--user", "is-active", "stlc-inbox.path"]).strip() != "active":
            probs.append("inbox watcher stlc-inbox.path not active (twins/install_inbox_watch.sh)")
        inc = os.path.join(cfg.get("submit_inbox") or "/var/lib/stlc/inbox", "incoming")
        if not os.access(inc, os.R_OK | os.W_OK | os.X_OK):
            probs.append("%s not readable/writable by this user (ACL)" % inc)
        if probs:
            return FAIL, "account stlc exists, but: " + "; ".join(probs)
        return OK, "account stlc exists (ASRLab %s); inbox %s watched by stlc-inbox.path" % (
            vals.get("ASRLAB_IP", "?"), inc)
    if keyf and os.path.exists(keyf):
        return FAIL, "ASRLab key is here (%s) but the account is not open: inbox/open_stlc_account.sh --apply" % keyf
    return FAIL, "account stlc not open: waiting for ASRLab's public key at %s (IP %s ready in inbox/stlc_account.env)" % (
        keyf or "?", vals.get("ASRLAB_IP", "?"))


def check_sut(cfg):
    from . import sut as sut_mod, sut_install
    rel = {d["version"]: d for d in sut_mod.list_versions(cfg) if (d.get("kind") or "release") == "release"}
    bad = []
    for v in EXPECTED_SUT:
        if v not in rel:
            bad.append("%s not registered" % v)
            continue
        probs = sut_install.verify(cfg, rel[v]["sut_id"], v)
        if probs:
            bad.append("; ".join(probs))
    tes = os.path.join(SUT_DIST, "TESLIM.json")
    try:
        with open(tes, encoding="utf-8") as f:
            deliver = [x["package"] for x in json.load(f)["deliver"]]
    except (OSError, ValueError, KeyError) as e:
        deliver = None
        bad.append("%s unreadable: %s" % (tes, e))
    if deliver is not None:
        leak = [p for p in deliver for v in NOT_DELIVERED if "-%s.sut.tar" % v in p]
        if leak:
            bad.append("TESLIM.json lists a version that is never delivered: %s" % ", ".join(leak))
        for v in EXPECTED_SUT:
            if "%s-%s.sut.tar" % (cfg["sut"]["sut_id"], v) not in deliver:
                bad.append("sut_dist package of %s missing from TESLIM.json" % v)
    if bad:
        return FAIL, "; ".join(bad)
    return OK, "to ASRLab: %s; not delivered: %s; " % (", ".join(deliver or []), ", ".join(NOT_DELIVERED)) + \
        ", ".join("%s (%s…%s)" % (v, rel[v]["source_sha256"][:12],
                                         ", fixes " + ",".join(rel[v]["fixes"]) if rel[v].get("fixes") else "")
                         for v in sorted(rel)) + "; installed and unchanged"


def check_qcr(cfg):
    from . import verdict_engine as ve
    from .admission import schema_errors
    try:
        with open(cfg["requirements_path"], encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        return FAIL, "%s: %s" % (cfg["requirements_path"], e)
    errs = schema_errors(cfg, "requirements", doc) + ve.requirements_set_problems(doc) + ve.acceptance_problems(doc)
    if errs:
        return FAIL, "%s: %s" % (doc.get("requirements_set_version"), "; ".join(errs)[:200])
    reqs = doc["requirements"]
    return OK, "%s: %s" % (doc["requirements_set_version"], ", ".join("%s %s %s" % (r["id"], r["type"], r["priority"])
                                                                     for r in reqs))


CHECKS = [("1", "twin pool and health", check_pool), ("2", "golden runs", check_golden),
          ("3", "approved contract", check_contract), ("4", "twin_config records", check_twin_config),
          ("5", "id registry", check_ids), ("6", "production root", check_production),
          ("7", "delivery configuration", check_delivery), ("8", "stlc account", check_account),
          ("9", "registered SUT versions", check_sut), ("10", "current QCR set", check_qcr)]


def run(cfg):
    rows = []
    for no, name, fn in CHECKS:
        try:
            st, detail = fn(cfg)
        except Exception as e:  # noqa: BLE001  a broken check is a FAIL, never a crash
            st, detail = FAIL, "check failed: %s" % e
        rows.append({"no": no, "item": name, "status": st, "detail": detail})
    return rows


def table(rows, color=True):
    c = {OK: "\033[32m", WARN: "\033[33m", FAIL: "\033[1;31m"} if color else {}
    end = "\033[0m" if color else ""
    out = ["%-3s %-25s %-5s %s" % ("#", "item", "state", "detail"), "-" * 110]
    for r in rows:
        out.append("%-3s %-25s %s%-5s%s %s" % (r["no"], r["item"], c.get(r["status"], ""), r["status"], end, r["detail"]))
    n_fail = sum(r["status"] == FAIL for r in rows)
    out.append("-" * 110)
    out.append("%sREADY for the joint test%s" % (c.get(OK, ""), end) if not n_fail else
               "%sNOT READY: %d item(s) FAIL%s" % (c.get(FAIL, ""), n_fail, end))
    return "\n".join(out)


def _ranges(ns):
    ns = sorted(ns)
    out, i = [], 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        out.append(str(ns[i]) if i == j else "%d-%d" % (ns[i], ns[j]))
        i = j + 1
    return ",".join(out)


def _pkg_key(name):
    v = name.rsplit("-", 1)[-1][:-4]
    try:
        return tuple(int(x) for x in v.split("."))
    except ValueError:
        return (0,)
