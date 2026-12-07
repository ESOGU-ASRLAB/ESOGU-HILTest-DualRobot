"""Task 9 (decision 13, INT-04, INT-05, EXE-06): result package and delivery to the ASRLab
inbox. scp is mocked: no network. The run is a real finalize() on synthetic work files."""
import json
import os
import sys
import tarfile
import unittest
from unittest import mock

import jsonschema

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, delivery, pipeline, submission  # noqa: E402
from test_admission import Base  # noqa: E402


def schema(name):
    with open(os.path.join(HARNESS, "contracts", "schemas", name + ".schema.json")) as f:
        return json.load(f)


class Delivery(Base):
    def setUp(self):
        super().setUp()
        res = submission.submit(self.cfg, self.write(self.manifest()))
        self.run_id = res["run_ids"][0]
        work = pipeline.work_dir(self.cfg, self.run_id)
        os.makedirs(os.path.join(work, "out"), exist_ok=True)
        with open(os.path.join(work, "harness.log"), "w") as f:
            f.write("[harness] reset: status=homed tiers=removed_goals\n")
        with open(os.path.join(work, "out", "junit.xml"), "w") as f:
            f.write('<testsuites><testsuite><testcase name="test_motion_010_reject_beyond_limit"/></testsuite></testsuites>')
        with open(os.path.join(work, "out", "coverage.xml"), "w") as f:
            f.write('<coverage line-rate="0.5"/>')
        self.verdict = pipeline.finalize(self.cfg, self.run_id, 0, 3, None, None, "2026-11-23T10:00:00+03:00",
                                         "2026-11-23T10:01:00+03:00", "manifest")
        self.rf = archive.RunFolder(self.cfg["runs_root"], self.run_id)
        self.pkg = "%s__%s.result.tar" % (self.verdict["submission_id"], self.run_id)

    def configure(self, **kw):
        self.cfg["delivery"] = dict(self.cfg["delivery"], host="192.0.2.10", user="stlc_inbox", remote_dir="/inbox",
                                    identity_file="~/.ssh/id_test", max_attempts=3, backoff_s=[0], **kw)

    def test_package_contents_hashes_and_schema(self):
        with tarfile.open(self.rf.p(self.pkg)) as tar:
            names = tar.getnames()
            result = json.load(tar.extractfile("result.json"))
            blobs = {n: tar.extractfile(n).read() for n in names}
        self.assertEqual(names, ["result.json", "verdict.json", "metrics.json", "junit.xml", "coverage.xml"])
        jsonschema.validate(result, schema("result"))
        self.assertEqual(result["kind"], "result")
        self.assertEqual({f["name"]: f["sha256"] for f in result["files"]},
                         {n: archive.sha256_bytes(b) for n, b in blobs.items() if n != "result.json"})
        self.assertEqual(result["test_case"]["test_case_id"], "MOTION_010")
        self.assertEqual(result["sut"], self.sut_ref)
        mcap = [e for e in result["evidence"] if e["path"].endswith("metrics.json")]
        self.assertTrue(mcap and mcap[0]["in_package"])
        self.assertTrue(os.path.exists(os.path.join(self.cfg["outbox"], self.pkg)))
        self.assertEqual(self.rf.verify(), [])                       # package sealed with the run

    def test_package_is_deterministic(self):
        sums = {n: archive.sha256_file(self.rf.p(n)) for n in self.rf.files()}
        r1 = delivery.build_result(self.rf, sums)
        r2 = delivery.build_result(self.rf, sums)
        self.assertEqual(r1, r2)
        with tarfile.open(self.rf.p(self.pkg)) as tar:
            self.assertTrue(all(m.mtime == 0 and m.uid == 0 for m in tar.getmembers()))

    def test_unconfigured_target_stays_pending(self):
        self.assertEqual(delivery.deliver(self.cfg, self.run_id), "pending")
        st = self.rf.delivery()
        self.assertEqual(st["status"], "pending")
        self.assertIn("not configured", st["note"])
        jsonschema.validate(st, schema("delivery"))

    def test_retries_then_failed_and_never_reruns(self):
        self.configure()
        calls = []
        with mock.patch.object(delivery, "scp", side_effect=lambda c, p: (calls.append(p), (False, "timeout"))[1]), \
                mock.patch.object(pipeline, "finalize") as fin:
            self.assertEqual(delivery.deliver(self.cfg, self.run_id, sleep=lambda s: None), "failed")
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(p.endswith(self.pkg) for p in calls))
        fin.assert_not_called()
        self.assertEqual(self.rf.delivery()["attempts"], 3)

    def test_sent_then_acknowledged_and_not_sent_twice(self):
        self.configure()
        with mock.patch.object(delivery, "scp", return_value=(True, "")) as s:
            self.assertEqual(delivery.deliver(self.cfg, self.run_id), "sent")
            self.assertEqual(delivery.deliver(self.cfg, self.run_id), "sent")
        self.assertEqual(s.call_count, 1)
        delivery.acknowledge(self.cfg, self.run_id, "imported")
        self.assertEqual(self.rf.delivery()["status"], "acknowledged")
        with open(self.rf.p("delivery.jsonl")) as f:
            self.assertEqual([json.loads(l)["status"] for l in f], ["pending", "sent", "acknowledged"])

    def test_rejected_package_travels_the_same_way(self):
        self.configure()
        res = submission.submit(self.cfg, self.write(self.manifest(code_sha256="0" * 64, submission_id="S-2026-11-23-0099"),
                                                     name="S-2026-11-23-0099__MOTION_010__reject_beyond_limit"))
        key = os.path.basename(res["reject_dir"])
        self.assertIn(key, delivery.pending(self.cfg))
        with mock.patch.object(delivery, "scp", return_value=(True, "")) as s:
            self.assertEqual(delivery.deliver(self.cfg, key), "sent")
        self.assertTrue(s.call_args[0][1].endswith("S-2026-11-23-0099__REJECTED.result.tar"))
        self.assertNotIn(key, delivery.pending(self.cfg))

    def test_scp_command_uses_sftp_mode_key_only(self):
        self.configure()
        cmd = delivery.scp_command(self.cfg, "/x/p.tar")
        self.assertEqual(cmd[:3], ["scp", "-q", "-s"])
        self.assertIn("BatchMode=yes", cmd)
        self.assertIn("IdentitiesOnly=yes", cmd)
        self.assertEqual(cmd[-1], "stlc_inbox@192.0.2.10:/inbox/")
        self.cfg["delivery"]["sftp_mode"] = False
        self.assertNotIn("-s", delivery.scp_command(self.cfg, "/x/p.tar"))

    def test_no_worker_without_target(self):
        with mock.patch.object(delivery.subprocess, "Popen") as p:
            delivery.spawn_worker(self.cfg, self.run_id)
        p.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class OnlySsh(unittest.TestCase):
    """K5 (decision 13, design 6.1): submissions and results travel only over SSH; no HTTP
    client or server in the harness, delivery is scp only."""
    HTTP = ("urllib", "import requests", "from requests", "http.server", "http.client", "flask", "curl ", "wget ",
            "aiohttp", "httpx")

    def test_no_http_in_the_harness(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        found = []
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in (".git", "studies", "tests", "__pycache__")]
            for fn in fns:
                if fn.endswith((".py", ".sh")) or fn in ("stlc_submit", "Dockerfile"):
                    with open(os.path.join(dp, fn), encoding="utf-8", errors="replace") as f:
                        text = f.read()
                    found += ["%s: %s" % (os.path.relpath(os.path.join(dp, fn), root), w) for w in self.HTTP if w in text]
        self.assertEqual(found, [])

    def test_delivery_command_is_scp(self):
        from stlc_trace import config
        cfg = config.load("/nonexistent.json")
        cfg["delivery"] = dict(cfg["delivery"], host="asrlab.invalid", user="ifarlab", remote_dir="/inbox")
        cmd = delivery.scp_command(cfg, "/tmp/x.result.tar")
        self.assertEqual(cmd[0], "scp")
        self.assertIn("-s", cmd)
        self.assertTrue(cmd[-1].endswith(":/inbox/"))
