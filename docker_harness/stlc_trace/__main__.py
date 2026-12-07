"""python3 -m stlc_trace <command>   (run from ~/colcon_ws/src/docker_harness)

Called by twins/run_test.sh and twins/run_case.sh:
  submit FILE                           -> admission, archive, split into test case runs, queue;
                                           shell assignments (MODE, SUBMISSION_ID, RUN_IDS ...)
  run-info RUN_ID                       -> shell assignments of one queued run (FUNCTION, CODE ...)
  evidence-start RUN_ID TWIN            -> start bag recorder + collision monitor
  finalize RUN_ID --exit RC [...]       -> metrics, verdict, seal, index, package, delivery
  summary RUN_ID                        -> the [harness] verdict lines of a finished run
For people:
  status [--sut V]                      -> requirement decisions per SUT version (coverage, verification,
                                           regressions) + latest runs
  report SUT_VERSION                    -> requirement_report JSON of one SUT version
  record-add FILE                       -> store + index a defect/patch/rc_report/promotion/deployment record
  regress SUT_VERSION [--wait] [--again] -> FIX-04: queue the whole suite again on a new SUT version
  rc-check SUT_VERSION                  -> REL-01: release candidate exit criteria, each with its reason
  promotion-gate SUT_VERSION            -> decision of the promotion gate (recorded write-once)
  gate-history [--sut V]                -> earlier gate decisions
  regressions SUT_VERSION               -> requirements PASS in the previous version, FAIL in this one
  repeat-stats TEST_CASE_ID [--sut V]   -> NFR-03: run-to-run spread of every metric of one test case
  chain-report DEP-YYYY-NNNN [--out F]  -> the same chain as one Markdown report
  chain DEP-YYYY-NNNN                   -> AT-08: deployment -> promotion -> RC -> SUT -> runs -> evidence -> QCR
  query NAME [ARG]                      -> named index queries (query --list)
  reindex                               -> rebuild index.sqlite from the archive
  verify RUN_ID|--all                   -> check SHA256SUMS of run folders
  deliver RUN_ID|REJECTED_DIR [--once] | --pending
                                        -> (re)send result / REJECTED packages; never re-runs a test
  ack RUN_ID|REJECTED_DIR               -> mark a delivery acknowledged
  recover                               -> finalize runs whose run_test.sh died (partial evidence)
  jobs [--all]                          -> the run queue
  sut-release VERSION --out DIR [...]   -> package the workspace SUT packages (QC team helper)
  sut-register RELEASE_JSON ARCHIVE     -> take a SUT version into the immutable store
  sut-list                              -> registered SUT versions
  sut-install VERSION [--jobs N]        -> colcon-build a registered SUT version into its own install
  twin-config new TWIN-x.y.z [--sut VERSION|--workspace] [--image TAG]
  twin-config verify [--sut VERSION|--workspace]
  twin-config show [VERSION]
  preflight RUN_ID TWIN                 -> pre-run check (SUT on the twin, install, twin_config)
  cov-mark TWIN CONTEXT                 -> switch + save the coverage context of a twin in coverage mode
"""
import argparse
import json
import os
import sys
import time

from . import archive
from . import config


def wait_runs(cfg, run_ids, timeout=None):
    """For run_test.sh: print a [harness] run= line when a queued run starts and its verdict
    lines when it ends. Exit 0 when all are done, 3 when the timeout hit first (the runs stay
    queued; their result packages follow)."""
    from . import jobs, pipeline
    t0 = time.time()
    shown_start, shown_end = set(), set()
    while True:
        for rid in run_ids:
            j = jobs.get(cfg, rid)
            if j is None:
                continue
            if j["state"] in ("running", "done") and rid not in shown_start and j["twin"]:
                n = j["twin"]
                sys.stderr.write("[harness] run=%s test_case=%s twin=%d domain=%d container=stlc-twin%d-%s\n"
                                 % (rid, j["test_case_id"] or "-", n, 10 + n, n, rid))
                shown_start.add(rid)
            if j["state"] == "done" and rid not in shown_end:
                rf = archive.RunFolder(cfg["runs_root"], rid)
                if rf.exists("verdict.json"):
                    sys.stderr.write("\n".join(pipeline.summary_lines(rf.read_json("verdict.json"))) + "\n")
                shown_end.add(rid)
        sys.stderr.flush()
        if len(shown_end) == len(run_ids):
            return 0
        if timeout and time.time() - t0 > timeout:
            left = [r for r in run_ids if r not in shown_end]
            sys.stderr.write("[harness] still queued or running after %d s: %s (the result packages follow)\n"
                             % (timeout, " ".join(left)))
            return 3
        time.sleep(2)


def _pct(x):
    return "-" if x is None else "%d%%" % round(100 * x)


def ratio_lines(sv, rep):
    """trace status / report: ratios in total and per type, the targets ('all requirements
    met', report configuration) and the release candidate exit criterion, kept apart."""
    r = rep["ratios"]
    out = ["SUT %s (verification_level twin, QCR set %s)" % (sv, rep.get("requirements_set_version") or "-"),
           "  %-15s %-14s %-14s %-14s" % ("", "coverage", "verification", "acceptance")]
    rows = [("total", r)] + [(t, r["by_type"][t]) for t in ("functional", "non_functional")]
    for name, b in rows:
        out.append("  %-15s %-14s %-14s %-14s" % (
            name, "%s %d/%d" % (_pct(b["coverage"]), b["covered"], b["requirements_total"]),
            "%s %d/%d" % (_pct(b["verification"]), b["passed"], b["requirements_total"]),
            "%s %d/%d" % (_pct(b["acceptance_coverage"]), b["acceptance_checked"], b["acceptance_total"])))
    am = rep.get("all_requirements_met")
    if am:
        parts = ["%s %s target %s" % (t, "met" if v["met"] else ("n/a" if v["met"] is None else "NOT met"),
                                      _pct(v["target"])) for t, v in am["by_type"].items()]
        out.append("  all requirements met (targets, report configuration): %s  [%s]"
                   % ("YES" if am["met"] else "NO", "; ".join(parts)))
    rce = rep["release_candidate_exit"]
    out.append("  release candidate exit (REL-01: coverage 100 %%, every mandatory QCR PASS): %s%s"
               % ("met" if rce["met"] else "NOT met", "" if rce["met"] else "  [" + "; ".join(rce["blocking"]) + "]"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m stlc_trace")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("submit")
    p.add_argument("file")
    p = sub.add_parser("run-info")
    p.add_argument("run_id")
    p = sub.add_parser("jobs")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("sut-release")
    p.add_argument("version")
    p.add_argument("--out", required=True)
    p.add_argument("--previous")
    p.add_argument("--fix", action="append", default=[])
    p.add_argument("--commit")
    p.add_argument("--src-root", help="tree holding the SUT packages (default: the workspace src)")
    p = sub.add_parser("sut-register")
    p.add_argument("release")
    p.add_argument("archive")
    sub.add_parser("sut-list")
    p = sub.add_parser("sut-install")
    p.add_argument("version")
    p.add_argument("--sut-id")
    p.add_argument("--jobs", type=int)
    p = sub.add_parser("twin-config")
    p.add_argument("action", choices=("new", "verify", "show"))
    p.add_argument("version", nargs="?")
    p.add_argument("--sut")
    p.add_argument("--workspace", action="store_true")
    p.add_argument("--image", default=os.environ.get("HARNESS_IMAGE", "ros2-exec-harness:0.3.2"))
    p.add_argument("--note", action="append", default=[])
    p = sub.add_parser("cov-mark")
    p.add_argument("twin", type=int)
    p.add_argument("context")
    p = sub.add_parser("dispatch")
    p.add_argument("--idle-exit", type=float, default=None, help="exit after this many idle seconds")
    sub.add_parser("dispatcher-start")
    p = sub.add_parser("wait")
    p.add_argument("run_ids", nargs="+")
    p.add_argument("--timeout", type=float, default=None)
    p = sub.add_parser("preflight", help="no arguments: system pre-check table (2026-11-25); "
                                          "RUN_ID TWIN: the pre-run check of one run (run_case.sh)")
    p.add_argument("run_id", nargs="?")
    p.add_argument("twin", type=int, nargs="?")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--image", default=os.environ.get("HARNESS_IMAGE", "ros2-exec-harness:0.3.2"))
    p = sub.add_parser("evidence-start")
    p.add_argument("run_id")
    p.add_argument("twin", type=int)
    p = sub.add_parser("finalize")
    p.add_argument("run_id")
    p.add_argument("--exit", type=int, default=None)
    p.add_argument("--twin", type=int, default=None)
    p.add_argument("--container")
    p.add_argument("--image")
    p.add_argument("--started")
    p.add_argument("--finished")
    p.add_argument("--mode", default="manifest")
    p.add_argument("--infra-problem", action="append", default=[])
    p.add_argument("--twin-down-at", default="", help="wall time the twin went down during the run (run_case.sh)")
    p = sub.add_parser("summary")
    p.add_argument("run_id")
    p = sub.add_parser("exit-code")
    p.add_argument("run_ids", nargs="*")
    p = sub.add_parser("status")
    p.add_argument("--sut")
    p = sub.add_parser("report")
    p.add_argument("sut")
    p = sub.add_parser("record-add")
    p.add_argument("file")
    p = sub.add_parser("rc-check")
    p.add_argument("sut_version")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("promotion-gate")
    p.add_argument("sut_version")
    p.add_argument("--note")
    p = sub.add_parser("gate-history")
    p.add_argument("--sut")
    p = sub.add_parser("regress", help="LOCAL trial/demo only: re-send the suite as new admitted submissions "
                                        "(origin ifarlab_local) against a SUT version; in the real flow ASRLab sends them")
    p.add_argument("sut_version")
    p.add_argument("--again", action="store_true", help="send even if the version has runs (re-run after STALE)")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--timeout", type=float, default=3600)
    p = sub.add_parser("mutant-request", help="decision 25: register, build and run a mutant (mutant_request.json)")
    p.add_argument("file")
    p.add_argument("--jobs", type=int, default=16)
    p.add_argument("--wait", action="store_true", help="wait for the runs, then write mutant_result.json")
    p.add_argument("--timeout", type=float, default=3600)
    p = sub.add_parser("mutant-result", help="write mutant_result.json + <mutant_id>__MUTANT.result.tar")
    p.add_argument("mutant_id")
    p = sub.add_parser("mutant-clean", help="delete a mutant's install dir (only mutants registered here)")
    p.add_argument("mutant_id")
    p = sub.add_parser("golden", help="TWN-03: golden runs (REF_001 per twin) and twin quarantine")
    p.add_argument("action", choices=("reference", "run", "status", "evaluate"))
    p.add_argument("--from", dest="from_runs", nargs="*", default=[])
    p.add_argument("--tolerance", type=float, default=0.01)
    p.add_argument("--twins", default="1-16", help="e.g. 1-16 or 3,5")
    p.add_argument("--sut")
    p.add_argument("--run")
    p.add_argument("--timeout", type=float, default=1800)
    p = sub.add_parser("ids", help="machine-wide id registry (run_id, submission_id): seed | show")
    p.add_argument("action", choices=("seed", "show"))
    p.add_argument("--day")
    p = sub.add_parser("regressions")
    p.add_argument("sut_version")
    p = sub.add_parser("repeat-stats")
    p.add_argument("test_case_id")
    p.add_argument("--sut")
    p = sub.add_parser("chain")
    p.add_argument("deployment_id")
    p = sub.add_parser("chain-report")
    p.add_argument("deployment_id")
    p.add_argument("--out")
    p = sub.add_parser("query")
    p.add_argument("name", nargs="?")
    p.add_argument("arg", nargs="?")
    p.add_argument("--list", action="store_true")
    sub.add_parser("reindex")
    p = sub.add_parser("verify")
    p.add_argument("run_id", nargs="?")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("deliver")
    p.add_argument("key", nargs="?", help="run_id or rejected folder name")
    p.add_argument("--once", action="store_true")
    p.add_argument("--pending", action="store_true", help="every package not sent yet")
    p = sub.add_parser("ack")
    p.add_argument("key")
    p.add_argument("--note")
    sub.add_parser("recover")
    a = ap.parse_args(argv)
    cfg = config.load()

    if a.cmd == "submit":
        from . import submission
        res = submission.submit(cfg, a.file)
        if res["mode"] == "rejected":
            sys.stderr.write("[harness] submission REJECTED (not run): %s\n" % "; ".join(res["reasons"]))
        elif res["mode"] == "duplicate":
            sys.stderr.write("[harness] submission %s already received (runs %s); queued again: %s\n"
                             % (res["submission_id"], " ".join(res["run_ids"]) or "-",
                                " ".join(res["new_run_ids"]) or "nothing"))
        else:
            sys.stderr.write("[harness] %s: %d test case run(s) queued: %s\n"
                             % (res["submission_id"] or "legacy run", len(res["run_ids"]), " ".join(res["run_ids"])))
        sys.stdout.write(submission.shell(res))
        return 0
    if a.cmd == "run-info":
        from . import pipeline
        sys.stdout.write(pipeline.run_info(cfg, a.run_id))
        return 0
    if a.cmd == "jobs":
        from . import jobs
        states = ("pending", "running", "done") if a.all else ("pending", "running")
        for j in jobs.list_jobs(cfg, states):
            print("%-16s %-8s twin=%-4s %-18s %-12s %-28s %s" % (
                j["run_id"], j["state"], j["twin"] or "-", j["submission_id"] or "(legacy)", j["test_case_id"] or "-",
                j["function"] or "-", j["verdict"] or ""))
        return 0
    if a.cmd == "sut-release":
        from . import sut
        if a.src_root:
            cfg["src_root"] = os.path.abspath(os.path.expanduser(a.src_root))
        doc, path = sut.make_release(cfg, a.version, a.out, a.previous, a.fix, a.commit)
        print("%s\n%s  source_sha256 %s" % (os.path.join(a.out, "sut_release.json"), path, doc["source_sha256"]))
        return 0
    if a.cmd == "sut-register":
        from . import sut
        try:
            doc, created = sut.register(cfg, a.release, a.archive)
        except sut.SutError as e:
            print("REFUSED: %s" % e)
            return 1
        print("%s %s %s" % (doc["sut_id"], doc["version"], "registered" if created else "already registered (same sha256)"))
        return 0
    if a.cmd == "sut-install":
        from . import sut_install
        sid = a.sut_id or cfg["sut"]["sut_id"]
        try:
            meta = sut_install.install(cfg, sid, a.version, jobs=a.jobs)
        except sut_install.InstallError as e:
            print("FAILED: %s" % e)
            return 1
        print("%s %s installed at %s (tree %s)" % (sid, a.version, meta["install"], meta["tree_sha256"][:16]))
        return 0
    if a.cmd == "twin-config":
        from . import sut as sut_mod, sut_install, twin_config as tcfg
        sid = cfg["sut"]["sut_id"]
        ref, install_root = None, os.path.expanduser("~/colcon_ws/install")
        if a.sut and not a.workspace:
            reg = sut_mod.get(cfg, sid, a.sut)
            meta = sut_install.installed(cfg, sid, a.sut)
            if reg is None or meta is None:
                print("SUT %s %s is not registered and installed" % (sid, a.sut))
                return 1
            ref = {"sut_id": sid, "version": a.sut, "source_sha256": reg["source_sha256"]}
            install_root = meta["install"]
        if a.action == "new":
            try:
                doc = tcfg.build(cfg, a.version, install_root, a.image, ref, a.note)
            except tcfg.TwinConfigError as e:
                print("REFUSED: %s" % e)
                return 1
            print("%s twin_config_sha256 %s (%d entries) for SUT %s" % (doc["twin_config_version"], doc["twin_config_sha256"],
                                                                       len(doc["files"]), a.sut or "workspace"))
            same = [v for v in sorted(os.listdir(tcfg.root(cfg))) if v.endswith(".json") and v != doc["twin_config_version"] + ".json"
                    and (tcfg.get(cfg, v[:-5]) or {}).get("twin_config_sha256") == doc["twin_config_sha256"]]
            if same:
                print("note: the same configuration as %s (nothing changed; decisions do not become STALE)"
                      % ", ".join(v[:-5] for v in same))
            return 0
        if a.action == "verify":
            doc = tcfg.current_for(cfg, ref)
            if doc is None:
                print("no twin_config for SUT %s" % (a.sut or "workspace"))
                return 1
            probs = tcfg.verify(cfg, doc, install_root)
            print("%s: %s" % (doc["twin_config_version"], "OK" if not probs else "\n  ".join(probs)))
            return 1 if probs else 0
        doc = tcfg.get(cfg, a.version) if a.version else tcfg.current_for(cfg, ref)
        print(json.dumps(doc, indent=2) if doc else "none")
        return 0
    if a.cmd == "cov-mark":
        from . import coverage_report, runenv
        st = runenv.twin_state(a.twin) or {}
        if st.get("coverage_dir"):
            coverage_report.mark(st["coverage_dir"], a.context)
            time.sleep(1.0)            # let the processes save
        return 0
    if a.cmd == "dispatch":
        from . import dispatcher
        return dispatcher.loop(cfg, float(os.environ.get("HARNESS_MIN_UPTIME", "60")), a.idle_exit,
                               log=lambda m: print(time.strftime("%Y-%m-%dT%H:%M:%S ") + m, flush=True))
    if a.cmd == "dispatcher-start":
        from . import dispatcher
        print(dispatcher.ensure_running(cfg))
        return 0
    if a.cmd == "wait":
        return wait_runs(cfg, a.run_ids, a.timeout)
    if a.cmd == "preflight" and a.run_id is None:
        from . import syscheck
        rows = syscheck.run(cfg)
        if a.json:
            print(json.dumps(rows, indent=1, ensure_ascii=False))
        else:
            print(syscheck.table(rows, color=not a.no_color and sys.stdout.isatty() or
                                 os.environ.get("STLC_COLOR") == "1"))
        return 1 if any(r["status"] == syscheck.FAIL for r in rows) else 0
    if a.cmd == "preflight":
        import shlex
        from . import pipeline, runenv
        res = runenv.preflight(cfg, a.run_id, a.twin, a.image)
        work = pipeline.work_dir(cfg, a.run_id)
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "preflight.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, sort_keys=True)
        want = res.get("want_sut") or {}
        sys.stdout.write("PREFLIGHT=%s\nWANT_SUT_ID=%s\nWANT_SUT_VERSION=%s\nPROBLEMS=%s\n" % (
            res["status"], shlex.quote(want.get("sut_id", "")), shlex.quote(want.get("version", "")),
            shlex.quote(" | ".join(res["problems"]))))
        return 0
    if a.cmd == "sut-list":
        from . import sut
        for d in sut.list_versions(cfg):
            print("%s %-10s %s previous=%s fixes=%s" % (d["sut_id"], d["version"], d["source_sha256"][:16],
                                                       d.get("previous_version"), ",".join(d.get("fixes", [])) or "-"))
        return 0
    if a.cmd == "evidence-start":
        from . import evidence, pipeline
        st = evidence.start(pipeline.work_dir(cfg, a.run_id), a.twin, cfg)
        for prob in st["problems"]:
            sys.stderr.write("[harness] evidence: %s\n" % prob)
        return 0
    if a.cmd == "finalize":
        from . import pipeline
        v = pipeline.finalize(cfg, a.run_id, a.exit, a.twin, a.container, a.image, a.started, a.finished, a.mode,
                              infra_problems=a.infra_problem,
                              twin_down_at=float(a.twin_down_at) if a.twin_down_at else None)
        sys.stderr.write("\n".join(pipeline.summary_lines(v)) + "\n")
        return 0
    if a.cmd == "summary":
        from . import pipeline
        rf = archive.RunFolder(cfg["runs_root"], a.run_id)
        if not rf.exists("verdict.json"):
            sys.stderr.write("[harness] run %s: not finished yet\n" % a.run_id)
            return 0
        sys.stderr.write("\n".join(pipeline.summary_lines(rf.read_json("verdict.json"))) + "\n")
        return 0
    if a.cmd == "exit-code":
        # information only: 0 when every finished run's container exited 0, else the first other code
        for rid in a.run_ids:
            try:
                rf = archive.RunFolder(cfg["runs_root"], rid)
                ec = rf.read_json("env.json").get("exit_code") if rf.exists("env.json") else None
            except FileNotFoundError:
                ec = None
            if ec not in (0, None):
                print(ec)
                return 0
        print(0)
        return 0
    if a.cmd == "status":
        from . import index
        db = index.connect(cfg)
        versions = [a.sut] if a.sut else index.sut_versions(db)
        if index.current_requirements(cfg) is None:
            print("no current requirements.json at %s" % cfg["requirements_path"])
        for sv in versions:
            rep = index.requirement_report(cfg, sv, db)
            print("\n".join(ratio_lines(sv, rep)))
            for q in rep["requirements"]:
                print("  %-8s %-9s %-13s %s" % (q["requirement_id"], q.get("priority") or "-", q["status"],
                                                q["reason"][:150]))
            if rep.get("set_problems"):
                print("  INVALID QCR SET: " + "; ".join(rep["set_problems"]))
            if rep.get("mandatory_without_test_case"):
                print("  mandatory QCR without a test case (GEN-01): " + ", ".join(rep["mandatory_without_test_case"]))
            for g in rep["regressions"]:
                print("  REGRESSION %s: %s" % (g["requirement_id"], g["reason"][:150]))
            for sv_old, h in (rep.get("previous_sets") or {}).items():
                print("  earlier QCR set %s (history, not counted): %d run(s) %s" % (
                    sv_old, h["runs"], " ".join("%s=%d" % kv for kv in h["verdicts"].items())))
        print("latest runs:")
        for r in db.execute("SELECT run_id, submission_id, test_case_id, sut_version, twin, exit_code, verdict, "
                            "fail_cause, delivery_status FROM runs ORDER BY run_id DESC LIMIT 15"):
            print("  " + "  ".join("%s" % (x if x is not None else "-") for x in tuple(r)))
        return 0
    if a.cmd == "report":
        from . import index
        rep = index.requirement_report(cfg, a.sut)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0
    if a.cmd == "record-add":
        from . import records
        try:
            kind, rid = records.add(cfg, a.file)
        except records.RecordError as e:
            print("REFUSED: %s" % e)
            return 1
        print("%s %s stored" % (kind, rid))
        return 0
    if a.cmd == "regress":
        from . import dispatcher, regression
        try:
            res = regression.regress(cfg, a.sut_version, again=a.again)
        except regression.RegressionError as e:
            print("REFUSED: %s" % e)
            return 1
        new = [r for _tc, r, _n in res if r]
        for tc, rid, note in res:
            print("%-12s %-16s %s" % (tc, rid or "-", note))
        if a.wait and new:
            dispatcher.ensure_running(cfg)
            return wait_runs(cfg, new, a.timeout)
        return 0
    if a.cmd == "ids":
        from . import ids
        if a.action == "seed":
            print("registry %s: %d new id(s) from %d folder(s)" % (ids.registry_path(), ids.seed(), len(ids.known_roots())))
            return 0
        db = ids._connect()
        q = "SELECT kind, day, MAX(num), COUNT(*) FROM ids %sGROUP BY kind, day ORDER BY day, kind" % (
            "WHERE day IN (?, ?) " if a.day else "")
        args = (a.day, "%s-%s-%s" % (a.day[:4], a.day[4:6], a.day[6:])) if a.day else ()
        print("registry %s" % ids.registry_path())
        for kind, day, mx, n in db.execute(q, args):
            print("  %-10s %-10s max %04d  (%d ids)" % (kind, day, mx, n))
        return 0
    if a.cmd == "golden":
        from . import golden
        try:
            if a.action == "reference":
                doc = golden.make_reference(cfg, a.from_runs, a.tolerance)
                print("%s: %s" % (doc["reference_id"], json.dumps(doc["checks"])))
                return 0
            if a.action == "evaluate":
                print(json.dumps(golden.evaluate(cfg, a.run), indent=2))
                return 0
            if a.action == "run":
                twins = []
                for part in a.twins.split(","):
                    lo, _, hi = part.partition("-")
                    twins += list(range(int(lo), int(hi or lo) + 1))
                for n, rid, ev in golden.run(cfg, twins, a.sut, a.timeout):
                    print("twin %-2d %s  %s  %s" % (n, rid, "-" if ev is None else ("OK" if ev["within_tolerance"]
                                                                                     else "QUARANTINED"),
                                                    "" if ev is None else "; ".join(ev["reasons"])[:160]))
        except golden.GoldenError as e:
            print("REFUSED: %s" % e)
            return 1
        st = golden.status(cfg)
        ref = golden.reference(cfg)
        print("reference: %s" % ((ref or {}).get("reference_id") or "none"))
        for n in sorted(st, key=int):
            x = st[n]
            print("twin %-2s %-12s %s %s %s" % (n, x["state"], x["golden_run_id"], x["date"], "; ".join(x["reasons"])[:150]))
        return 0
    if a.cmd == "mutant-request":
        from . import dispatcher, mutant
        try:
            res = mutant.request(cfg, a.file, jobs_n=a.jobs)
        except Exception as e:  # noqa: BLE001  MutantError, InstallError, TwinConfigError, SutError
            print("REFUSED: %s" % e)
            return 1
        print("%s -> SUT %s %s (%s)" % (res["mutant_id"], res["sut"]["sut_id"], res["sut"]["version"],
                                        res["sut"]["source_sha256"][:16]))
        for tc, rid, note in res["runs"]:
            print("  %-12s %-16s %s" % (tc, rid or "-", note))
        new = [r for _tc, r, _n in res["runs"] if r]
        if a.wait:
            if new:
                dispatcher.ensure_running(cfg)
                wait_runs(cfg, new, a.timeout)
            try:
                doc = mutant.finish(cfg, res["mutant_id"])
            except mutant.MutantError as e:
                print("mutant result: %s" % e)
                return 1
            print("%s: %s %s" % (doc["mutant_id"], doc["outcome"].upper(),
                                 ("killed by " + ", ".join(doc["killed_by"])) if doc["killed_by"] else ""))
        return 0
    if a.cmd == "mutant-result":
        from . import mutant
        try:
            doc = mutant.finish(cfg, a.mutant_id)
        except mutant.MutantError as e:
            print("REFUSED: %s" % e)
            return 1
        print("%s: %s %s" % (doc["mutant_id"], doc["outcome"].upper(),
                             ("killed by " + ", ".join(doc["killed_by"])) if doc["killed_by"] else ""))
        for r in doc["runs"]:
            print("  %s %-10s %-12s %-14s %s" % (r["run_id"], r["test_case_id"], r["verdict"], r["fail_cause"] or "-",
                                               r["reason"][:120]))
        return 0
    if a.cmd == "mutant-clean":
        from . import mutant
        try:
            removed = mutant.clean(cfg, a.mutant_id)
        except mutant.MutantError as e:
            print("REFUSED: %s" % e)
            return 1
        print("removed: %s" % (", ".join(removed) or "nothing (already clean)"))
        return 0
    if a.cmd == "rc-check":
        from . import promotion
        r = promotion.rc_check(cfg, a.sut_version)
        if a.json:
            print(json.dumps(r, indent=2, ensure_ascii=False))
            return 0
        print("RC exit criteria for SUT %s (QCR set %s):" % (r["sut_version"], r["requirements_set_version"]))
        for c in r["criteria"]:
            print("  %s %-13s %-38s %s" % (c["id"], c["status"], c["criterion"], c["detail"]))
        if r.get("desired_not_pass"):
            print("  desired QCR not PASS (reported, does not block): " +
                  ", ".join("%s %s" % (d["requirement_id"], d["status"]) for d in r["desired_not_pass"]))
        print("simulation criteria (C1-C4) met: %s; eligible for promotion: %s" % (
            "yes" if r["simulation_criteria_met"] else "no", "yes" if r["eligible"] else "no (C5/C6 not met here)"))
        return 0
    if a.cmd == "promotion-gate":
        from . import promotion
        g = promotion.promotion_gate(cfg, a.sut_version, a.note)
        print("%s  SUT %s  %s  (promotion %s, RC %s)" % (g["gate_id"], g["sut_version"], g["decision"], g["promotion_id"], g["rc_id"]))
        for r in g["reasons"]:
            print("  - %s" % r)
        print("  not checked here: %s" % "; ".join(g["not_checked_here"]))
        return 0
    if a.cmd == "gate-history":
        from . import promotion
        for g in promotion.gate_history(cfg, a.sut):
            print("%s %s %s %s" % (g["gate_id"], g["decided_at"], g["decision"], " | ".join(g["reasons"])[:160]))
        return 0
    if a.cmd == "regressions":
        from . import index
        rep = index.requirement_report(cfg, a.sut_version)
        print("SUT %s vs previous %s: %d regression(s)" % (a.sut_version, rep["previous_sut_version"], len(rep["regressions"])))
        for g in rep["regressions"]:
            print("  %s: %s" % (g["requirement_id"], g["reason"]))
        return 0
    if a.cmd == "repeat-stats":
        from . import index
        r = index.repeat_stats(cfg, a.test_case_id, a.sut)
        print("%s (SUT %s): %d runs %s" % (r["test_case_id"], r["sut_version"] or "all", len(r["runs"]),
                                           " ".join("%s=%s" % kv for kv in r["runs"].items())))
        for m in r["metrics"]:
            print("  %-32s %-4s n=%d mean %.4f sd %.4f range %.4f cv %s" % (
                m["metric"], m["clock"], m["n"], m["mean"], m["sd"], m["range"],
                "%.1f%%" % (100 * m["cv"]) if m["cv"] is not None else "-"))
        return 0
    if a.cmd == "chain-report":
        from . import index
        rep = index.deployment_chain(cfg, a.deployment_id)
        if rep is None:
            print("no deployment %s" % a.deployment_id)
            return 1
        md = index.chain_markdown(rep)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(md)
            print(a.out)
        else:
            sys.stdout.write(md)
        return 0
    if a.cmd == "chain":
        from . import index
        rep = index.deployment_chain(cfg, a.deployment_id)
        print(json.dumps(rep, indent=2, ensure_ascii=False) if rep else "no deployment %s" % a.deployment_id)
        return 0 if rep else 1
    if a.cmd == "query":
        from . import index
        if a.list or not a.name:
            for k, (desc, _) in index.QUERIES.items():
                print("%-22s %s" % (k, desc))
            return 0
        desc, sql = index.QUERIES[a.name]
        db = index.connect(cfg)
        args = (a.arg,) if "?" in sql else ()
        cur = db.execute(sql, args)
        cols = [c[0] for c in cur.description]
        print("\t".join(cols))
        for row in cur:
            print("\t".join("" if x is None else str(x) for x in row))
        return 0
    if a.cmd == "reindex":
        from . import index
        print("indexed %d runs into %s" % (index.rebuild(cfg), cfg["index_path"]))
        return 0
    if a.cmd == "verify":
        bad = 0
        runs = list(archive.iter_runs(cfg["runs_root"])) if a.all else [archive.RunFolder(cfg["runs_root"], a.run_id)]
        for rf in runs:
            probs = rf.verify()
            if probs:
                bad += 1
            print("%s: %s" % (rf.run_id, "OK" if not probs else "; ".join(probs)))
        return 1 if bad else 0
    if a.cmd == "deliver":
        from . import delivery
        try:
            delivery.require_production(cfg)
        except delivery.NotProduction as e:
            print("REFUSED: %s" % e)
            return 1
        keys = delivery.pending(cfg) if a.pending else [a.key]
        for k in keys:
            print("%s %s" % (k, delivery.deliver(cfg, k, once=a.once)))
        return 0
    if a.cmd == "ack":
        from . import delivery
        delivery.acknowledge(cfg, a.key, a.note)
        return 0
    if a.cmd == "recover":
        from . import pipeline
        work_root = os.path.join(cfg["runs_root"], ".work")
        for rid in sorted(os.listdir(work_root)) if os.path.isdir(work_root) else []:
            if not archive.RUN_ID_RE.match(rid):
                continue
            rf = archive.RunFolder(cfg["runs_root"], rid)
            if rf.exists("verdict.json"):
                continue
            st = {}
            sp = os.path.join(work_root, rid, "recorders.json")
            if os.path.exists(sp):
                st = json.load(open(sp))
            mode = "manifest" if rf.exists("manifest.json") else "legacy"
            print("recovering %s (run_test.sh did not finish it)" % rid)
            pipeline.finalize(cfg, rid, None, st.get("twin"), None, None, None, archive.now_iso(), mode)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
