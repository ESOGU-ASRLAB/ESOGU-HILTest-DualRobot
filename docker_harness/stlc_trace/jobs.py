"""Persistent run queue: one job = one test case run (decision 10).

SQLite at cfg["queue_path"] (WAL, every transition in one IMMEDIATE transaction), so
jobs survive a restart of the host or of the dispatcher. States:

    pending  -> running (claimed, twin assigned) -> done
    running whose worker died -> done as INCONCLUSIVE by recover() (never re-run)

The queue only schedules; the run's record of truth is runs/<run_id>/.
"""
import json
import os
import sqlite3

from . import archive

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    run_id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL,
    submission_id TEXT,
    test_case_id TEXT,
    function TEXT,
    sut_id TEXT,
    sut_version TEXT,
    code_path TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending', 'running', 'done')),
    twin INTEGER,
    pid INTEGER,
    enqueued_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    exit_code INTEGER,
    verdict TEXT,
    note TEXT
);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state, seq);
"""


def connect(cfg):
    os.makedirs(os.path.dirname(cfg["queue_path"]), exist_ok=True)
    db = sqlite3.connect(cfg["queue_path"], timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    cols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
    if "pin_twin" not in cols:           # K7: a golden run is pinned to its twin
        try:
            db.execute("ALTER TABLE jobs ADD COLUMN pin_twin INTEGER")
        except sqlite3.OperationalError:
            pass                          # added by a concurrent connection
    return db


def enqueue(cfg, job):
    """job: run_id, submission_id, test_case_id, function, sut_id, sut_version, code_path."""
    db = connect(cfg)
    db.execute("BEGIN IMMEDIATE")
    try:
        seq = db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM jobs").fetchone()[0]
        db.execute("INSERT INTO jobs (run_id, seq, submission_id, test_case_id, function, sut_id, sut_version, "
                   "code_path, state, enqueued_at, pin_twin) VALUES (?,?,?,?,?,?,?,?, 'pending', ?, ?)",
                   (job["run_id"], seq, job.get("submission_id"), job.get("test_case_id"), job.get("function"),
                    job.get("sut_id"), job.get("sut_version"), job["code_path"], archive.now_iso(),
                    job.get("pin_twin")))
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return seq


def get(cfg, run_id):
    r = connect(cfg).execute("SELECT * FROM jobs WHERE run_id = ?", (run_id,)).fetchone()
    return dict(r) if r else None


def list_jobs(cfg, states=("pending", "running"), limit=500):
    q = "SELECT * FROM jobs WHERE state IN (%s) ORDER BY seq LIMIT ?" % ",".join("?" * len(states))
    return [dict(r) for r in connect(cfg).execute(q, tuple(states) + (limit,))]


def claim(cfg, run_id, twin, pid=None):
    """pending -> running for this run on this twin. False if someone else took it."""
    db = connect(cfg)
    db.execute("BEGIN IMMEDIATE")
    cur = db.execute("UPDATE jobs SET state='running', twin=?, pid=?, started_at=? WHERE run_id=? AND state='pending'",
                     (twin, pid, archive.now_iso(), run_id))
    db.execute("COMMIT")
    return cur.rowcount == 1


def claim_next(cfg, twin, pid=None, run_ids=None):
    """Oldest pending job (optionally only among run_ids) -> running on twin. Returns the job or None."""
    db = connect(cfg)
    db.execute("BEGIN IMMEDIATE")
    try:
        if run_ids:
            q = "SELECT run_id FROM jobs WHERE state='pending' AND run_id IN (%s) ORDER BY seq LIMIT 1" % \
                ",".join("?" * len(run_ids))
            row = db.execute(q, tuple(run_ids)).fetchone()
        else:
            row = db.execute("SELECT run_id FROM jobs WHERE state='pending' ORDER BY seq LIMIT 1").fetchone()
        if row is None:
            db.execute("COMMIT")
            return None
        db.execute("UPDATE jobs SET state='running', twin=?, pid=?, started_at=? WHERE run_id=?",
                   (twin, pid, archive.now_iso(), row[0]))
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return get(cfg, row[0])


def set_pid(cfg, run_id, pid):
    connect(cfg).execute("UPDATE jobs SET pid=? WHERE run_id=?", (pid, run_id))


def finish(cfg, run_id, exit_code=None, verdict=None, note=None):
    connect(cfg).execute("UPDATE jobs SET state='done', finished_at=?, exit_code=?, verdict=?, "
                         "note=COALESCE(?, note) WHERE run_id=?",
                         (archive.now_iso(), exit_code, verdict, note, run_id))


def release(cfg, run_id, note=None):
    """running -> pending (the job never started: e.g. the twin was taken)."""
    connect(cfg).execute("UPDATE jobs SET state='pending', twin=NULL, pid=NULL, started_at=NULL, "
                         "note=COALESCE(?, note) WHERE run_id=? AND state='running'", (note, run_id))


def dumps_job(job):
    return json.dumps(job, sort_keys=True)
