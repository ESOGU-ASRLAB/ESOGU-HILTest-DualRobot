"""IP4 in simulation (REL-01, REL-03, AT-06 analogue, TRC-01): release candidate exit
criteria, the promotion gate's decision, the PRM -> ... -> QCR chain. The runs are engine
outputs on synthetic inputs; RC / promotion / defect records are MOCK records."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HARNESS, "contracts"))
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, index, promotion, records, twin_config as tcfg  # noqa: E402
import build_vectors as bv  # noqa: E402
import test_index  # noqa: E402


class Promotion(test_index.Index):
    def setUp(self):
        super().setUp()
        with open(self.cfg["requirements_path"], "w") as f:     # QCR-001..003 (no inspection QCR)
            json.dump(bv.requirements(bv.QCR_001, bv.QCR_002, bv.QCR_003), f)

    def rec(self, doc):
        p = os.path.join(self.tmp, "rec_%s.json" % len(os.listdir(self.tmp)))
        with open(p, "w") as f:
            json.dump(doc, f)
        records.add(self.cfg, p)
        return archive.sha256_file(p)

    def mock_rc_prm(self, sha=None):
        rc_sha = self.rec({"schema_version": "1.0", "rc_id": "RC-1.2.0-1", "sut_version": "1.2.0",
                           "run_ids": ["R-20261123-0001", "R-20261123-0002"], "closed_defects": [], "note": "MOCK"})
        self.rec({"schema_version": "1.0", "promotion_id": "PRM-2026-0001", "rc_id": "RC-1.2.0-1",
                  "rc_report_sha256": sha or rc_sha, "approved_by": "MOCK engineer", "date": "2026-11-23T16:00:00+03:00"})

    def status(self, r):
        return {c["id"]: c["status"] for c in r["criteria"]}

    def test_rc_check_lists_every_criterion(self):
        r = promotion.rc_check(self.cfg, "1.2.0", self.db)
        self.assertEqual(self.status(r), {"C1": "met", "C2": "met", "C3": "met", "C4": "met",
                                          "C5": "not_measured", "C6": "out_of_scope"})
        self.assertTrue(r["simulation_criteria_met"])
        self.assertFalse(r["eligible"])                   # C5 / C6 are never counted as PASS
        self.assertEqual(self.status(promotion.rc_check(self.cfg, "1.1.0", self.db))["C1"], "not_met")

    def test_desired_fail_does_not_block_mandatory_fail_does(self):
        # K1: on 1.1.0 QCR-001 FAILs. Mandatory -> C1 not met; desired -> C1 met, listed
        self.assertEqual(self.status(promotion.rc_check(self.cfg, "1.1.0", self.db))["C1"], "not_met")
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(bv.requirements(dict(bv.QCR_001, priority="desired"), bv.QCR_002, bv.QCR_003), f)
        r = promotion.rc_check(self.cfg, "1.1.0", self.db)
        self.assertEqual(self.status(r)["C1"], "met")
        self.assertEqual(r["desired_not_pass"], [{"requirement_id": "QCR-001", "status": "FAIL"}])

    def test_qcr_without_priority_fails_c1(self):
        q3 = dict(bv.QCR_003)
        del q3["priority"]
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(bv.requirements(bv.QCR_001, bv.QCR_002, q3), f)
        r = promotion.rc_check(self.cfg, "1.2.0", self.db)
        self.assertEqual(self.status(r)["C1"], "not_met")
        self.assertIn("priority missing", r["criteria"][0]["detail"])

    def test_open_severe_defect_until_a_version_fixes_it(self):
        self.rec({"schema_version": "1.0", "defect_id": "D-2026-0007", "sut_version": "1.1.0", "requirement_id": "QCR-001",
                  "test_case_id": "MOTION_004", "run_id": "R-20261122-0001", "fail_cause": "sut", "severity": "high",
                  "status": "open"})
        self.assertEqual(self.status(promotion.rc_check(self.cfg, "1.1.0", self.db))["C4"], "not_met")
        self.assertEqual(self.status(promotion.rc_check(self.cfg, "1.2.0", self.db))["C4"], "met")   # 1.2.0 fixes it

    def test_gate_closed_without_promotion_then_open(self):
        g = promotion.promotion_gate(self.cfg, "1.2.0")
        self.assertEqual(g["decision"], "CLOSED")
        self.assertIn("no promotion record", g["reasons"][0])
        self.mock_rc_prm()
        g = promotion.promotion_gate(self.cfg, "1.2.0")
        self.assertEqual((g["decision"], g["promotion_id"], g["rc_id"]), ("OPEN_SIMULATION_SCOPE", "PRM-2026-0001", "RC-1.2.0-1"))
        self.assertEqual(len(promotion.gate_history(self.cfg, "1.2.0")), 2)          # every decision recorded once
        for n in os.listdir(promotion.gate_root(self.cfg)):
            self.assertEqual(os.stat(os.path.join(promotion.gate_root(self.cfg), n)).st_mode & 0o222, 0)

    def test_gate_closed_when_promotion_approves_another_report(self):
        self.mock_rc_prm(sha="9" * 64)
        g = promotion.promotion_gate(self.cfg, "1.2.0")
        self.assertEqual(g["decision"], "CLOSED")
        self.assertIn("approves RC report sha256", g["reasons"][0])

    def test_at06_simulation_twin_config_change_closes_the_gate(self):
        self.mock_rc_prm()
        self.assertEqual(promotion.promotion_gate(self.cfg, "1.2.0")["decision"], "OPEN_SIMULATION_SCOPE")
        tcfg.set_current(self.cfg, {"sut_id": "IFARLAB-QC", "version": "1.2.0"}, "TWIN-1.2.1")
        with open(tcfg.path_of(self.cfg, "TWIN-1.2.1"), "w") as f:
            json.dump({"twin_config_version": "TWIN-1.2.1", "twin_config_sha256": bv.TWIN_NEW["sha256"],
                       "harness_image": {"tag": "x", "digest": bv.IMAGE}}, f)
        g = promotion.promotion_gate(self.cfg, "1.2.0")
        self.assertEqual(g["decision"], "CLOSED")
        self.assertTrue(any("STALE" in r for r in g["reasons"]), g["reasons"])

    def test_promotion_chain_is_one_query(self):
        self.mock_rc_prm()
        rows = self.q("promotion-evidence", "PRM-2026-0001")
        self.assertEqual({r["run_id"] for r in rows}, {"R-20261123-0001", "R-20261123-0002"})
        self.assertTrue(any(r["requirement_id"] == "QCR-001" and r["evidence"] == "robot.mcap" for r in rows))
        self.assertEqual({r["rc_id"] for r in rows}, {"RC-1.2.0-1"})

    def test_at08_chain_report(self):
        self.mock_rc_prm()
        self.rec({"schema_version": "1.0", "deployment_id": "DEP-2026-0001", "cell": "MOCK cell", "sut": bv.sut("1.2.0"),
                  "promotion_id": "PRM-2026-0001", "date": "2026-11-23T17:00:00+03:00", "action": "install", "status": "planned"})
        chain = index.deployment_chain(self.cfg, "DEP-2026-0001")
        self.assertEqual([r["run_id"] for r in chain["runs"]], ["R-20261123-0001", "R-20261123-0002"])   # listed by the RC
        md = index.chain_markdown(chain)
        for s in ("DEP-2026-0001", "PRM-2026-0001", "RC-1.2.0-1", "QCR-001", "R-20261123-0001", "robot.mcap", "**MOCK**"):
            self.assertIn(s, md)

    def test_old_index_schema_is_rebuilt_from_the_archive(self):
        self.db.execute("PRAGMA user_version = 1")
        self.db.commit()
        self.db.close()
        self.db = index.connect(self.cfg)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], index.INDEX_SCHEMA)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 7)


# Promotion reuses test_index.Index's fixture runs only, not its tests.
for _name in dir(test_index.Index):
    if _name.startswith("test_") and _name not in Promotion.__dict__:
        setattr(Promotion, _name, None)


if __name__ == "__main__":
    unittest.main()
