"""Task 6 (EXE-02, EXE-04, decisions 11, 14, 16, 19): metrics.json from the evidence of
one run, in sim time and in the test case window, and finalize with the final engine.
Synthetic evidence (no bag, no ROS, no twin): these are mock tests."""
import json
import os
import shutil
import sys
import tempfile
import unittest

import jsonschema

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, config, metrics, pipeline, submission  # noqa: E402

SCHEMAS = os.path.join(HARNESS, "contracts", "schemas")
LIMITS = metrics.contract_limits(os.path.join(HARNESS, "robot_capabilities.json"))
HOME = {metrics.UR[0]: 1.0, metrics.UR[1]: 0.0, metrics.UR[2]: -1.5708, metrics.UR[3]: 0.0,
        metrics.UR[4]: -1.5708, metrics.UR[5]: 0.0, metrics.UR[6]: 0.0}


def schema(name):
    with open(os.path.join(SCHEMAS, name + ".schema.json")) as f:
        return json.load(f)


def evidence(rtf=0.5, t0=1000.0, motion=(1002.0, 1012.0), collisions=None):
    """Wall 1000..1020 s; sim runs at rtf. One joint moves during `motion` (wall)."""
    ev = metrics.Evidence()
    for i in range(0, 2001):                          # 100 Hz wall
        w = t0 + i * 0.01
        sim = 50.0 + (w - t0) * rtf
        if i % 10 == 0:
            ev.gz_stats.append((w, sim))
        moving = motion[0] <= w <= motion[1]
        q = dict(HOME)
        q[metrics.UR[2]] = -1.5708 + (0.2 * min(max(w - motion[0], 0), motion[1] - motion[0]))
        v = {j: 0.0 for j in metrics.UR}
        if moving:
            v[metrics.UR[2]] = 0.2
        ev.js.append((w, q, v, sim))
    ev.requests.append((motion[0] - 0.5, {metrics.UR[2]: -1.5708 + 2.0}, 0.1))
    ev.plans.append((motion[0] - 0.3, 19.9, {metrics.UR[2]: -1.5708 + 2.0}))
    for k in range(0, 200):
        w = t0 + k * 0.1
        valid = True if collisions is None else collisions(w)
        ev.collisions.append({"event": "check", "ok": True, "wall": w, "valid": valid, "contacts": []})
    return ev


def by(doc, metric, clock="sim"):
    return next(m for m in doc["measurements"] if m["metric"] == metric and m["clock"] == clock)


class Metrics(unittest.TestCase):
    def build(self, ev=None, window=(1001.0, 1015.0), tc="MOTION_004", tiers="removed_goals"):
        return metrics.build("R-20261123-0001", tc, window, ev or evidence(), LIMITS, "homed", tiers,
                             "f" * 64, (1000.5, 1016.0))

    def test_schema_and_record_fields(self):
        d = self.build()
        jsonschema.validate(d, schema("metrics"))
        self.assertEqual(d["sim_clock_source"], "gz:/world/ifarlab/stats")
        for m in d["measurements"]:
            self.assertEqual((m["test_case_id"], m["run_id"]), ("MOTION_004", "R-20261123-0001"))
            self.assertIn(m["clock"], ("sim", "wall"))

    def test_durations_in_sim_and_wall(self):
        d = self.build()
        self.assertAlmostEqual(by(d, "trajectory_duration_s")["value"], 5.0, delta=0.05)          # 10 s wall at RTF 0.5
        self.assertAlmostEqual(by(d, "trajectory_duration_s", "wall")["value"], 10.0, delta=0.05)
        self.assertAlmostEqual(by(d, "test_duration_s")["value"], 7.0, delta=0.01)
        self.assertAlmostEqual(by(d, "test_duration_s", "wall")["value"], 14.0, delta=0.01)
        self.assertAlmostEqual(by(d, "planning_time_s")["value"], 0.1, delta=0.01)
        self.assertAlmostEqual(by(d, "planning_time_s", "wall")["value"], 0.2, delta=0.01)

    def test_window_edges_in_sim_time(self):
        d = self.build()
        self.assertAlmostEqual(by(d, "tc_start_s")["value"], 50.5, delta=0.01)
        self.assertAlmostEqual(by(d, "tc_end_s")["value"], 57.5, delta=0.01)

    def test_only_the_window_is_measured(self):
        late = evidence(collisions=lambda w: not (1017.0 <= w <= 1018.0))   # collision after the window
        self.assertEqual(by(self.build(late), "collision_count")["value"], 0)
        inside = evidence(collisions=lambda w: not (1005.0 <= w <= 1006.0))
        self.assertEqual(by(self.build(inside), "collision_count")["value"], 1)

    def test_unavailable_is_null_never_zero(self):
        ev = evidence()
        ev.collisions = []
        m = by(self.build(ev), "collision_count")
        self.assertEqual((m["value"], m["status"]), (None, "unavailable"))

    def test_no_gz_stats_falls_back_to_clock_then_none(self):
        ev = evidence()
        ev.clock, ev.gz_stats = list(ev.gz_stats), []
        self.assertEqual(self.build(ev)["sim_clock_source"], "ros:/clock")
        ev.clock = []
        d = self.build(ev)
        self.assertIsNone(d["sim_clock_source"])
        self.assertEqual(by(d, "rtf_min")["status"], "unavailable")
        self.assertEqual(by(d, "tc_start_s")["status"], "unavailable")

    def test_scene_clean(self):
        self.assertTrue(by(self.build(), "scene_clean")["value"])
        self.assertFalse(by(self.build(tiers="cleanup2"), "scene_clean")["value"])
        stuck = evidence(collisions=lambda w: not (1014.0 <= w <= 1016.0))      # in collision at the window end
        self.assertFalse(by(self.build(stuck), "scene_clean")["value"])
        ev = evidence()
        ev.collisions = []
        self.assertIsNone(by(self.build(ev, tiers="no_snapshot"), "scene_clean")["value"])

    def test_no_window_every_metric_unavailable(self):
        d = self.build(window=None)
        jsonschema.validate(d, schema("metrics"))
        for name in ("collision_count", "trajectory_duration_s", "tc_start_s", "scene_clean"):
            self.assertEqual(by(d, name)["status"], "unavailable", name)

    def test_legacy_run_measures_the_session(self):
        d = self.build(window=None, tc=None)
        self.assertEqual(by(d, "collision_count")["status"], "measured")
        self.assertIsNone(d["test_case_id"])


class Finalize(unittest.TestCase):
    """finalize() on a queued run with synthetic work files: final engine, schemas, hashes."""

    def setUp(self):
        sys.path.insert(0, HERE)
        from test_admission import Base, SID, CODE, t
        self.tmp = tempfile.mkdtemp(prefix="stlc_fin_")
        b = Base("setUp")
        b.setUp()
        self.b = b
        self.cfg = b.cfg
        man = b.manifest()
        res = submission.submit(self.cfg, b.write(man))
        self.run_id = res["run_ids"][0]

    def tearDown(self):
        self.b.tearDown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_finalize_writes_final_records(self):
        work = pipeline.work_dir(self.cfg, self.run_id)
        os.makedirs(os.path.join(work, "out"), exist_ok=True)
        with open(os.path.join(work, "harness.log"), "w") as f:
            f.write("[harness] reset: status=homed tiers=removed_goals\n")
        with open(os.path.join(work, "out", "junit.xml"), "w") as f:
            f.write('<testsuites><testsuite><testcase classname="g" name="test_motion_010_reject_beyond_limit"/>'
                    '</testsuite></testsuites>')
        with open(os.path.join(work, "out", "timing.json"), "w") as f:
            json.dump({"session": {"start_wall": 1000.5, "end_wall": 1016.0},
                       "tests": [{"function": "test_motion_010_reject_beyond_limit", "start_wall": 1001.0,
                                  "end_wall": 1015.0, "outcome": "passed"}]}, f)
        with open(os.path.join(work, "gz_stats.jsonl"), "w") as f:
            for w, s in evidence().gz_stats:
                f.write(json.dumps({"wall": w, "sim": s}) + "\n")
        v = pipeline.finalize(self.cfg, self.run_id, 0, 3, "stlc-twin3-" + self.run_id, None,
                              "2026-11-23T10:00:00+03:00", "2026-11-23T10:01:00+03:00", "manifest")
        rf = archive.RunFolder(self.cfg["runs_root"], self.run_id)
        jsonschema.validate(rf.read_json("verdict.json"), schema("verdict"))
        jsonschema.validate(rf.read_json("metrics.json"), schema("metrics"))
        jsonschema.validate(rf.read_json("run_meta.json"), schema("run_meta"))
        # no recorders were started in this test -> the evidence is incomplete -> INCONCLUSIVE
        self.assertEqual((v["verdict"], v["test_case_id"], v["assertion"]), ("INCONCLUSIVE", "MOTION_010", "PASS"))
        self.assertTrue(any("evidence incomplete" in r for r in v["validity_reasons"]))
        for key, name in (("requirements_sha256", "requirements.json"), ("manifest_sha256", "manifest.json"),
                          ("metrics_sha256", "metrics.json"), ("run_meta_sha256", "run_meta.json")):
            self.assertEqual(v["inputs"][key], archive.sha256_file(rf.p(name)))
        self.assertEqual(rf.verify(), [])
        env = rf.read_json("env.json")
        self.assertEqual((env["twin"], env["ros_domain_id"], env["test_case_id"]), (3, 13, "MOTION_010"))
        self.assertEqual(env["sim_clock_source"], "gz:/world/ifarlab/stats")
        lines = pipeline.summary_lines(v)
        self.assertTrue(lines[1].startswith("[harness] verdict MOTION_010 test_motion_010_reject_beyond_limit: INCONCLUSIVE"))

    def test_not_started_run_is_inconclusive_infrastructure(self):
        v = pipeline.finalize(self.cfg, self.run_id, None, 3, None, None, None, None, "manifest",
                              infra_problems=["SUT IFARLAB-QC 1.0.0 install changed after the build"])
        self.assertEqual(v["verdict"], "INCONCLUSIVE")
        self.assertIn("infrastructure: SUT IFARLAB-QC 1.0.0 install changed after the build", v["reason"])


if __name__ == "__main__":
    unittest.main()
