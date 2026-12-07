"""FIX-03 / FIX-04 (IFARLAB side): a new SUT version with fixes, the whole suite queued
again on it, regressions in the index. Mock: synthetic finalize, no twin."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, jobs, pipeline, regression, submission, sut  # noqa: E402
from test_admission import Base, CODE, SID, TEST_011, t  # noqa: E402


class Regression(Base):
    def finish(self, rid):
        jobs.claim(self.cfg, rid, 1)
        pipeline.finalize(self.cfg, rid, 0, None, None, None, None, "2026-11-23T10:0%s:00+03:00" % rid[-1], "manifest")

    def setUp(self):
        super().setUp()
        code = CODE + TEST_011
        m = self.manifest(code=code, tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                            t("test_motion_011_reject_wrist", "MOTION_011")])
        self.res = submission.submit(self.cfg, self.write(m, code, name=SID + "__MOTION_010+1__reject_beyond_limit"))
        for rid in self.res["run_ids"]:
            self.finish(rid)
        # the QC team releases 1.1.0, fixing D-2026-0007
        self.make_sut("1.1.0", content="v2", register=False)
        out = os.path.join(self.tmp, "rel110")
        doc, path = sut.make_release(self.cfg, "1.1.0", out, previous_version="1.0.0", fixes=["D-2026-0007"])
        sut.register(self.cfg, os.path.join(out, "sut_release.json"), path)

    def new_runs(self, res):
        return [r for _tc, r, _n in res if r]

    def test_whole_suite_is_a_new_admitted_submission(self):
        # K3: a new submission_id, the same code, only `sut` changed in the manifest, admitted
        res = regression.regress(self.cfg, "1.1.0", day="2026-11-24")
        new = self.new_runs(res)
        self.assertEqual([tc for tc, _r, _n in res], ["MOTION_010", "MOTION_011"])
        self.assertEqual(len(new), 2)
        sdir = submission.submission_dir(self.cfg, "S-2026-11-24-9001")
        with open(os.path.join(sdir, "manifest.json")) as f:
            man = json.load(f)
        with open(os.path.join(submission.submission_dir(self.cfg, SID), "manifest.json")) as f:
            old = json.load(f)
        diff = sorted(k for k in set(man) | set(old) if man.get(k) != old.get(k))
        self.assertEqual(diff, ["original_filename", "submission_id", "sut"])
        self.assertEqual(man["sut"]["version"], "1.1.0")
        self.assertEqual(man["code_sha256"], old["code_sha256"])
        self.assertEqual(man["original_filename"], "S-2026-11-24-9001__MOTION_010+1__reject_beyond_limit.py")
        with open(os.path.join(sdir, "admission.json")) as f:
            adm = json.load(f)
        self.assertEqual((adm["admission"], adm["origin"]), ("ACCEPTED", "ifarlab_local"))
        self.assertEqual(adm["regression_of"]["submission_id"], SID)
        self.assertTrue(adm["checks"] and all(c["passed"] for c in adm["checks"]), adm["checks"])
        for rid, old_rid in zip(new, self.res["run_ids"]):
            j = archive.RunFolder(self.cfg["runs_root"], rid).read_json("job.json")
            self.assertEqual((j["sut"]["version"], j["regression_of"], j["origin"]), ("1.1.0", old_rid, "ifarlab_local"))
            self.assertEqual(jobs.get(self.cfg, rid)["sut_version"], "1.1.0")
        self.assertEqual(sut.get(self.cfg, "IFARLAB-QC", "1.1.0")["fixes"], ["D-2026-0007"])

    def test_admission_is_not_skipped(self):
        # the QCR set changed since the suite was sent: the re-sent manifest names the old set -> REJECTED
        with open(self.cfg["requirements_path"]) as f:
            d = json.load(f)
        d["requirements_set_version"] = "QCR-2026-11-24"
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(d, f)
        res = regression.regress(self.cfg, "1.1.0", day="2026-11-24")
        self.assertEqual(self.new_runs(res), [])
        self.assertTrue(all("REJECTED" in n and "requirements_set_version" in n for _tc, _r, n in res), res)
        self.assertEqual(len(os.listdir(self.cfg["rejected_root"])), 1)

    def test_local_ids_use_the_9xxx_range_and_increase(self):
        # every call takes an id from the shared registry: never the same one twice
        self.assertEqual(regression.local_submission_id(self.cfg, "2026-11-24"), "S-2026-11-24-9001")
        regression.regress(self.cfg, "1.1.0", day="2026-11-24")          # takes 9002
        self.assertEqual(regression.local_submission_id(self.cfg, "2026-11-24"), "S-2026-11-24-9003")

    def test_second_call_does_not_queue_again_once_started(self):
        for rid in self.new_runs(regression.regress(self.cfg, "1.1.0", day="2026-11-24")):
            self.finish(rid)
        again = regression.regress(self.cfg, "1.1.0", day="2026-11-24")
        self.assertTrue(all(r is None for _tc, r, _n in again))
        self.assertTrue(all("already has run" in n for _tc, _r, n in again))
        self.assertEqual(len(self.new_runs(regression.regress(self.cfg, "1.1.0", again=True, day="2026-11-24"))), 2)

    def test_unregistered_version_refused(self):
        with self.assertRaises(regression.RegressionError):
            regression.regress(self.cfg, "9.9.9")

    def test_regression_run_verdict_belongs_to_the_new_version(self):
        rid = self.new_runs(regression.regress(self.cfg, "1.1.0", day="2026-11-24"))[0]
        self.finish(rid)
        v = archive.RunFolder(self.cfg["runs_root"], rid).read_json("verdict.json")
        self.assertEqual(v["sut_version"], "1.1.0")

    def test_local_packages_are_not_delivered(self):
        from stlc_trace import delivery
        rid = self.new_runs(regression.regress(self.cfg, "1.1.0", day="2026-11-24"))[0]
        self.finish(rid)
        self.cfg["delivery"] = dict(self.cfg["delivery"], host="asrlab.invalid", remote_dir="/inbox", user="x")
        self.assertEqual(delivery.deliver(self.cfg, rid, once=True), "pending")
        self.assertIn("ifarlab_local", archive.RunFolder(self.cfg["runs_root"], rid).delivery()["note"])

    def test_same_code_new_submission_new_sut_is_valid(self):
        # K3.1: ASRLab re-sends the same code (same code_sha256) with a new submission_id and a new SUT
        code = CODE + TEST_011
        sid2 = "S-2026-11-24-0007"
        m = self.manifest(code=code, submission_id=sid2, sut=self.sut_110(),
                          tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                 t("test_motion_011_reject_wrist", "MOTION_011")])
        res = submission.submit(self.cfg, self.write(m, code, name=sid2 + "__MOTION_010+1__reject_beyond_limit"))
        self.assertEqual(res["mode"], "accepted", res.get("reasons"))
        self.assertEqual(len(res["run_ids"]), 2)
        with open(os.path.join(submission.submission_dir(self.cfg, sid2), "admission.json")) as f:
            self.assertEqual(json.load(f)["origin"], "inbox")

    def sut_110(self):
        d = sut.get(self.cfg, "IFARLAB-QC", "1.1.0")
        return {"sut_id": d["sut_id"], "version": "1.1.0", "source_sha256": d["source_sha256"]}


if __name__ == "__main__":
    unittest.main()
