"""2026-11-25: one id registry for every archive root; only the production root delivers.
MOCK: temporary roots and registry, no twin, no network."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401
from stlc_trace import archive, config, delivery, ids  # noqa: E402


class SharedIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_ids_t_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.roots = [os.path.join(self.tmp, n, "runs") for n in ("root_a", "root_b", "golden")]
        _isolation.per_test(self, self.tmp, os.path.join(self.tmp, "production", "runs"))

    def test_consecutive_runs_in_two_roots_get_different_ids(self):
        a, b = self.roots[0], self.roots[1]
        got = [archive.allocate_run_id(a, "20261126"), archive.allocate_run_id(b, "20261126"),
               archive.allocate_run_id(a, "20261126"), archive.allocate_run_id(b, "20261126")]
        self.assertEqual(got, ["R-20261126-0001", "R-20261126-0002", "R-20261126-0003", "R-20261126-0004"])
        self.assertEqual(len(set(got)), 4)
        self.assertEqual(sorted(os.listdir(a)), ["R-20261126-0001", "R-20261126-0003"])

    def test_continues_after_the_largest_id_used_in_any_root(self):
        # e.g. an old golden run R-20261125-8035 in another root: the next run of that day is 8036
        os.makedirs(os.path.join(self.roots[2], "R-20261125-8035"))
        os.makedirs(os.path.join(self.roots[0], "R-20261125-0012"))
        db = ids._connect()
        ids._seed(db, [("golden", self.roots[2]), ("a", self.roots[0])])
        db.close()
        self.assertEqual(archive.allocate_run_id(self.roots[1], "20261125"), "R-20261125-8036")

    def test_folder_made_behind_the_registry_is_skipped(self):
        os.makedirs(os.path.join(self.roots[0], "R-20261126-0001"))
        self.assertEqual(archive.allocate_run_id(self.roots[0], "20261126"), "R-20261126-0002")

    def test_submission_ids_local_range_and_noted_ids(self):
        self.assertTrue(ids.note("S-2026-11-26-9001", "asrlab"))
        self.assertFalse(ids.note("S-2026-11-26-9001", "asrlab"))
        self.assertEqual(ids.allocate_submission_id(day="2026-11-26"), "S-2026-11-26-9002")
        self.assertEqual(ids.allocate_submission_id(day="2026-11-26", local=False), "S-2026-11-26-0001")
        self.assertEqual(ids.allocate_submission_id(day="2026-11-26"), "S-2026-11-26-9003")


class OnlyProductionDelivers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_prod_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.prod = os.path.join(self.tmp, "stlc_runs", "runs")
        _isolation.per_test(self, self.tmp, self.prod)

    def cfg(self, runs_root):
        c = config.load(os.path.join(self.tmp, "none.json"))
        c["runs_root"] = runs_root
        c["delivery"] = dict(c["delivery"], host="asrlab.invalid", user="x", remote_dir="/inbox")
        return c

    def test_trial_roots_are_refused(self):
        for name in ("ip1_acceptance", "ip3_acceptance", "demo_20261123_b", "k_20261124", "hazirlik_20261125"):
            c = self.cfg(os.path.join(self.tmp, "stlc_runs", name, "runs"))
            with self.assertRaises(delivery.NotProduction):
                delivery.require_production(c)
            self.assertFalse(delivery.is_production(c))
        delivery.require_production(self.cfg(self.prod))

    def test_deliver_never_calls_scp_outside_production(self):
        root = os.path.join(self.tmp, "stlc_runs", "k_20261124", "runs")
        os.makedirs(os.path.join(root, "R-20261126-0001"))
        rf = archive.RunFolder(root, "R-20261126-0001")
        rf.write_text("S-x__R-20261126-0001.result.tar", "pkg")
        rf.set_delivery({"schema_version": "1.0", "run_id": rf.run_id, "submission_id": None,
                         "package": "S-x__R-20261126-0001.result.tar", "package_sha256": "0" * 64, "status": "pending",
                         "attempts": 0, "target": None, "error": None, "note": None})
        with mock.patch.object(delivery, "scp", side_effect=AssertionError("scp called")):
            self.assertEqual(delivery.deliver(self.cfg(root), rf.run_id, once=True), "refused")
        self.assertIn("never delivered", rf.delivery()["note"])

    def test_cli_deliver_refuses(self):
        import subprocess
        root = os.path.join(self.tmp, "stlc_runs", "demo_x", "runs")
        cp = os.path.join(self.tmp, "demo.json")
        with open(cp, "w") as f:
            json.dump({"runs_root": root}, f)
        r = subprocess.run([sys.executable, "-m", "stlc_trace", "deliver", "--pending"], cwd=HARNESS,
                           env=dict(os.environ, STLC_TRACE_CONFIG=cp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(r.returncode, 1)
        self.assertIn(b"REFUSED", r.stdout)


if __name__ == "__main__":
    unittest.main()


class Placeholders(unittest.TestCase):
    def test_placeholder_inbox_is_not_configured(self):
        c = config.load("/nonexistent.json")
        c["delivery"] = dict(c["delivery"], host="<ASRLAB_INBOX_HOST>", user="<ASRLAB_INBOX_USER>",
                             remote_dir="<ASRLAB_INBOX_DIR>")
        self.assertFalse(delivery.configured(c))
        c["delivery"].update(host="192.168.3.90", remote_dir="/inbox")
        self.assertTrue(delivery.configured(c))
