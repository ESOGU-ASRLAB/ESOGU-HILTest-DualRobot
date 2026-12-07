#!/usr/bin/env python3
"""Builds the verdict-engine test vectors in contracts/vectors/ (final contract, engine 2.x).

vectors/test_case/<name>/    one run = one test case:
    requirements.json, manifest.json (absent = legacy run), metrics.json, run_meta.json
    -> expected_verdict.json
vectors/requirement/<name>/  requirement decisions from several runs:
    requirements.json, results/<run_id>.json (verdict.json documents), query.json
    -> expected_report.json

The inputs are written by this script. The expected outputs are written only with
--write-expected, reviewed, and then kept fixed: tests/test_verdict_engine.py checks
the meaning of every vector (verdict, fail_cause, contradiction, status ...) on its own,
and `verdict_engine.py vectors contracts/vectors` checks that the engine still produces
exactly the stored output. ASRLab runs the same command on its copy of the engine.

Scope (2026-11-23 decision): phase 1 covers motion requirements only; inspection
vectors (correct reject, false accept, false reject against ground truth) follow with
the inspection node.

    python3 contracts/build_vectors.py                  # rewrite inputs only
    python3 contracts/build_vectors.py --write-expected # also (re)write the expected outputs
"""
import copy
import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "stlc_trace"))
import verdict_engine as ve  # noqa: E402

VECTORS = os.path.join(HERE, "vectors")


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


CONTRACT = "580d1637d385c8602fd3ff1f4f12e913030b156eb0f0c146cdaf311db98001d9"  # robot_capabilities.json today
CONTRACT_NEW = h("robot_capabilities.json v2 (example)")
SUT = {"sut_id": "IFARLAB-QC", "version": "1.0.0", "source_sha256": h("IFARLAB-QC 1.0.0 source (example)")}
TWIN = {"version": "TWIN-1.0.0", "sha256": h("TWIN-1.0.0 (example)")}
TWIN_NEW = {"version": "TWIN-1.1.0", "sha256": h("TWIN-1.1.0 (example)")}
IMAGE = "sha256:" + h("ros2-exec-harness:0.3.2 (example digest)")
IMAGE_NEW = "sha256:" + h("ros2-exec-harness:0.3.3 (example digest)")
SEEDS = {"ompl": 42, "gazebo": 7}
SET = "QCR-2026-11-19"

QCR_001 = {"id": "QCR-001", "version": "1.0", "type": "non_functional", "priority": "mandatory",
           "text": "The inspection motion shall complete within 20 seconds.",
           "acceptance": [{"metric": "trajectory_duration_s", "operator": "<=", "threshold": 20,
                           "unit": "s", "clock": "sim"}]}
QCR_002 = {"id": "QCR-002", "version": "1.0", "type": "functional", "priority": "mandatory",
           "text": "The arm shall reach every verified inspection pose within 0.01 rad.",
           "expected_outcome": "reach", "oracle": {"joint_tolerance_rad": 0.01}, "acceptance": []}
QCR_003 = {"id": "QCR-003", "version": "1.0", "type": "functional", "priority": "mandatory",
           "text": "The software shall reject a joint target outside the joint limits without moving the arm.",
           "expected_outcome": "reject", "expected_reason": "joint_limit", "acceptance": []}
QCR_012 = {"id": "QCR-012", "version": "1.0", "type": "functional", "priority": "mandatory",
           "text": "The QC software shall reject parts with surface scratches longer than 1.5 mm.",
           "expected_outcome": "reject", "expected_reason": "surface_scratch",
           "acceptance": [{"metric": "false_accept_count", "operator": "==", "threshold": 0, "unit": "count"}]}


def requirements(*reqs):
    return {"schema_version": "1.0", "requirements_set_version": SET, "sut_id": "IFARLAB-QC",
            "requirements": [copy.deepcopy(r) for r in reqs]}


REQS = requirements(QCR_001, QCR_002, QCR_003, QCR_012)

T_MOTION_004 = {"function": "test_motion_004_pose3_left", "test_case_id": "MOTION_004", "test_case_version": "1.0",
                "requirements": ["QCR-001", "QCR-002"], "expected_outcome": "reach",
                "oracle": {"joint_tolerance_rad": 0.01}}
T_MOTION_005 = {"function": "test_motion_005_pose5_right", "test_case_id": "MOTION_005", "test_case_version": "1.0",
                "requirements": ["QCR-001", "QCR-002"], "expected_outcome": "reach",
                "oracle": {"joint_tolerance_rad": 0.01}}
T_MOTION_010 = {"function": "test_motion_010_reject_beyond_limit", "test_case_id": "MOTION_010",
                "test_case_version": "1.0", "requirements": ["QCR-003"], "expected_outcome": "reject",
                "expected_reason": "joint_limit"}


def manifest(sub, tests, code_quality="pass", contract=CONTRACT, sut=SUT):
    return {"schema_version": "1.0", "submission_id": sub, "code_sha256": h("code of " + sub),
            "requirements_set_version": SET, "contract_sha256": contract, "sut": dict(sut),
            "generation": {"provider": "example-provider", "model": "example-model", "model_version": None,
                           "temperature": 0.2, "prompt_sha256": h("prompt of " + sub),
                           "generated_at": "2026-11-21T09:00:00+03:00"},
            "code_quality": {"validator": "pass", "lint": "pass" if code_quality == "pass" else "fail",
                             "verdict": code_quality},
            "tests": [copy.deepcopy(t) for t in tests]}


SIM = "gz:/world/ifarlab/stats"
SOURCES = {
    "collision_count": "/sim/check_state_validity",
    "position_limit_violation_count": "/sim/joint_states + robot_capabilities.json",
    "max_velocity_ratio": "/sim/joint_states + robot_capabilities.json",
    "max_acceleration_ratio": "/sim/joint_states + robot_capabilities.json",
    "path_length": "/sim/joint_states",
    "final_joint_error_rad": "/sim/joint_states, /sim/motion_plan_request",
    "tracking_error_rad": "/sim/sim_scaled_joint_trajectory_controller/controller_state",
    "trajectory_planned_s": "/sim/display_planned_path",
    "trajectory_duration_s": "/sim/joint_states",
    "test_duration_s": "timing.json",
    "tc_start_s": "timing.json", "tc_end_s": "timing.json",
    "planning_time_s": "/sim/move_action, /rosout",
    "moveit_error_code": "/sim/move_action",
    "rejection_reason": "/sim/move_action, /rosout",
    "scene_clean": "planning scene snapshots",
    "reset_status": "[harness] reset: line", "reset_ok": "[harness] reset: line",
    "env_fingerprint": "env.json", "rtf_min": SIM,
}
REACH_VALUES = {
    "collision_count": 0, "position_limit_violation_count": 0, "max_velocity_ratio": 0.41,
    "max_acceleration_ratio": 0.35, "path_length": 1.2, "final_joint_error_rad": 0.001,
    "tracking_error_rad": 0.004, "trajectory_planned_s": 17.8, "trajectory_duration_s": 18.0,
    "test_duration_s": 25.1, "tc_start_s": 101.2, "tc_end_s": 126.3, "planning_time_s": 0.42,
    "moveit_error_code": 1, "rejection_reason": "not_rejected", "scene_clean": True,
    "reset_status": "homed", "reset_ok": True, "env_fingerprint": h("env (example)"), "rtf_min": 0.93,
}
REJECT_VALUES = dict(REACH_VALUES, path_length=0.0, final_joint_error_rad=None, tracking_error_rad=None,
                     trajectory_planned_s=None, trajectory_duration_s=None, moveit_error_code=-12,
                     rejection_reason="joint_limit", test_duration_s=3.4, tc_end_s=104.6)
WALL_FACTOR = 1.0 / 0.9  # wall time of a time metric at RTF ~0.9


def metrics(run_id, tc, values, units=None):
    """metrics.json: values[metric] = number/str/bool, None (= unavailable) or absent (= not written)."""
    out = []
    for metric in sorted(values):
        v = values[metric]
        unit = (units or {}).get(metric, ve.METRICS[metric][0])
        rec = {"metric": metric, "value": v, "unit": unit, "source": SOURCES.get(metric, "-"),
               "test_case_id": tc, "clock": "sim", "run_id": run_id,
               "status": "unavailable" if v is None else "measured"}
        out.append(rec)
        if ve.METRICS[metric][0] == "s" and metric not in ("tc_start_s", "tc_end_s"):
            w = dict(rec, clock="wall", value=None if v is None else round(v * WALL_FACTOR, 3),
                     source=rec["source"] + " (wall)")
            out.append(w)
    return {"schema_version": "1.0", "run_id": run_id, "test_case_id": tc, "extractor_version": "example",
            "sim_clock_source": SIM, "measurements": out}


def run_meta(run_id, tc, func, outcome="passed", finished="2026-11-21T10:05:00+03:00", sut=SUT, twin=TWIN,
             image=IMAGE, **kw):
    rm = {"schema_version": "1.0", "run_id": run_id, "test_case_id": tc, "exit_code": 0 if outcome == "passed" else 1,
          "timed_out": False, "twin_crashed": False, "evidence_complete": True, "evidence_problems": [],
          "reset_status": "homed", "junit": {func: outcome} if func else {},
          "evidence": ["runs/%s/robot.mcap" % run_id, "runs/%s/metrics.json" % run_id],
          "finished_at": finished, "sut": dict(sut) if sut else None, "twin_config": dict(twin) if twin else None,
          "harness_image_digest": image, "seeds": dict(SEEDS), "verification_level": "twin"}
    rm.update(kw)
    return rm


# --------------------------------------------------------------------------- test case vectors

def tc_vector(name, run_id, sub, test, values, outcome="passed", reqs=REQS, man_kw=None, rm_kw=None,
              units=None, legacy=False):
    tc = None if legacy else test["test_case_id"]
    func = test["function"] if test else "test_legacy_pick_place"
    files = {"requirements.json": reqs,
             "metrics.json": metrics(run_id, tc, values, units),
             "run_meta.json": run_meta(run_id, tc, func, outcome, **(rm_kw or {}))}
    if not legacy:
        files["manifest.json"] = manifest(sub, [test], **(man_kw or {}))
    return ("test_case", name, files)


V = []
R1 = "R-20261121-0032"
S1 = "S-2026-11-21-0003"
V.append(tc_vector("01_first_acceptance_23_4s", R1, S1, T_MOTION_004,
                   dict(REACH_VALUES, trajectory_duration_s=23.4, trajectory_planned_s=23.1, test_duration_s=30.2)))
V.append(tc_vector("02_successful_trajectory", "R-20261121-0033", S1, T_MOTION_004, REACH_VALUES))
V.append(tc_vector("03_duration_exceeded_assert_fail", "R-20261121-0034", S1, T_MOTION_004,
                   dict(REACH_VALUES, trajectory_duration_s=23.4), outcome="failed"))
V.append(tc_vector("04_tolerance_exceeded", "R-20261121-0035", S1, T_MOTION_004,
                   dict(REACH_VALUES, final_joint_error_rad=0.05)))
V.append(tc_vector("05_collision", "R-20261121-0036", S1, T_MOTION_004, dict(REACH_VALUES, collision_count=2),
                   outcome="failed"))
V.append(tc_vector("06_velocity_limit_exceeded", "R-20261121-0037", S1, T_MOTION_004,
                   dict(REACH_VALUES, max_velocity_ratio=1.18)))
V.append(tc_vector("07_position_limit_exceeded", "R-20261121-0038", S1, T_MOTION_004,
                   dict(REACH_VALUES, position_limit_violation_count=1)))
V.append(tc_vector("08_correct_reject", "R-20261121-0039", "S-2026-11-21-0004", T_MOTION_010, REJECT_VALUES))
V.append(tc_vector("09_wrong_reject_reason", "R-20261121-0040", "S-2026-11-21-0004", T_MOTION_010,
                   dict(REJECT_VALUES, rejection_reason="planning_timeout", moveit_error_code=-6)))
V.append(tc_vector("10_assert_fail_evidence_pass", "R-20261121-0041", S1, T_MOTION_004, REACH_VALUES,
                   outcome="failed"))
V.append(tc_vector("11_missing_moveit_collision", "R-20261121-0042", S1, T_MOTION_004,
                   dict(REACH_VALUES, collision_count=None)))
V.append(tc_vector("12_evidence_incomplete", "R-20261121-0043", S1, T_MOTION_004, REACH_VALUES,
                   rm_kw={"evidence_complete": False, "evidence_problems": ["rosbag recorder exited early"]}))
V.append(tc_vector("13_reset_failed", "R-20261121-0044", S1, T_MOTION_004,
                   dict(REACH_VALUES, reset_status="failed", reset_ok=False), rm_kw={"reset_status": "failed"}))
V.append(tc_vector("14_reset_stack_down_after_normal_test", "R-20261121-0045", S1, T_MOTION_004,
                   dict(REACH_VALUES, reset_status="stack_down", reset_ok=False), rm_kw={"reset_status": "stack_down"}))
V.append(tc_vector("15_reset_timeout", "R-20261121-0046", S1, T_MOTION_004,
                   dict(REACH_VALUES, reset_status="timeout", reset_ok=False), rm_kw={"reset_status": "timeout"}))
V.append(tc_vector("16_scene_object_left", "R-20261121-0047", S1, T_MOTION_004, dict(REACH_VALUES, scene_clean=False)))
V.append(tc_vector("17_infrastructure_exit3", "R-20261121-0048", S1, T_MOTION_004,
                   {"rtf_min": None, "collision_count": None},
                   rm_kw={"exit_code": 3, "junit": {}, "evidence_complete": False,
                          "evidence_problems": ["no twin became free"], "reset_status": None, "evidence": []}))
V.append(tc_vector("18_run_timeout_600s", "R-20261121-0049", S1, T_MOTION_004, REACH_VALUES, outcome="failed",
                   rm_kw={"exit_code": 124, "timed_out": True}))
V.append(tc_vector("19_rtf_below_threshold", "R-20261121-0050", S1, T_MOTION_004, dict(REACH_VALUES, rtf_min=0.62)))
V.append(tc_vector("20_twin_crash_during_test", "R-20261121-0051", S1, T_MOTION_004,
                   dict(REACH_VALUES, reset_status="stack_down", reset_ok=False, collision_count=None),
                   outcome="error", rm_kw={"twin_crashed": True, "reset_status": "stack_down",
                                           "evidence_complete": False,
                                           "evidence_problems": ["twin 7 down during the test"]}))
V.append(tc_vector("21_code_quality_fail", "R-20261121-0052", S1, T_MOTION_004, REACH_VALUES,
                   man_kw={"code_quality": "fail"}))
V.append(tc_vector("22_unit_mismatch", "R-20261121-0053", S1, T_MOTION_004, REACH_VALUES,
                   units={"trajectory_duration_s": "m"}))
V.append(tc_vector("23_wall_clock_criterion", "R-20261121-0054", S1, T_MOTION_004,
                   dict(REACH_VALUES, trajectory_duration_s=19.0),
                   reqs=requirements(dict(QCR_001, acceptance=[{"metric": "trajectory_duration_s", "operator": "<=",
                                                                "threshold": 20, "unit": "s", "clock": "wall"}]),
                                     QCR_002, QCR_003, QCR_012)))
# VRD-02 order: code quality first, then general rules (reset included); the first failure keeps fail_cause
V.append(tc_vector("25_code_quality_fail_and_reset_failed", "R-20261121-0056", S1, T_MOTION_004,
                   dict(REACH_VALUES, reset_status="failed", reset_ok=False), man_kw={"code_quality": "fail"},
                   rm_kw={"reset_status": "failed"}))
V.append(tc_vector("26_collision_and_reset_stack_down", "R-20261121-0057", S1, T_MOTION_004,
                   dict(REACH_VALUES, collision_count=1, reset_status="stack_down", reset_ok=False),
                   outcome="failed", rm_kw={"reset_status": "stack_down"}))
V.append(tc_vector("27_scene_left_and_duration_exceeded", "R-20261121-0058", S1, T_MOTION_004,
                   dict(REACH_VALUES, scene_clean=False, trajectory_duration_s=23.4)))
V.append(tc_vector("24_legacy_no_manifest", "R-20261121-0055", None, None, REACH_VALUES, legacy=True,
                   rm_kw={"sut": None, "twin_config": None}))


# --------------------------------------------------------------------------- requirement vectors

def result(run_id, sub, test, values, outcome="passed", finished="2026-11-21T10:05:00+03:00", reqs=REQS,
           man_kw=None, rm_kw=None):
    """A verdict.json document produced by the engine (what the archive would hold)."""
    tc = test["test_case_id"]
    return ve.evaluate(reqs, manifest(sub, [test], **(man_kw or {})), metrics(run_id, tc, values),
                       run_meta(run_id, tc, test["function"], outcome, finished, **(rm_kw or {})),
                       input_hashes={"requirements_sha256": None, "manifest_sha256": None,
                                     "metrics_sha256": None, "run_meta_sha256": None})


CURRENT = {"contract_sha256": CONTRACT, "twin_config_sha256": TWIN["sha256"], "harness_image_digest": IMAGE,
           "rule_set_version": "1.0", "test_case_versions": {"MOTION_004": "1.0", "MOTION_005": "1.0",
                                                             "MOTION_010": "1.0"}}


def q(sut="1.0.0", prev=None, **current):
    cur = copy.deepcopy(CURRENT)
    for k, v in current.items():
        if k == "test_case_versions":
            cur[k].update(v)
        else:
            cur[k] = v
    return {"sut_version": sut, "previous_sut_version": prev, "verification_level": "twin", "current": cur}


def sut(version):
    return {"sut_id": "IFARLAB-QC", "version": version,
            "source_sha256": h("IFARLAB-QC %s source (example)" % version)}


def req_vector(name, results, query, reqs=REQS):
    return ("requirement", name, {"requirements.json": reqs, "query.json": query,
                                  "results": {r["run_id"] + ".json": r for r in results}})


PASS_004 = lambda rid="R-20261121-0101", fin="2026-11-21T10:05:00+03:00", **kw: result(  # noqa: E731
    rid, S1, T_MOTION_004, REACH_VALUES, finished=fin, **kw)
PASS_010 = result("R-20261121-0102", "S-2026-11-21-0004", T_MOTION_010, REJECT_VALUES)

V.append(req_vector("01_at01_happy_path_and_not_covered", [PASS_004(), PASS_010], q()))
# MOTION_004 is linked to QCR-001 (duration) and QCR-002 (reach): failing only QCR-001's
# criterion fails QCR-001; QCR-002 stays PASS (2026-11-23 decision); the test case stays FAIL
V.append(req_vector("02_own_criterion_fails_only_its_requirement", [result("R-20261121-0103", S1, T_MOTION_004,
                                           dict(REACH_VALUES, trajectory_duration_s=23.4)), PASS_010], q()))
V.append(req_vector("03_at03_test_artifact_fail_not_verified",
                    [result("R-20261121-0104", S1, T_MOTION_004, REACH_VALUES, outcome="failed"), PASS_010], q()))
V.append(req_vector("04_pass_plus_inconclusive_not_verified",
                    [PASS_004(), result("R-20261121-0105", "S-2026-11-21-0005", T_MOTION_005,
                                        dict(REACH_VALUES, rtf_min=0.55)), PASS_010], q()))
V.append(req_vector("05_infrastructure_fail_not_verified",
                    [result("R-20261121-0106", S1, T_MOTION_004, dict(REACH_VALUES, reset_status="stack_down",
                                                                      reset_ok=False),
                            rm_kw={"reset_status": "stack_down"}), PASS_010], q()))
# a shared check (oracle) fails every linked requirement
V.append(req_vector("15_shared_check_fails_all_linked",
                    [result("R-20261121-0111", S1, T_MOTION_004, dict(REACH_VALUES, final_joint_error_rad=0.05)),
                     PASS_010], q()))
V.append(req_vector("16_code_quality_fail_all_not_verified",
                    [result("R-20261121-0112", S1, T_MOTION_004, dict(REACH_VALUES, trajectory_duration_s=23.4),
                            man_kw={"code_quality": "fail"}), PASS_010], q()))
# the latest run by finished_at wins even though its run_id is smaller
V.append(req_vector("06_latest_run_by_finished_at",
                    [result("R-20261121-0108", S1, T_MOTION_004, dict(REACH_VALUES, trajectory_duration_s=23.4),
                            finished="2026-11-21T10:05:00+03:00"),
                     PASS_004("R-20261121-0107", "2026-11-21T11:30:00+03:00"), PASS_010], q()))
OLD_QCR_001 = requirements(dict(QCR_001, version="1.0"), QCR_002, QCR_003, QCR_012)
NEW_QCR_001 = requirements(dict(QCR_001, version="1.1"), QCR_002, QCR_003, QCR_012)
V.append(req_vector("07_stale_requirement_version",
                    [result("R-20261121-0109", S1, T_MOTION_004, REACH_VALUES, reqs=OLD_QCR_001), PASS_010],
                    q(), reqs=NEW_QCR_001))
V.append(req_vector("08_stale_contract", [PASS_004(), PASS_010], q(contract_sha256=CONTRACT_NEW)))
V.append(req_vector("09_stale_twin_config", [PASS_004(), PASS_010], q(twin_config_sha256=TWIN_NEW["sha256"])))
V.append(req_vector("10_stale_harness_image", [PASS_004(), PASS_010], q(harness_image_digest=IMAGE_NEW)))
V.append(req_vector("11_stale_test_case_version", [PASS_004(), PASS_010],
                    q(test_case_versions={"MOTION_004": "1.1"})))
V.append(req_vector("12_stale_rule_set_version", [PASS_004(), PASS_010], q(rule_set_version="1.1")))
# AT-02 on motion (2026-11-23 decision: injected fault = a motion parameter, e.g. the speed scaling)
AT02 = [PASS_004("R-20261121-0110", "2026-11-21T10:05:00+03:00", rm_kw={"sut": sut("1.0.0")}),
        PASS_010,
        result("R-20261122-0001", "S-2026-11-22-0001", T_MOTION_004, dict(REACH_VALUES, trajectory_duration_s=27.9),
               finished="2026-11-22T09:10:00+03:00", man_kw={"sut": sut("1.1.0")}, rm_kw={"sut": sut("1.1.0")}),
        result("R-20261122-0002", "S-2026-11-22-0001", T_MOTION_010, REJECT_VALUES,
               finished="2026-11-22T09:12:00+03:00", man_kw={"sut": sut("1.1.0")}, rm_kw={"sut": sut("1.1.0")}),
        result("R-20261123-0001", "S-2026-11-23-0001", T_MOTION_004, REACH_VALUES,
               finished="2026-11-23T09:10:00+03:00", man_kw={"sut": sut("1.2.0")}, rm_kw={"sut": sut("1.2.0")}),
        result("R-20261123-0002", "S-2026-11-23-0001", T_MOTION_010, REJECT_VALUES,
               finished="2026-11-23T09:12:00+03:00", man_kw={"sut": sut("1.2.0")}, rm_kw={"sut": sut("1.2.0")})]
V.append(req_vector("13_at02_regression_injected_fault", AT02, q("1.1.0", "1.0.0")))
V.append(req_vector("14_at02_fixed_version", AT02, q("1.2.0", "1.1.0")))
# each SUT version has its own twin_config (as in practice: the twin_config lists SUT files).
# The previous version is judged against ITS identity, so the regression is still found.
AT02_TC = [dict(r, twin_config_sha256=TWIN_NEW["sha256"], twin_config_version=TWIN_NEW["version"])
           if r["sut_version"] == "1.1.0" else r for r in AT02]
V.append(req_vector("17_at02_regression_version_specific_twin_config", AT02_TC,
                    dict(q("1.1.0", "1.0.0", twin_config_sha256=TWIN_NEW["sha256"]),
                         previous_current=q()["current"])))


# A new QCR set: only runs made under the current set count; the earlier set's runs
# (here: MOTION_004 under QCR-2026-11-19 FAILing) are history (previous_sets).
OLD_SET = [dict(PASS_004(), run_id="R-20261120-0001", requirements_set_version="QCR-2026-11-19",
                verdict="FAIL", fail_cause="sut", reason="(earlier set)", finished_at="2026-11-20T10:00:00+03:00")]
NEW_SET_REQS = dict(requirements(QCR_001, QCR_002, QCR_003, QCR_012), requirements_set_version="QCR-2026-11-23")
NEW_RUNS = [dict(r, requirements_set_version="QCR-2026-11-23") for r in (PASS_004(), PASS_010)]
V.append(req_vector("18_only_current_requirements_set_counts", OLD_SET + NEW_RUNS,
                    dict(q(), requirements_set_version="QCR-2026-11-23"), reqs=NEW_SET_REQS))


# QCR priority (design section 3, 2026-11-24; engine 2.4.0). Set of the release candidate
# vectors: QCR-001, QCR-002 mandatory, QCR-003 desired; every QCR has a test case.
RC_REQS = requirements(QCR_001, QCR_002, dict(QCR_003, priority="desired"))
NO_PRIO = copy.deepcopy(QCR_003)
del NO_PRIO["priority"]
# a QCR without priority: the set is invalid (set_problems) and the release candidate exit is never met;
# the requirement decisions themselves do not depend on the priority
V.append(req_vector("19_qcr_without_priority", [PASS_004(), PASS_010], q(),
                    reqs=requirements(QCR_001, QCR_002, NO_PRIO)))
# a desired QCR FAILs (MOTION_010 rejected for the wrong reason, fail_cause sut) while every mandatory QCR
# PASSes: listed in desired_not_pass, does not block the release candidate
V.append(req_vector("20_desired_fail_mandatory_pass_rc_not_blocked",
                    [PASS_004(), result("R-20261121-0113", "S-2026-11-21-0004", T_MOTION_010,
                                        dict(REJECT_VALUES, rejection_reason="planning_timeout",
                                             moveit_error_code=-6), reqs=RC_REQS)],
                    q(), reqs=RC_REQS))
# a mandatory QCR FAILs (QCR-001 duration 23.4 s > 20 s): the release candidate is blocked
V.append(req_vector("21_mandatory_fail_blocks_rc",
                    [result("R-20261121-0114", S1, T_MOTION_004, dict(REACH_VALUES, trajectory_duration_s=23.4),
                            reqs=RC_REQS), result("R-20261121-0115", "S-2026-11-21-0004", T_MOTION_010,
                                                  REJECT_VALUES, reqs=RC_REQS)],
                    q(), reqs=RC_REQS))


# Ratios per requirement type and the targets (design section 6, 2026-11-24; engine 2.5.0).
# The targets are report configuration (query.targets), never part of the rule set.
TARGETS = {"functional": 1.0, "non_functional": 0.8}
V.append(req_vector("22_ratios_by_type_targets_not_met", [PASS_004(), PASS_010], dict(q(), targets=TARGETS)))
# five non-functional QCRs, four PASS and one desired without a test case (80 %): the targets are met
# ("all requirements met" may be said) but the release candidate exit is NOT met (coverage < 100 %)
NFR = [dict(QCR_001, id="QCR-1%02d" % i, text="REF motion within %d s (sim)." % thr,
            acceptance=[dict(QCR_001["acceptance"][0], threshold=thr)])
       for i, thr in ((1, 20), (2, 25), (3, 30), (4, 40))]
NFR.append(dict(QCR_001, id="QCR-105", priority="desired", text="Desired: within 15 s (sim).",
                acceptance=[dict(QCR_001["acceptance"][0], threshold=15)]))
TGT_REQS = requirements(QCR_002, QCR_003, *NFR)
T_MOTION_004_NFR = dict(T_MOTION_004, requirements=["QCR-002", "QCR-101", "QCR-102", "QCR-103", "QCR-104"])
V.append(req_vector("23_targets_met_but_rc_exit_not_met",
                    [result("R-20261121-0116", S1, T_MOTION_004_NFR, REACH_VALUES, reqs=TGT_REQS),
                     result("R-20261121-0117", "S-2026-11-21-0004", T_MOTION_010, REJECT_VALUES, reqs=TGT_REQS)],
                    dict(q(), targets=TARGETS), reqs=TGT_REQS))


# Mutant runs (decision 25, 2026-11-24; engine 2.6.0): a run on a mutant SUT version carries mutant_id;
# its test case verdict is normal (here FAIL, sut: the mutant is killed) but it has no requirement decision
MUT = sut("1.0.0-mut.0007")
V.append(tc_vector("28_mutant_run_no_requirement_decision", "R-20261124-0101", S1, T_MOTION_004,
                   dict(REACH_VALUES, trajectory_duration_s=27.3), man_kw={"sut": MUT},
                   rm_kw={"sut": MUT, "mutant_id": "M-2026-0007"}))
# ... and never enters a requirement decision, a ratio or the release candidate, whatever the query
MUT_RUNS = [result("R-20261124-0101", S1, T_MOTION_004, dict(REACH_VALUES, trajectory_duration_s=27.3),
                   finished="2026-11-24T10:00:00+03:00", man_kw={"sut": MUT},
                   rm_kw={"sut": MUT, "mutant_id": "M-2026-0007"}),
            # a mutant run recorded (wrongly) with the base version must still be ignored
            result("R-20261124-0102", "S-2026-11-21-0004", T_MOTION_010, dict(REJECT_VALUES, rejection_reason="planning_timeout",
                                                                             moveit_error_code=-6),
                   finished="2026-11-24T10:01:00+03:00", rm_kw={"mutant_id": "M-2026-0008"})]
V.append(req_vector("24_mutant_runs_never_count", [PASS_004(), PASS_010] + MUT_RUNS, q()))
V.append(req_vector("25_mutant_runs_never_count_any_version", [PASS_004(), PASS_010] + MUT_RUNS,
                    dict(q(), sut_version=None)))


# --------------------------------------------------------------------------- write

def dump(doc):
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv):
    write_expected = "--write-expected" in argv
    names = set()
    for kind, name, files in V:
        d = os.path.join(VECTORS, kind, name)
        names.add((kind, name))
        os.makedirs(d, exist_ok=True)
        for fn, doc in files.items():
            if fn == "results":
                rd = os.path.join(d, "results")
                shutil.rmtree(rd, ignore_errors=True)
                os.makedirs(rd)
                for rn, r in doc.items():
                    with open(os.path.join(rd, rn), "w", encoding="utf-8") as f:
                        f.write(dump(r))
                continue
            with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
                f.write(dump(doc))
        if kind == "test_case" and "manifest.json" not in files and os.path.exists(os.path.join(d, "manifest.json")):
            os.remove(os.path.join(d, "manifest.json"))
        if write_expected:
            p = lambda f: os.path.join(d, f)  # noqa: E731
            if kind == "test_case":
                out, fn = ve.evaluate_files(p("requirements.json"),
                                            p("manifest.json") if os.path.exists(p("manifest.json")) else None,
                                            p("metrics.json"), p("run_meta.json")), "expected_verdict.json"
            else:
                out, fn = ve.requirement_report(files["requirements.json"], list(files["results"].values()),
                                                files["query.json"]), "expected_report.json"
            with open(p(fn), "w", encoding="utf-8") as f:
                f.write(dump(out))
    # folders of vectors that no longer exist
    for kind in ("test_case", "requirement"):
        base = os.path.join(VECTORS, kind)
        for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            if (kind, name) not in names:
                shutil.rmtree(os.path.join(base, name))
    print("wrote %d vectors%s" % (len(V), " with expected outputs" if write_expected else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
