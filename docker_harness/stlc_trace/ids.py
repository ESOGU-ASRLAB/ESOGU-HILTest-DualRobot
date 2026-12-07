"""One identity registry for every archive root on this machine (2026-11-25).

run_id (R-YYYYMMDD-NNNN) and IFARLAB-made submission_id (S-YYYY-MM-DD-NNNN) are never
issued twice, not even in two different roots (production ~/stlc_runs/runs, the trial and
demonstration roots, the golden-run archive). Every issued or seen id is recorded in one
SQLite file; the next number of a day continues from the LARGEST number ever used on that
day in any root.

    registry   $STLC_ID_REGISTRY, else ~/stlc_runs/.ids/ids.sqlite (one per machine, shared
               by every root; a root's stlc_trace.json cannot move it)
    seeding    on first use (and with `python3 -m stlc_trace ids seed`) every known root is
               scanned: ~/stlc_runs/runs|submissions|rejected, the roots named by every
               ~/stlc_runs/*/stlc_trace.json, the golden archive ~/stlc_runs/twin_health/archive.
               Folders created later in a root without going through the registry are
               picked up by allocate_run_id, which also checks the target folder.

Ranges:
    run_id         one counter per day for every kind of run: verification, regression,
                   mutant AND golden runs (the golden 8xxx range of 24-25 Nov is retired;
                   those ids stay in the registry, so on 2026-11-25 the counter continues
                   after R-20261125-8035)
    submission_id  ASRLab makes its own ids; IFARLAB records every id it takes in. IFARLAB
                   itself makes ids only for local trials (trace regress): the documented
                   range 9001-9999 of the day, so they cannot meet ASRLab's daily sequence
                   (allocate_submission_id(local=True)); local=False continues the
                   ordinary sequence (manual IFARLAB submissions, e.g. demonstrations).
"""
import datetime
import glob
import json
import os
import re
import sqlite3

RUN_RE = re.compile(r"^R-(\d{8})-(\d{4})$")
SUB_RE = re.compile(r"^S-(\d{4}-\d{2}-\d{2})-(\d{4})(?:__|$)")
LOCAL_SUB_START = 9001


class IdError(Exception):
    pass


def registry_path():
    return os.environ.get("STLC_ID_REGISTRY") or os.path.join(os.path.expanduser("~"), "stlc_runs", ".ids",
                                                              "ids.sqlite")


def _connect():
    p = registry_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    db = sqlite3.connect(p, timeout=60, isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS ids (id TEXT PRIMARY KEY, kind TEXT NOT NULL, day TEXT NOT NULL, "
               "num INTEGER NOT NULL, root TEXT, at TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS ids_day ON ids (kind, day, num)")
    db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    if db.execute("SELECT v FROM meta WHERE k = 'seeded'").fetchone() is None and \
            not os.environ.get("STLC_ID_REGISTRY_NO_SEED"):
        db.execute("BEGIN IMMEDIATE")
        try:
            if db.execute("SELECT v FROM meta WHERE k = 'seeded'").fetchone() is None:
                _seed(db, known_roots())
                db.execute("INSERT INTO meta VALUES ('seeded', ?)", (_now(),))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
    return db


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def parse(i):
    m = RUN_RE.match(i)
    if m:
        return "run", m.group(1), int(m.group(2))
    m = SUB_RE.match(i)
    if m:
        return "submission", m.group(1), int(m.group(2))
    return None


def known_roots():
    """[(label, folder)] of every folder that can hold run or submission ids."""
    base = os.path.join(os.path.expanduser("~"), "stlc_runs")
    out = [("production", os.path.join(base, n)) for n in ("runs", "submissions", "rejected")]
    for cfgp in sorted(glob.glob(os.path.join(base, "*", "stlc_trace.json")) +
                       glob.glob(os.path.join(base, "twin_health", "archive", "stlc_trace.json"))):
        try:
            with open(cfgp, encoding="utf-8") as f:
                c = json.load(f)
        except (OSError, ValueError):
            continue
        for k in ("runs_root", "submissions_root", "rejected_root"):
            if c.get(k):
                out.append((os.path.dirname(cfgp), c[k]))
    return out


def _seed(db, roots):
    n = 0
    for label, folder in roots:
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            p = parse(name)
            if p:
                ident = name.split("__")[0]
                cur = db.execute("INSERT OR IGNORE INTO ids VALUES (?,?,?,?,?,?)",
                                 (ident, p[0], p[1], p[2], folder, _now()))
                n += cur.rowcount
    return n


def seed():
    """Scan every known root again (idempotent). Returns the number of new ids."""
    db = _connect()
    db.execute("BEGIN IMMEDIATE")
    try:
        n = _seed(db, known_roots())
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    finally:
        pass
    db.close()
    return n


def note(ident, root=None):
    """Record an id issued elsewhere (an ASRLab submission_id taken in). Returns True when new."""
    p = parse(ident)
    if p is None:
        raise IdError("not an id: %r" % ident)
    db = _connect()
    try:
        return db.execute("INSERT OR IGNORE INTO ids VALUES (?,?,?,?,?,?)",
                          (ident, p[0], p[1], p[2], root, _now())).rowcount == 1
    finally:
        db.close()


def _next(kind, day, root, lo=1, hi=9999, fmt=None, exists=None):
    db = _connect()
    db.execute("BEGIN IMMEDIATE")
    try:
        if kind == "run":
            row = db.execute("SELECT MAX(num) FROM ids WHERE kind = ? AND day = ?", (kind, day)).fetchone()
        else:
            row = db.execute("SELECT MAX(num) FROM ids WHERE kind = ? AND day = ? AND num BETWEEN ? AND ?",
                             (kind, day, lo, hi)).fetchone()
        n = max((row[0] or 0) + 1, lo)
        while True:
            if n > hi:
                raise IdError("no %s id left on %s (range %d-%d)" % (kind, day, lo, hi))
            ident = fmt % (day, n)
            if db.execute("SELECT 1 FROM ids WHERE id = ?", (ident,)).fetchone() is None and \
                    not (exists and exists(ident)):
                break
            n += 1
        db.execute("INSERT INTO ids VALUES (?,?,?,?,?,?)", (ident, kind, day, n, root, _now()))
        db.execute("COMMIT")
        return ident
    except Exception:
        db.execute("ROLLBACK")
        raise
    finally:
        db.close()


def allocate_run_id(runs_root, day=None):
    """Next run_id for any root; the run folder is created (mkdir = the claim in that root)."""
    day = day or datetime.date.today().strftime("%Y%m%d")
    os.makedirs(runs_root, exist_ok=True)
    while True:
        ident = _next("run", day, runs_root, fmt="R-%s-%04d",
                      exists=lambda i: os.path.exists(os.path.join(runs_root, i)))
        try:
            os.mkdir(os.path.join(runs_root, ident))
            return ident
        except FileExistsError:
            continue          # created behind the registry's back: it is recorded now, take the next


def allocate_submission_id(root=None, day=None, local=True):
    """IFARLAB-made submission_id: local=True -> the trial range 9001-9999 of the day."""
    day = day or datetime.date.today().isoformat()
    if local:
        return _next("submission", day, root, LOCAL_SUB_START, 9999, "S-%s-%04d")
    return _next("submission", day, root, 1, LOCAL_SUB_START - 1, "S-%s-%04d")
