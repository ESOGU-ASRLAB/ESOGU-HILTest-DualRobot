"""K7 / TWN-03 (MOCK: synthetic golden runs, no twin): reference, evaluation, quarantine,
release by a passing golden run, env.json link, separate archive and run id range."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, golden, runenv  # noqa: E402
from test_admission import Base  # noqa: E402


class Golden(Base):
    def fake_run(self, root, rid, dur, verdict="PASS", twin=None, tc="REF_001", err=0.00002):
        os.makedirs(os.path.join(root, rid))
        rf = archive.RunFolder(root, rid)
        rf.write_json("verdict.json", {"run_id": rid, "test_case_id": tc, "verdict": verdict, "validity": "VALID",
                                       "mutant_id": None, "sut": dict(self.sut_ref), "twin_config_sha256": "a" * 64,
                                       "finished_at": "2026-11-25T10:00:00+03:00", "reason": "x"})
        rf.write_json("metrics.json", {"measurements": [
            {"metric": "trajectory_duration_s", "clock": "sim", "value": dur, "status": "measured"},
            {"metric": "final_joint_error_rad", "clock": "sim", "value": err, "status": "measured"},
            {"metric": "collision_count", "clock": "sim", "value": 0, "status": "measured"}]})
        if twin is not None:
            rf.write_json("job.json", {"golden_twin": twin})
            rf.write_json("env.json", {"twin": twin})
        return rid

    def setUp(self):
        super().setUp()
        for i, d in enumerate((17.24, 17.25, 17.26)):
            self.fake_run(self.cfg["runs_root"], "R-20261124-%04d" % (i + 1), d)
        self.ref = golden.make_reference(self.cfg, ["R-20261124-0001", "R-20261124-0002", "R-20261124-0003"])
        self.g = golden.golden_config(self.cfg)

    def test_reference(self):
        c = self.ref["checks"][0]
        self.assertEqual((c["reference"], c["min"], c["max"]), (17.25, 17.0775, 17.4225))
        self.assertEqual(golden.reference(self.cfg)["reference_id"], "GOLD-1")

    def test_separate_archive_shared_run_counter(self):
        self.assertNotEqual(self.g["runs_root"], self.cfg["runs_root"])
        self.assertEqual(self.g["sut_root"], self.cfg["sut_root"])
        a = archive.allocate_run_id(self.cfg["runs_root"], "20261126")
        b = archive.allocate_run_id(self.g["runs_root"], "20261126")      # golden archive: same counter
        self.assertEqual((a, b), ("R-20261126-0001", "R-20261126-0002"))

    def test_pass_ok_then_fault_quarantines_then_pass_releases(self):
        r1 = self.fake_run(self.g["runs_root"], "R-20261125-8001", 17.25, twin=5)
        self.assertTrue(golden.evaluate(self.cfg, r1)["within_tolerance"])
        self.assertFalse(golden.quarantined(self.cfg, 5))
        r2 = self.fake_run(self.g["runs_root"], "R-20261125-8002", 34.6, verdict="FAIL", twin=5)
        ev = golden.evaluate(self.cfg, r2)
        self.assertFalse(ev["within_tolerance"])
        self.assertTrue(golden.quarantined(self.cfg, 5))
        self.assertTrue(any("trajectory_duration_s 34.6 outside" in r for r in ev["reasons"]))
        self.assertEqual(golden.evaluate(self.cfg, r2), ev)                 # written once
        r3 = self.fake_run(self.g["runs_root"], "R-20261125-8003", 17.26, twin=5)
        golden.evaluate(self.cfg, r3)
        self.assertFalse(golden.quarantined(self.cfg, 5))

    def test_env_json_link(self):
        r1 = self.fake_run(self.g["runs_root"], "R-20261125-8001", 17.25, twin=6)
        golden.evaluate(self.cfg, r1)
        st = golden.twin_status(self.cfg, 6)
        today = archive.now_iso()[:10]
        self.assertEqual(runenv.golden_run_for(self.cfg, 6), r1 if st["date"] == today else None)
        self.assertIsNone(runenv.golden_run_for(self.cfg, 7))

    def test_reference_only_from_passing_ref_001(self):
        self.fake_run(self.cfg["runs_root"], "R-20261124-0009", 17.25, verdict="FAIL")
        with self.assertRaises(golden.GoldenError):
            golden.make_reference(self.cfg, ["R-20261124-0009"])


if __name__ == "__main__":
    unittest.main()
