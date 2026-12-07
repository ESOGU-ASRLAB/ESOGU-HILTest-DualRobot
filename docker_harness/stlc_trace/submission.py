"""Submission intake: admission, immutable archive, split into test case runs, queue.

  accepted   submissions/<submission_id>/ (code.py, manifest.json, requirements.json,
             admission.json, runs.jsonl) and one runs/<run_id>/ per test case
             (code.py, manifest.json, requirements.json, admission.json, job.json);
             every run is queued.
  rejected   rejected/<submission_id>__<stamp>/ (admission.json, code.py, manifest.json)
             + <submission_id>__REJECTED.result.tar; nothing runs.
  duplicate  same submission_id + same code: no new run_id (INT-05); the existing runs are
             reported. A test case whose latest run never started (exit 3/64, container
             never ran) is queued again with a new run_id (design section 5: the resend of a
             test that never ran is not a second run). Logged in runs.jsonl.
  conflict   same submission_id + other code -> REJECTED.
  legacy     exec-<uuid>.py without manifest: one run of the whole file, "no manifest".
"""
import datetime
import fcntl
import json
import os
import sys

from . import admission
from . import archive
from . import jobs

NEVER_STARTED = (3, 64, None)


def submission_dir(cfg, sid):
    return os.path.join(cfg["submissions_root"], sid)


def _lock(cfg):
    os.makedirs(cfg["submissions_root"], exist_ok=True)
    f = open(os.path.join(cfg["submissions_root"], ".lock"), "a")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


def _log_runs(cfg, sid, entries):
    with open(os.path.join(submission_dir(cfg, sid), "runs.jsonl"), "a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(dict(e, at=archive.now_iso()), sort_keys=True) + "\n")


def submission_runs(cfg, sid):
    """runs.jsonl entries in order: {run_id, test_case_id, reason, at} per run and
    {event: resent, new_runs, at} for every resend of the same submission (INT-05 log)."""
    p = os.path.join(submission_dir(cfg, sid), "runs.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def reject(cfg, adm, code_path, man_path, provenance=None):
    from . import delivery
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S%f")
    sid = (adm.manifest or {}).get("submission_id")
    d = os.path.join(cfg["rejected_root"], "%s__%s" % (sid or "unknown", stamp))
    os.makedirs(d)
    doc = dict(adm.to_doc(code_path, man_path, cfg), **(provenance or {"origin": "inbox"}))
    archive.write_once(os.path.join(d, "admission.json"), archive.dumps(doc).encode())
    if adm.code is not None:
        archive.write_once(os.path.join(d, "code.py"), adm.code)
    if os.path.exists(man_path):
        with open(man_path, "rb") as f:
            archive.write_once(os.path.join(d, "manifest.json"), f.read())
    if sid:
        try:
            delivery.build_rejected_package(cfg, d, doc)
            delivery.spawn_worker(cfg, os.path.basename(d))
        except Exception as e:  # noqa: BLE001
            sys.stderr.write("[harness] REJECTED package failed: %s\n" % e)
    try:
        from . import index
        index.add_rejection(cfg, d)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("[harness] index update failed: %s\n" % e)
    return d, doc


def _new_run(cfg, sid, code, man, req_raw, adm_doc, test, job_extra=None):
    run_id = archive.allocate_run_id(cfg["runs_root"])
    rf = archive.RunFolder(cfg["runs_root"], run_id)
    rf.write_bytes("code.py", code)
    rf.write_json("manifest.json", man)
    if req_raw is not None:
        rf.write_bytes("requirements.json", req_raw)
    rf.write_json("admission.json", adm_doc)
    job = {"schema_version": "1.0", "run_id": run_id, "submission_id": sid,
           "test_case_id": test["test_case_id"] if test else None,
           "function": test["function"] if test else None,
           "sut": man.get("sut") if man else None, "created_at": archive.now_iso()}
    job.update(job_extra or {})
    rf.write_json("job.json", job)
    jobs.enqueue(cfg, {"run_id": run_id, "submission_id": sid, "test_case_id": job["test_case_id"],
                       "function": job["function"], "sut_id": (job["sut"] or {}).get("sut_id"),
                       "sut_version": (job["sut"] or {}).get("version"), "code_path": rf.p("code.py")})
    return run_id


def _latest_exit(cfg, run_id):
    try:
        rf = archive.RunFolder(cfg["runs_root"], run_id)
    except FileNotFoundError:
        return "missing"
    if not rf.exists("verdict.json"):
        return "running"            # queued or running: not finished, do not queue again
    env = rf.read_json("env.json") if rf.exists("env.json") else {}
    return env.get("exit_code")


def _note_submission_id(cfg, sid):
    """Shared id registry (ids.py): an id taken in anywhere is never made by IFARLAB again."""
    if not sid:
        return
    try:
        from . import ids
        ids.note(sid, cfg["submissions_root"])
    except Exception as e:  # noqa: BLE001  never blocks an intake
        sys.stderr.write("[harness] id registry: %s\n" % e)


def submit(cfg, code_path, provenance=None):
    """Returns {mode, submission_id, run_ids, new_run_ids, reject_dir, reasons}.

    provenance (IFARLAB's own record, never part of the manifest): None for the normal
    intake (origin "inbox": ASRLab's scp / submit), or {"origin": "ifarlab_local",
    "regression_of": {"submission_id": S, "runs": {test_case_id: run_id}}} for a submission
    that `trace regress` built (local trial and demonstration only, K3). It is written to
    admission.json (submission and runs) and, per test case, regression_of to job.json."""
    prov = dict(provenance or {})
    prov.setdefault("origin", "inbox")
    reg = prov.get("regression_of") or {}

    def job_extra(t):
        old = (reg.get("runs") or {}).get(t["test_case_id"]) if t else None
        return {"origin": prov["origin"], "regression_of": old} if old else {"origin": prov["origin"]}
    code_path = os.path.abspath(code_path)
    man_path = admission.manifest_path_for(code_path)
    if not os.path.exists(man_path):
        with open(code_path, "rb") as f:
            code = f.read()
        adm_doc = {"schema_version": "1.0", "admission": "ACCEPTED", "manifest": False,
                   "reasons": ["no manifest: legacy run"], "original_filename": os.path.basename(code_path),
                   "code_sha256": archive.sha256_bytes(code), "checked_at": archive.now_iso()}
        run_id = _new_run(cfg, None, code, None, None, adm_doc, None)
        return {"mode": "legacy", "submission_id": None, "run_ids": [run_id], "new_run_ids": [run_id]}

    adm = admission.admit(code_path, cfg, man_path)
    _note_submission_id(cfg, (adm.manifest or {}).get("submission_id"))
    if not adm.accepted:
        d, doc = reject(cfg, adm, code_path, man_path, prov)
        return {"mode": "rejected", "submission_id": doc["submission_id"], "run_ids": [], "new_run_ids": [],
                "reject_dir": d, "reasons": doc["reasons"]}

    man = dict(adm.manifest, original_filename=os.path.basename(code_path))
    sid = man["submission_id"]
    code_sha = archive.sha256_bytes(adm.code)
    lock = _lock(cfg)
    try:
        sdir = submission_dir(cfg, sid)
        if os.path.isdir(sdir) and os.path.exists(os.path.join(sdir, "manifest.json")):
            with open(os.path.join(sdir, "manifest.json"), encoding="utf-8") as f:
                old = json.load(f)
            if old["code_sha256"] != code_sha:
                adm.fail("code_sha256", "submission_id %s already used for different code (%s)"
                         % (sid, old["code_sha256"]))
                lock.close()
                lock = None
                d, doc = reject(cfg, adm, code_path, man_path)
                return {"mode": "rejected", "submission_id": sid, "run_ids": [], "new_run_ids": [],
                        "reject_dir": d, "reasons": doc["reasons"]}
            runs = submission_runs(cfg, sid)
            latest = {}
            for e in runs:
                if "run_id" in e:
                    latest[e["test_case_id"]] = e["run_id"]
            new = []
            adm_doc = dict(adm.to_doc(code_path, man_path, cfg), **prov)
            for t in man["tests"]:
                rid = latest.get(t["test_case_id"])
                if rid is not None and _latest_exit(cfg, rid) not in NEVER_STARTED:
                    continue
                new.append((t, _new_run(cfg, sid, adm.code, man, adm.requirements_raw, adm_doc, t, job_extra(t))))
            _log_runs(cfg, sid, [{"event": "resent", "new_runs": [r for _t, r in new]}] +
                      [{"run_id": r, "test_case_id": t["test_case_id"], "reason": "resend: previous run never started"}
                       for t, r in new])
            all_ids = [e["run_id"] for e in runs if "run_id" in e] + [r for _t, r in new]
            return {"mode": "duplicate", "submission_id": sid, "run_ids": all_ids,
                    "new_run_ids": [r for _t, r in new]}

        os.makedirs(sdir)
        archive.write_once(os.path.join(sdir, "code.py"), adm.code)
        archive.write_once(os.path.join(sdir, "manifest.json"), archive.dumps(man).encode())
        archive.write_once(os.path.join(sdir, "requirements.json"), adm.requirements_raw)
        adm_doc = dict(adm.to_doc(code_path, man_path, cfg), **prov)
        archive.write_once(os.path.join(sdir, "admission.json"), archive.dumps(adm_doc).encode())
        archive_requirements(cfg, adm.requirements, adm.requirements_raw)
        run_ids = []
        for t in man["tests"]:
            rid = _new_run(cfg, sid, adm.code, man, adm.requirements_raw, adm_doc, t, job_extra(t))
            run_ids.append(rid)
            _log_runs(cfg, sid, [{"run_id": rid, "test_case_id": t["test_case_id"], "reason": "initial"}])
        return {"mode": "accepted", "submission_id": sid, "run_ids": run_ids, "new_run_ids": run_ids}
    finally:
        if lock:
            lock.close()


def archive_requirements(cfg, req_doc, raw):
    os.makedirs(cfg["requirements_archive"], exist_ok=True)
    name = "%s__%s.json" % (req_doc["requirements_set_version"], archive.sha256_bytes(raw)[:12])
    path = os.path.join(cfg["requirements_archive"], name)
    if not os.path.exists(path):
        try:
            archive.write_once(path, raw)
        except archive.AlreadyExists:
            pass
    return path


def shell(result):
    import shlex
    kv = {"MODE": result["mode"], "SUBMISSION_ID": result.get("submission_id") or "",
          "RUN_IDS": " ".join(result.get("run_ids", [])), "NEW_RUN_IDS": " ".join(result.get("new_run_ids", [])),
          "REJECT_DIR": result.get("reject_dir") or ""}
    return "".join("%s=%s\n" % (k, shlex.quote(str(v))) for k, v in kv.items())
