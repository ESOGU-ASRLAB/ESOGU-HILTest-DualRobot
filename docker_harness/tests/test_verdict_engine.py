"""Task 2 (VRD-01...05, EXE-07): the verdict engine and its test vectors.

The stored expected outputs are checked byte for byte by `vectors`; this file checks
the MEANING of every vector on its own, so a wrong expected file cannot hide a bug.
These are pure unit tests (no ROS, no twin)."""
import ast
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.join(HERE, "..")
VEC = os.path.join(HARNESS, "contracts", "vectors")
ENGINE = os.path.join(HARNESS, "stlc_trace", "verdict_engine.py")
sys.path.insert(0, os.path.join(HARNESS, "stlc_trace"))
import verdict_engine as ve  # noqa: E402


def load(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return json.load(f)


def tc(name):
    return load(VEC, "test_case", name, "expected_verdict.json")


def report(name):
    return load(VEC, "requirement", name, "expected_report.json")


def status(rep):
    return {r["requirement_id"]: r["status"] for r in rep["requirements"]}


class Vectors(unittest.TestCase):
    def test_engine_reproduces_every_stored_vector(self):
        passed, failures = ve.run_vectors(VEC)
        self.assertEqual(failures, [])
        self.assertEqual(passed, 53)

    def test_test_case_vector_meanings(self):
        # name: (validity, verdict, fail_cause, contradiction)
        expect = {
            "01_first_acceptance_23_4s": ("VALID", "FAIL", "sut", True),
            "02_successful_trajectory": ("VALID", "PASS", None, False),
            "03_duration_exceeded_assert_fail": ("VALID", "FAIL", "sut", False),
            "04_tolerance_exceeded": ("VALID", "FAIL", "sut", True),
            "05_collision": ("VALID", "FAIL", "sut", False),
            "06_velocity_limit_exceeded": ("VALID", "FAIL", "sut", True),
            "07_position_limit_exceeded": ("VALID", "FAIL", "sut", True),
            "08_correct_reject": ("VALID", "PASS", None, False),
            "09_wrong_reject_reason": ("VALID", "FAIL", "sut", True),
            "10_assert_fail_evidence_pass": ("VALID", "FAIL", "test_artifact", True),
            "11_missing_moveit_collision": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "12_evidence_incomplete": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "13_reset_failed": ("VALID", "FAIL", "sut", False),
            "14_reset_stack_down_after_normal_test": ("VALID", "FAIL", "infrastructure", False),
            "15_reset_timeout": ("VALID", "FAIL", "infrastructure", False),
            "16_scene_object_left": ("VALID", "FAIL", "test_artifact", False),
            "17_infrastructure_exit3": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "18_run_timeout_600s": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "19_rtf_below_threshold": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "20_twin_crash_during_test": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "21_code_quality_fail": ("VALID", "FAIL", "test_artifact", False),
            "22_unit_mismatch": ("INCONCLUSIVE", "INCONCLUSIVE", None, False),
            "23_wall_clock_criterion": ("VALID", "FAIL", "sut", True),
            "24_legacy_no_manifest": ("VALID", None, None, False),
            "25_code_quality_fail_and_reset_failed": ("VALID", "FAIL", "test_artifact", False),
            "26_collision_and_reset_stack_down": ("VALID", "FAIL", "sut", False),
            "27_scene_left_and_duration_exceeded": ("VALID", "FAIL", "test_artifact", True),
            "28_mutant_run_no_requirement_decision": ("VALID", "FAIL", "sut", True),
        }
        self.assertEqual(sorted(expect), sorted(os.listdir(os.path.join(VEC, "test_case"))))
        for name, (validity, verdict, cause, contra) in expect.items():
            v = tc(name)
            with self.subTest(name=name):
                self.assertEqual((v["validity"], v["verdict"], v["fail_cause"], v["contradiction"]),
                                 (validity, verdict, cause, contra))

    def test_reasons_name_the_decisive_cause(self):
        self.assertEqual(tc("01_first_acceptance_23_4s")["reason"], "QCR-001: trajectory_duration_s 23.4 > 20 s")
        self.assertIn("rejection_reason planning_timeout != joint_limit", tc("09_wrong_reject_reason")["reason"])
        self.assertTrue(tc("13_reset_failed")["reason"].startswith("reset_status failed"))
        self.assertEqual(tc("19_rtf_below_threshold")["reason"], "rtf_min 0.62 < 0.7")
        self.assertIn("collision_count unavailable", tc("11_missing_moveit_collision")["reason"])
        self.assertIn("(wall)", tc("23_wall_clock_criterion")["reason"])
        self.assertTrue(tc("20_twin_crash_during_test")["reason"].startswith("infrastructure: twin crashed"))

    def test_first_acceptance_matches_design_example(self):
        """Design section 5 / task doc Gorev 2: the expected verdict.json summary."""
        v = tc("01_first_acceptance_23_4s")
        want = {"run_id": "R-20261121-0032", "submission_id": "S-2026-11-21-0003", "test_case_id": "MOTION_004",
                "rule_set_version": "1.0", "admission": "ACCEPTED", "validity": "VALID", "code_quality": "pass",
                "assertion": "PASS", "robot_evaluation": "FAIL", "verdict": "FAIL", "contradiction": True,
                "fail_cause": "sut", "verification_level": "twin", "seeds": {"ompl": 42, "gazebo": 7},
                "reason": "QCR-001: trajectory_duration_s 23.4 > 20 s"}
        for k, val in want.items():
            self.assertEqual(v[k], val, k)
        self.assertEqual(v["sut_version"], "1.0.0")
        self.assertRegex(v["twin_config_sha256"], "^[0-9a-f]{64}$")
        c0, c1 = v["checks"][0], v["checks"][1]
        self.assertEqual((c0["requirement_id"], c0["metric"], c0["actual"], c0["operator"], c0["threshold"],
                          c0["unit"], c0["passed"], c0["clock"]),
                         ("QCR-001", "trajectory_duration_s", 23.4, "<=", 20, "s", False, "sim"))
        self.assertEqual((c1["source"], c1["metric"], c1["actual"], c1["threshold"], c1["passed"]),
                         ("oracle", "final_joint_error_rad", 0.001, 0.01, True))
        coll = next(c for c in v["checks"] if c["metric"] == "collision_count")
        self.assertEqual((coll["source"], coll["actual"], coll["passed"]), ("general", 0, True))
        self.assertEqual(v["evidence"], ["runs/R-20261121-0032/robot.mcap", "runs/R-20261121-0032/metrics.json"])
        self.assertEqual([(r["requirement_id"], r["status"]) for r in v["requirements"]],
                         [("QCR-001", "FAIL"), ("QCR-002", "PASS")])

    def test_legacy_run_has_no_verdict_and_no_requirement(self):
        v = tc("24_legacy_no_manifest")
        self.assertIsNone(v["verdict"])
        self.assertEqual(v["requirements"], [])
        self.assertFalse(v["manifest"])

    def test_code_quality_fail_still_records_robot_evaluation(self):
        v = tc("21_code_quality_fail")
        self.assertEqual((v["robot_evaluation"], v["assertion"]), ("PASS", "PASS"))

    def test_failed_checks_carry_fail_cause(self):
        for name in os.listdir(os.path.join(VEC, "test_case")):
            for c in tc(name)["checks"]:
                with self.subTest(name=name, metric=c["metric"]):
                    self.assertEqual("fail_cause" in c, c["passed"] is False)


class RequirementVectors(unittest.TestCase):
    def test_meanings(self):
        base = {"QCR-003": "PASS", "QCR-012": "NOT_COVERED"}
        expect = {
            "01_at01_happy_path_and_not_covered": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "02_own_criterion_fails_only_its_requirement": dict(base, **{"QCR-001": "FAIL", "QCR-002": "PASS"}),
            "03_at03_test_artifact_fail_not_verified": dict(base, **{"QCR-001": "NOT_VERIFIED", "QCR-002": "NOT_VERIFIED"}),
            "04_pass_plus_inconclusive_not_verified": dict(base, **{"QCR-001": "NOT_VERIFIED", "QCR-002": "NOT_VERIFIED"}),
            "05_infrastructure_fail_not_verified": dict(base, **{"QCR-001": "NOT_VERIFIED", "QCR-002": "NOT_VERIFIED"}),
            "06_latest_run_by_finished_at": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "07_stale_requirement_version": dict(base, **{"QCR-001": "STALE", "QCR-002": "PASS"}),
            "08_stale_contract": {"QCR-001": "STALE", "QCR-002": "STALE", "QCR-003": "STALE", "QCR-012": "NOT_COVERED"},
            "09_stale_twin_config": {"QCR-001": "STALE", "QCR-002": "STALE", "QCR-003": "STALE", "QCR-012": "NOT_COVERED"},
            "10_stale_harness_image": {"QCR-001": "STALE", "QCR-002": "STALE", "QCR-003": "STALE", "QCR-012": "NOT_COVERED"},
            "11_stale_test_case_version": dict(base, **{"QCR-001": "STALE", "QCR-002": "STALE"}),
            "12_stale_rule_set_version": {"QCR-001": "STALE", "QCR-002": "STALE", "QCR-003": "STALE", "QCR-012": "NOT_COVERED"},
            "13_at02_regression_injected_fault": dict(base, **{"QCR-001": "FAIL", "QCR-002": "PASS"}),
            "14_at02_fixed_version": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "15_shared_check_fails_all_linked": dict(base, **{"QCR-001": "FAIL", "QCR-002": "FAIL"}),
            "16_code_quality_fail_all_not_verified": dict(base, **{"QCR-001": "NOT_VERIFIED",
                                                                   "QCR-002": "NOT_VERIFIED"}),
            "17_at02_regression_version_specific_twin_config": dict(base, **{"QCR-001": "FAIL", "QCR-002": "PASS"}),
            "18_only_current_requirements_set_counts": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "19_qcr_without_priority": {"QCR-001": "PASS", "QCR-002": "PASS", "QCR-003": "PASS"},
            "20_desired_fail_mandatory_pass_rc_not_blocked": {"QCR-001": "PASS", "QCR-002": "PASS", "QCR-003": "FAIL"},
            "21_mandatory_fail_blocks_rc": {"QCR-001": "FAIL", "QCR-002": "PASS", "QCR-003": "PASS"},
            "22_ratios_by_type_targets_not_met": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "24_mutant_runs_never_count": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "25_mutant_runs_never_count_any_version": dict(base, **{"QCR-001": "PASS", "QCR-002": "PASS"}),
            "23_targets_met_but_rc_exit_not_met": {"QCR-002": "PASS", "QCR-003": "PASS", "QCR-101": "PASS",
                                                   "QCR-102": "PASS", "QCR-103": "PASS", "QCR-104": "PASS",
                                                   "QCR-105": "NOT_COVERED"},
        }
        self.assertEqual(sorted(expect), sorted(os.listdir(os.path.join(VEC, "requirement"))))
        for name, st in expect.items():
            with self.subTest(name=name):
                self.assertEqual(status(report(name)), st)

    def test_each_stale_trigger_is_named(self):
        words = {"07_stale_requirement_version": "requirement version 1.0 -> 1.1",
                 "08_stale_contract": "contract changed", "09_stale_twin_config": "twin_config changed",
                 "10_stale_harness_image": "harness image changed",
                 "11_stale_test_case_version": "test_case_version 1.0 -> 1.1",
                 "12_stale_rule_set_version": "rule_set_version changed"}
        for name, w in words.items():
            with self.subTest(name=name):
                self.assertIn(w, report(name)["requirements"][0]["reason"])

    def test_regressions_and_ratios(self):
        r13 = report("13_at02_regression_injected_fault")
        self.assertEqual([x["requirement_id"] for x in r13["regressions"]], ["QCR-001"])
        self.assertEqual(report("14_at02_fixed_version")["regressions"], [])
        self.assertEqual([x["requirement_id"] for x in
                          report("17_at02_regression_version_specific_twin_config")["regressions"]], ["QCR-001"])
        ok = report("01_at01_happy_path_and_not_covered")["ratios"]
        self.assertEqual((ok["requirements_total"], ok["covered"], ok["passed"], ok["coverage"], ok["verification"]),
                         (4, 3, 3, 0.75, 0.75))
        self.assertEqual((ok["acceptance_total"], ok["acceptance_checked"]), (2, 1))

    def test_test_case_verdict_unchanged_but_other_requirement_passes(self):
        rep = report("02_own_criterion_fails_only_its_requirement")
        q1, q2 = rep["requirements"][0], rep["requirements"][1]
        self.assertEqual([(e["verdict"], e["outcome"], e["outcome_fail_cause"]) for e in q1["test_cases"]],
                         [("FAIL", "FAIL", "sut")])
        self.assertEqual([(e["verdict"], e["outcome"], e["outcome_fail_cause"]) for e in q2["test_cases"]],
                         [("FAIL", "PASS", None)])

    def test_priority_and_release_candidate_exit(self):
        # K1 (2026-11-24): priority mandatory | desired, no default
        r19 = report("19_qcr_without_priority")
        self.assertEqual(r19["set_problems"], ["QCR-003: priority missing (mandatory | desired; no default)"])
        self.assertFalse(r19["release_candidate_exit"]["met"])
        self.assertIsNone(r19["requirements"][2]["priority"])
        r20 = report("20_desired_fail_mandatory_pass_rc_not_blocked")["release_candidate_exit"]
        self.assertTrue(r20["met"])
        self.assertTrue(r20["mandatory_all_pass"])
        self.assertEqual(r20["desired_not_pass"], [{"requirement_id": "QCR-003", "status": "FAIL"}])
        r21 = report("21_mandatory_fail_blocks_rc")["release_candidate_exit"]
        self.assertFalse(r21["met"])
        self.assertEqual(r21["mandatory_not_pass"], [{"requirement_id": "QCR-001", "status": "FAIL"}])
        self.assertEqual(r21["blocking"], ["mandatory QCR-001 FAIL"])
        r01 = report("01_at01_happy_path_and_not_covered")
        self.assertEqual(r01["mandatory_without_test_case"], ["QCR-012"])   # GEN-01
        self.assertFalse(r01["release_candidate_exit"]["met"])
        for name in os.listdir(os.path.join(VEC, "requirement")):
            for r in report(name)["requirements"]:
                self.assertIn(r["priority"], ("mandatory", "desired", None))

    def test_targets_separate_from_release_candidate_exit(self):
        r22 = report("22_ratios_by_type_targets_not_met")
        self.assertFalse(r22["all_requirements_met"]["met"])
        self.assertEqual(r22["ratios"]["by_type"]["functional"]["coverage"], 0.666667)
        r23 = report("23_targets_met_but_rc_exit_not_met")
        self.assertTrue(r23["all_requirements_met"]["met"])                 # NFR 4/5 = 80 % meets the target
        self.assertFalse(r23["release_candidate_exit"]["met"])              # coverage 6/7 < 100 %
        self.assertNotIn("all_requirements_met", report("01_at01_happy_path_and_not_covered"))  # no targets given

    def test_mutant_runs_never_count(self):
        # decision 25 (K4): a mutant run has its own test case verdict but no requirement decision
        self.assertEqual(tc("28_mutant_run_no_requirement_decision")["requirements"], [])
        self.assertEqual(tc("28_mutant_run_no_requirement_decision")["mutant_id"], "M-2026-0007")
        self.assertIsNone(tc("02_successful_trajectory")["mutant_id"])
        for name in ("24_mutant_runs_never_count", "25_mutant_runs_never_count_any_version"):
            rep = report(name)
            runs = {t["run_id"] for r in rep["requirements"] for t in r["test_cases"]}
            self.assertFalse(runs & {"R-20261124-0101", "R-20261124-0102"}, name)
            self.assertEqual(rep["ratios"], report("01_at01_happy_path_and_not_covered")["ratios"])
            self.assertEqual(rep["release_candidate_exit"], report("01_at01_happy_path_and_not_covered")["release_candidate_exit"])

    def test_mutant_outcome(self):
        p = {"run_id": "R-1", "verdict": "PASS"}
        f_sut = {"run_id": "R-2", "verdict": "FAIL", "fail_cause": "sut"}
        f_ta = {"run_id": "R-3", "verdict": "FAIL", "fail_cause": "test_artifact"}
        inc = {"run_id": "R-4", "verdict": "INCONCLUSIVE"}
        self.assertEqual(ve.mutant_outcome([p, f_sut, inc]), ("killed", ["R-2"]))
        self.assertEqual(ve.mutant_outcome([p, p]), ("survived", []))
        self.assertEqual(ve.mutant_outcome([p, inc]), ("inconclusive", []))
        self.assertEqual(ve.mutant_outcome([p, f_ta]), ("inconclusive", []))
        self.assertEqual(ve.mutant_outcome([]), ("inconclusive", []))

    def test_earlier_set_is_history_only(self):
        rep = report("18_only_current_requirements_set_counts")
        self.assertEqual(rep["previous_sets"], {"QCR-2026-11-19": {"runs": 1, "test_cases": ["MOTION_004"],
                                                                    "verdicts": {"FAIL": 1}}})
        self.assertEqual(rep["requirements_set_version"], "QCR-2026-11-23")

    def test_latest_is_by_finished_at_not_run_id(self):
        entry = report("06_latest_run_by_finished_at")["requirements"][0]["test_cases"][0]
        self.assertEqual((entry["run_id"], entry["verdict"]), ("R-20261121-0107", "PASS"))


class Determinism(unittest.TestCase):
    D = os.path.join(VEC, "test_case", "01_first_acceptance_23_4s")

    def files(self):
        return [os.path.join(self.D, f) for f in ("requirements.json", "manifest.json", "metrics.json", "run_meta.json")]

    def test_same_input_same_output(self):
        a = ve.dumps(ve.evaluate_files(*self.files()))
        b = ve.dumps(ve.evaluate_files(*self.files()))
        self.assertEqual(a, b)

    def test_inputs_are_sha256_of_file_bytes(self):
        v = ve.evaluate_files(*self.files())
        for key, path in zip(("requirements_sha256", "manifest_sha256", "metrics_sha256", "run_meta_sha256"),
                             self.files()):
            with open(path, "rb") as f:
                self.assertEqual(v["inputs"][key], hashlib.sha256(f.read()).hexdigest())

    def test_cli_evaluate_equals_stored_vector(self):
        r, m, x, rm = self.files()
        p = subprocess.run([sys.executable, ENGINE, "evaluate", "--requirements", r, "--manifest", m,
                            "--metrics", x, "--run-meta", rm], stdout=subprocess.PIPE, check=True)
        with open(os.path.join(self.D, "expected_verdict.json"), "rb") as f:
            self.assertEqual(p.stdout, f.read())

    def test_cli_report_equals_stored_vector(self):
        d = os.path.join(VEC, "requirement", "13_at02_regression_injected_fault")
        p = subprocess.run([sys.executable, ENGINE, "report", "--requirements", os.path.join(d, "requirements.json"),
                            "--results", os.path.join(d, "results"), "--query", os.path.join(d, "query.json")],
                           stdout=subprocess.PIPE, check=True)
        with open(os.path.join(d, "expected_report.json"), "rb") as f:
            self.assertEqual(p.stdout, f.read())

    def test_engine_is_standalone(self):
        with open(ENGINE) as f:
            tree = ast.parse(f.read())
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertTrue(mods <= {"hashlib", "json", "math", "os", "sys", "argparse"}, mods)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        self.assertNotIn("eval", names)
        self.assertNotIn("exec", names)


class Rules(unittest.TestCase):
    def setUp(self):
        d = os.path.join(VEC, "test_case", "02_successful_trajectory")
        self.req, self.man = load(d, "requirements.json"), load(d, "manifest.json")
        self.met, self.rm = load(d, "metrics.json"), load(d, "run_meta.json")

    def ev(self, req=None, man=None, met=None, rm=None):
        return ve.evaluate(req or self.req, man or self.man, met or self.met, rm or self.rm)

    def set_metric(self, met, metric, value, clock="sim"):
        for m in met["measurements"]:
            if m["metric"] == metric and m["clock"] == clock:
                m["value"] = value
                m["status"] = "unavailable" if value is None else "measured"

    def test_baseline_pass(self):
        self.assertEqual(self.ev()["verdict"], "PASS")

    def test_missing_metric_is_never_zero(self):
        met = copy.deepcopy(self.met)
        met["measurements"] = [m for m in met["measurements"] if m["metric"] != "collision_count"]
        v = self.ev(met=met)
        self.assertEqual(v["verdict"], "INCONCLUSIVE")
        coll = next(c for c in v["checks"] if c["metric"] == "collision_count")
        self.assertIsNone(coll["actual"])

    def test_measurements_of_another_test_case_are_ignored(self):
        met = copy.deepcopy(self.met)
        for m in met["measurements"]:
            if m["metric"] == "collision_count":
                m["test_case_id"] = "MOTION_099"
        self.assertEqual(self.ev(met=met)["verdict"], "INCONCLUSIVE")

    def test_time_metric_uses_sim_clock_by_default(self):
        met = copy.deepcopy(self.met)
        self.set_metric(met, "trajectory_duration_s", 99.0, clock="wall")  # wall over, sim fine
        self.assertEqual(self.ev(met=met)["verdict"], "PASS")

    def test_reset_problem_wins_over_other_validity_problems(self):
        rm = dict(self.rm, reset_status="failed", evidence_complete=False, evidence_problems=["x"])
        met = copy.deepcopy(self.met)
        self.set_metric(met, "reset_status", "failed")
        self.set_metric(met, "reset_ok", False)
        v = self.ev(met=met, rm=rm)
        self.assertEqual((v["verdict"], v["fail_cause"], v["validity"]), ("FAIL", "sut", "INCONCLUSIVE"))
        man = copy.deepcopy(self.man)
        man["code_quality"]["verdict"] = "fail"
        self.assertEqual(self.ev(man=man, met=met, rm=rm)["fail_cause"], "test_artifact")

    def test_twin_crash_during_test_beats_reset_stack_down(self):
        met = copy.deepcopy(self.met)
        self.set_metric(met, "reset_status", "stack_down")
        self.set_metric(met, "reset_ok", False)
        crashed = self.ev(met=met, rm=dict(self.rm, reset_status="stack_down", twin_crashed=True))
        normal = self.ev(met=met, rm=dict(self.rm, reset_status="stack_down"))
        self.assertEqual((crashed["verdict"], crashed["fail_cause"]), ("INCONCLUSIVE", None))
        self.assertEqual((normal["verdict"], normal["fail_cause"]), ("FAIL", "infrastructure"))

    def test_not_run_wins_over_reset_problem(self):
        rm = dict(self.rm, exit_code=3, junit={}, reset_status="stack_down")
        self.assertEqual(self.ev(rm=rm)["verdict"], "INCONCLUSIVE")

    def test_code_quality_fail_wins_over_robot_fail(self):
        man = copy.deepcopy(self.man)
        man["code_quality"]["verdict"] = "fail"
        met = copy.deepcopy(self.met)
        self.set_metric(met, "collision_count", 3)
        v = self.ev(man=man, met=met)
        self.assertEqual((v["verdict"], v["fail_cause"], v["robot_evaluation"]), ("FAIL", "test_artifact", "FAIL"))

    def test_general_rules_decide_before_acceptance(self):
        met = copy.deepcopy(self.met)
        self.set_metric(met, "scene_clean", False)
        self.set_metric(met, "trajectory_duration_s", 30.0)
        self.assertEqual(self.ev(met=met)["fail_cause"], "test_artifact")

    def test_missing_function_in_junit_is_assertion_fail(self):
        v = self.ev(rm=dict(self.rm, junit={}))
        self.assertEqual((v["assertion"], v["junit_outcome"], v["verdict"], v["fail_cause"]),
                         ("FAIL", "missing", "FAIL", "test_artifact"))

    def test_rtf_threshold_is_configurable_by_rule_set(self):
        sets = dict(ve.RULE_SETS)
        sets["1.1"] = dict(ve.RULE_SETS["1.0"], rtf_min_threshold=0.95)
        v = ve.evaluate(self.req, self.man, self.met, self.rm, "1.1", sets)
        self.assertEqual((v["verdict"], v["rule_set_version"]), ("INCONCLUSIVE", "1.1"))

    def test_changed_used_rule_set_is_refused(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"rule_sets": {"1.0": dict(ve.RULE_SETS["1.0"], rtf_min_threshold=0.6)}}, f)
        try:
            with self.assertRaises(ValueError):
                ve.load_rule_sets(f.name)
        finally:
            os.unlink(f.name)

    def test_unknown_test_case_raises(self):
        with self.assertRaises(ValueError):
            self.ev(rm=dict(self.rm, test_case_id="MOTION_999"))


class AdmissionHelpers(unittest.TestCase):
    def test_acceptance_problems(self):
        doc = {"requirements": [{"id": "QCR-001", "acceptance": [
            {"metric": "nope_s", "operator": "<=", "threshold": 1, "unit": "s"},
            {"metric": "trajectory_duration_s", "operator": "<=", "threshold": 20, "unit": "ms"},
            {"metric": "trajectory_duration_s", "operator": "=~", "threshold": 20, "unit": "s"},
            {"metric": "collision_count", "operator": "==", "threshold": 0, "unit": "count", "clock": "sim"},
            {"metric": "scene_clean", "operator": "<", "threshold": True, "unit": "bool"},
            {"metric": "collision_count", "operator": "==", "threshold": "0", "unit": "count"}]}]}
        probs = ve.acceptance_problems(doc)
        self.assertEqual(len(probs), 6, probs)

    def test_oracle_mismatches(self):
        d = os.path.join(VEC, "test_case", "08_correct_reject")
        req, man = load(d, "requirements.json"), load(d, "manifest.json")
        self.assertEqual(ve.oracle_mismatches(req, man), [])
        man["tests"][0]["expected_reason"] = "planning_timeout"
        self.assertEqual(len(ve.oracle_mismatches(req, man)), 1)


if __name__ == "__main__":
    unittest.main()
