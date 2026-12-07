"""Task 7 (decision 10, NFR-01, NFR-02): persistent queue, parallel dispatch of test case
runs, interrupted runs, twin crash during the test vs during the reset, inbox intake.
Mock tests: fake twins (systemctl is patched), a fake run_case.sh, no Docker."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, dispatcher, jobs, pipeline, submission  # noqa: E402
from test_admission import Base, CODE, SID, TEST_011, TEST_012, t  # noqa: E402

FAKE_RUN_CASE = """#!/bin/bash
# fake worker: records start, holds the inherited twin lock for $HOLD seconds
echo "$1 $2 $(date +%s.%N)" >> "$MARKS"
sleep "${HOLD:-1}"
"""


class Queue(Base):
    def test_fifo_and_atomic_claim(self):
        for i in range(3):
            jobs.enqueue(self.cfg, {"run_id": "R-20261123-%04d" % (i + 1), "code_path": "/x"})
        self.assertTrue(jobs.claim(self.cfg, "R-20261123-0001", 1))
        self.assertFalse(jobs.claim(self.cfg, "R-20261123-0001", 2))
        j = jobs.claim_next(self.cfg, 2)
        self.assertEqual((j["run_id"], j["twin"], j["state"]), ("R-20261123-0002", 2, "running"))

    def test_queue_survives_a_new_connection(self):
        jobs.enqueue(self.cfg, {"run_id": "R-20261123-0001", "code_path": "/x"})
        self.assertEqual([j["run_id"] for j in jobs.list_jobs(dict(self.cfg))], ["R-20261123-0001"])


class Dispatch(Base):
    def setUp(self):
        super().setUp()
        self.locks = os.path.join(self.tmp, "locks")
        os.makedirs(self.locks)
        self.marks = os.path.join(self.tmp, "marks.txt")
        fake = os.path.join(self.tmp, "run_case.sh")
        with open(fake, "w") as f:
            f.write(FAKE_RUN_CASE)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        self.patches = [mock.patch.object(dispatcher, "RUN_CASE", fake),
                        mock.patch.object(dispatcher, "running_twins", lambda: [1, 2, 3, 4]),
                        mock.patch.object(dispatcher, "healthy", lambda n, u: True),
                        mock.patch.dict(os.environ, {"HARNESS_LOCK_DIR": self.locks, "MARKS": self.marks,
                                                     "HOLD": "2"})]
        for p in self.patches:
            p.start()
        code = CODE + TEST_011 + TEST_012
        m = self.manifest(code=code, tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                            t("test_motion_011_reject_wrist", "MOTION_011"),
                                            t("test_motion_012_reject_shoulder", "MOTION_012")])
        self.res = submission.submit(self.cfg, self.write(m, code, name=SID + "__MOTION_010+2__reject_beyond_limit"))

    def tearDown(self):
        for p in self.patches:
            p.stop()
        for p in list(dispatcher._workers.values()):
            p.wait()
        dispatcher._workers.clear()
        super().tearDown()

    def test_three_test_cases_start_in_parallel_on_three_twins(self):
        n = dispatcher.assign(self.cfg, 0, log=lambda m: None)
        self.assertEqual(n, 3)
        run = jobs.list_jobs(self.cfg, ("running",))
        self.assertEqual(sorted(j["twin"] for j in run), [1, 2, 3])
        self.assertEqual(sorted(j["run_id"] for j in run), sorted(self.res["run_ids"]))
        time.sleep(0.5)
        # the workers hold the twin locks
        for n_ in (1, 2, 3):
            self.assertIsNone(dispatcher.try_lock(n_))
        fd = dispatcher.try_lock(4)
        self.assertIsNotNone(fd)
        os.close(fd)
        for p in list(dispatcher._workers.values()):
            p.wait()
        for n_ in (1, 2, 3):                      # released when the worker ends
            fd = dispatcher.try_lock(n_)
            self.assertIsNotNone(fd)
            os.close(fd)
        with open(self.marks) as f:
            starts = [float(l.split()[2]) for l in f]
        self.assertLess(max(starts) - min(starts), 1.5)      # started together, not one after another

    def test_max_parallel(self):
        self.cfg["max_parallel"] = 2
        self.assertEqual(dispatcher.assign(self.cfg, 0, log=lambda m: None), 2)
        self.assertEqual(len(jobs.list_jobs(self.cfg, ("pending",))), 1)

    def test_locked_twin_is_skipped(self):
        fd = dispatcher.try_lock(1)                 # e.g. a manual run holds twin 1
        try:
            dispatcher.assign(self.cfg, 0, log=lambda m: None)
            self.assertNotIn(1, [j["twin"] for j in jobs.list_jobs(self.cfg, ("running",))])
        finally:
            os.close(fd)

    def test_interrupted_run_is_inconclusive_and_never_rerun(self):
        rid = self.res["run_ids"][0]
        jobs.claim(self.cfg, rid, 2, pid=999999)        # a worker that no longer exists
        with mock.patch.object(dispatcher.subprocess, "run"):
            self.assertEqual(dispatcher.recover(self.cfg, log=lambda m: None), 1)
        v = archive.RunFolder(self.cfg["runs_root"], rid).read_json("verdict.json")
        self.assertEqual(v["verdict"], "INCONCLUSIVE")
        self.assertIn("run interrupted", v["reason"])
        self.assertEqual(jobs.get(self.cfg, rid)["state"], "done")
        self.assertNotIn(rid, [j["run_id"] for j in jobs.list_jobs(self.cfg, ("pending",))])

    def test_inbox_intake(self):
        box = os.path.join(self.tmp, "box")
        os.makedirs(os.path.join(box, "incoming"))
        self.cfg["submit_inbox"] = box
        code = CODE.replace("-3.2", "-3.4")
        sid = "S-2026-11-23-0043"
        man = self.manifest(code=code, submission_id=sid)
        name = sid + "__MOTION_010__reject_beyond_limit"
        with open(os.path.join(box, "incoming", name + ".py"), "w") as f:
            f.write(code)
        with open(os.path.join(box, "incoming", name + ".manifest.json"), "w") as f:
            json.dump(man, f)
        self.assertEqual(dispatcher.take_inbox(self.cfg, log=lambda m: None), 0)   # not complete yet
        open(os.path.join(box, "incoming", name + ".py.ready"), "w").close()
        self.assertEqual(dispatcher.take_inbox(self.cfg, log=lambda m: None), 1)
        self.assertEqual(os.listdir(os.path.join(box, "incoming")), [])
        self.assertTrue(os.path.isdir(submission.submission_dir(self.cfg, sid)))


class TwinCrash(Base):
    """Decision 10 vs 14: the twin going down during the test vs only during the reset."""

    def run_with_down_at(self, down_at, reset_line):
        res = submission.submit(self.cfg, self.write(self.manifest()))
        rid = res["run_ids"][0]
        work = pipeline.work_dir(self.cfg, rid)
        os.makedirs(os.path.join(work, "out"), exist_ok=True)
        with open(os.path.join(work, "harness.log"), "w") as f:
            f.write(reset_line + "\n")
        with open(os.path.join(work, "out", "timing.json"), "w") as f:
            json.dump({"session": {"start_wall": 1000.0, "end_wall": 1010.0},
                       "tests": [{"function": "test_motion_010_reject_beyond_limit", "start_wall": 1001.0,
                                  "end_wall": 1009.0}]}, f)
        with open(os.path.join(work, "out", "junit.xml"), "w") as f:
            f.write('<testsuites><testsuite><testcase name="test_motion_010_reject_beyond_limit"/></testsuite></testsuites>')
        return pipeline.finalize(self.cfg, rid, 0, 3, None, None, None, None, "manifest", twin_down_at=down_at)

    def test_down_during_test_is_inconclusive(self):
        v = self.run_with_down_at(1005.0, "[harness] reset: status=stack_down")
        self.assertEqual((v["verdict"], v["fail_cause"]), ("INCONCLUSIVE", None))
        self.assertIn("twin crashed during the test", v["reason"])

    def test_down_during_reset_is_fail_infrastructure(self):
        v = self.run_with_down_at(1030.0, "[harness] reset: status=stack_down")
        self.assertEqual(v["verdict"], "FAIL")
        self.assertEqual(v["fail_cause"], "infrastructure")


if __name__ == "__main__":
    unittest.main()


class Quarantine(Dispatch):
    """K7 (TWN-03): a quarantined twin gets no job; a job pinned to a twin (golden run)
    goes only to that twin, also when it is quarantined (that is how it comes back)."""

    def test_quarantined_twin_gets_no_job(self):
        from stlc_trace import golden
        golden._set_status(self.cfg, 1, {"state": "quarantined", "golden_run_id": "R-20261125-8001",
                                         "date": "2026-11-25", "reasons": ["test"], "reference_id": "GOLD-1"})
        dispatcher.assign(self.cfg, 0, log=lambda m: None)
        self.assertEqual(sorted(j["twin"] for j in jobs.list_jobs(self.cfg, ("running",))), [2, 3, 4])

    def test_pinned_job_only_on_its_twin(self):
        from stlc_trace import golden
        golden._set_status(self.cfg, 4, {"state": "quarantined", "golden_run_id": "R-20261125-8001",
                                         "date": "2026-11-25", "reasons": ["test"], "reference_id": "GOLD-1"})
        jobs.enqueue(self.cfg, {"run_id": "R-20261125-8002", "code_path": "/x", "pin_twin": 4})
        self.cfg["max_parallel"] = 4
        dispatcher.assign(self.cfg, 0, log=lambda m: None)
        run = {j["run_id"]: j["twin"] for j in jobs.list_jobs(self.cfg, ("running",))}
        self.assertEqual(run["R-20261125-8002"], 4)
        self.assertEqual(sorted(t for r, t in run.items() if r != "R-20261125-8002"), [1, 2, 3])


for _n in [n for n in vars(Dispatch) if n.startswith("test_")]:
    setattr(Quarantine, _n, None)
