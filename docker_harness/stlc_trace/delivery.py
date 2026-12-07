"""Result package of a run (or of a rejected submission) and its delivery to the ASRLab
inbox (task doc Gorev 9, decision 13, INT-04, INT-05, EXE-06).

Package <submission_id>__<run_id>.result.tar (one run = one test case):
    result.json   kind "result": submission, run, test case verdict, requirement
                  decisions, SUT version, twin_config_sha256, verification_level,
                  generation, sha256 of every other file in the package (files[]),
                  evidence references (robot.mcap stays at IFARLAB: path + sha256)
    verdict.json, metrics.json, junit.xml, coverage.xml (when collected)
Package <submission_id>__REJECTED.result.tar: result.json only (kind "rejected").
Both are deterministic tars (fixed mtime/owner/mode), kept in their folder and in the
local outbox, and travel the same way.

Delivery: scp (SFTP mode, -s: works with an internal-sftp restricted account on the
ASRLab side) to delivery.host:remote_dir. Until the ASRLab inbox is configured
(host None) packages wait in the outbox and delivery.json stays "pending" -- no
address is invented. Failed attempts are retried max_attempts times with back-off by a
detached worker. Re-delivery sends the same file under the same name and never re-runs
the test. Status (delivery.json, the only mutable file; history in delivery.jsonl):
pending | sent | acknowledged | failed.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time

from . import archive

PACKAGE_FILES = ("verdict.json", "metrics.json", "junit.xml", "coverage.xml")
EVIDENCE_FILES = ("robot.mcap", "robot.db3", "collisions.jsonl", "gz_stats.jsonl", "harness.log", "metrics.json",
                  "junit.xml", "coverage.xml", "verdict.json", "code.py", "manifest.json", "env.json", "run_meta.json",
                  "timing.json")


def package_name(submission_id, run_id):
    return "%s__%s.result.tar" % (submission_id, run_id)


def _tar_add(tar, name, data):
    ti = tarfile.TarInfo(name)
    ti.size = len(data)
    ti.mtime = 0
    ti.mode = 0o444
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = "stlc"
    tar.addfile(ti, io.BytesIO(data))


def _tar_bytes(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in members:
            _tar_add(tar, name, data)
    return buf.getvalue()


def build_result(rf, sums):
    """result.json (kind result) of a finished run. sums: sha256 of the run's files."""
    man = rf.read_json("manifest.json")
    v = rf.read_json("verdict.json")
    env = rf.read_json("env.json")
    in_pkg = [n for n in PACKAGE_FILES if rf.exists(n)]
    ev = []
    for name in EVIDENCE_FILES:
        if name in sums:
            ev.append({"path": "runs/%s/%s" % (rf.run_id, name), "sha256": sums[name],
                       "size_bytes": os.path.getsize(rf.p(name)), "in_package": name in in_pkg})
    tc_keys = ("test_case_id", "test_case_version", "function", "scenario_id", "expected_outcome",
               "linked_requirements", "validity", "validity_reasons", "code_quality", "assertion",
               "robot_evaluation", "verdict", "contradiction", "fail_cause", "reset_status", "reason", "checks",
               "inputs", "engine_version", "seeds")
    return {
        "schema_version": "1.0", "kind": "result",
        "package": package_name(man["submission_id"], rf.run_id),
        "submission_id": man["submission_id"], "run_id": rf.run_id, "admission": "ACCEPTED",
        "rule_set_version": v["rule_set_version"],
        "test_case": {k: v.get(k) for k in tc_keys},
        "requirements": v["requirements"],
        "sut": v.get("sut"), "twin_config_sha256": v.get("twin_config_sha256"),
        "verification_level": v.get("verification_level", "twin"),
        "run": {"exit_code": env.get("exit_code"), "started_at": env.get("started_at"),
                "finished_at": env.get("finished_at"), "twin": env.get("twin"),
                "harness_image": env.get("harness_image"), "twin_config": env.get("twin_config"),
                "sim_clock_source": env.get("sim_clock_source"), "evidence_complete": bool(env.get("evidence_complete")),
                "original_filename": man.get("original_filename")},
        "generation": man["generation"],
        "files": [{"name": n, "sha256": sums.get(n) or archive.sha256_file(rf.p(n))} for n in in_pkg],
        "evidence": ev,
    }


def build_package(cfg, rf, sums):
    """Writes result.json and the tar into the run folder and copies the tar to the outbox."""
    result = build_result(rf, sums)
    rf.write_json("result.json", result)
    with open(rf.p("result.json"), "rb") as f:
        members = [("result.json", f.read())]
    for n in PACKAGE_FILES:
        if rf.exists(n):
            with open(rf.p(n), "rb") as f:
                members.append((n, f.read()))
    name = result["package"]
    rf.write_bytes(name, _tar_bytes(members))
    _to_outbox(cfg, rf.p(name), name)
    return rf.p(name)


def _to_outbox(cfg, path, name, suffix=None):
    os.makedirs(cfg["outbox"], exist_ok=True)
    out = os.path.join(cfg["outbox"], name)
    if os.path.exists(out):
        if archive.sha256_file(out) == archive.sha256_file(path):
            return out
        out = os.path.join(cfg["outbox"], "%s.%s" % (name, suffix or archive.sha256_file(path)[:12]))
    shutil.copyfile(path, out + ".part")
    os.replace(out + ".part", out)
    return out


def build_rejected_package(cfg, reject_dir, adm_doc):
    """<submission_id>__REJECTED.result.tar with result.json only (kind rejected: reasons and
    the check list). Written into the rejected folder and copied to the outbox; it travels
    the same way as a result package (task doc Gorev 3, "Red donusu")."""
    sid = adm_doc["submission_id"]
    result = {
        "schema_version": "1.0", "kind": "rejected", "package": package_name(sid, "REJECTED"),
        "submission_id": sid, "run_id": None, "admission": "REJECTED",
        "rejection": {"reasons": adm_doc["reasons"] or ["rejected"], "checks": adm_doc.get("checks", []),
                      "code_sha256": adm_doc.get("code_sha256"), "checked_at": adm_doc["checked_at"]},
        "files": [],
    }
    data = archive.dumps(result).encode("utf-8")
    archive.write_once(os.path.join(reject_dir, "result.json"), data)
    name = result["package"]
    path = os.path.join(reject_dir, name)
    archive.write_once(path, _tar_bytes([("result.json", data)]))
    _to_outbox(cfg, path, name, os.path.basename(reject_dir).split("__")[-1])
    unit = Unit.for_rejected(reject_dir)
    unit.set({"schema_version": "1.0", "run_id": None, "submission_id": sid, "package": name,
              "package_sha256": archive.sha256_file(path), "status": "pending", "attempts": 0,
              "target": None, "error": None, "note": None})
    return path


# --------------------------------------------------------------------------- delivery state

MUTANT_ID_RE = re.compile(r"^M-\d{4}-\d{4}$")


class Unit:
    """Something with a package and a delivery.json: a run folder or a rejected folder."""

    def __init__(self, key, folder, run_folder=None, kind=None):
        self.key, self.folder, self.rf = key, folder, run_folder
        self.kind = kind or ("run" if run_folder is not None else "rejected")

    @classmethod
    def for_mutant(cls, cfg, mutant_id):
        """records/mutants/<mutant_id>/: mutant_result.json in <mutant_id>__MUTANT.result.tar (K4)."""
        from . import mutant
        return cls(mutant_id, mutant.folder(cfg, mutant_id), kind="mutant")

    @classmethod
    def for_run(cls, cfg, run_id):
        rf = archive.RunFolder(cfg["runs_root"], run_id)
        return cls(run_id, rf.path, rf)

    @classmethod
    def for_rejected(cls, folder):
        return cls(os.path.basename(folder), folder)

    @classmethod
    def resolve(cls, cfg, key):
        """run_id, or the name of a rejected/ folder."""
        if archive.RUN_ID_RE.match(key):
            return cls.for_run(cfg, key)
        if MUTANT_ID_RE.match(key):
            return cls.for_mutant(cfg, key)
        d = os.path.join(cfg["rejected_root"], os.path.basename(key))
        if not os.path.isdir(d):
            raise FileNotFoundError(key)
        return cls.for_rejected(d)

    def origin(self):
        """admission.json origin: "inbox" (ASRLab's submission) or "ifarlab_local" (built
        by `trace regress`, local trial only: never sent to ASRLab, which never saw that
        submission_id)."""
        p = os.path.join(self.folder, "admission.json")
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f).get("origin") or "inbox"
        except (OSError, ValueError):
            return "inbox"

    def get(self):
        p = os.path.join(self.folder, "delivery.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def set(self, doc):
        if self.rf is not None:
            self.rf.set_delivery(doc)
            return
        doc = dict(doc, updated_at=archive.now_iso())
        with open(os.path.join(self.folder, "delivery.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(doc, sort_keys=True) + "\n")
        archive.replace_atomic(os.path.join(self.folder, "delivery.json"), archive.dumps(doc).encode("utf-8"))

    def path(self, name):
        return os.path.join(self.folder, name)

    def index_status(self, cfg, status):
        try:
            from . import index
            if self.kind == "run":
                index.update_delivery(cfg, self.key, status)
            elif self.kind == "rejected":
                index.add_rejection(cfg, self.folder)
        except Exception:  # noqa: BLE001  rebuildable
            pass


def init_status(rf, package):
    """First delivery.json of a run: the package exists, nothing sent yet."""
    man = rf.read_json("manifest.json") if rf.exists("manifest.json") else {}
    rf.set_delivery({"schema_version": "1.0", "run_id": rf.run_id, "submission_id": man.get("submission_id"),
                     "package": package, "package_sha256": archive.sha256_file(rf.p(package)),
                     "status": "pending", "attempts": 0, "target": None, "error": None, "note": None})


def scp_command(cfg, path):
    d = cfg["delivery"]
    target = "%s%s:%s" % ((d["user"] + "@") if d.get("user") else "", d["host"], d["remote_dir"].rstrip("/") + "/")
    cmd = ["scp", "-q"]
    if d.get("sftp_mode", True):
        cmd.append("-s")               # SFTP protocol: an internal-sftp-only account accepts it
    cmd += ["-P", str(d.get("port", 22)), "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=%d" % d.get("connect_timeout_s", 15)]
    if d.get("identity_file"):
        cmd += ["-i", os.path.expanduser(d["identity_file"]), "-o", "IdentitiesOnly=yes"]
    return cmd + [path, target]


def scp(cfg, path):
    p = subprocess.run(scp_command(cfg, path), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return p.returncode == 0, p.stdout.decode(errors="replace").strip()[-500:]


def _placeholder(v):
    return v is None or (isinstance(v, str) and (not v.strip() or (v.startswith("<") and v.endswith(">"))))


def configured(cfg):
    """True when the ASRLab inbox is filled in. Placeholders such as "<ASRLAB_INBOX_HOST>"
    count as not configured: packages then wait in the outbox ("pending")."""
    d = cfg["delivery"]
    return not (_placeholder(d.get("host")) or _placeholder(d.get("remote_dir")))


def production_runs_root():
    """The only archive whose packages go to ASRLab (2026-11-25): ~/stlc_runs/runs.
    $STLC_PRODUCTION_RUNS_ROOT moves it (unit tests only)."""
    return os.path.realpath(os.environ.get("STLC_PRODUCTION_RUNS_ROOT") or
                            os.path.join(os.path.expanduser("~"), "stlc_runs", "runs"))


def is_production(cfg):
    return os.path.realpath(cfg["runs_root"]) == production_runs_root()


class NotProduction(Exception):
    pass


def require_production(cfg):
    """Trial and demonstration roots (ip1_acceptance, ip3_acceptance, demo_*, k_20261124,
    hazirlik_*, the golden archive, ...) are never delivered to ASRLab."""
    if not is_production(cfg):
        raise NotProduction("%s is not the production archive %s: trial/demonstration results are never "
                            "delivered to ASRLab" % (cfg["runs_root"], production_runs_root()))


def deliver(cfg, key, once=False, sleep=time.sleep):
    """Delivery loop of one package (runs detached). key = run_id or rejected folder name.
    Returns the final status. Never runs anything but scp."""
    u = Unit.resolve(cfg, key)
    st = u.get() or {}
    pkg = st.get("package")
    if not pkg or not os.path.exists(u.path(pkg)):
        u.set(dict(st, status="failed", error="no result package"))
        u.index_status(cfg, "failed")
        return "failed"
    if st.get("status") in ("sent", "acknowledged"):
        return st["status"]
    if not is_production(cfg):
        u.set(dict(st, status="pending", target=None,
                   note="non-production root %s (trial/demonstration): never delivered to ASRLab" % cfg["runs_root"]))
        return "refused"
    if u.origin() in ("ifarlab_local", "golden"):
        u.set(dict(st, status="pending", target=None,
                   note="origin %s (IFARLAB-internal run): not delivered to ASRLab" % u.origin()))
        u.index_status(cfg, "pending")
        return "pending"
    d = cfg["delivery"]
    if not configured(cfg):
        u.set(dict(st, status="pending", target=None, note="ASRLab inbox not configured; package in %s" % cfg["outbox"]))
        u.index_status(cfg, "pending")
        return "pending"
    attempts = st.get("attempts", 0)
    backoff = d.get("backoff_s") or [60]
    target = "%s:%s" % (d["host"], d["remote_dir"])
    while attempts < d["max_attempts"]:
        attempts += 1
        ok, out = scp(cfg, u.path(pkg))
        if ok:
            u.set(dict(st, status="sent", attempts=attempts, target=target, error=None, note=None))
            u.index_status(cfg, "sent")
            return "sent"
        st = dict(st, status="pending", attempts=attempts, target=target, error=out)
        u.set(st)
        if once or attempts >= d["max_attempts"]:
            break
        sleep(backoff[min(attempts - 1, len(backoff) - 1)])
    if attempts >= d["max_attempts"]:
        u.set(dict(st, status="failed", attempts=attempts))
        u.index_status(cfg, "failed")
        return "failed"
    u.index_status(cfg, "pending")
    return "pending"


def spawn_worker(cfg, key):
    """Detached delivery worker, so the run returns without waiting for retries. Not
    started while no ASRLab inbox is configured: the package then just waits in the
    outbox ("pending"); `deliver --pending` sends everything once the target is set."""
    if not configured(cfg) or not is_production(cfg):
        return
    log = os.path.join(cfg["runs_root"], ".work", "delivery.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "ab") as f:
        env = dict(os.environ)
        if cfg.get("_config_path"):
            env["STLC_TRACE_CONFIG"] = cfg["_config_path"]
        subprocess.Popen([sys.executable, "-m", "stlc_trace", "deliver", key],
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         start_new_session=True, env=env)


def pending(cfg):
    """Keys (run ids and rejected folders) whose package is not sent yet."""
    out = []
    for rf in archive.iter_runs(cfg["runs_root"]):
        st = rf.delivery()
        if st and st.get("status") in ("pending", "failed"):
            out.append(rf.run_id)
    if os.path.isdir(cfg["rejected_root"]):
        for d in sorted(os.listdir(cfg["rejected_root"])):
            u = Unit.for_rejected(os.path.join(cfg["rejected_root"], d))
            st = u.get()
            if st and st.get("status") in ("pending", "failed"):
                out.append(d)
    from . import mutant
    mroot = mutant.root(cfg)
    for mid in sorted(os.listdir(mroot)) if os.path.isdir(mroot) else []:
        st = Unit.for_mutant(cfg, mid).get()
        if st and st.get("status") in ("pending", "failed"):
            out.append(mid)
    return out


def acknowledge(cfg, key, note=None):
    u = Unit.resolve(cfg, key)
    st = u.get() or {}
    u.set(dict(st, status="acknowledged", note=note))
    u.index_status(cfg, "acknowledged")
