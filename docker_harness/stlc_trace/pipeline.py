"""The steps twins/run_case.sh calls around the harness container (one run = one test case).

  run-info  RUN_ID                    shell assignments for the run (function, code, work dir)
  evidence-start RUN_ID TWIN          recorders (bag + collision monitor)
  finalize  RUN_ID --exit RC ...      stop recorders, junit, metrics, verdict, seal,
                                      index, result package, delivery
Every run, legacy or not, gets runs/<run_id>/; the work folder runs/.work/<run_id>/
holds the files while the run is going and is removed once they are archived.
"""
import datetime
import json
import os
import platform
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

from . import archive
from . import evidence
from . import metrics as metrics_mod
from . import verdict_engine as ve

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.dirname(HARNESS)
FINGERPRINT_FILES = {
    "contract": os.path.join(HARNESS, "robot_capabilities.json"),
    "validator": os.path.join(HARNESS, "validate_generated.py"),
    "reset_home": os.path.join(HARNESS, "reset_home.py"),
    "entrypoint": os.path.join(HARNESS, "entrypoint.sh"),
    "run_test": os.path.join(HARNESS, "twins", "run_test.sh"),
    "verdict_engine": os.path.join(HARNESS, "stlc_trace", "verdict_engine.py"),
    "metrics_extractor": os.path.join(HARNESS, "stlc_trace", "metrics.py"),
    "twin_launch": os.path.join(SRC, "Universal_Robots_ROS2_Tutorials", "my_robot_cell",
                                "my_robot_cell_control", "launch", "ifarlab_digital_twin.launch.py"),
    "pymoveit2_sim_moveit2": os.path.join(SRC, "pymoveit2_sim", "pymoveit2_sim", "moveit2.py"),
    "sim_robot_goal": os.path.join(SRC, "pymoveit2_sim", "examples", "sim_robot_goal.py"),
    "sim_robot_joint_goal": os.path.join(SRC, "pymoveit2_sim", "examples", "sim_robot_joint_goal.py"),
}
EXIT_REJECTED = 65


def work_dir(cfg, run_id):
    return os.path.join(cfg["runs_root"], ".work", run_id)


def _shell(**kv):
    import shlex
    return "".join("%s=%s\n" % (k, shlex.quote(str(v))) for k, v in kv.items())


# --------------------------------------------------------------------------- run info

def run_info(cfg, run_id):
    """Shell assignments for twins/run_case.sh: MODE FUNCTION CODE RUN_WORK SUBMISSION_ID TEST_CASE_ID."""
    rf = archive.RunFolder(cfg["runs_root"], run_id)
    job = rf.read_json("job.json") if rf.exists("job.json") else {}
    os.makedirs(work_dir(cfg, run_id), exist_ok=True)
    return _shell(MODE="manifest" if rf.exists("manifest.json") else "legacy",
                  FUNCTION=job.get("function") or "", CODE=rf.p("code.py"), RUN_WORK=work_dir(cfg, run_id),
                  SUBMISSION_ID=job.get("submission_id") or "", TEST_CASE_ID=job.get("test_case_id") or "")


# --------------------------------------------------------------------------- finalize

def parse_junit(path, functions=None):
    """{function: passed|failed|error|skipped} (+ 'missing' for expected functions not in the file)."""
    out = {}
    if path and os.path.exists(path):
        try:
            root = ET.parse(path).getroot()
            for tc in root.iter("testcase"):
                name = tc.get("name", "").split("[")[0]
                if tc.find("error") is not None:
                    st = "error"
                elif tc.find("failure") is not None:
                    st = "failed"
                elif tc.find("skipped") is not None:
                    st = "skipped"
                else:
                    st = "passed"
                prev = out.get(name)
                out[name] = st if prev in (None, "passed") else prev
        except ET.ParseError:
            pass
    for f in functions or []:
        out.setdefault(f, "missing")
    return out


def image_digest(image):
    try:
        out = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", image],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
        return out.stdout.decode().strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def fingerprint():
    return {k: (archive.sha256_file(p) if os.path.exists(p) else None) for k, p in sorted(FINGERPRINT_FILES.items())}


def finalize(cfg, run_id, exit_code, twin, container, image, started, finished, mode, infra_problems=(),
             twin_crashed=False, twin_down_at=None):
    """Measure, decide and archive one run (= one test case): stop the recorders, write
    env.json, metrics.json (sim time, this test case's window), run_meta.json, verdict.json
    (final engine, with the input hashes), seal, index, result package, delivery."""
    from . import index
    from . import delivery
    from . import runenv
    rf = archive.RunFolder(cfg["runs_root"], run_id)
    work = work_dir(cfg, run_id)
    os.makedirs(work, exist_ok=True)
    manifest = rf.read_json("manifest.json") if rf.exists("manifest.json") else None
    admission_doc = rf.read_json("admission.json")
    job = rf.read_json("job.json") if rf.exists("job.json") else {}
    tc = job.get("test_case_id") if manifest else None
    func = job.get("function")

    # 1. stop the recorders, collect their files
    problems = []
    bag = None
    if twin is not None and os.path.exists(os.path.join(work, "recorders.json")):
        bag, problems = evidence.stop(work, cfg)
    elif twin is not None:
        problems.append("evidence recorders were never started")
    else:
        problems.append("no twin: test did not run")

    # 2. env.json (Gorev 4 fields from the pre-run check)
    pre = None
    if os.path.exists(os.path.join(work, "preflight.json")):
        with open(os.path.join(work, "preflight.json"), encoding="utf-8") as f:
            pre = json.load(f)
    infra = list(infra_problems or [])
    if pre and pre.get("status") != "ok":
        infra += [p for p in pre.get("problems", []) if p not in infra]
    if infra:
        problems += ["run did not start: " + p for p in infra]
    digest = image_digest(image) if image else None
    env = {
        "schema_version": "1.0", "run_id": run_id, "mode": mode,
        "submission_id": manifest.get("submission_id") if manifest else None,
        "test_case_id": tc, "function": func,
        "original_filename": admission_doc.get("original_filename"),
        "container": container, "exit_code": exit_code, "started_at": started, "finished_at": finished,
        "host": platform.node(), "rule_set_version": cfg["rule_set_version"],
        "verdict_engine_version": ve.ENGINE_VERSION, "metrics_extractor_version": metrics_mod.EXTRACTOR_VERSION,
        "recording_storage": cfg["recording"]["storage"], "file_sha256": fingerprint(),
        "infrastructure_problems": infra, "twin_crashed": bool(twin_crashed), "twin_down_at": twin_down_at,
    }
    env.update(runenv.env_fields(cfg, pre or {"twin": twin}, image, digest))
    env["env_fingerprint"] = archive.sha256_bytes(json.dumps(
        {k: env[k] for k in ("harness_image", "file_sha256", "twin", "twin_config", "sut")}, sort_keys=True).encode())

    # 3. archive the raw evidence
    def take(src_name, dst_name):
        p = os.path.join(work, src_name)
        if os.path.exists(p):
            rf.move_in(dst_name, p)
            return True
        return False

    take("harness.log", "harness.log")
    out_dir = os.path.join(work, "out")
    # EXE-06: coverage of this run's context, when the twin ran in coverage mode
    st = (pre or {}).get("twin_state") or {}
    if st.get("coverage_dir") and func and os.path.isdir(st["coverage_dir"]):
        try:
            from . import coverage_report
            xml, cov_n, cov_valid = coverage_report.build(st["coverage_dir"], run_id, st["install_root"],
                                                          cfg["sut"]["coverage_packages"])
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "coverage.xml"), "wb") as f:
                f.write(xml)
        except Exception as e:  # noqa: BLE001
            env["coverage_note"] = "coverage.xml not built: %s" % e      # not mandatory evidence
    for n in ("junit.xml", "timing.json", "coverage.xml"):
        p = os.path.join(out_dir, n)
        if os.path.exists(p):
            shutil.copyfile(p, os.path.join(work, n))
            take(n, n)
    for n in ("collisions.jsonl", "gz_stats.jsonl", "recorder.log", "collision_monitor.log", "gz_stats_recorder.log"):
        take(n, n)
    bag_name = None
    if bag:
        bag_name = "robot.mcap" if bag.endswith(".mcap") else "robot.db3"
        rf.move_in(bag_name, bag)
        meta = os.path.join(work, "bag", "metadata.yaml")
        if os.path.exists(meta):
            rf.move_in("robot_metadata.yaml", meta)

    # 4. metrics (this test case's window, sim time)
    junit = parse_junit(rf.p("junit.xml") if rf.exists("junit.xml") else None, [func] if func else [])
    log_text = open(rf.p("harness.log"), errors="replace").read() if rf.exists("harness.log") else ""
    reset_status, reset_tiers = metrics_mod.parse_reset(log_text)
    if exit_code not in (3, 64, None) and not rf.exists("junit.xml") and grep_tests(rf.p("code.py")):
        problems.append("junit.xml missing")
    ev = metrics_mod.Evidence()
    if bag_name:
        try:
            metrics_mod.read_bag(rf.p(bag_name), "mcap" if bag_name.endswith(".mcap") else "sqlite3", ev)
        except Exception as e:  # noqa: BLE001
            problems.append("recording unreadable: %s" % e)
        if ev.read_errors:
            problems.append("recording cut short (%s)" % ev.read_errors[0][:120])
    metrics_mod.read_collisions(rf.p("collisions.jsonl"), ev)
    metrics_mod.read_gz_stats(rf.p("gz_stats.jsonl"), ev)
    window, run_window = None, None
    if rf.exists("timing.json"):
        tim = rf.read_json("timing.json")
        for t in tim.get("tests", []):
            if func and t.get("function") == func:
                window = (t.get("start_wall"), t.get("end_wall"))
        sess = tim.get("session", {})
        if sess.get("start_wall") and sess.get("end_wall"):
            run_window = (sess["start_wall"], sess["end_wall"])
    # twin crash during the TEST (decision 10) vs only during the reset (decision 14)
    if twin_down_at is not None:
        test_end = window[1] if window else None
        if test_end is None or twin_down_at <= test_end + 1.0:
            twin_crashed = True
            problems.append("twin %s went down during the test" % twin)
    limits = metrics_mod.contract_limits(cfg["contract_path"])
    mdoc = metrics_mod.build(run_id, tc, window, ev, limits, reset_status, reset_tiers, env["env_fingerprint"],
                             run_window)
    rf.write_json("metrics.json", mdoc)
    env["sim_clock_source"] = mdoc.get("sim_clock_source")
    tcs = {m["metric"]: m["value"] for m in mdoc["measurements"] if m["clock"] == "sim"}
    env["sim_started_s"], env["sim_finished_s"] = tcs.get("tc_start_s"), tcs.get("tc_end_s")
    env["evidence_complete"] = not problems
    env["evidence_problems"] = problems
    env["twin_crashed"] = bool(twin_crashed)
    rf.write_json("env.json", env)

    # 5. verdict (final engine; inputs = sha256 of the exact files)
    evidence_list = ["runs/%s/%s" % (run_id, n) for n in (bag_name, "collisions.jsonl", "gz_stats.jsonl", "metrics.json",
                                                           "junit.xml", "harness.log")
                     if n and rf.exists(n)]
    run_meta = {"schema_version": "1.0", "run_id": run_id, "test_case_id": tc, "exit_code": exit_code,
                "timed_out": exit_code == 124, "twin_crashed": bool(twin_crashed),
                "evidence_complete": not problems, "evidence_problems": problems,
                "infrastructure_problems": infra, "reset_status": reset_status,
                "junit": {k: v for k, v in junit.items() if v != "missing"},
                # the SUT the twin ran (pre-run check); for a run that never got that far, the
                # SUT version it was queued for -- so it counts for that version
                "evidence": evidence_list, "finished_at": finished, "sut": env.get("sut") or job.get("sut"),
                "twin_config": env.get("twin_config"), "harness_image_digest": digest,
                "seeds": env.get("seeds") or {}, "verification_level": "twin"}
    if job.get("mutant_id"):                 # decision 25: a mutant run never enters a requirement decision
        run_meta["mutant_id"] = job["mutant_id"]
    rf.write_json("run_meta.json", run_meta)
    sets = ve.load_rule_sets(cfg["rule_sets_path"])
    if rf.exists("requirements.json"):
        verdict = ve.evaluate_files(rf.p("requirements.json"), rf.p("manifest.json") if manifest else None,
                                    rf.p("metrics.json"), rf.p("run_meta.json"), cfg["rule_set_version"], sets)
    else:
        verdict = ve.evaluate(None, None, mdoc, run_meta, cfg["rule_set_version"], sets,
                              {"requirements_sha256": None, "manifest_sha256": None,
                               "metrics_sha256": archive.sha256_file(rf.p("metrics.json")),
                               "run_meta_sha256": archive.sha256_file(rf.p("run_meta.json"))})
    rf.write_text("verdict.json", ve.dumps(verdict))

    # 6. result package (hashes of the evidence go into result.json), seal, index, deliver
    pkg = None
    if manifest:
        pre_sums = {n: archive.sha256_file(rf.p(n)) for n in rf.files() if n not in archive.MUTABLE}
        try:
            pkg = delivery.build_package(cfg, rf, pre_sums)
        except Exception as e:  # noqa: BLE001
            sys.stderr.write("[harness] result package failed: %s\n" % e)
    rf.seal()
    if pkg:
        delivery.init_status(rf, os.path.basename(pkg))
    try:
        index.add_run(cfg, rf)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("[harness] index update failed: %s\n" % e)
    if pkg:
        delivery.spawn_worker(cfg, run_id)
    try:
        from . import jobs
        jobs.finish(cfg, run_id, exit_code, verdict.get("verdict"))
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("[harness] queue update failed: %s\n" % e)
    shutil.rmtree(work, ignore_errors=True)
    return verdict


def grep_tests(code_path):
    try:
        with open(code_path, errors="replace") as f:
            return any(l.startswith(("def test_", "async def test_", "class Test")) for l in f)
    except OSError:
        return False


def summary_lines(verdict):
    """The [harness] lines of one run (one test case) for the SSH caller and the panel."""
    tc = verdict.get("test_case_id") or "-"
    out = ["[harness] run %s: validity=%s%s" % (verdict["run_id"], verdict["validity"],
                                                ("" if verdict["manifest"] else " (no manifest)"))]
    cause = (" [%s]" % verdict["fail_cause"]) if verdict.get("fail_cause") else ""
    out.append("[harness] verdict %s %s: %s%s - %s" % (tc, verdict.get("function") or "-",
                                                     verdict["verdict"] if verdict["verdict"] else "not decided",
                                                     cause, verdict["reason"]))
    for r in verdict["requirements"]:
        out.append("[harness] requirement %s: %s - %s" % (r["requirement_id"], r["status"], r["reason"]))
    return out
