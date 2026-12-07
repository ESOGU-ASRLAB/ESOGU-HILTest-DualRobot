"""SQLite index over the archive (task doc Gorev 8, TRC-01/02/04/05, FIX-04).

Sources of truth: runs/<run_id>/, rejected/, submissions/, the SUT store and records/.
The index can be deleted and rebuilt from them at any time (`python3 -m stlc_trace
reindex`). Requirement decisions are not stored: requirement_report() computes them on
request with verdict_engine.requirement_report() per SUT version, from the verdict.json
of every run and today's identity (requirements, contract, twin_config, harness image,
test_case_version, rule_set_version) -- so STALE is always current.

TRC-04: the requirement x test case x SUT version matrix is ONE query (QUERIES["matrix"])
over the per-run requirement outcomes. TRC-05: the four reverse questions are named
queries (tests-for-requirement, failing-requirements, defect-closure,
deployment-evidence) and are also answered in the panel.
"""
import json
import os
import sqlite3

from . import archive
from . import verdict_engine as ve

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY, code_sha256 TEXT, original_filename TEXT,
    provider TEXT, model TEXT, model_version TEXT, temperature REAL, prompt_sha256 TEXT,
    generated_at TEXT, requirements_set_version TEXT, contract_sha256 TEXT, sut_id TEXT, sut_version TEXT,
    cq_validator TEXT, cq_lint TEXT, cq_verdict TEXT, origin TEXT, regression_of TEXT);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, submission_id TEXT, test_case_id TEXT, test_case_version TEXT, function TEXT,
    mode TEXT, original_filename TEXT, sut_id TEXT, sut_version TEXT, twin INTEGER, exit_code INTEGER,
    started_at TEXT, finished_at TEXT, validity TEXT, verdict TEXT, fail_cause TEXT, contradiction INTEGER,
    assertion TEXT, robot_evaluation TEXT, code_quality TEXT, reason TEXT, verification_level TEXT,
    twin_config_version TEXT, twin_config_sha256 TEXT, harness_image_digest TEXT, rule_set_version TEXT,
    evidence_complete INTEGER, delivery_status TEXT, path TEXT, verdict_json TEXT, requirements_set_version TEXT,
    mutant_id TEXT);
CREATE TABLE IF NOT EXISTS run_requirements (
    run_id TEXT, requirement_id TEXT, requirement_version TEXT, outcome TEXT, outcome_fail_cause TEXT,
    PRIMARY KEY (run_id, requirement_id));
CREATE TABLE IF NOT EXISTS checks (
    run_id TEXT, idx INTEGER, requirement_id TEXT, source TEXT, metric TEXT, actual TEXT, operator TEXT,
    threshold TEXT, unit TEXT, clock TEXT, passed INTEGER, fail_cause TEXT, error TEXT, PRIMARY KEY (run_id, idx));
CREATE TABLE IF NOT EXISTS metrics (
    run_id TEXT, test_case_id TEXT, metric TEXT, clock TEXT, value TEXT, unit TEXT, source TEXT, status TEXT,
    note TEXT);
CREATE TABLE IF NOT EXISTS evidence (
    run_id TEXT, name TEXT, path TEXT, sha256 TEXT, size_bytes INTEGER, PRIMARY KEY (run_id, name));
CREATE TABLE IF NOT EXISTS requirement_sets (
    set_version TEXT, file TEXT, sha256 TEXT, PRIMARY KEY (set_version, sha256));
CREATE TABLE IF NOT EXISTS requirements (
    set_version TEXT, id TEXT, version TEXT, type TEXT, priority TEXT, text TEXT, acceptance TEXT,
    expected_outcome TEXT, PRIMARY KEY (set_version, id));
CREATE TABLE IF NOT EXISTS rejections (
    folder TEXT PRIMARY KEY, submission_id TEXT, original_filename TEXT, reasons TEXT, checks TEXT,
    checked_at TEXT, delivery_status TEXT);
CREATE TABLE IF NOT EXISTS sut_releases (
    sut_id TEXT, version TEXT, commit_id TEXT, source_sha256 TEXT, previous_version TEXT, released_at TEXT,
    requirements_set_version TEXT, kind TEXT, base_version TEXT, mutant_id TEXT, PRIMARY KEY (sut_id, version));
CREATE TABLE IF NOT EXISTS mutants (mutant_id TEXT PRIMARY KEY, sut_version TEXT, base_version TEXT,
    mutation_type TEXT, outcome TEXT, run_ids TEXT, killed_by TEXT, request_sha256 TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS sut_fixes (sut_id TEXT, version TEXT, defect_id TEXT, PRIMARY KEY (sut_id, version, defect_id));
CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, sha256 TEXT, json TEXT, PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS defects (defect_id TEXT PRIMARY KEY, sut_version TEXT, requirement_id TEXT,
    test_case_id TEXT, run_id TEXT, severity TEXT, status TEXT, proposed_patch TEXT);
CREATE TABLE IF NOT EXISTS patches (patch_id TEXT PRIMARY KEY, defect_id TEXT, status TEXT, applied_in_version TEXT);
CREATE TABLE IF NOT EXISTS rc_reports (rc_id TEXT PRIMARY KEY, sut_version TEXT, sha256 TEXT);
CREATE TABLE IF NOT EXISTS rc_runs (rc_id TEXT, run_id TEXT, PRIMARY KEY (rc_id, run_id));
CREATE TABLE IF NOT EXISTS promotions (promotion_id TEXT PRIMARY KEY, rc_id TEXT, rc_report_sha256 TEXT,
    approved_by TEXT, date TEXT);
CREATE TABLE IF NOT EXISTS deployments (deployment_id TEXT PRIMARY KEY, cell TEXT, sut_id TEXT, sut_version TEXT,
    promotion_id TEXT, date TEXT, action TEXT, status TEXT, previous_deployment_id TEXT);
CREATE INDEX IF NOT EXISTS rr_req ON run_requirements (requirement_id);
CREATE INDEX IF NOT EXISTS runs_tc ON runs (test_case_id, sut_version);
-- latest decided run of every (test case, SUT version, verification level): finished_at, then run_id;
-- mutant runs (decision 25) are never part of it
CREATE VIEW IF NOT EXISTS latest_runs AS
    SELECT r.* FROM runs r
    WHERE r.verdict IS NOT NULL AND r.test_case_id IS NOT NULL AND r.mutant_id IS NULL
      AND NOT EXISTS (SELECT 1 FROM runs r2
                      WHERE r2.verdict IS NOT NULL AND r2.test_case_id = r.test_case_id
                        AND COALESCE(r2.sut_version, '') = COALESCE(r.sut_version, '')
                        AND COALESCE(r2.verification_level, '') = COALESCE(r.verification_level, '')
                        AND (COALESCE(r2.finished_at, '') > COALESCE(r.finished_at, '')
                             OR (COALESCE(r2.finished_at, '') = COALESCE(r.finished_at, '') AND r2.run_id > r.run_id)));
"""

QUERIES = {
    "matrix": (
        "TRC-04: requirement x test case x SUT version (latest run of each test case per SUT version)",
        "SELECT rr.requirement_id, l.test_case_id, l.sut_version, l.requirements_set_version, l.verification_level, rr.outcome, "
        "rr.outcome_fail_cause, l.verdict AS test_case_verdict, l.run_id, l.submission_id "
        "FROM latest_runs l JOIN run_requirements rr ON rr.run_id = l.run_id "
        "ORDER BY rr.requirement_id, l.test_case_id, l.sut_version"),
    "tests-for-requirement": (
        "TRC-05: which test cases verify requirement ? (with their latest run per SUT version)",
        "SELECT rr.requirement_id, l.test_case_id, l.function, l.sut_version, rr.outcome, l.verdict, l.run_id, "
        "l.submission_id FROM run_requirements rr JOIN latest_runs l ON l.run_id = rr.run_id "
        "WHERE rr.requirement_id = ? ORDER BY l.sut_version, l.test_case_id"),
    "failing-requirements": (
        "TRC-05: which requirements FAIL (SUT-caused) in SUT version ? (latest runs; STALE via 'report')",
        "SELECT DISTINCT rr.requirement_id, l.test_case_id, l.run_id, l.reason FROM latest_runs l "
        "JOIN run_requirements rr ON rr.run_id = l.run_id "
        "WHERE l.sut_version = ? AND rr.outcome = 'FAIL' AND rr.outcome_fail_cause = 'sut' "
        "ORDER BY rr.requirement_id"),
    "defect-closure": (
        "TRC-05: defect ? -> patch -> SUT version that lists it in fixes -> that version's verdicts",
        "SELECT d.defect_id, d.requirement_id, d.test_case_id, d.run_id AS found_in_run, d.sut_version AS found_in, "
        "p.patch_id, p.status AS patch_status, f.version AS fixed_in, l.run_id AS run_in_fixed_version, "
        "l.verdict, rr.outcome FROM defects d LEFT JOIN patches p ON p.defect_id = d.defect_id "
        "LEFT JOIN sut_fixes f ON f.defect_id = d.defect_id "
        "LEFT JOIN latest_runs l ON l.sut_version = f.version AND l.test_case_id = d.test_case_id "
        "LEFT JOIN run_requirements rr ON rr.run_id = l.run_id AND rr.requirement_id = d.requirement_id "
        "WHERE d.defect_id = ?"),
    "deployment-evidence": (
        "TRC-05 / AT-08: deployment ? -> promotion -> RC -> SUT version -> runs -> evidence -> QCR",
        "SELECT dp.deployment_id, dp.cell, dp.sut_version, pr.promotion_id, pr.approved_by, rc.rc_id, "
        "l.run_id, l.test_case_id, l.verdict, rr.requirement_id, rr.outcome, e.name AS evidence, e.sha256 "
        "FROM deployments dp LEFT JOIN promotions pr ON pr.promotion_id = dp.promotion_id "
        "LEFT JOIN rc_reports rc ON rc.rc_id = pr.rc_id "
        "LEFT JOIN latest_runs l ON l.sut_version = rc.sut_version "
        "LEFT JOIN run_requirements rr ON rr.run_id = l.run_id "
        "LEFT JOIN evidence e ON e.run_id = l.run_id AND e.name IN ('robot.mcap', 'metrics.json', 'verdict.json') "
        "WHERE dp.deployment_id = ? ORDER BY rr.requirement_id, l.test_case_id, e.name"),
    "promotion-evidence": (
        "PRM -> RC -> SUT version -> runs the RC report lists -> requirement outcomes -> evidence -> QCR (promotion ?)",
        "SELECT pr.promotion_id, pr.approved_by, pr.date, rc.rc_id, rc.sut_version, l.run_id, l.test_case_id, "
        "l.requirements_set_version, l.verdict, rr.requirement_id, rr.outcome, e.name AS evidence, e.sha256 "
        "FROM promotions pr JOIN rc_reports rc ON rc.rc_id = pr.rc_id "
        "LEFT JOIN rc_runs x ON x.rc_id = rc.rc_id LEFT JOIN runs l ON l.run_id = x.run_id "
        "LEFT JOIN run_requirements rr ON rr.run_id = l.run_id "
        "LEFT JOIN evidence e ON e.run_id = l.run_id AND e.name IN ('robot.mcap', 'metrics.json', 'verdict.json') "
        "WHERE pr.promotion_id = ? ORDER BY rr.requirement_id, l.test_case_id, e.name"),
    "model-of-test-case": (
        "which model generated test case ?",
        "SELECT r.test_case_id, r.run_id, s.submission_id, s.provider, s.model, s.model_version, s.temperature, "
        "s.generated_at FROM runs r JOIN submissions s ON s.submission_id = r.submission_id "
        "WHERE r.test_case_id = ? ORDER BY r.run_id"),
    "model-pass-rate": (
        "share of PASS test case runs per model (latest runs)",
        "SELECT s.provider, s.model, COUNT(*) AS runs, SUM(l.verdict = 'PASS') AS passed, "
        "ROUND(100.0 * SUM(l.verdict = 'PASS') / COUNT(*), 1) AS pass_pct "
        "FROM latest_runs l JOIN submissions s ON s.submission_id = l.submission_id GROUP BY s.provider, s.model"),
    "requirements-without-tests": (
        "requirements of set ? that no test case is linked to",
        "SELECT q.id, q.version, q.text FROM requirements q WHERE q.set_version = ? "
        "AND NOT EXISTS (SELECT 1 FROM run_requirements rr WHERE rr.requirement_id = q.id) ORDER BY q.id"),
    "inconclusive-runs": (
        "runs whose verdict is INCONCLUSIVE, with the reason",
        "SELECT run_id, test_case_id, sut_version, twin, reason FROM runs WHERE verdict = 'INCONCLUSIVE' "
        "ORDER BY run_id DESC"),
    "contradictions": (
        "VRD-05: runs whose assertion and robot evaluation disagree (human review)",
        "SELECT run_id, test_case_id, sut_version, assertion, robot_evaluation, verdict, fail_cause, reason "
        "FROM runs WHERE contradiction = 1 ORDER BY run_id DESC"),
    "evidence-of-run": (
        "evidence files of run ? with sha256",
        "SELECT name, path, sha256, size_bytes FROM evidence WHERE run_id = ? ORDER BY name"),
    "checks-of-run": (
        "checks of run ? (measured value, threshold, unit, PASS/FAIL, fail_cause)",
        "SELECT requirement_id, source, metric, actual, operator, threshold, unit, clock, passed, fail_cause, error "
        "FROM checks WHERE run_id = ? ORDER BY idx"),
    "suite-duration": (
        "NFR-01: full suite time per submission (first start to last finish of its runs)",
        "SELECT submission_id, COUNT(*) AS runs, MIN(started_at) AS first_start, MAX(finished_at) AS last_finish "
        "FROM runs WHERE submission_id IS NOT NULL AND mutant_id IS NULL GROUP BY submission_id "
        "ORDER BY submission_id DESC"),
    "sut-history": (
        "SUT versions, what they fix and their predecessor",
        "SELECT s.sut_id, s.version, s.previous_version, s.source_sha256, s.released_at, "
        "GROUP_CONCAT(f.defect_id) AS fixes FROM sut_releases s LEFT JOIN sut_fixes f "
        "ON f.sut_id = s.sut_id AND f.version = s.version WHERE COALESCE(s.kind, 'release') = 'release' "
        "GROUP BY s.sut_id, s.version ORDER BY s.released_at"),
    "mutants": (
        "Decision 25: mutant SUT versions and their outcome (never part of a requirement decision)",
        "SELECT m.mutant_id, m.sut_version, m.base_version, m.mutation_type, m.outcome, m.killed_by, m.run_ids "
        "FROM mutants m ORDER BY m.mutant_id"),
    "local-regressions": (
        "K3: submissions built by `trace regress` (origin ifarlab_local; local trial only) and what they re-send",
        "SELECT submission_id, regression_of, sut_version, code_sha256, original_filename FROM submissions "
        "WHERE origin = 'ifarlab_local' ORDER BY submission_id"),
    "rejected": (
        "REJECTED submissions with reasons",
        "SELECT submission_id, original_filename, checked_at, reasons FROM rejections ORDER BY checked_at DESC"),
}


INDEX_SCHEMA = 5          # raise when SCHEMA changes: an older index is rebuilt from the archive


def connect(cfg, _rebuilding=False):
    os.makedirs(os.path.dirname(cfg["index_path"]), exist_ok=True)
    existed = os.path.exists(cfg["index_path"])
    db = sqlite3.connect(cfg["index_path"], timeout=60)
    db.row_factory = sqlite3.Row
    if existed and not _rebuilding and db.execute("PRAGMA user_version").fetchone()[0] != INDEX_SCHEMA:
        db.close()
        rebuild(cfg)               # the archive is the source; the index is only a cache
        return connect(cfg, True)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    db.execute("PRAGMA user_version = %d" % INDEX_SCHEMA)
    return db


def _j(x):
    return None if x is None else json.dumps(x, ensure_ascii=False, sort_keys=True)


def add_requirements_file(db, path):
    with open(path, "rb") as f:
        raw = f.read()
    doc = json.loads(raw)
    sv = doc["requirements_set_version"]
    db.execute("INSERT OR IGNORE INTO requirement_sets VALUES (?,?,?)", (sv, path, archive.sha256_bytes(raw)))
    for r in doc["requirements"]:
        db.execute("INSERT OR REPLACE INTO requirements VALUES (?,?,?,?,?,?,?,?)",
                   (sv, r["id"], r["version"], r["type"], r.get("priority"), r["text"], _j(r.get("acceptance")),
                    r.get("expected_outcome")))


def _regression_of_submission(x):
    """K3 form {submission_id, runs} -> submission_id; the 23-Nov form was a bare run_id
    (regression written straight into a run folder): no submission to name."""
    return x.get("submission_id") if isinstance(x, dict) else None


def _add_run(db, rf):
    run_id = rf.run_id
    for table in ("runs", "run_requirements", "checks", "metrics", "evidence"):
        db.execute("DELETE FROM %s WHERE run_id = ?" % table, (run_id,))
    env = rf.read_json("env.json") if rf.exists("env.json") else {}
    man = rf.read_json("manifest.json") if rf.exists("manifest.json") else None
    adm = rf.read_json("admission.json") if rf.exists("admission.json") else {}
    job = rf.read_json("job.json") if rf.exists("job.json") else {}
    v = rf.read_json("verdict.json") if rf.exists("verdict.json") else None
    if v is not None and "engine_version" not in v:
        v = None                                     # 18-Nov format (pre-final): not indexed as a verdict
    if man and not job.get("mutant_id"):       # a mutant run re-uses an admitted submission's manifest
        g, cq = man["generation"], man["code_quality"]
        sref = man.get("sut") or {}
        db.execute("INSERT OR REPLACE INTO submissions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (man["submission_id"], man["code_sha256"], man.get("original_filename"),
                    g.get("provider"), g.get("model"), g.get("model_version"), g.get("temperature"),
                    g.get("prompt_sha256"), g.get("generated_at"), man["requirements_set_version"],
                    man["contract_sha256"], sref.get("sut_id"), sref.get("version"),
                    cq.get("validator"), cq.get("lint"), cq.get("verdict"),
                    adm.get("origin") or "inbox", _regression_of_submission(adm.get("regression_of"))))
    if rf.exists("requirements.json"):
        add_requirements_file(db, rf.p("requirements.json"))
    dl = rf.delivery()
    sut = (v or {}).get("sut") or env.get("sut") or job.get("sut") or {}
    db.execute("INSERT INTO runs VALUES (%s)" % ",".join("?" * 32), (
        run_id, man["submission_id"] if man else None, job.get("test_case_id"),
        (v or {}).get("test_case_version"), job.get("function") or (v or {}).get("function"),
        env.get("mode") or ("manifest" if man else "legacy"), adm.get("original_filename"),
        sut.get("sut_id"), sut.get("version"), env.get("twin"), env.get("exit_code"), env.get("started_at"),
        env.get("finished_at"), (v or {}).get("validity"), (v or {}).get("verdict"), (v or {}).get("fail_cause"),
        int(bool((v or {}).get("contradiction"))), (v or {}).get("assertion"), (v or {}).get("robot_evaluation"),
        (v or {}).get("code_quality"), (v or {}).get("reason"), (v or {}).get("verification_level"),
        (v or {}).get("twin_config_version"), (v or {}).get("twin_config_sha256"),
        (v or {}).get("harness_image_digest"), (v or {}).get("rule_set_version"),
        int(bool(env.get("evidence_complete"))) if env else None, dl["status"] if dl else None, rf.path, _j(v),
        (v or {}).get("requirements_set_version"), job.get("mutant_id")))
    if v and not job.get("mutant_id"):
        for rid in v.get("linked_requirements", []):
            outcome, cause, _why = ve.requirement_outcome(v, rid) if v.get("verdict") else (None, None, None)
            db.execute("INSERT INTO run_requirements VALUES (?,?,?,?,?)",
                       (run_id, rid, v.get("requirement_versions", {}).get(rid), outcome, cause))
    if v:
        for i, c in enumerate(v.get("checks", [])):
            db.execute("INSERT INTO checks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, i, c.get("requirement_id"), c.get("source"), c["metric"], _j(c.get("actual")),
                        c.get("operator"), _j(c.get("threshold")), c.get("unit"), c.get("clock"),
                        None if c.get("passed") is None else int(c["passed"]), c.get("fail_cause"), c.get("error")))
    if rf.exists("metrics.json"):
        m = rf.read_json("metrics.json")
        for x in m.get("measurements", []):
            db.execute("INSERT INTO metrics VALUES (?,?,?,?,?,?,?,?,?)",
                       (run_id, x.get("test_case_id"), x["metric"], x.get("clock"), _j(x.get("value")), x.get("unit"),
                        x.get("source"), x.get("status"), x.get("note")))
    sums = rf.sums()
    for name in rf.files():
        db.execute("INSERT INTO evidence VALUES (?,?,?,?,?)",
                   (run_id, name, "runs/%s/%s" % (run_id, name), sums.get(name), os.path.getsize(rf.p(name))))


def add_run(cfg, rf):
    db = connect(cfg)
    with db:
        _add_run(db, rf)
    db.close()


def _add_rejection(db, folder):
    with open(os.path.join(folder, "admission.json"), encoding="utf-8") as f:
        a = json.load(f)
    dl = None
    if os.path.exists(os.path.join(folder, "delivery.json")):
        with open(os.path.join(folder, "delivery.json"), encoding="utf-8") as f:
            dl = json.load(f).get("status")
    db.execute("INSERT OR REPLACE INTO rejections VALUES (?,?,?,?,?,?,?)",
               (os.path.basename(folder), a.get("submission_id"), a.get("original_filename"), _j(a.get("reasons")),
                _j(a.get("checks")), a.get("checked_at"), dl))


def add_rejection(cfg, folder):
    db = connect(cfg)
    with db:
        _add_rejection(db, folder)
    db.close()


def _add_sut_release(db, doc):
    db.execute("INSERT OR REPLACE INTO sut_releases VALUES (?,?,?,?,?,?,?,?,?,?)",
               (doc["sut_id"], doc["version"], doc.get("commit"), doc["source_sha256"], doc.get("previous_version"),
                doc.get("released_at"), doc.get("requirements_set_version"),
                doc.get("kind") or "release",          # no kind = release (records before 2026-11-24)
                doc.get("base_version"), doc.get("mutant_id")))
    for d in doc.get("fixes", []):
        db.execute("INSERT OR IGNORE INTO sut_fixes VALUES (?,?,?)", (doc["sut_id"], doc["version"], d))


def add_sut_release(cfg, doc):
    db = connect(cfg)
    with db:
        _add_sut_release(db, doc)
    db.close()


def _add_record(db, kind, rid, doc, sha):
    db.execute("INSERT OR REPLACE INTO records VALUES (?,?,?,?)", (kind, rid, sha, _j(doc)))
    if kind == "defect":
        db.execute("INSERT OR REPLACE INTO defects VALUES (?,?,?,?,?,?,?,?)",
                   (doc["defect_id"], doc["sut_version"], doc["requirement_id"], doc["test_case_id"], doc["run_id"],
                    doc.get("severity"), doc["status"], doc.get("proposed_patch")))
    elif kind == "patch":
        db.execute("INSERT OR REPLACE INTO patches VALUES (?,?,?,?)",
                   (doc["patch_id"], doc["defect_id"], doc["status"], doc.get("applied_in_version")))
    elif kind == "rc_report":
        db.execute("INSERT OR REPLACE INTO rc_reports VALUES (?,?,?)", (doc["rc_id"], doc["sut_version"], sha))
        for r in doc.get("run_ids", []):
            db.execute("INSERT OR IGNORE INTO rc_runs VALUES (?,?)", (doc["rc_id"], r))
    elif kind == "promotion":
        db.execute("INSERT OR REPLACE INTO promotions VALUES (?,?,?,?,?)",
                   (doc["promotion_id"], doc["rc_id"], doc["rc_report_sha256"], doc["approved_by"], doc["date"]))
    elif kind == "deployment":
        db.execute("INSERT OR REPLACE INTO deployments VALUES (?,?,?,?,?,?,?,?,?)",
                   (doc["deployment_id"], doc["cell"], doc["sut"]["sut_id"], doc["sut"]["version"],
                    doc.get("promotion_id"), doc["date"], doc["action"], doc["status"],
                    doc.get("previous_deployment_id")))


def add_record(cfg, kind, rid, doc, sha):
    db = connect(cfg)
    with db:
        _add_record(db, kind, rid, doc, sha)
    db.close()


def update_delivery(cfg, run_id, status):
    db = connect(cfg)
    with db:
        db.execute("UPDATE runs SET delivery_status = ? WHERE run_id = ?", (status, run_id))
    db.close()


def rebuild(cfg):
    """Drop and rebuild the index from the archive. Returns the number of runs indexed."""
    if os.path.exists(cfg["index_path"]):
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(cfg["index_path"] + suffix):
                os.remove(cfg["index_path"] + suffix)
    db = connect(cfg, _rebuilding=True)
    try:
        _fill(cfg, db)
    except Exception:
        db.close()
        for suffix in ("", "-wal", "-shm"):     # never leave a half-built index that looks current
            if os.path.exists(cfg["index_path"] + suffix):
                os.remove(cfg["index_path"] + suffix)
        raise
    n = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    db.close()
    return n


def _fill(cfg, db):
    from . import records, sut as sut_mod
    with db:
        for rf in archive.iter_runs(cfg["runs_root"]):
            _add_run(db, rf)
        if os.path.isdir(cfg["rejected_root"]):
            for d in sorted(os.listdir(cfg["rejected_root"])):
                if os.path.exists(os.path.join(cfg["rejected_root"], d, "admission.json")):
                    _add_rejection(db, os.path.join(cfg["rejected_root"], d))
        if os.path.isdir(cfg["requirements_archive"]):
            for fn in sorted(os.listdir(cfg["requirements_archive"])):
                if fn.endswith(".json"):
                    add_requirements_file(db, os.path.join(cfg["requirements_archive"], fn))
        for doc in sut_mod.list_versions(cfg):
            _add_sut_release(db, doc)
        for kind, rid, doc, sha in records.iter_records(cfg):
            _add_record(db, kind, rid, doc, sha)
        from . import mutant
        for doc in mutant.results(cfg):
            _add_mutant(db, doc)


# --------------------------------------------------------------------------- reports

def current_requirements(cfg):
    p = cfg["requirements_path"]
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def results(db, sut_version=None):
    q = "SELECT verdict_json FROM runs WHERE verdict_json IS NOT NULL AND verdict IS NOT NULL"
    args = ()
    if sut_version is not None:
        q += " AND sut_version = ?"
        args = (sut_version,)
    return [json.loads(r[0]) for r in db.execute(q, args)]


def current_identity(cfg, db, sut_ref):
    """Today's identity for STALE: contract, twin_config + image of that SUT version,
    rule set, and the newest test_case_version submitted for every test case."""
    from . import twin_config as tcfg
    tc_doc = tcfg.current_for(cfg, sut_ref) if sut_ref else None
    tcv = {}
    for row in db.execute("SELECT test_case_id, test_case_version, finished_at FROM runs "
                          "WHERE test_case_version IS NOT NULL ORDER BY finished_at, run_id"):
        tcv[row[0]] = row[1]
    return {"contract_sha256": archive.sha256_file(cfg["contract_path"]),
            "twin_config_sha256": tc_doc["twin_config_sha256"] if tc_doc else None,
            "harness_image_digest": tc_doc["harness_image"]["digest"] if tc_doc else None,
            "rule_set_version": cfg["rule_set_version"], "test_case_versions": tcv}


def semver_key(v):
    core, _, pre = (v or "").partition("-")
    nums = []
    for x in core.split("."):
        nums.append(int(x) if x.isdigit() else -1)
    return (nums, pre == "", pre)          # a pre-release sorts before its release


def sut_versions(db):
    """SUT versions (releases, not mutants) that have runs, in SemVer order (1.2.0 before 1.10.0)."""
    return sorted((r[0] for r in db.execute(
        "SELECT DISTINCT sut_version FROM runs WHERE sut_version IS NOT NULL AND mutant_id IS NULL "
        "AND sut_version NOT IN (SELECT version FROM sut_releases WHERE kind = 'mutant')")), key=semver_key)


def _add_mutant(db, doc):
    db.execute("INSERT OR REPLACE INTO mutants VALUES (?,?,?,?,?,?,?,?,?)",
               (doc["mutant_id"], doc["sut"]["version"], doc["base_version"], doc.get("mutation_type"),
                doc["outcome"], _j(doc["run_ids"]), _j(doc.get("killed_by", [])), doc.get("request_sha256"),
                doc.get("decided_at")))


def add_mutant(cfg, doc):
    db = connect(cfg)
    with db:
        _add_mutant(db, doc)
    db.close()


def previous_version(db, sut_id, version):
    r = db.execute("SELECT previous_version FROM sut_releases WHERE sut_id = ? AND version = ?",
                   (sut_id, version)).fetchone()
    return r[0] if r else None


def requirement_report(cfg, sut_version, db=None, requirements_doc=None):
    """verdict_engine.requirement_report for one SUT version (requirements, regressions
    against the previous version, ratios) with today's identity."""
    own = db is None
    db = db or connect(cfg)
    try:
        reqs = requirements_doc or current_requirements(cfg)
        if reqs is None:
            return None
        sut_id = cfg["sut"]["sut_id"]
        prev = previous_version(db, sut_id, sut_version)
        reg = db.execute("SELECT source_sha256 FROM sut_releases WHERE sut_id = ? AND version = ?",
                         (sut_id, sut_version)).fetchone()
        ref = {"sut_id": sut_id, "version": sut_version, "source_sha256": reg[0] if reg else None}
        query = {"sut_version": sut_version, "previous_sut_version": prev, "verification_level": "twin",
                 "current": current_identity(cfg, db, ref),
                 "requirements_set_version": reqs["requirements_set_version"],
                 "targets": dict(cfg.get("report_targets") or {})}
        if prev:
            preg = db.execute("SELECT source_sha256 FROM sut_releases WHERE sut_id = ? AND version = ?",
                              (sut_id, prev)).fetchone()
            query["previous_current"] = current_identity(
                cfg, db, {"sut_id": sut_id, "version": prev, "source_sha256": preg[0] if preg else None})
        return ve.requirement_report(reqs, results(db), query)
    finally:
        if own:
            db.close()


def repeat_stats(cfg, test_case_id, sut_version=None, db=None):
    """NFR-03: per metric (and clock) mean, sd, range and coefficient of variation over all
    decided runs of one test case (optionally one SUT version). No seed is involved: the
    twin runs as it is; this measures how much the same test case varies between runs."""
    import statistics
    own = db is None
    db = db or connect(cfg)
    try:
        q = ("SELECT r.run_id, r.verdict, m.metric, m.clock, m.value FROM runs r JOIN metrics m ON m.run_id = r.run_id "
             "WHERE r.test_case_id = ? AND r.verdict IS NOT NULL AND m.status = 'measured'")
        args = [test_case_id]
        if sut_version:
            q += " AND r.sut_version = ?"
            args.append(sut_version)
        vals, runs = {}, {}
        for run_id, verdict, metric, clock, value in db.execute(q, args):
            runs[run_id] = verdict
            v = json.loads(value)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals.setdefault((metric, clock), []).append(v)
        out = []
        for (metric, clock), xs in sorted(vals.items()):
            mean = statistics.mean(xs)
            sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
            out.append({"metric": metric, "clock": clock, "n": len(xs), "mean": round(mean, 6), "sd": round(sd, 6),
                        "min": min(xs), "max": max(xs), "range": round(max(xs) - min(xs), 6),
                        "cv": round(sd / mean, 6) if mean else None})
        return {"test_case_id": test_case_id, "sut_version": sut_version, "runs": dict(sorted(runs.items())),
                "metrics": out}
    finally:
        if own:
            db.close()


def chain_markdown(chain):
    """AT-08: the whole chain of one deployment as one Markdown report."""
    def mock(kind):
        doc = ((chain.get("records") or {}).get(kind) or {}).get("doc") or {}
        text = " ".join(str(doc.get(k, "")) for k in ("note", "cell", "approved_by", "symptom"))
        return " **MOCK**" if "MOCK" in text else ""
    d, p, rc = chain["deployment"], chain["promotion"], chain["rc_report"]
    rel = chain.get("sut_release") or {}
    L = ["# Zincir raporu: %s (AT-08)" % d["deployment_id"], "",
         "DEP → PRM → RC → SUT sürümü → gereksinim kararları → koşular → kanıt → QCR. Kaynak: IFARLAB indeksi ve arşivi.", "",
         "| Halka | Kayıt |", "|---|---|",
         "| Kurulum (DEP)%s | %s, hücre %s, SUT %s, %s, durum `%s`, tarih %s |" % (
             mock("deployment"), d["deployment_id"], d["cell"], d["sut_version"], d["action"], d["status"], d["date"]),
         "| Terfi (PRM)%s | %s |" % (mock("promotion"), ("%s, onaylayan %s, %s, RC rapor sha256 `%s…`" % (
             p["promotion_id"], p["approved_by"], p["date"], p["rc_report_sha256"][:16])) if p else "yok"),
         "| Sürüm adayı (RC)%s | %s |" % (mock("rc_report"), ("%s, SUT %s, kayıt sha256 `%s…`; PRM ile eşleşme: %s" % (
             rc["rc_id"], rc["sut_version"], rc["sha256"][:16], "evet" if chain["rc_matches_promotion"] else "**HAYIR**")) if rc else "yok"),
         "| SUT sürümü | %s, source_sha256 `%s…`, önceki %s, düzelttiği hatalar: %s |" % (
             chain["sut_version"], (rel.get("source_sha256") or "?")[:16], rel.get("previous_version") or "—",
             ", ".join(chain.get("fixes") or []) or "—"), ""]
    r = chain.get("ratios") or {}
    L += ["## Gereksinim kararları (QCR seti %s, twin)" % chain.get("requirements_set_version"), "",
          "Kapsama %s/%s, doğrulama %s/%s, kabul kriteri kapsaması %s/%s. Kararlar bugünkü kimlikle (twin_config, "
          "sözleşme, image) hesaplanır; sonradan değişen bir halka STALE gösterir." % (
              r.get("covered"), r.get("requirements_total"), r.get("passed"), r.get("requirements_total"),
              r.get("acceptance_checked"), r.get("acceptance_total")), "",
          "| QCR | Karar | Gerekçe |", "|---|---|---|"]
    for q in chain["requirements"]:
        L.append("| %s | %s | %s |" % (q["requirement_id"], q["status"], q["reason"].replace("|", "/")))
    L += ["", "## Koşular ve kanıt (%s)" % chain["runs_source"], "",
          "| Koşu | Test case | Karar | QCR sonuçları | Kanıt (sha256) |", "|---|---|---|---|---|"]
    for x in chain["runs"]:
        ev = "<br>".join("`%s` %s…" % (e["name"], (e["sha256"] or "?")[:12]) for e in x["evidence"])
        qs = ", ".join("%s %s" % (q["requirement_id"], q["outcome"]) for q in x.get("requirements", []))
        L.append("| %s | %s | %s%s | %s | %s |" % (x["run_id"], x["test_case_id"], x["verdict"],
                                                  (" [%s]" % x["fail_cause"]) if x.get("fail_cause") else "", qs, ev))
    L += ["", "Kanıt dosyaları IFARLAB arşivinde: `runs/<run_id>/`; sha256'ları her koşunun `SHA256SUMS` dosyasında.", ""]
    return "\n".join(L)


def deployment_chain(cfg, deployment_id, db=None):
    """AT-08: one report from a deployment back to the QCRs (DEP -> PRM -> RC -> SUT version
    -> requirement decisions -> runs -> evidence)."""
    own = db is None
    db = db or connect(cfg)
    try:
        dep = db.execute("SELECT * FROM deployments WHERE deployment_id = ?", (deployment_id,)).fetchone()
        if dep is None:
            return None
        dep = dict(dep)
        prm = db.execute("SELECT * FROM promotions WHERE promotion_id = ?", (dep["promotion_id"],)).fetchone()
        rc = db.execute("SELECT * FROM rc_reports WHERE rc_id = ?", (prm["rc_id"],)).fetchone() if prm else None
        rc = dict(rc) if rc else None
        sut_v = dep["sut_version"]
        rep = requirement_report(cfg, sut_v, db)
        # the runs the RC report is based on; without such a list, the latest runs of the current QCR set
        if rc is not None and db.execute("SELECT COUNT(*) FROM rc_runs WHERE rc_id = ?", (rc["rc_id"],)).fetchone()[0]:
            runs = [dict(r) for r in db.execute(
                "SELECT l.run_id, l.test_case_id, l.verdict, l.fail_cause, l.submission_id, l.requirements_set_version "
                "FROM rc_runs x JOIN runs l ON l.run_id = x.run_id WHERE x.rc_id = ? ORDER BY l.test_case_id", (rc["rc_id"],))]
            runs_source = "listed by %s" % rc["rc_id"]
        else:
            cur = (current_requirements(cfg) or {}).get("requirements_set_version")
            runs = [dict(r) for r in db.execute(
                "SELECT run_id, test_case_id, verdict, fail_cause, submission_id, requirements_set_version FROM latest_runs "
                "WHERE sut_version = ? AND requirements_set_version = ? ORDER BY test_case_id", (sut_v, cur))]
            runs_source = "latest runs of SUT %s under the current QCR set" % sut_v
        for r in runs:
            r["requirements"] = [dict(x) for x in db.execute(
                "SELECT requirement_id, outcome, outcome_fail_cause FROM run_requirements WHERE run_id = ? ORDER BY requirement_id",
                (r["run_id"],))]
        for r in runs:
            r["evidence"] = [dict(e) for e in db.execute(
                "SELECT name, path, sha256 FROM evidence WHERE run_id = ? AND name IN "
                "('robot.mcap', 'metrics.json', 'verdict.json', 'junit.xml') ORDER BY name", (r["run_id"],))]
        recs = {}
        for kind, rid in (("deployment", deployment_id), ("promotion", prm["promotion_id"] if prm else None),
                          ("rc_report", rc["rc_id"] if rc else None)):
            row = db.execute("SELECT json, sha256 FROM records WHERE kind = ? AND id = ?", (kind, rid)).fetchone() if rid else None
            recs[kind] = {"doc": json.loads(row[0]), "sha256": row[1]} if row else None
        sut_row = db.execute("SELECT * FROM sut_releases WHERE version = ?", (sut_v,)).fetchone()
        return {"deployment": dep, "promotion": dict(prm) if prm else None, "rc_report": dict(rc) if rc else None,
                "rc_matches_promotion": bool(prm and rc and prm["rc_report_sha256"] == rc["sha256"]),
                "sut_version": sut_v, "sut_release": dict(sut_row) if sut_row else None,
                "fixes": [r[0] for r in db.execute("SELECT defect_id FROM sut_fixes WHERE version = ?", (sut_v,))],
                "requirements_set_version": (rep or {}).get("requirements_set_version"),
                "requirements": rep["requirements"] if rep else [],
                "ratios": rep["ratios"] if rep else None, "runs": runs, "runs_source": runs_source, "records": recs}
    finally:
        if own:
            db.close()
