"""
Traceability tab -- backend (task doc Gorev 8, MON-01, TRC-04, TRC-05, VRD-05, FIX-04).

Read-only views of the IFARLAB traceability archive (docker_harness/stlc_trace): per SUT
version the requirement decisions with reasons and ratios, regressions against the
previous SUT version, the requirement x test case x SUT version matrix, contradictory
verdicts, runs and their checks (measured value, threshold, unit, PASS/FAIL,
fail_cause), evidence files, model / submission / run ids, the run queue, the SUT
history and the TRC-05 reverse queries. The archive is the source; the SQLite index
answers the lists; requirement decisions are computed on request by the verdict engine.

  GET /api/trace/overview[?sut=V]       everything the tab shows for SUT version V (default newest)
  GET /api/trace/query/<name>?arg=X     one named index query (TRC-05 and others; whitelisted)
  GET /api/trace/chain/<DEP-YYYY-NNNN>  AT-08 chain: deployment -> ... -> QCR
  GET /api/trace/run/<run_id>           one run: verdict, metrics, env, manifest, delivery, files
  GET /api/trace/file/<run_id>/<name>   one evidence file of a run (download)
"""

import json
import os
import re
import sys

from flask import Blueprint, abort, jsonify, request, send_file

HARNESS = os.path.join(os.path.expanduser("~"), "colcon_ws/src/docker_harness")
if HARNESS not in sys.path:
    sys.path.insert(0, HARNESS)

from stlc_trace import archive, config, index, jobs  # noqa: E402

bp = Blueprint("stlc_trace_ui", __name__)
RUN_RE = re.compile(r"^R-\d{8}-\d{4}$")
DEP_RE = re.compile(r"^DEP-\d{4}-\d{4}$")
ARG_RE = re.compile(r"^[A-Za-z0-9_.+-]{1,64}$")
PANEL_QUERIES = ("tests-for-requirement", "failing-requirements", "defect-closure", "deployment-evidence",
                 "promotion-evidence",
                 "model-of-test-case", "inconclusive-runs", "contradictions", "evidence-of-run", "checks-of-run",
                 "requirements-without-tests", "suite-duration", "sut-history", "model-pass-rate", "rejected",
                 "mutants", "local-regressions")


def _cfg():
    return config.load()


def _rows(cur):
    return [dict(r) for r in cur]


@bp.route("/api/trace/overview")
def api_overview():
    cfg = _cfg()
    db = index.connect(cfg)
    try:
        versions = index.sut_versions(db)
        sut = request.args.get("sut") or (versions[-1] if versions else None)
        reqs = index.current_requirements(cfg)
        report = index.requirement_report(cfg, sut, db, reqs) if (reqs and sut) else None
        meta = {r["id"]: r for r in (reqs or {}).get("requirements", [])}
        requirements = []
        for r in (report or {}).get("requirements", []):
            m = meta.get(r["requirement_id"], {})
            requirements.append(dict(r, type=m.get("type"), priority=m.get("priority"), text=m.get("text"),
                                     acceptance=m.get("acceptance", [])))
        matrix = _rows(db.execute(index.QUERIES["matrix"][1]))
        runs = _rows(db.execute(
            "SELECT r.run_id, r.submission_id, r.test_case_id, r.sut_version, r.original_filename, r.twin, "
            "r.exit_code, r.finished_at, r.validity, r.verdict, r.fail_cause, r.contradiction, r.delivery_status, "
            "r.evidence_complete, s.provider, s.model FROM runs r LEFT JOIN submissions s "
            "ON s.submission_id = r.submission_id ORDER BY r.run_id DESC LIMIT 200"))
        rejected = _rows(db.execute("SELECT submission_id, original_filename, checked_at, reasons, delivery_status "
                                    "FROM rejections ORDER BY checked_at DESC LIMIT 50"))
        for r in rejected:
            r["reasons"] = json.loads(r["reasons"] or "[]")
        try:
            queue = jobs.list_jobs(cfg, ("pending", "running"))
        except Exception:  # noqa: BLE001
            queue = []
        return jsonify({
            "requirements_path": cfg["requirements_path"],
            "requirements_set_version": (reqs or {}).get("requirements_set_version"),
            "sut_versions": versions, "sut": sut, "verification_level": "twin",
            "ratios": (report or {}).get("ratios"), "regressions": (report or {}).get("regressions", []),
            "previous_sut_version": (report or {}).get("previous_sut_version"),
            "previous_sets": (report or {}).get("previous_sets") or {},
            "set_problems": (report or {}).get("set_problems", []),
            "mandatory_without_test_case": (report or {}).get("mandatory_without_test_case", []),
            "release_candidate_exit": (report or {}).get("release_candidate_exit"),
            "all_requirements_met": (report or {}).get("all_requirements_met"),
            "requirements": requirements, "matrix": matrix,
            "contradictions": _rows(db.execute(index.QUERIES["contradictions"][1])),
            "runs": runs, "rejected": rejected, "queue": queue,
            "models": _rows(db.execute(index.QUERIES["model-pass-rate"][1])),
            "sut_history": _rows(db.execute(index.QUERIES["sut-history"][1])),
            "suites": _rows(db.execute(index.QUERIES["suite-duration"][1] + " LIMIT 20")),
            "deployments": _rows(db.execute("SELECT deployment_id, sut_version, status, date FROM deployments "
                                            "ORDER BY date DESC")),
            "promotions": _rows(db.execute("SELECT p.promotion_id, p.rc_id, r.sut_version, p.approved_by, p.date "
                                           "FROM promotions p LEFT JOIN rc_reports r ON r.rc_id = p.rc_id ORDER BY p.date DESC")),
            "rc_check": _rc_check(cfg, sut) if (reqs and sut) else None,
            "gates": _gates(cfg, sut),
        })
    finally:
        db.close()


def _rc_check(cfg, sut):
    try:
        from stlc_trace import promotion
        return promotion.rc_check(cfg, sut)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _gates(cfg, sut):
    try:
        from stlc_trace import promotion
        return promotion.gate_history(cfg, sut)[-10:]
    except Exception:  # noqa: BLE001
        return []


@bp.route("/api/trace/query/<name>")
def api_query(name):
    if name not in PANEL_QUERIES:
        abort(404)
    desc, sql = index.QUERIES[name]
    arg = request.args.get("arg", "")
    if "?" in sql and not ARG_RE.match(arg):
        return jsonify({"error": "argument needed (letters, digits, - . _ +)", "description": desc}), 400
    db = index.connect(_cfg())
    try:
        cur = db.execute(sql, (arg,) if "?" in sql else ())
        cols = [c[0] for c in cur.description]
        return jsonify({"name": name, "description": desc, "columns": cols, "rows": [list(r) for r in cur]})
    finally:
        db.close()


@bp.route("/api/trace/chain/<dep>")
def api_chain(dep):
    if not DEP_RE.match(dep):
        abort(404)
    rep = index.deployment_chain(_cfg(), dep)
    if rep is None:
        abort(404)
    return jsonify(rep)


@bp.route("/api/trace/run/<run_id>")
def api_run(run_id):
    if not RUN_RE.match(run_id):
        abort(404)
    cfg = _cfg()
    try:
        rf = archive.RunFolder(cfg["runs_root"], run_id)
    except FileNotFoundError:
        abort(404)

    def j(name):
        try:
            return rf.read_json(name) if rf.exists(name) else None
        except (OSError, ValueError):
            return None

    sums = rf.sums()
    files = [{"name": n, "size_bytes": os.path.getsize(rf.p(n)), "sha256": sums.get(n)} for n in rf.files()]
    man = j("manifest.json")
    return jsonify({
        "run_id": run_id, "verdict": j("verdict.json"), "metrics": j("metrics.json"), "env": j("env.json"),
        "admission": j("admission.json"), "delivery": rf.delivery(), "run_meta": j("run_meta.json"),
        "job": j("job.json"),
        "generation": man.get("generation") if man else None,
        "code_quality": man.get("code_quality") if man else None,
        "submission_id": man.get("submission_id") if man else None,
        "original_filename": (man or {}).get("original_filename") or (j("admission.json") or {}).get("original_filename"),
        "files": files, "integrity": rf.verify() if sums else ["not sealed yet"],
    })


@bp.route("/api/trace/file/<run_id>/<name>")
def api_file(run_id, name):
    if not RUN_RE.match(run_id):
        abort(404)
    cfg = _cfg()
    try:
        rf = archive.RunFolder(cfg["runs_root"], run_id)
    except FileNotFoundError:
        abort(404)
    if name not in rf.files():          # exact names only: no paths, no hidden files
        abort(404)
    text = name.endswith((".json", ".jsonl", ".log", ".xml", ".py", ".yaml")) or name == "SHA256SUMS"
    return send_file(rf.p(name), mimetype="text/plain; charset=utf-8" if text else "application/octet-stream",
                     as_attachment=not text, download_name=name)
