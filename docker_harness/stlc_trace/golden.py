"""Golden runs and twin quarantine (TWN-03, design section 7, task doc Gorev 10 / K7).

Every day each twin runs the reference motion REF_001 (Pilz PTP, deterministic). Its
metrics are compared with a fixed reference; a twin outside the tolerance is
QUARANTINED: the dispatcher gives it no job until a golden run on it passes again.
The twin's passing golden run of the day is written into every env.json
(golden_run_id), so a result can be shown not to depend on the twin it ran on.

    python3 -m stlc_trace golden reference --from R-... R-... [--tolerance 0.01]
    python3 -m stlc_trace golden run [--twins 1-16] [--sut 1.2.0] [--wait]
    python3 -m stlc_trace golden status

Golden runs are IFARLAB-internal twin health checks, not verification runs: they live in
their own archive (twin_health_root/archive: runs, index, queue), so they never enter a
requirement decision of the verification archive and need no change of the verdict
engine or the contract. Their run_ids come from the machine-wide id registry (ids.py), the
same counter as every other run, so a golden_run_id never collides with any run_id (the
8NNN range used on 24-25 Nov 2026 is retired; those ids stay recorded).
They are never delivered to ASRLab (origin golden).

twin_health_root (default ~/stlc_runs/twin_health; shared by every archive, because the
twins are shared):
    reference/GOLD-N.json        write-once reference (values, tolerances, source runs)
    reference/current            name of the reference in force
    golden/<run_id>.json         write-once evaluation of one golden run
    status.json                  per twin: state ok | quarantined, golden_run_id, date, reasons
    status.jsonl                 every status change (append-only)
"""
import json
import os
import statistics

from . import archive
from . import config as config_mod
from . import jobs

GOLDEN_TC = "REF_001"


class GoldenError(Exception):
    pass


def health_root(cfg):
    return os.path.expanduser(cfg.get("twin_health_root") or os.path.join(os.path.expanduser("~"), "stlc_runs",
                                                                          "twin_health"))


def _read(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------------------- status

def status(cfg):
    return _read(os.path.join(health_root(cfg), "status.json"), {}) or {}


def twin_status(cfg, n):
    return status(cfg).get(str(n))


def quarantined(cfg, n):
    st = twin_status(cfg, n)
    return bool(st and st.get("state") == "quarantined")


def _set_status(cfg, n, doc):
    root = health_root(cfg)
    os.makedirs(root, exist_ok=True)
    m = status(cfg)
    m[str(n)] = doc
    with open(os.path.join(root, "status.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(doc, twin=n), sort_keys=True) + "\n")
    archive.replace_atomic(os.path.join(root, "status.json"), archive.dumps(m).encode())


# --------------------------------------------------------------------------- reference

def reference(cfg):
    root = os.path.join(health_root(cfg), "reference")
    try:
        with open(os.path.join(root, "current"), encoding="utf-8") as f:
            name = f.read().strip()
    except OSError:
        return None
    return _read(os.path.join(root, name + ".json"))


def _metric(rf, metric, clock="sim"):
    m = rf.read_json("metrics.json") if rf.exists("metrics.json") else {}
    for x in m.get("measurements", []):
        if x["metric"] == metric and x.get("clock", "sim") == clock and x.get("status") == "measured":
            return x["value"]
    return None


def make_reference(cfg, run_ids, tolerance_rel=0.01, note=None):
    """A new write-once reference from PASSing REF_001 runs of the verification archive."""
    vals, sut, twin = [], set(), set()
    for rid in run_ids:
        rf = archive.RunFolder(cfg["runs_root"], rid)
        v = rf.read_json("verdict.json")
        if v.get("test_case_id") != GOLDEN_TC or v.get("verdict") != "PASS" or v.get("mutant_id"):
            raise GoldenError("%s is not a PASSing %s run of a release" % (rid, GOLDEN_TC))
        vals.append(_metric(rf, "trajectory_duration_s"))
        sut.add(v["sut"]["source_sha256"])
        twin.add(v.get("twin_config_sha256"))
    if None in vals:
        raise GoldenError("trajectory_duration_s (sim) missing in a source run")
    root = os.path.join(health_root(cfg), "reference")
    os.makedirs(root, exist_ok=True)
    n = 1 + len([x for x in os.listdir(root) if x.startswith("GOLD-") and x.endswith(".json")])
    name = "GOLD-%d" % n
    ref = statistics.median(vals)
    doc = {"schema_version": "1.0", "reference_id": name, "test_case_id": GOLDEN_TC, "created_at": archive.now_iso(),
           "source_runs": list(run_ids), "source_values": vals, "sut_source_sha256": sorted(sut),
           "twin_config_sha256": sorted(t for t in twin if t),
           "checks": [
               {"metric": "trajectory_duration_s", "clock": "sim", "reference": ref, "tolerance_rel": tolerance_rel,
                "min": round(ref * (1 - tolerance_rel), 6), "max": round(ref * (1 + tolerance_rel), 6)},
               {"metric": "final_joint_error_rad", "clock": "sim", "max": 0.01},
               {"metric": "collision_count", "clock": "sim", "max": 0}],
           "require": {"validity": "VALID", "verdict": "PASS"},
           "note": note or ("tolerance: PTP +-%g %% (2026-11-23 NFR-03 proposal for PTP motions); IFARLAB-side "
                            "value (task doc section 5)" % (100 * tolerance_rel))}
    archive.write_once(os.path.join(root, name + ".json"), archive.dumps(doc).encode())
    archive.replace_atomic(os.path.join(root, "current"), (name + "\n").encode())
    return doc


# --------------------------------------------------------------------------- golden archive

def golden_config(cfg):
    """The golden archive's config (own runs/index/queue; SUT store, twin_config,
    requirements and contract shared with the verification archive). Written on demand."""
    root = os.path.join(health_root(cfg), "archive")
    os.makedirs(root, exist_ok=True)
    doc = {k: os.path.join(root, v) for k, v in {
        "inbox": "inbox", "runs_root": "runs", "rejected_root": "rejected", "index_path": "index.sqlite",
        "outbox": "outbox", "requirements_archive": "requirements", "submissions_root": "submissions",
        "queue_path": "queue.sqlite", "records_root": "records"}.items()}
    for k in ("sut_root", "twin_config_root", "requirements_path", "contract_path", "scenario_catalog_path"):
        if cfg.get(k):
            doc[k] = cfg[k]
    doc["twin_health_root"] = health_root(cfg)
    path = os.path.join(root, "stlc_trace.json")
    if _read(path) != doc:
        archive.replace_atomic(path, archive.dumps(doc).encode())
    return config_mod.load(path)


def start(cfg, twins, sut_version=None):
    """Queues one golden run of REF_001 per twin, pinned to that twin, in the golden
    archive. The code and manifest are those of the latest admitted REF_001 run of the
    verification archive (cfg), with sut = sut_version (default: that run's SUT)."""
    from . import regression, sut as sut_mod
    if reference(cfg) is None:
        raise GoldenError("no golden reference (golden reference --from RUN ...)")
    latest = regression.suite(cfg).get(GOLDEN_TC)
    if latest is None:
        raise GoldenError("no admitted %s run in %s" % (GOLDEN_TC, cfg["runs_root"]))
    old, v = latest
    man = old.read_json("manifest.json")
    ref = dict(man["sut"])
    if sut_version:
        reg = sut_mod.get(cfg, ref["sut_id"], sut_version)
        if reg is None:
            raise GoldenError("SUT %s is not registered" % sut_version)
        ref = {"sut_id": ref["sut_id"], "version": sut_version, "source_sha256": reg["source_sha256"]}
    gcfg = golden_config(cfg)
    os.makedirs(gcfg["runs_root"], exist_ok=True)
    with open(cfg["requirements_path"], "rb") as f:
        req_raw = f.read()
    job_old = old.read_json("job.json")
    out = []
    for n in twins:
        run_id = archive.allocate_run_id(gcfg["runs_root"])      # shared counter (ids.py)
        rf = archive.RunFolder(gcfg["runs_root"], run_id)
        with open(old.p("code.py"), "rb") as f:
            rf.write_bytes("code.py", f.read())
        rf.write_json("manifest.json", dict(man, sut=ref))
        rf.write_bytes("requirements.json", req_raw)
        rf.write_json("admission.json", {
            "schema_version": "1.0", "admission": "ACCEPTED", "manifest": True, "reasons": [], "origin": "golden",
            "submission_id": man["submission_id"], "original_filename": man.get("original_filename"),
            "note": "TWN-03 golden run of twin %d (code of %s); not a verification run" % (n, old.run_id),
            "checked_at": archive.now_iso()})
        rf.write_json("job.json", {"schema_version": "1.0", "run_id": run_id, "submission_id": man["submission_id"],
                                   "test_case_id": GOLDEN_TC, "function": job_old["function"], "sut": ref,
                                   "origin": "golden", "golden_twin": n, "golden_of": old.run_id,
                                   "created_at": archive.now_iso()})
        jobs.enqueue(gcfg, {"run_id": run_id, "submission_id": man["submission_id"], "test_case_id": GOLDEN_TC,
                            "function": job_old["function"], "sut_id": ref["sut_id"], "sut_version": ref["version"],
                            "code_path": rf.p("code.py"), "pin_twin": n})
        out.append((n, run_id))
    return gcfg, out


def evaluate(cfg, run_id):
    """Compares one finished golden run with the reference, writes golden/<run_id>.json
    once and sets the twin's state. Returns the evaluation."""
    gcfg = golden_config(cfg)
    root = health_root(cfg)
    p = os.path.join(root, "golden", run_id + ".json")
    done = _read(p)
    if done:
        return done
    rf = archive.RunFolder(gcfg["runs_root"], run_id)
    if not rf.exists("verdict.json"):
        raise GoldenError("%s not finished" % run_id)
    v = rf.read_json("verdict.json")
    env = rf.read_json("env.json") if rf.exists("env.json") else {}
    job = rf.read_json("job.json")
    n = job["golden_twin"]
    ref = reference(cfg)
    reasons, checks = [], []
    for k, want in ref["require"].items():
        if v.get(k) != want:
            reasons.append("%s %s (expected %s): %s" % (k, v.get(k), want, v.get("reason", "")))
    for c in ref["checks"]:
        val = _metric(rf, c["metric"], c.get("clock", "sim"))
        ok = val is not None and ("min" not in c or val >= c["min"]) and val <= c["max"]
        checks.append({"metric": c["metric"], "value": val, "min": c.get("min"), "max": c["max"], "passed": ok})
        if not ok:
            reasons.append("%s %s outside [%s, %s]" % (c["metric"], val, c.get("min", "-"), c["max"]))
    if env.get("twin") not in (None, n):
        reasons.append("ran on twin %s, pinned to %d" % (env.get("twin"), n))
    doc = {"schema_version": "1.0", "run_id": run_id, "twin": n, "reference_id": ref["reference_id"],
           "date": (v.get("finished_at") or archive.now_iso())[:10], "verdict": v.get("verdict"),
           "validity": v.get("validity"), "sut": v.get("sut"), "twin_config_sha256": v.get("twin_config_sha256"),
           "checks": checks, "within_tolerance": not reasons, "reasons": reasons, "evaluated_at": archive.now_iso()}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    archive.write_once(p, archive.dumps(doc).encode())
    _set_status(cfg, n, {"state": "ok" if not reasons else "quarantined", "golden_run_id": run_id,
                         "date": doc["date"], "reference_id": ref["reference_id"], "reasons": reasons,
                         "at": archive.now_iso()})
    return doc


def run(cfg, twins, sut_version=None, timeout=1800, log=print):
    """start + dispatcher + wait + evaluate. Returns [(twin, run_id, evaluation or None)]."""
    import time
    from . import dispatcher
    gcfg, queued = start(cfg, twins, sut_version)
    dispatcher.ensure_running(gcfg)
    t0 = time.time()
    pending = {rid for _n, rid in queued}
    while pending and time.time() - t0 < timeout:
        for rid in sorted(pending):
            if archive.RunFolder(gcfg["runs_root"], rid).exists("verdict.json"):
                pending.discard(rid)
        time.sleep(3)
    out = []
    for n, rid in queued:
        try:
            ev = evaluate(cfg, rid)
        except GoldenError as e:
            log("twin %d %s: %s" % (n, rid, e))
            ev = None
        out.append((n, rid, ev))
    return out
