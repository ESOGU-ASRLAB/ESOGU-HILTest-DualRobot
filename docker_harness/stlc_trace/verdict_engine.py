#!/usr/bin/env python3
"""verdict_engine.py -- deterministic verdicts for STLC test runs (final contract).

Standalone module: Python 3.8+ standard library only, no ROS, no LLM, no eval().
IFARLAB writes verdict.json with it; STLC Manager (ASRLab) can copy this one file
and run the same test vectors. The binding decision is IFARLAB's verdict.json.

Design: Izlenebilirlik_Tasarim_20112026_final.docx (decisions 1-24, section 5) and
the task definition v0.1 (VRD-01...05). One run = one test case (decision 10).

Inputs  requirements.json, manifest.json (None for a legacy run), metrics.json,
        run_meta.json (contracts/schemas/run_meta.schema.json)
Output  verdict.json (contracts/schemas/verdict.schema.json)
        requirement_report() -> contracts/schemas/requirement_report.schema.json

Same inputs + same rule_set_version -> byte-identical output (no clock, no
randomness, sorted keys, stable ordering).

Test case decision (first matching row wins; VRD-02 order):
  1. container never ran (exit null / 3 / 64, or run_meta.infrastructure_problems: SUT
     install or twin_config check failed) or the twin crashed during the test
                                                     -> INCONCLUSIVE           (decision 10)
  2. reset problem (failed / stack_down / timeout) after a test that ran normally
                                                     -> FAIL, fail_cause by status:
                                                        failed -> sut, else infrastructure (decision 14)
  3. other validity problems (no reset problem): 600 s run timeout, evidence incomplete, a metric a check
     needs is unavailable (MoveIt collision is always needed), rtf_min < threshold,
     unit or clock mismatch                          -> INCONCLUSIVE           (decisions 9, 11)
  4. failures in the order code quality -> general rules (reset included) -> oracle ->
     acceptance criteria -> assertion               -> FAIL; the FIRST failure sets fail_cause
     and later ones never change it: code quality -> test_artifact, scene not clean ->
     test_artifact, reset -> as in 2, assertion -> test_artifact, any other check -> sut
  5. otherwise                                       -> PASS
  On an otherwise invalid run with a reset problem (row 2) only code quality can take
  precedence over the reset cause.
  contradiction = assertion and robot evaluation disagree (both known, run valid)  (VRD-05);
                  post-test checks (scene_clean, reset_ok) are left out: the assertion cannot see them

Requirement decision (per SUT version and verification level, from the latest run of
every linked test case; latest = finished_at, then run_id):
  NOT_COVERED (no linked run) | STALE > FAIL > NOT_VERIFIED > PASS        (decisions 12, 17)
  Per linked run the requirement's OUTCOME is used, not the test case verdict: it fails
  only through its own acceptance criteria or a shared check of the test case (code
  quality, general rules, reset, oracle, assertion); a test case failing only on another
  requirement's criterion counts as PASS here. FAIL = an outcome FAIL with cause sut;
  NOT_VERIFIED = an INCONCLUSIVE run or an outcome FAIL not caused by the SUT.
  STALE: since that run the requirement version, contract, twin_config, harness image,
  test_case_version or rule_set_version changed.

QCR priority (design section 3, 2026-11-24; engine 2.4.0): every QCR carries priority
mandatory | desired, with no default; a QCR without it makes the set invalid
(set_problems). The report lists mandatory QCRs without a test case (GEN-01) and the
release candidate exit criterion (REL-01): requirement coverage 100 %, acceptance
criterion coverage 100 % and every mandatory QCR PASS. A desired QCR that is not PASS
is reported but never blocks. Priorities do not change any requirement decision.

Ratios by type (design section 6, 2026-11-24; engine 2.5.0): coverage, verification and
acceptance criterion coverage are given in total and per type (functional,
non_functional), each with its own denominator. The targets (functional 100 %,
non-functional 80 %) are REPORT CONFIGURATION, not rules: they come in the query
(query.targets), never from the rule set, so they never change rule_set_version or make
a decision STALE. all_requirements_met is true only when every type meets its target
for coverage and verification (a type without requirements is not applicable and does
not block). It is separate from release_candidate_exit.

Mutant runs (design decision 25, 2026-11-24; engine 2.6.0): a run on a mutant SUT version
carries mutant_id (run_meta -> verdict.json). Its test case verdict is computed as for any
run, but it never enters a requirement decision, a regression, the release candidate exit
or a coverage ratio: latest_runs() and ratios() skip it and its own verdict.json lists no
requirement decision. A mutant is killed when a test case FAILs with fail_cause sut
(mutant_outcome()); the mutation score is ASRLab's.

CLI:
  verdict_engine.py evaluate --requirements R [--manifest M] --metrics X --run-meta RM [--out F]
  verdict_engine.py report --requirements R --results DIR_OR_JSON --query Q [--out F]
  verdict_engine.py vectors <vectors dir>      # every vector; exit 1 on a mismatch
"""

import hashlib
import json
import math
import os
import sys

ENGINE_VERSION = "2.6.0"
SCHEMA_VERSION = "1.0"

# Built-in rule sets. contracts/rule_sets.json may add versions; a version present in
# both must be identical: a rule set version that was used never changes.
RULE_SETS = {
    "1.0": {
        "rtf_min_threshold": 0.7,
        "default_joint_tolerance_rad": 0.01,
        "default_rail_tolerance_m": 0.005,
        "reject_max_path_length_rad": 0.02,
        "max_velocity_ratio": 1.0,
        "max_acceleration_ratio": 1.0,
        "reset_ok_statuses": ["already_home", "homed"],
        "reset_problem_statuses": ["failed", "stack_down", "timeout"],
    }
}
DEFAULT_RULE_SET = "1.0"

# Every metric name (acceptance.metric, metrics.json, verdict.json): unit and value type.
# Requirements are checked against this list at admission, so a requirement cannot point
# at a metric IFARLAB never measures. "phase" 2 = defined, not measured yet (inspection).
METRICS = {
    "collision_count": ("count", "number"),
    "trajectory_planned_s": ("s", "number"),
    "trajectory_duration_s": ("s", "number"),
    "test_duration_s": ("s", "number"),
    "tc_start_s": ("s", "number"),
    "tc_end_s": ("s", "number"),
    "max_velocity_ratio": ("ratio", "number"),
    "max_acceleration_ratio": ("ratio", "number"),
    "path_length": ("rad", "number"),
    "rail_path_length_m": ("m", "number"),
    "position_limit_violation_count": ("count", "number"),
    "final_joint_error_rad": ("rad", "number"),
    "final_rail_error_m": ("m", "number"),
    "tracking_error_rad": ("rad", "number"),
    "planning_time_s": ("s", "number"),
    "moveit_error_code": ("code", "number"),
    "rejection_reason": ("enum", "string"),
    "scene_clean": ("bool", "boolean"),
    "reset_status": ("enum", "string"),
    "reset_ok": ("bool", "boolean"),
    "env_fingerprint": ("sha256", "string"),
    "rtf_min": ("ratio", "number"),
    # inspection (phase 2: no inspection node in the SUT yet -> always unavailable)
    "inspection_decision": ("enum", "string"),
    "false_accept_count": ("count", "number"),
    "false_reject_count": ("count", "number"),
    "defect_location_error_m": ("m", "number"),
    "cycle_time_s": ("s", "number"),
}
PHASE2_METRICS = ("inspection_decision", "false_accept_count", "false_reject_count",
                  "defect_location_error_m", "cycle_time_s")

REJECTION_REASONS = ["joint_limit", "planning_timeout", "planning_failed", "goal_in_collision",
                     "start_in_collision", "invalid_request", "not_rejected", "unknown"]
OPERATORS = ("==", "!=", "<", "<=", ">", ">=")
NEGATION = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}
NOT_RUN_EXIT_CODES = (3, 64)
RUN_TIMEOUT_EXIT_CODE = 124
FAIL_CAUSES = ("sut", "test_artifact", "infrastructure")
POST_TEST_METRICS = ("scene_clean", "reset_ok")
RESET_PROBLEMS = ("failed", "stack_down", "timeout")
STALE_KEYS = (("contract_sha256", "contract"), ("twin_config_sha256", "twin_config"),
              ("harness_image_digest", "harness image"), ("rule_set_version", "rule_set_version"))


# --------------------------------------------------------------------------- helpers

def load_rule_sets(path=None):
    """Built-in rule sets plus the ones in contracts/rule_sets.json (if given)."""
    sets = {k: dict(v) for k, v in RULE_SETS.items()}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for ver, rules in data.get("rule_sets", {}).items():
            if ver in RULE_SETS and rules != RULE_SETS[ver]:
                raise ValueError("rule set %s in %s differs from the built-in one; "
                                 "a used rule set version must never change" % (ver, path))
            sets[ver] = dict(rules)
    return sets


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _fmt(x):
    if isinstance(x, bool):
        return "true" if x else "false"
    if _is_number(x):
        return "%g" % x
    return str(x)


def _unit_suffix(unit):
    return "" if unit in ("enum", "bool", "count", "code", "sha256", "ratio") else " " + unit


def compare(actual, operator, threshold):
    """Typed comparison. Returns (passed or None, error or None)."""
    if operator not in OPERATORS:
        return None, "unknown operator %r" % (operator,)
    if _is_number(actual) and _is_number(threshold):
        a, t = float(actual), float(threshold)
        return {"==": a == t, "!=": a != t, "<": a < t, "<=": a <= t,
                ">": a > t, ">=": a >= t}[operator], None
    same_kind = (isinstance(actual, bool) and isinstance(threshold, bool)) or \
                (isinstance(actual, str) and isinstance(threshold, str))
    if same_kind:
        if operator not in ("==", "!="):
            return None, "operator %s not defined for %s" % (operator, type(actual).__name__)
        return (actual == threshold) if operator == "==" else (actual != threshold), None
    return None, "type mismatch: %s vs %s" % (type(actual).__name__, type(threshold).__name__)


def _uniq(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


class Metrics:
    """metrics.json lookup for one test case. Records of another test case are ignored
    (metrics come from the test case window, decision 19). Time metrics (unit s) are
    looked up by clock; the default is sim (decision 16)."""

    def __init__(self, doc, test_case_id):
        self.records = [m for m in (doc or {}).get("measurements", [])
                        if m.get("test_case_id") == test_case_id]

    def get(self, metric, clock=None):
        cands = [m for m in self.records if m.get("metric") == metric]
        if METRICS.get(metric, ("",))[0] == "s":
            want = clock or "sim"
            cands = [m for m in cands if m.get("clock") == want]
        elif len(cands) > 1:
            cands = [m for m in cands if m.get("clock") == "sim"] or cands
        return cands[0] if cands else None

    def value(self, metric, clock=None):
        """(value, unit, clock, error); error set when missing or unavailable."""
        m = self.get(metric, clock)
        unit = METRICS.get(metric, ("?",))[0]
        want_clock = (clock or "sim") if unit == "s" else None
        if m is None:
            where = " (clock %s)" % want_clock if want_clock else ""
            return None, unit, want_clock, "%s%s not in metrics.json" % (metric, where)
        if m.get("status") != "measured" or m.get("value") is None:
            return None, m.get("unit"), m.get("clock"), "%s unavailable" % metric
        return m["value"], m.get("unit"), m.get("clock"), None


def make_check(label, metric, actual, operator, threshold, unit, metrics_unit=None, clock=None,
               fail_cause="sut", error=None):
    """One entry of verdict.json checks[]. label = {'requirement_id': ..} or {'source': ..}."""
    check = dict(label)
    check.update({"metric": metric, "actual": actual, "operator": operator,
                  "threshold": threshold, "unit": unit})
    if clock:
        check["clock"] = clock
    if error is None and metrics_unit is not None and metrics_unit != unit:
        error = "unit mismatch: criterion %s, measurement %s" % (unit, metrics_unit)
    if error is None:
        passed, error = compare(actual, operator, threshold)
    else:
        passed = None
    check["passed"] = passed
    if passed is False:
        check["fail_cause"] = fail_cause
    if error:
        check["error"] = error
    return check


def check_text(check):
    who = check.get("requirement_id") or check.get("source")
    if check["passed"] is None:
        return "%s: %s not evaluated (%s)" % (who, check["metric"], check.get("error", "?"))
    clock = " (%s)" % check["clock"] if check.get("clock") == "wall" else ""
    return "%s: %s %s %s %s%s%s" % (who, check["metric"], _fmt(check["actual"]),
                                    NEGATION[check["operator"]], _fmt(check["threshold"]),
                                    _unit_suffix(check["unit"]), clock)


def _metric_check(metrics, label, metric, operator, threshold, fail_cause="sut", optional=False):
    actual, m_unit, clock, err = metrics.value(metric)
    if err and optional:
        return None
    return make_check(label, metric, actual, operator, threshold, METRICS[metric][0],
                      metrics_unit=None if err else m_unit, clock=clock if METRICS[metric][0] == "s" else None,
                      fail_cause=fail_cause, error=err)


# --------------------------------------------------------------------------- one run

def _checks(test, req_by_id, metrics, rules, reset_status):
    """(acceptance, oracle, general) check lists of one test case."""
    acceptance, req_versions = [], {}
    for rid in test.get("requirements", []):
        req = req_by_id.get(rid)
        if req is None:
            acceptance.append(make_check({"requirement_id": rid}, "-", None, "==", None, "-",
                                         error="requirement %s not in requirements.json" % rid))
            continue
        req_versions[rid] = req.get("version")
        for crit in req.get("acceptance", []):
            metric = crit["metric"]
            clock = crit.get("clock") if crit.get("unit") == "s" else None
            actual, m_unit, m_clock, err = metrics.value(metric, clock)
            acceptance.append(make_check({"requirement_id": rid}, metric, actual, crit["operator"],
                                         crit["threshold"], crit["unit"],
                                         metrics_unit=None if err else m_unit,
                                         clock=(clock or "sim") if crit.get("unit") == "s" else None,
                                         error=err))

    oracle_checks = []
    expected = test.get("expected_outcome")
    oracle = test.get("oracle") or {}
    o = {"source": "oracle"}
    if expected == "reach":
        oracle_checks.append(_metric_check(metrics, o, "final_joint_error_rad", "<=",
                                           oracle.get("joint_tolerance_rad", rules["default_joint_tolerance_rad"])))
        rail = _metric_check(metrics, o, "final_rail_error_m", "<=",
                             oracle.get("rail_tolerance_m", rules["default_rail_tolerance_m"]),
                             optional="rail_tolerance_m" not in oracle)
        if rail is not None:
            oracle_checks.append(rail)
    elif expected == "reject":
        if test.get("scenario_id"):
            # inspection reject (phase 2): the SUT's decision against the scenario's ground truth
            oracle_checks.append(_metric_check(metrics, o, "inspection_decision", "==", "reject"))
        else:
            reason = test.get("expected_reason")
            oracle_checks.append(_metric_check(metrics, o, "rejection_reason", "==" if reason else "!=",
                                               reason or "not_rejected"))
            oracle_checks.append(_metric_check(metrics, o, "path_length", "<=",
                                               rules["reject_max_path_length_rad"]))
    elif expected == "accept":
        oracle_checks.append(_metric_check(metrics, o, "inspection_decision", "==", "accept"))

    g = {"source": "general"}
    reset_cause = "sut" if reset_status == "failed" else "infrastructure"
    general = [
        _metric_check(metrics, g, "collision_count", "==", 0),
        _metric_check(metrics, g, "position_limit_violation_count", "==", 0),
        _metric_check(metrics, g, "max_velocity_ratio", "<=", rules["max_velocity_ratio"]),
        _metric_check(metrics, g, "max_acceleration_ratio", "<=", rules["max_acceleration_ratio"]),
        _metric_check(metrics, g, "scene_clean", "==", True, fail_cause="test_artifact"),
        _metric_check(metrics, g, "reset_ok", "==", True, fail_cause=reset_cause),
    ]
    return acceptance, oracle_checks, general, req_versions


def _reset_status(metrics, run_meta):
    m = metrics.get("reset_status")
    if m is not None and m.get("status") == "measured":
        return m.get("value")
    return run_meta.get("reset_status")


def run_validity(metrics, run_meta, rules):
    """(not_run_reasons, other_reasons) of the run as a whole."""
    not_run, other = [], []
    ec = run_meta.get("exit_code")
    if ec is None:
        not_run.append("infrastructure: container did not start")
    elif ec in NOT_RUN_EXIT_CODES:
        not_run.append("infrastructure: exit %d, test did not run" % ec)
    for p in run_meta.get("infrastructure_problems") or []:
        not_run.append("infrastructure: %s" % p)
    if run_meta.get("twin_crashed"):
        not_run.append("infrastructure: twin crashed during the test")
    if run_meta.get("timed_out") or ec == RUN_TIMEOUT_EXIT_CODE:
        other.append("run time limit (600 s) exceeded")
    if not run_meta.get("evidence_complete", False):
        probs = run_meta.get("evidence_problems") or ["robot evidence incomplete"]
        other.append("evidence incomplete: " + ", ".join(probs))
    rtf, _unit, _clock, err = metrics.value("rtf_min")
    if err:
        other.append(err)
    elif not _is_number(rtf):
        other.append("rtf_min is not a number")
    elif rtf < rules["rtf_min_threshold"]:
        other.append("rtf_min %s < %s" % (_fmt(rtf), _fmt(rules["rtf_min_threshold"])))
    return not_run, other


def failures(code_quality, checks, assertion, junit_outcome, reset_status, requirement_id=None):
    """Ordered failures [(fail_cause, text, kind)] in the VRD-02 order: code quality ->
    general rules (reset included) -> oracle -> acceptance criteria -> assertion. The first
    one decides fail_cause; later ones never change it. requirement_id: count only that
    requirement's acceptance criteria (the shared test case checks always count)."""
    reset_problem = reset_status in RESET_PROBLEMS
    reset_cause = "sut" if reset_status == "failed" else "infrastructure"
    reset_text = "reset_status %s (reset problem -> FAIL)" % reset_status
    out = []
    if code_quality == "fail":
        out.append(("test_artifact", "code_quality.verdict = fail (ASRLab)", "code_quality"))
    general = [c for c in checks if c.get("source") == "general"]
    for c in general:
        if c["passed"] is False:
            if c["metric"] == "reset_ok" and reset_problem:
                out.append((reset_cause, reset_text, "reset"))
            else:
                out.append((c["fail_cause"], check_text(c), "general"))
    if reset_problem and not any(k == "reset" for _c, _t, k in out):
        out.append((reset_cause, reset_text, "reset"))
    for c in checks:
        if c.get("source") == "oracle" and c["passed"] is False:
            out.append((c["fail_cause"], check_text(c), "oracle"))
    for c in checks:
        if c.get("requirement_id") and c["passed"] is False and requirement_id in (None, c["requirement_id"]):
            out.append((c["fail_cause"], check_text(c), "acceptance"))
    if assertion == "FAIL":
        out.append(("test_artifact", "assertion: junit %s" % junit_outcome, "assertion"))
    return out


def requirement_outcome(result, requirement_id):
    """(outcome, fail_cause, reason) of one requirement in one run (verdict.json document).
    The test case verdict does not change; a requirement fails only through its own
    acceptance criteria or a shared check of the test case (code quality, general rules,
    reset, oracle, the test's assertion)."""
    v = result.get("verdict")
    if v in ("PASS", "INCONCLUSIVE"):
        return v, None, result.get("reason", "")
    if result.get("validity") != "VALID":           # reset problem on an otherwise invalid run
        return "FAIL", result.get("fail_cause"), result.get("reason", "")
    fails = failures(result.get("code_quality"), result.get("checks", []), result.get("assertion"),
                     result.get("junit_outcome"), result.get("reset_status"), requirement_id)
    if not fails:
        return "PASS", None, "test case FAIL only on another requirement's criterion: %s" % result.get("reason", "")
    return "FAIL", fails[0][0], "; ".join(_uniq(t for _c, t, _k in fails))


def evaluate(requirements_doc, manifest, metrics_doc, run_meta, rule_set_version=DEFAULT_RULE_SET,
             rule_sets=None, input_hashes=None):
    """verdict.json of one run (= one test case). input_hashes: sha256 of the input files'
    exact bytes ({'requirements_sha256': .., 'manifest_sha256': .., 'metrics_sha256': ..,
    'run_meta_sha256': ..}); the CLI and the vector runner compute them."""
    sets = rule_sets or RULE_SETS
    if rule_set_version not in sets:
        raise ValueError("unknown rule_set_version %r" % rule_set_version)
    rules = sets[rule_set_version]
    tc = run_meta.get("test_case_id")
    metrics = Metrics(metrics_doc, tc)
    has_manifest = manifest is not None
    req_by_id = {r["id"]: r for r in (requirements_doc or {}).get("requirements", [])}

    test = None
    if has_manifest:
        test = next((t for t in manifest["tests"] if t["test_case_id"] == tc), None)
        if test is None:
            raise ValueError("test case %r of run %s is not in the manifest" % (tc, run_meta.get("run_id")))
    junit = run_meta.get("junit", {})
    func = test["function"] if test else (sorted(junit)[0] if len(junit) == 1 else None)

    reset_status = _reset_status(metrics, run_meta)
    reset_problem = reset_status in rules["reset_problem_statuses"]
    acceptance, oracle_checks, general, req_versions = _checks(test or {}, req_by_id, metrics, rules,
                                                               reset_status)
    checks = acceptance + oracle_checks + general          # display order (design doc example)
    evaluation_order = general + oracle_checks + acceptance  # decision order (task doc Gorev 2)

    not_run, other = run_validity(metrics, run_meta, rules)
    unevaluated = [check_text(c) for c in checks if c["passed"] is None]
    validity_reasons = _uniq(not_run + other + unevaluated)
    validity = "INCONCLUSIVE" if validity_reasons else "VALID"

    failed = [c for c in evaluation_order if c["passed"] is False]
    if failed:
        robot = "FAIL"
    elif any(c["passed"] is None for c in checks):
        robot = None
    else:
        robot = "PASS"

    if func is not None and not not_run:
        outcome = junit.get(func, "missing")
        assertion = "PASS" if outcome == "passed" else "FAIL"
    else:
        outcome, assertion = None, None
    code_quality = manifest["code_quality"]["verdict"] if has_manifest else None

    reset_cause = "sut" if reset_status == "failed" else "infrastructure"
    fails = failures(code_quality, checks, assertion, outcome, reset_status)
    fail_cause = None
    reasons = []
    if not has_manifest:
        verdict = None
        reasons.append("no manifest: no requirement link, verdict not decided")
    elif not_run:
        verdict = "INCONCLUSIVE"
        reasons += not_run
    elif validity == "INCONCLUSIVE" and not reset_problem:
        verdict = "INCONCLUSIVE"
        reasons += validity_reasons
    elif validity == "INCONCLUSIVE":
        # Karar 14: a reset problem is FAIL even when the run is otherwise not valid.
        # Code quality still comes first (VRD-02); other checks are not trusted here.
        verdict = "FAIL"
        fail_cause = "test_artifact" if code_quality == "fail" else reset_cause
        reasons += [t for _c, t, _k in fails if _k in ("code_quality", "reset")] + validity_reasons
    elif fails:
        verdict = "FAIL"
        fail_cause = fails[0][0]
        reasons += [t for _c, t, _k in fails]
    else:
        verdict = "PASS"

    # The assertion cannot see what happens after the test (reset, objects left in the
    # scene), so those two checks do not make a contradiction (VRD-05).
    during = [c for c in checks if c["metric"] not in POST_TEST_METRICS]
    robot_during = "FAIL" if any(c["passed"] is False for c in during) else (
        None if any(c["passed"] is None for c in during) else "PASS")
    contradiction = (validity == "VALID" and has_manifest and robot_during is not None
                     and assertion is not None and assertion != robot_during)
    if verdict == "PASS":
        reason = "all checks passed"
    else:
        reason = "; ".join(_uniq(reasons)) or "-"

    sut = run_meta.get("sut")
    twin = run_meta.get("twin_config") or {}
    doc = {
        "schema_version": SCHEMA_VERSION,
        "engine_version": ENGINE_VERSION,
        "rule_set_version": rule_set_version,
        "run_id": run_meta["run_id"],
        "submission_id": manifest.get("submission_id") if has_manifest else None,
        "test_case_id": tc,
        "test_case_version": test.get("test_case_version") if test else None,
        "function": func,
        "scenario_id": test.get("scenario_id") if test else None,
        "expected_outcome": test.get("expected_outcome") if test else None,
        "linked_requirements": list(test.get("requirements", [])) if test else [],
        "requirement_versions": req_versions,
        "requirements_set_version": manifest.get("requirements_set_version") if has_manifest else None,
        "contract_sha256": manifest.get("contract_sha256") if has_manifest else None,
        "manifest": has_manifest,
        "admission": "ACCEPTED",
        "validity": validity,
        "validity_reasons": validity_reasons,
        "code_quality": code_quality,
        "assertion": assertion,
        "junit_outcome": outcome,
        "robot_evaluation": robot,
        "verdict": verdict,
        "contradiction": contradiction,
        "reset_status": reset_status,
        "fail_cause": fail_cause,
        "verification_level": run_meta.get("verification_level", "twin"),
        "sut_version": sut.get("version") if sut else None,
        "sut": sut,
        "twin_config_version": twin.get("version"),
        "twin_config_sha256": twin.get("sha256"),
        "harness_image_digest": run_meta.get("harness_image_digest"),
        "seeds": run_meta.get("seeds") or {},
        "finished_at": run_meta.get("finished_at"),
        "inputs": dict(input_hashes or {}),
        "checks": checks,
        "evidence": list(run_meta.get("evidence", [])),
        "reason": reason,
        "mutant_id": run_meta.get("mutant_id"),
        "requirements": [],
    }
    if has_manifest and verdict is not None and not doc["mutant_id"]:
        current = {"contract_sha256": doc["contract_sha256"], "twin_config_sha256": doc["twin_config_sha256"],
                   "harness_image_digest": doc["harness_image_digest"], "rule_set_version": rule_set_version}
        doc["requirements"] = requirement_verdicts(
            requirements_doc or {}, [doc], current=current, sut_version=doc["sut_version"],
            verification_level=doc["verification_level"], only_ids=set(doc["linked_requirements"]))
    return doc


# --------------------------------------------------------------------------- requirements

def latest_runs(results, sut_version=None, verification_level="twin"):
    """Latest decided run of every test case (finished_at, then run_id), for one SUT
    version and verification level. results: verdict.json documents."""
    best = {}
    for r in results:
        if r.get("verdict") not in ("PASS", "FAIL", "INCONCLUSIVE") or not r.get("test_case_id"):
            continue
        if r.get("mutant_id"):              # decision 25: never part of a requirement decision
            continue
        if sut_version is not None and r.get("sut_version") != sut_version:
            continue
        if r.get("verification_level", "twin") != verification_level:
            continue
        key = (r.get("finished_at") or "", r["run_id"])
        cur = best.get(r["test_case_id"])
        if cur is None or key > (cur.get("finished_at") or "", cur["run_id"]):
            best[r["test_case_id"]] = r
    return [best[k] for k in sorted(best)]


def stale_reasons(result, req, current):
    out = []
    if result.get("requirement_versions", {}).get(req["id"]) != req.get("version"):
        out.append("requirement version %s -> %s" % (result.get("requirement_versions", {}).get(req["id"]),
                                                    req.get("version")))
    cur = current or {}
    for key, label in STALE_KEYS:
        if cur.get(key) is not None and result.get(key) != cur[key]:
            out.append("%s changed" % label)
    want_tcv = (cur.get("test_case_versions") or {}).get(result["test_case_id"])
    if want_tcv is not None and result.get("test_case_version") != want_tcv:
        out.append("test_case_version %s -> %s" % (result.get("test_case_version"), want_tcv))
    return out


def requirement_verdicts(requirements_doc, results, current=None, sut_version=None,
                         verification_level="twin", only_ids=None):
    """Requirement decisions from the latest run of every linked test case.

    current: today's identity {contract_sha256, twin_config_sha256, harness_image_digest,
    rule_set_version, test_case_versions: {tc: ver}}; a key that is None is not compared.
    """
    latest = latest_runs(results, sut_version, verification_level)
    out = []
    for req in requirements_doc.get("requirements", []):
        rid = req["id"]
        if only_ids is not None and rid not in only_ids:
            continue
        linked = [t for t in latest if rid in t.get("linked_requirements", [])]
        entries, stale, sut_fail, other_fail, inconclusive, passed = [], [], [], [], [], []
        for t in linked:
            st = stale_reasons(t, req, current)
            outcome, cause, why = requirement_outcome(t, rid)
            entries.append({"test_case_id": t["test_case_id"], "test_case_version": t.get("test_case_version"),
                            "run_id": t["run_id"], "submission_id": t.get("submission_id"),
                            "verdict": t["verdict"], "fail_cause": t.get("fail_cause"),
                            "outcome": outcome, "outcome_fail_cause": cause,
                            "stale": bool(st), "stale_reasons": st})
            item = (t, why, cause)
            if st:
                stale.append((t, st))
            if outcome == "FAIL" and cause == "sut":
                sut_fail.append(item)
            elif outcome == "FAIL":
                other_fail.append(item)
            elif outcome == "INCONCLUSIVE":
                inconclusive.append(item)
            else:
                passed.append(item)
        if not linked:
            status, reason = "NOT_COVERED", "no test case run" + (
                " for SUT %s" % sut_version if sut_version else "")
        elif stale:
            status = "STALE"
            reason = "; ".join("%s (%s): %s" % (t["test_case_id"], t["run_id"], ", ".join(st)) for t, st in stale)
        elif sut_fail:
            status = "FAIL"
            reason = "; ".join("%s FAIL (%s): %s" % (t["test_case_id"], t["run_id"], w) for t, w, _c in sut_fail)
        elif other_fail or inconclusive:
            status = "NOT_VERIFIED"
            reason = "; ".join(
                ["%s FAIL [%s] (%s): %s" % (t["test_case_id"], c, t["run_id"], w) for t, w, c in other_fail] +
                ["%s INCONCLUSIVE (%s): %s" % (t["test_case_id"], t["run_id"], w) for t, w, _c in inconclusive])
        else:
            status = "PASS"
            reason = "; ".join("%s PASS (%s)" % (t["test_case_id"], t["run_id"]) +
                               ("" if t["verdict"] == "PASS" else " [test case FAIL on another requirement]")
                               for t, _w, _c in passed)
        out.append({"requirement_id": rid, "version": req.get("version"), "status": status, "reason": reason,
                    "priority": req.get("priority"), "type": req.get("type"),
                    "sut_version": sut_version, "verification_level": verification_level,
                    "test_cases": entries})
    return out


def regressions(previous, current):
    """Requirements PASS in the previous SUT version and FAIL in this one (FIX-04)."""
    prev = {r["requirement_id"]: r for r in previous}
    out = []
    for r in current:
        p = prev.get(r["requirement_id"])
        if p is not None and p["status"] == "PASS" and r["status"] == "FAIL":
            out.append({"requirement_id": r["requirement_id"], "previous_status": "PASS", "status": "FAIL",
                        "reason": "PASS in %s, FAIL in %s: %s" % (p.get("sut_version"), r.get("sut_version"),
                                                                 r["reason"])})
    return out


REQUIREMENT_TYPES = ("functional", "non_functional")


def _ratio(a, b):
    return round(a / b, 6) if b else None


def _ratio_block(reqs, req_verdicts, checked):
    ids = {r["id"] for r in reqs}
    rv = [r for r in req_verdicts if r["requirement_id"] in ids]
    total = len(reqs)
    covered = sum(1 for r in rv if r["status"] != "NOT_COVERED")
    passed = sum(1 for r in rv if r["status"] == "PASS")
    items = [(r["id"], c["metric"], c["operator"], json.dumps(c["threshold"]), c["unit"])
             for r in reqs for c in r.get("acceptance", [])]
    n_checked = sum(1 for i in items if i in checked)
    return {"requirements_total": total, "covered": covered, "passed": passed,
            "coverage": _ratio(covered, total), "verification": _ratio(passed, total),
            "acceptance_total": len(items), "acceptance_checked": n_checked,
            "acceptance_coverage": _ratio(n_checked, len(items))}


def ratios(requirements_doc, req_verdicts, results, sut_version=None, verification_level="twin"):
    """Coverage, verification and acceptance-criterion coverage. The denominator is the
    full requirement list (decision 3), in total and per type (by_type, design section 6).
    An acceptance item counts as checked when a VALID run of this SUT version evaluated it
    (passed true or false)."""
    reqs = requirements_doc.get("requirements", [])
    checked = set()
    for res in results:
        if res.get("validity") != "VALID" or res.get("verification_level", "twin") != verification_level:
            continue
        if res.get("mutant_id"):
            continue
        if sut_version is not None and res.get("sut_version") != sut_version:
            continue
        for c in res.get("checks", []):
            if c.get("requirement_id") and c.get("passed") is not None:
                checked.add((c["requirement_id"], c["metric"], c["operator"], json.dumps(c["threshold"]),
                             c["unit"]))
    out = _ratio_block(reqs, req_verdicts, checked)
    out["by_type"] = {t: _ratio_block([r for r in reqs if r.get("type") == t], req_verdicts, checked)
                      for t in REQUIREMENT_TYPES}
    return out


def targets_met(ratio_doc, targets):
    """'All requirements met' (design section 6): every requirement type meets its target
    for coverage and verification. targets = {functional: 1.0, non_functional: 0.8} comes
    from the report configuration, never from the rule set."""
    per = {}
    for t in REQUIREMENT_TYPES:
        b = ratio_doc["by_type"][t]
        target = targets.get(t)
        if b["requirements_total"] == 0:
            per[t] = {"target": target, "coverage": None, "verification": None, "met": None,
                      "note": "no %s requirement in the set (not applicable)" % t}
            continue
        met = target is not None and b["coverage"] >= target and b["verification"] >= target
        per[t] = {"target": target, "coverage": b["coverage"], "verification": b["verification"], "met": met}
    return {"targets": {t: targets.get(t) for t in REQUIREMENT_TYPES}, "by_type": per,
            "met": all(v["met"] is not False for v in per.values()) and any(v["met"] for v in per.values())}


def mutant_outcome(results):
    """Result of one mutant from the verdicts of its runs (decision 25):
    killed = a test case FAIL with fail_cause sut; survived = every test case PASS;
    inconclusive = otherwise (an INCONCLUSIVE run or a FAIL not caused by the SUT, and no
    sut FAIL). results: verdict.json documents of the mutant's runs."""
    decided = [r for r in results if r.get("verdict") in ("PASS", "FAIL", "INCONCLUSIVE")]
    killers = sorted(r["run_id"] for r in decided if r["verdict"] == "FAIL" and r.get("fail_cause") == "sut")
    if killers:
        return "killed", killers
    if decided and all(r["verdict"] == "PASS" for r in decided):
        return "survived", []
    return "inconclusive", []


PRIORITIES = ("mandatory", "desired")


def requirements_set_problems(requirements_doc):
    """Problems that make a QCR set invalid regardless of any run: every QCR needs
    priority mandatory | desired (no default, design section 3)."""
    out = []
    for req in requirements_doc.get("requirements", []):
        if "priority" not in req:
            out.append("%s: priority missing (mandatory | desired; no default)" % req.get("id"))
        elif req["priority"] not in PRIORITIES:
            out.append("%s: priority %r is not mandatory | desired" % (req.get("id"), req["priority"]))
    return out


def release_candidate_exit(requirements_doc, req_verdicts, ratio_doc):
    """REL-01 exit criterion: requirement coverage 100 %, acceptance criterion coverage
    100 % (a set without acceptance criteria counts as covered) and every mandatory QCR
    PASS. desired QCRs that are not PASS are listed and never block. An invalid set
    (set_problems) never meets it."""
    set_problems = requirements_set_problems(requirements_doc)
    mand = [r for r in req_verdicts if r.get("priority") == "mandatory"]
    mand_bad = [{"requirement_id": r["requirement_id"], "status": r["status"]} for r in mand if r["status"] != "PASS"]
    des_bad = [{"requirement_id": r["requirement_id"], "status": r["status"]}
               for r in req_verdicts if r.get("priority") == "desired" and r["status"] != "PASS"]
    cov = ratio_doc.get("coverage") == 1
    acc = ratio_doc.get("acceptance_total") == 0 or ratio_doc.get("acceptance_coverage") == 1
    mand_ok = bool(mand) and not mand_bad
    blocking = []
    if set_problems:
        blocking.append("invalid QCR set: " + "; ".join(set_problems))
    if not cov:
        blocking.append("requirement coverage %s/%s" % (ratio_doc.get("covered"), ratio_doc.get("requirements_total")))
    if not acc:
        blocking.append("acceptance criterion coverage %s/%s" % (ratio_doc.get("acceptance_checked"),
                                                                 ratio_doc.get("acceptance_total")))
    if not mand:
        blocking.append("no mandatory QCR in the set")
    for b in mand_bad:
        blocking.append("mandatory %s %s" % (b["requirement_id"], b["status"]))
    return {"requirement_coverage_100": cov, "acceptance_coverage_100": acc, "mandatory_all_pass": mand_ok,
            "mandatory_not_pass": mand_bad, "desired_not_pass": des_bad, "blocking": blocking,
            "met": not blocking}


def requirement_report(requirements_doc, results, query):
    """Requirement report of one SUT version (requirement_report.schema.json).
    query: {sut_version, previous_sut_version?, verification_level?, current?, previous_current?}
    previous_current = today's identity OF THE PREVIOUS VERSION (its own twin_config, ...):
    the previous version is judged against its own configuration, otherwise a new
    twin_config would make every earlier run STALE and hide the regressions (FIX-04).
    Missing -> current.
    requirements_set_version (2026-11-23 decision): only runs made under this QCR set count;
    runs of earlier sets stay in the archive and are listed in previous_sets (history). A new
    set therefore needs the whole suite run again. Missing -> every run counts."""
    sv = query.get("sut_version")
    level = query.get("verification_level", "twin")
    current = query.get("current")
    set_version = query.get("requirements_set_version")
    previous_sets = {}
    if set_version:
        kept = []
        for r in results:
            if r.get("mutant_id"):
                continue
            rs = r.get("requirements_set_version")
            if rs == set_version:
                kept.append(r)
            elif r.get("verdict") is not None and (sv is None or r.get("sut_version") == sv):
                e = previous_sets.setdefault(rs or "unknown", {"runs": 0, "test_cases": set(), "verdicts": {}})
                e["runs"] += 1
                e["test_cases"].add(r.get("test_case_id"))
                e["verdicts"][r["verdict"]] = e["verdicts"].get(r["verdict"], 0) + 1
        results = kept
        previous_sets = {k: {"runs": v["runs"], "test_cases": sorted(t for t in v["test_cases"] if t),
                             "verdicts": dict(sorted(v["verdicts"].items()))} for k, v in sorted(previous_sets.items())}
    reqs = requirement_verdicts(requirements_doc, results, current, sv, level)
    regs = []
    if query.get("previous_sut_version"):
        prev_current = query.get("previous_current", current)
        prev = requirement_verdicts(requirements_doc, results, prev_current, query["previous_sut_version"], level)
        regs = regressions(prev, reqs)
    rat = ratios(requirements_doc, reqs, results, sv, level)
    doc = {"schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "sut_version": sv,
           "previous_sut_version": query.get("previous_sut_version"), "verification_level": level,
           "requirements": reqs, "regressions": regs, "ratios": rat,
           "set_problems": requirements_set_problems(requirements_doc),
           "mandatory_without_test_case": [r["requirement_id"] for r in reqs
                                           if r.get("priority") == "mandatory" and r["status"] == "NOT_COVERED"],
           "release_candidate_exit": release_candidate_exit(requirements_doc, reqs, rat)}
    if query.get("targets"):
        doc["all_requirements_met"] = targets_met(rat, query["targets"])
    if set_version:
        doc["requirements_set_version"] = set_version
        doc["previous_sets"] = previous_sets
    return doc


def acceptance_problems(requirements_doc):
    """Admission-time check of requirements.json: every acceptance metric is known, its
    unit matches, the operator is supported, the threshold has the right type and a
    clock is given only for time metrics."""
    problems = []
    for req in requirements_doc.get("requirements", []):
        for crit in req.get("acceptance", []):
            m = crit.get("metric")
            if m not in METRICS:
                problems.append("%s: unknown metric %r" % (req.get("id"), m))
                continue
            unit, kind = METRICS[m]
            if crit.get("unit") != unit:
                problems.append("%s: %s unit %r, expected %r" % (req.get("id"), m, crit.get("unit"), unit))
            if crit.get("operator") not in OPERATORS:
                problems.append("%s: unknown operator %r" % (req.get("id"), crit.get("operator")))
            if "clock" in crit and (unit != "s" or crit["clock"] not in ("sim", "wall")):
                problems.append("%s: %s clock %r only allowed (sim | wall) for time metrics"
                                % (req.get("id"), m, crit.get("clock")))
            thr = crit.get("threshold")
            ok_type = {"number": _is_number(thr), "string": isinstance(thr, str),
                       "boolean": isinstance(thr, bool)}[kind]
            if not ok_type:
                problems.append("%s: %s threshold %r is not a %s" % (req.get("id"), m, thr, kind))
            elif kind != "number" and crit.get("operator") not in ("==", "!="):
                problems.append("%s: operator %s not defined for %s" % (req.get("id"), crit.get("operator"), kind))
    return problems


def oracle_mismatches(requirements_doc, manifest):
    """Decision 20: expected_outcome, expected_reason and oracle of every manifest test
    must equal the definition in requirements.json (for each linked functional requirement)."""
    by_id = {r["id"]: r for r in requirements_doc.get("requirements", [])}
    out = []
    for t in manifest.get("tests", []):
        for rid in t.get("requirements", []):
            req = by_id.get(rid)
            if req is None or "expected_outcome" not in req:
                continue
            for key in ("expected_outcome", "expected_reason", "oracle"):
                if t.get(key) != req.get(key):
                    out.append("%s/%s: %s %r != requirement %r" % (t.get("test_case_id"), rid, key,
                                                                   t.get(key), req.get(key)))
    return out


def dumps(doc):
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


# --------------------------------------------------------------------------- CLI / vectors

def _read(path):
    with open(path, "rb") as f:
        raw = f.read()
    return json.loads(raw.decode("utf-8")), sha256_bytes(raw)


def evaluate_files(requirements, manifest, metrics, run_meta, rule_set_version=DEFAULT_RULE_SET, rule_sets=None):
    req, h_req = _read(requirements)
    man, h_man = _read(manifest) if manifest else (None, None)
    met, h_met = _read(metrics)
    rm, h_rm = _read(run_meta)
    return evaluate(req, man, met, rm, rule_set_version, rule_sets,
                    {"requirements_sha256": h_req, "manifest_sha256": h_man,
                     "metrics_sha256": h_met, "run_meta_sha256": h_rm})


def _load_results(path):
    if os.path.isdir(path):
        out = []
        for name in sorted(os.listdir(path)):
            if name.endswith(".json"):
                out.append(_read(os.path.join(path, name))[0])
        return out
    return _read(path)[0]


def run_vectors(vectors_dir, rule_sets=None):
    """vectors_dir/test_case/<name>/: requirements.json, manifest.json (optional),
    metrics.json, run_meta.json, expected_verdict.json[, rule_set_version]
    vectors_dir/requirement/<name>/: requirements.json, results/*.json (verdict.json
    documents), query.json, expected_report.json.  Returns (passed, failures)."""
    failures, passed = [], 0
    for kind in ("test_case", "requirement"):
        base = os.path.join(vectors_dir, kind)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            d = os.path.join(base, name)
            if not os.path.isdir(d):
                continue
            p = lambda f: os.path.join(d, f)  # noqa: E731
            if kind == "test_case":
                rsv = open(p("rule_set_version")).read().strip() if os.path.exists(p("rule_set_version")) \
                    else DEFAULT_RULE_SET
                got = evaluate_files(p("requirements.json"),
                                     p("manifest.json") if os.path.exists(p("manifest.json")) else None,
                                     p("metrics.json"), p("run_meta.json"), rsv, rule_sets)
                exp = _read(p("expected_verdict.json"))[0]
            else:
                got = requirement_report(_read(p("requirements.json"))[0], _load_results(p("results")),
                                         _read(p("query.json"))[0])
                exp = _read(p("expected_report.json"))[0]
            if dumps(got) == dumps(exp):
                passed += 1
            else:
                failures.append("%s/%s" % (kind, name))
    return passed, failures


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--requirements", required=True)
    e.add_argument("--manifest")
    e.add_argument("--metrics", required=True)
    e.add_argument("--run-meta", required=True)
    e.add_argument("--rule-set-version", default=DEFAULT_RULE_SET)
    e.add_argument("--rule-sets", help="contracts/rule_sets.json")
    e.add_argument("--out")
    r = sub.add_parser("report")
    r.add_argument("--requirements", required=True)
    r.add_argument("--results", required=True, help="folder of verdict.json files or one JSON list")
    r.add_argument("--query", required=True, help='{"sut_version": .., "previous_sut_version": .., "current": {..}}')
    r.add_argument("--out")
    v = sub.add_parser("vectors")
    v.add_argument("dir")
    v.add_argument("--rule-sets")
    a = ap.parse_args(argv)
    sets = load_rule_sets(getattr(a, "rule_sets", None))
    if a.cmd in ("evaluate", "report"):
        if a.cmd == "evaluate":
            doc = evaluate_files(a.requirements, a.manifest, a.metrics, a.run_meta, a.rule_set_version, sets)
        else:
            doc = requirement_report(_read(a.requirements)[0], _load_results(a.results), _read(a.query)[0])
        text = dumps(doc)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
        return 0
    passed, failures = run_vectors(a.dir, sets)
    print("vectors: %d passed, %d failed%s" % (passed, len(failures),
                                                (": " + ", ".join(failures)) if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
