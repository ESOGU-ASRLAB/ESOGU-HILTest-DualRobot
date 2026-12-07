"""Regression of the whole suite on a new SUT version (decision 22, FIX-04; K3 2026-11-24).

    python3 -m stlc_trace regress 1.2.0 [--wait] [--again]

In the real flow ASRLab starts a regression: for a new SUT version STLC Manager sends every
test case again as NEW submissions (new submission_id), and IFARLAB admits each one like any
other submission. This command is IFARLAB's LOCAL stand-in for trials and demonstrations
only; it does not skip the admission check:

  * the suite = the latest decided run (finished_at, run_id) of every test case;
  * the submissions holding those runs are chosen so that every test case is covered once
    (greedy: the submission covering most of the remaining test cases first; a submission
    file holds all its test functions, and a file and its manifest are re-sent unchanged);
  * for each one a NEW submission is built: the same code bytes (same code_sha256), the same
    manifest with only `sut` changed (and the new submission_id), file name
    <new submission_id>__<rest of the original name>;
  * the new submission_id is S-<today>-9NNN from the shared id registry (ids.py): the 9xxx
    range keeps IFARLAB-local ids apart from ASRLab's daily sequence, and no id is issued
    twice in any root;
  * it goes through submission.submit() -> admission.admit(): every admission check runs,
    and a manifest of an earlier QCR set, a changed contract ... is REJECTED as it would be
    for ASRLab;
  * provenance is IFARLAB's own record, not the manifest: admission.json carries
    origin = "ifarlab_local" and regression_of = {submission_id, runs: {test_case_id: run_id}};
    each job.json carries regression_of = the run it repeats. Packages of these runs are not
    delivered to ASRLab (delivery.py).

The regression list (PASS in the previous version, FAIL in this one) is computed by the
verdict engine from the runs of the two versions, so it is the same whichever way the runs
came in. A submission whose test cases all have started runs on this version is not sent
again unless again=True (a manual re-run after decisions became STALE).
"""
import json
import os

from . import archive
from . import sut as sut_mod
from . import submission

class RegressionError(Exception):
    pass


def suite(cfg):
    """Latest decided run (finished_at, run_id) of every test case with a manifest.
    Mutant runs (K4) are never part of the suite."""
    best = {}
    for rf in archive.iter_runs(cfg["runs_root"]):
        if not (rf.exists("verdict.json") and rf.exists("manifest.json") and rf.exists("job.json")):
            continue
        if rf.read_json("job.json").get("mutant_id"):
            continue
        v = rf.read_json("verdict.json")
        tc = v.get("test_case_id")
        if not tc or v.get("verdict") is None:
            continue
        key = (v.get("finished_at") or "", rf.run_id)
        if tc not in best or key > best[tc][0]:
            best[tc] = (key, rf, v)
    return {tc: (rf, v) for tc, (_k, rf, v) in sorted(best.items())}


def _runs_on(cfg, tc, sut_version):
    out = []
    for rf in archive.iter_runs(cfg["runs_root"]):
        if not rf.exists("job.json"):
            continue
        j = rf.read_json("job.json")
        if j.get("test_case_id") == tc and (j.get("sut") or {}).get("version") == sut_version:
            out.append(rf.run_id)
    return out


def local_submission_id(cfg, day=None):
    """Next IFARLAB-local S-<day>-9NNN from the shared id registry (ids.py): never issued
    twice, in any root."""
    from . import ids
    try:
        return ids.allocate_submission_id(cfg["submissions_root"], day, local=True)
    except ids.IdError as e:
        raise RegressionError(str(e))


def _choose(cfg, latest, test_case_ids):
    """Submissions to re-send: [(old_sid, manifest, {tc: old run_id})], each test case once."""
    want = {tc for tc in latest if not test_case_ids or tc in test_case_ids}
    holders = {}
    for tc in sorted(want):
        rf, v = latest[tc]
        sid = v.get("submission_id")
        sdir = submission.submission_dir(cfg, sid) if sid else None
        if not sdir or not os.path.exists(os.path.join(sdir, "manifest.json")):
            continue
        if sid not in holders:
            with open(os.path.join(sdir, "manifest.json"), encoding="utf-8") as f:
                man = json.load(f)
            holders[sid] = {"manifest": man, "tcs": {t["test_case_id"]: t.get("test_case_version")
                                                     for t in man["tests"]},
                            "finished": ""}
        holders[sid]["finished"] = max(holders[sid]["finished"], v.get("finished_at") or "")
    remaining, chosen = set(want), []
    while remaining:
        # only a submission whose test case version equals the latest run's may stand in for it
        def covers(sid):
            h = holders[sid]
            return {tc for tc in remaining if tc in h["tcs"]
                    and h["tcs"][tc] == latest[tc][1].get("test_case_version")}
        cands = [sid for sid in holders if covers(sid)]
        if not cands:
            break
        # most test cases first, then the most recent submission (reverse finished), then id
        best = sorted(cands, key=lambda s: (len(covers(s)), holders[s]["finished"], s), reverse=True)[0]
        got = covers(best)
        runs = {}
        for tc in holders[best]["tcs"]:
            if tc in latest and latest[tc][1].get("submission_id") == best:
                runs[tc] = latest[tc][0].run_id
            elif tc in got:
                runs[tc] = latest[tc][0].run_id       # stands in for the latest run of another submission
        chosen.append((best, holders[best]["manifest"], runs))
        remaining -= got
        del holders[best]
    return sorted(chosen, key=lambda c: c[0]), sorted(remaining)


def regress(cfg, sut_version, sut_id=None, test_case_ids=None, again=False, day=None):
    """Re-send the suite as new submissions against sut_version.
    Returns [(test_case_id, new run_id or None, note)]."""
    sut_id = sut_id or cfg["sut"]["sut_id"]
    reg = sut_mod.get(cfg, sut_id, sut_version)
    if reg is None:
        raise RegressionError("SUT %s %s is not registered" % (sut_id, sut_version))
    ref = {"sut_id": sut_id, "version": sut_version, "source_sha256": reg["source_sha256"]}
    latest = suite(cfg)
    chosen, uncovered = _choose(cfg, latest, test_case_ids)
    out = [(tc, None, "no archived submission to re-send") for tc in uncovered]
    staging = os.path.join(cfg["inbox"], "ifarlab_local")
    os.makedirs(staging, exist_ok=True)
    for old_sid, man, runs in chosen:
        tcs = [t["test_case_id"] for t in man["tests"]]
        started = {tc: [r for r in _runs_on(cfg, tc, sut_version)
                        if submission._latest_exit(cfg, r) not in submission.NEVER_STARTED] for tc in tcs}
        if not again and all(started[tc] for tc in tcs):
            out += [(tc, None, "already has run(s) on %s: %s" % (sut_version, " ".join(started[tc]))) for tc in tcs]
            continue
        new_sid = local_submission_id(cfg, day)
        sdir = submission.submission_dir(cfg, old_sid)
        with open(os.path.join(sdir, "code.py"), "rb") as f:
            code = f.read()
        new_man = {k: v for k, v in man.items() if k != "original_filename"}
        new_man["submission_id"] = new_sid
        new_man["sut"] = ref
        rest = (man.get("original_filename") or "").split("__", 1)
        if len(rest) != 2:
            out += [(tc, None, "original file name of %s unknown" % old_sid) for tc in tcs]
            continue
        stem = "%s__%s" % (new_sid, rest[1][:-3] if rest[1].endswith(".py") else rest[1])
        code_path = os.path.join(staging, stem + ".py")
        with open(code_path, "wb") as f:
            f.write(code)
        with open(os.path.join(staging, stem + ".manifest.json"), "w", encoding="utf-8") as f:
            f.write(archive.dumps(new_man))
        res = submission.submit(cfg, code_path, provenance={
            "origin": "ifarlab_local",
            "regression_of": {"submission_id": old_sid, "runs": runs, "sut_version": sut_version}})
        if res["mode"] == "rejected":
            out += [(tc, None, "%s REJECTED: %s" % (new_sid, "; ".join(res.get("reasons") or []))) for tc in tcs]
            continue
        by_tc = {}
        for e in submission.submission_runs(cfg, new_sid):
            if "run_id" in e:
                by_tc[e["test_case_id"]] = e["run_id"]
        for tc in tcs:
            note = "%s (admitted; origin ifarlab_local) re-sends %s" % (new_sid, old_sid)
            if tc in runs:
                note += ", regression of %s" % runs[tc]
            out.append((tc, by_tc.get(tc), note))
    return out
