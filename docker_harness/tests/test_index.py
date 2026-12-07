"""Task 8 (TRC-01, TRC-02, TRC-04, TRC-05, VRD-05, FIX-04, AT-08 IFARLAB side): run folders,
SQLite index, reports. The runs are real engine outputs on synthetic inputs and the
ASRLab / deployment records are MOCK records written for this test (no real cell)."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, os.path.join(HARNESS, "contracts"))
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, config, index, records, twin_config as tcfg  # noqa: E402
import build_vectors as bv  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_idx_")
        self.cfg = config.load(os.path.join(self.tmp, "none.json"))
        for k, sub in (("runs_root", "runs"), ("rejected_root", "rejected"), ("index_path", "index.sqlite"),
                       ("requirements_archive", "requirements"), ("sut_root", "sut"), ("queue_path", "queue.sqlite"),
                       ("submissions_root", "submissions")):
            self.cfg[k] = os.path.join(self.tmp, sub)
        self.cfg["records_root"] = os.path.join(self.tmp, "records")
        self.cfg["twin_health_root"] = os.path.join(self.tmp, "twin_health")
        _isolation.per_test(self, self.tmp, self.cfg["runs_root"])
        self.cfg["twin_config_root"] = os.path.join(self.tmp, "twin_config")
        self.cfg["requirements_path"] = os.path.join(self.tmp, "requirements.json")
        self.cfg["contract_path"] = os.path.join(self.tmp, "contract.json")
        with open(self.cfg["contract_path"], "w") as f:
            f.write("{}")
        self.contract = archive.sha256_file(self.cfg["contract_path"])
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(bv.REQS, f)
        for v, prev, fixes in (("1.0.0", None, []), ("1.1.0", "1.0.0", []), ("1.2.0", "1.1.0", ["D-2026-0007"])):
            index.add_sut_release(self.cfg, {"sut_id": "IFARLAB-QC", "version": v, "source_sha256": bv.sut(v)["source_sha256"],
                                             "previous_version": prev, "fixes": fixes, "released_at": "2026-11-2%s" % v[2]})
        # twin_config in force for every SUT version = the one the example runs used
        for v in ("1.0.0", "1.1.0", "1.2.0"):
            tcfg.set_current(self.cfg, {"sut_id": "IFARLAB-QC", "version": v}, "TWIN-1.0.0")
        os.makedirs(tcfg.root(self.cfg), exist_ok=True)
        with open(tcfg.path_of(self.cfg, "TWIN-1.0.0"), "w") as f:
            json.dump({"twin_config_version": "TWIN-1.0.0", "twin_config_sha256": bv.TWIN["sha256"],
                       "harness_image": {"tag": "x", "digest": bv.IMAGE}}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_run(self, verdict, test, provider="example-provider", model="example-model"):
        """A sealed run folder whose verdict.json is `verdict` (an engine output)."""
        v = dict(verdict, contract_sha256=self.contract)
        rid = v["run_id"]
        os.makedirs(os.path.join(self.cfg["runs_root"], rid))
        rf = archive.RunFolder(self.cfg["runs_root"], rid)
        man = bv.manifest(v["submission_id"], [test], contract=self.contract, sut=v["sut"])
        man["generation"]["provider"], man["generation"]["model"] = provider, model
        rf.write_json("manifest.json", man)
        rf.write_json("job.json", {"run_id": rid, "submission_id": v["submission_id"], "test_case_id": test["test_case_id"],
                                   "function": test["function"], "sut": v["sut"]})
        rf.write_json("env.json", {"run_id": rid, "twin": 3, "exit_code": 0, "started_at": v["finished_at"],
                                   "finished_at": v["finished_at"], "sut": v["sut"], "evidence_complete": True})
        rf.write_json("verdict.json", v)
        rf.write_text("robot.mcap", "bag")
        rf.write_json("metrics.json", {"measurements": []})
        rf.seal()
        index.add_run(self.cfg, rf)
        return rid


class Index(Base):
    def setUp(self):
        super().setUp()
        # AT-02 on motion: 1.0.0 PASS, 1.1.0 injected fault (duration), 1.2.0 fixed
        rr = lambda *a, **k: bv.result(*a, **k)  # noqa: E731
        self.add_run(rr("R-20261121-0110", "S-2026-11-21-0003", bv.T_MOTION_004, bv.REACH_VALUES,
                        finished="2026-11-21T10:05:00+03:00"), bv.T_MOTION_004)
        self.add_run(rr("R-20261121-0111", "S-2026-11-21-0004", bv.T_MOTION_010, bv.REJECT_VALUES,
                        finished="2026-11-21T10:06:00+03:00"), bv.T_MOTION_010, model="other-model")
        for i, (sv, dur) in enumerate((("1.1.0", 27.9), ("1.2.0", 18.0))):
            day = "2026112%d" % (2 + i)
            sid = "S-2026-11-2%d-0001" % (2 + i)
            self.add_run(rr("R-%s-0001" % day, sid, bv.T_MOTION_004, dict(bv.REACH_VALUES, trajectory_duration_s=dur),
                            finished="2026-11-2%dT09:10:00+03:00" % (2 + i), man_kw={"sut": bv.sut(sv)},
                            rm_kw={"sut": bv.sut(sv)}), bv.T_MOTION_004)
            self.add_run(rr("R-%s-0002" % day, sid, bv.T_MOTION_010, bv.REJECT_VALUES,
                            finished="2026-11-2%dT09:12:00+03:00" % (2 + i), man_kw={"sut": bv.sut(sv)},
                            rm_kw={"sut": bv.sut(sv)}), bv.T_MOTION_010)
        # an assert-fail / evidence-pass contradiction on an older SUT version (0.9.0)
        self.add_run(rr("R-20261121-0112", "S-2026-11-21-0005", bv.T_MOTION_005, bv.REACH_VALUES, outcome="failed",
                        finished="2026-11-21T10:07:00+03:00", man_kw={"sut": bv.sut("0.9.0")},
                        rm_kw={"sut": bv.sut("0.9.0")}), bv.T_MOTION_005)
        self.db = index.connect(self.cfg)

    def tearDown(self):
        self.db.close()
        super().tearDown()

    def q(self, name, *args):
        return [dict(r) for r in self.db.execute(index.QUERIES[name][1], args)]

    def test_matrix_is_one_query(self):
        rows = self.q("matrix")
        cells = {(r["requirement_id"], r["test_case_id"], r["sut_version"]): r["outcome"] for r in rows}
        self.assertEqual(cells[("QCR-001", "MOTION_004", "1.1.0")], "FAIL")
        self.assertEqual(cells[("QCR-002", "MOTION_004", "1.1.0")], "PASS")    # its own criteria passed
        self.assertEqual(cells[("QCR-001", "MOTION_004", "1.2.0")], "PASS")
        self.assertEqual(cells[("QCR-003", "MOTION_010", "1.0.0")], "PASS")

    def test_trc05_tests_for_requirement(self):
        rows = self.q("tests-for-requirement", "QCR-001")
        self.assertEqual(sorted({(r["test_case_id"], r["sut_version"]) for r in rows}),
                         [("MOTION_004", "1.0.0"), ("MOTION_004", "1.1.0"), ("MOTION_004", "1.2.0"),
                          ("MOTION_005", "0.9.0")])

    def test_trc05_failing_requirements_in_version(self):
        self.assertEqual([r["requirement_id"] for r in self.q("failing-requirements", "1.1.0")], ["QCR-001"])
        self.assertEqual(self.q("failing-requirements", "1.2.0"), [])

    def test_trc05_defect_closure_with_mock_records(self):
        for doc in (
            {"schema_version": "1.0", "defect_id": "D-2026-0007", "sut_version": "1.1.0", "requirement_id": "QCR-001",
             "test_case_id": "MOTION_004", "run_id": "R-20261122-0001", "fail_cause": "sut", "status": "fixed"},
            {"schema_version": "1.0", "patch_id": "P-2026-0007", "defect_id": "D-2026-0007", "status": "applied",
             "applied_in_version": "1.2.0"},
        ):
            p = os.path.join(self.tmp, "rec.json")
            with open(p, "w") as f:
                json.dump(doc, f)
            records.add(self.cfg, p)
        rows = self.q("defect-closure", "D-2026-0007")
        self.assertEqual((rows[0]["patch_id"], rows[0]["fixed_in"], rows[0]["verdict"], rows[0]["outcome"]),
                         ("P-2026-0007", "1.2.0", "PASS", "PASS"))

    def test_at08_deployment_chain_with_mock_records(self):
        rc = {"schema_version": "1.0", "rc_id": "RC-1.2.0-1", "sut_version": "1.2.0",
              "run_ids": ["R-20261123-0001", "R-20261123-0002"], "closed_defects": ["D-2026-0007"]}
        p = os.path.join(self.tmp, "rc.json")
        with open(p, "w") as f:
            json.dump(rc, f)
        records.add(self.cfg, p)
        rc_sha = archive.sha256_file(p)
        for doc in (
            {"schema_version": "1.0", "promotion_id": "PRM-2026-0001", "rc_id": "RC-1.2.0-1", "rc_report_sha256": rc_sha,
             "approved_by": "MOCK engineer", "date": "2026-11-24T10:00:00+03:00"},
            {"schema_version": "1.0", "deployment_id": "DEP-2026-0001", "cell": "MOCK cell", "sut": bv.sut("1.2.0"),
             "promotion_id": "PRM-2026-0001", "date": "2026-11-24T11:00:00+03:00", "action": "install", "status": "planned"},
        ):
            with open(p, "w") as f:
                json.dump(doc, f)
            records.add(self.cfg, p)
        chain = index.deployment_chain(self.cfg, "DEP-2026-0001")
        self.assertTrue(chain["rc_matches_promotion"])
        self.assertEqual(chain["sut_version"], "1.2.0")
        self.assertEqual({r["requirement_id"]: r["status"] for r in chain["requirements"]},
                         {"QCR-001": "PASS", "QCR-002": "PASS", "QCR-003": "PASS", "QCR-012": "NOT_COVERED"})
        self.assertTrue(all(any(e["name"] == "robot.mcap" for e in r["evidence"]) for r in chain["runs"]))
        rows = self.q("deployment-evidence", "DEP-2026-0001")
        self.assertTrue(any(r["requirement_id"] == "QCR-001" and r["evidence"] == "robot.mcap" for r in rows))
        with open(p, "w") as f:
            json.dump(dict(json.load(open(records.root(self.cfg) + "/deployment/DEP-2026-0001.json")), status="installed"), f)
        with self.assertRaises(records.RecordError):         # never overwritten (TRC-02)
            records.add(self.cfg, p)

    def test_report_per_sut_version_with_regression(self):
        rep = index.requirement_report(self.cfg, "1.1.0", self.db)
        st = {r["requirement_id"]: r["status"] for r in rep["requirements"]}
        self.assertEqual((st["QCR-001"], st["QCR-002"], st["QCR-003"]), ("FAIL", "PASS", "PASS"))
        self.assertEqual([g["requirement_id"] for g in rep["regressions"]], ["QCR-001"])
        rep2 = index.requirement_report(self.cfg, "1.2.0", self.db)
        self.assertEqual(rep2["regressions"], [])
        self.assertEqual(rep2["ratios"]["coverage"], 0.75)

    def test_report_marks_stale_when_twin_config_changes(self):
        tcfg.set_current(self.cfg, {"sut_id": "IFARLAB-QC", "version": "1.2.0"}, "TWIN-1.1.0")
        with open(tcfg.path_of(self.cfg, "TWIN-1.1.0"), "w") as f:
            json.dump({"twin_config_version": "TWIN-1.1.0", "twin_config_sha256": bv.TWIN_NEW["sha256"],
                       "harness_image": {"tag": "x", "digest": bv.IMAGE}}, f)
        rep = index.requirement_report(self.cfg, "1.2.0", self.db)
        self.assertEqual({r["requirement_id"]: r["status"] for r in rep["requirements"]}["QCR-001"], "STALE")

    def test_contradictions_inconclusive_models_suite(self):
        # the injected fault run (assert passed, duration failed) and the assert-only failure
        self.assertEqual([r["run_id"] for r in self.q("contradictions")], ["R-20261122-0001", "R-20261121-0112"])
        models = {r["model"]: r for r in self.q("model-pass-rate")}
        self.assertEqual((models["other-model"]["runs"], models["other-model"]["passed"]), (1, 1))
        self.assertEqual(self.q("model-of-test-case", "MOTION_010")[0]["model"], "other-model")
        self.assertTrue(self.q("suite-duration"))
        self.assertIn("robot.mcap", [r["name"] for r in self.q("evidence-of-run", "R-20261121-0110")])
        self.assertTrue(self.q("checks-of-run", "R-20261122-0001"))

    def test_requirements_without_tests(self):
        rf = archive.RunFolder(self.cfg["runs_root"], "R-20261121-0110")
        index.add_requirements_file(self.db, self.cfg["requirements_path"])
        self.db.commit()
        self.assertEqual([r["id"] for r in self.q("requirements-without-tests", "QCR-2026-11-19")], ["QCR-012"])
        self.assertTrue(rf.exists("verdict.json"))

    def test_rebuild_from_archive(self):
        before = self.q("matrix")
        self.db.close()
        n = index.rebuild(self.cfg)
        self.db = index.connect(self.cfg)
        self.assertEqual(n, 7)
        self.assertEqual(self.q("matrix"), before)

    def test_repeat_stats(self):
        # two MOTION_004 runs in different SUT versions with 18.0 / 27.9 s trajectories (metrics are
        # empty in these fixture runs, so add two measured values)
        for rid, v in (("R-20261122-0001", 27.9), ("R-20261123-0001", 18.0)):
            self.db.execute("INSERT INTO metrics VALUES (?,?,?,?,?,?,?,?,?)",
                            (rid, "MOTION_004", "trajectory_duration_s", "sim", json.dumps(v), "s", "x", "measured", None))
        self.db.commit()
        r = index.repeat_stats(self.cfg, "MOTION_004", db=self.db)
        m = [x for x in r["metrics"] if x["metric"] == "trajectory_duration_s"][0]
        self.assertEqual((m["n"], m["min"], m["max"], round(m["range"], 2)), (2, 18.0, 27.9, 9.9))
        self.assertEqual(index.repeat_stats(self.cfg, "MOTION_004", "1.2.0", self.db)["metrics"][0]["n"], 1)

    def test_semver_order(self):
        self.assertEqual(sorted(["1.10.0", "1.2.0", "1.2.0-rc1", "0.9.0"], key=index.semver_key),
                         ["0.9.0", "1.2.0-rc1", "1.2.0", "1.10.0"])

    def test_sut_history(self):
        self.assertEqual([(r["version"], r["fixes"]) for r in self.q("sut-history")],
                         [("1.0.0", None), ("1.1.0", None), ("1.2.0", "D-2026-0007")])


if __name__ == "__main__":
    unittest.main()


class RatiosByType(Index):
    """K2 (design section 6): separate denominators for functional and non-functional QCRs;
    targets are report configuration (not the rule set); 'all requirements met' is shown
    apart from the release candidate exit criterion."""

    def test_report_has_ratios_per_type_and_targets(self):
        rep = index.requirement_report(self.cfg, "1.2.0", self.db)
        bt = rep["ratios"]["by_type"]
        # bv.REQS: QCR-001 non-functional; QCR-002, QCR-003, QCR-012 functional
        self.assertEqual((bt["functional"]["requirements_total"], bt["functional"]["covered"]), (3, 2))
        self.assertEqual((bt["non_functional"]["requirements_total"], bt["non_functional"]["passed"]), (1, 1))
        self.assertEqual(rep["ratios"]["requirements_total"], 4)
        am = rep["all_requirements_met"]
        self.assertEqual(am["targets"], {"functional": 1.0, "non_functional": 0.8})
        self.assertFalse(am["by_type"]["functional"]["met"])
        self.assertTrue(am["by_type"]["non_functional"]["met"])
        self.assertFalse(am["met"])
        self.assertFalse(rep["release_candidate_exit"]["met"])

    def test_targets_are_not_rules(self):
        with open(self.cfg["rule_sets_path"]) as f:
            text = f.read()
        self.assertNotIn("target", text)
        before = index.requirement_report(self.cfg, "1.2.0", self.db)
        self.cfg["report_targets"] = {"functional": 0.5, "non_functional": 0.5}
        after = index.requirement_report(self.cfg, "1.2.0", self.db)
        self.assertEqual([r["status"] for r in before["requirements"]], [r["status"] for r in after["requirements"]])
        self.assertTrue(after["all_requirements_met"]["met"])        # only the wording changes
        self.assertEqual(before["release_candidate_exit"], after["release_candidate_exit"])
        for r in after["requirements"]:
            for t in r["test_cases"]:
                self.assertFalse(t["stale"])

    def test_status_shows_both_lines_apart(self):
        from stlc_trace.__main__ import ratio_lines
        lines = ratio_lines("1.2.0", index.requirement_report(self.cfg, "1.2.0", self.db))
        text = "\n".join(lines)
        self.assertIn("functional      67% 2/3", text)
        self.assertIn("non_functional  100% 1/1", text)
        self.assertIn("all requirements met (targets, report configuration): NO", text)
        self.assertIn("release candidate exit (REL-01", text)
        self.assertEqual(sum(1 for line in lines if "all requirements met" in line), 1)


for _n in [n for n in vars(Index) if n.startswith("test_")]:   # run Index's own tests once, not again here
    setattr(RatiosByType, _n, None)


class OldRegressionRecord(unittest.TestCase):
    def test_bare_run_id_regression_of_is_accepted(self):
        # 23-Nov regression runs carry regression_of = "<run_id>" in admission.json
        self.assertIsNone(index._regression_of_submission("R-20261123-0001"))
        self.assertEqual(index._regression_of_submission({"submission_id": "S-2026-11-24-0001"}), "S-2026-11-24-0001")
        self.assertIsNone(index._regression_of_submission(None))
