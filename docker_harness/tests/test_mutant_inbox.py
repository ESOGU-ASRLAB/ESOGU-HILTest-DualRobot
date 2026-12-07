"""2026-11-25: mutant requests over the restricted account. `stlc_submit` is run as the forced
command with SSH_ORIGINAL_COMMAND set against a temporary inbox (no sshd, no real account);
the dispatcher hands an accepted request to the mutant pipeline (MOCK: mutant.request patched)."""
import copy
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401
from stlc_trace import dispatcher, mutant  # noqa: E402

SUBMIT = os.path.join(HARNESS, "inbox", "stlc_submit")
SCHEMA = os.path.join(HARNESS, "contracts", "schemas", "mutant_request.schema.json")
DIFF = "--- a/pkg_a/launch/x.launch.py\n+++ b/pkg_a/launch/x.launch.py\n@@ -1 +1 @@\n-# a\n+# b\n"


def request(mid="M-2026-0007", **over):
    doc = {"schema_version": "1.0", "mutant_id": mid,
           "base_version": {"sut_id": "IFARLAB-QC", "version": "1.1.0", "source_sha256": "a" * 64},
           "mutation_type": "config_parameter", "description": "test",
           "diff": {"format": "unified", "text": DIFF, "sha256": hashlib.sha256(DIFF.encode()).hexdigest()},
           "test_case_ids": ["REF_001"], "selection": {"method": "test", "seed": 1}}
    doc.update(over)
    return doc


def load_submit_module():
    loader = importlib.machinery.SourceFileLoader("stlc_submit_mod", SUBMIT)
    spec = importlib.util.spec_from_loader("stlc_submit_mod", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class MutantSubmit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_mut_in_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.inbox = os.path.join(self.tmp, "inbox")
        self.inc = os.path.join(self.inbox, "incoming")
        os.makedirs(self.inc)

    def run_submit(self, command, data=b"", schema=SCHEMA):
        env = dict(os.environ, STLC_INBOX=self.inbox, SSH_ORIGINAL_COMMAND=command, STLC_MUTANT_SCHEMA=schema)
        return subprocess.run([sys.executable, SUBMIT], input=data, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30)

    def outside(self):
        out = []
        for dp, _dn, fns in os.walk(self.tmp):
            if os.path.commonpath([dp, self.inc]) != self.inc:
                out += [os.path.join(dp, f) for f in fns]
        return out

    def test_valid_request_is_accepted(self):
        body = json.dumps(request()).encode()
        p = self.run_submit("mutant M-2026-0007.mutant_request.json", body)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(os.listdir(self.inc)),
                         ["M-2026-0007.mutant_request.json", "M-2026-0007.mutant_request.json.ready"])
        with open(os.path.join(self.inc, "M-2026-0007.mutant_request.json"), "rb") as f:
            self.assertEqual(f.read(), body)                 # the exact bytes (request_sha256)
        # never overwritten
        p = self.run_submit("mutant M-2026-0007.mutant_request.json", body)
        self.assertNotEqual(p.returncode, 0)

    def test_refusals(self):
        good = json.dumps(request()).encode()
        extra = request(); extra["unexpected"] = 1
        wrong_type = request(test_case_ids="REF_001")
        bad_id = request(mutant_id="M-26-7")
        other_id = request(mutant_id="M-2026-0008")
        bad_sha = request(); bad_sha["diff"] = dict(bad_sha["diff"], sha256="0" * 64)
        missing = request(); del missing["selection"]
        big = request(description="x" * (70 * 1024))
        cases = [
            ("mutant ../M-2026-0007.mutant_request.json", good, "bad mutant request name"),
            ("mutant M-2026-0007.mutant_request.json/../x", good, "bad mutant request name"),
            ("mutant /tmp/M-2026-0007.mutant_request.json", good, "bad mutant request name"),
            ("mutant M-2026-7.mutant_request.json", good, "bad mutant request name"),
            ("mutant M-2026-0007.mutant_request.json.py", good, "bad mutant request name"),
            ("mutant m-2026-0007.mutant_request.json", good, "bad mutant request name"),
            ("mutant M-2026-0007.json", good, "bad mutant request name"),
            ("mutant M-2026-0007.mutant_request.json x", good, "only"),
            ("mutant M-2026-0007.mutant_request.json", b"{not json", "not UTF-8 JSON"),
            ("mutant M-2026-0007.mutant_request.json", b"\xff\xfe", "not UTF-8 JSON"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(extra).encode(), "unexpected property"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(wrong_type).encode(), "not of type"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(missing).encode(), "is required"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(bad_id).encode(), "does not match"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(other_id).encode(), "does not match the name"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(bad_sha).encode(), "diff.sha256"),
            ("mutant M-2026-0007.mutant_request.json", json.dumps(big).encode(), "larger than 65536"),
            ("mutant", good, "only"),
            ("bash -c id", good, "only"),
        ]
        for cmd, data, why in cases:
            with self.subTest(cmd=cmd, why=why):
                p = self.run_submit(cmd, data)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(b"refused", p.stderr)
                self.assertIn(why.encode(), p.stderr)
        self.assertEqual(os.listdir(self.inc), [])
        self.assertEqual(self.outside(), [])

    def test_missing_schema_refuses(self):
        mod_env = os.path.join(self.tmp, "nowhere.json")
        p = self.run_submit("mutant M-2026-0007.mutant_request.json", json.dumps(request()).encode(), schema=mod_env)
        # the repo copy next to the script is the fallback; remove it from consideration by pointing
        # STLC_MUTANT_SCHEMA at a missing file and checking the search list instead
        mod = load_submit_module()
        self.assertIn(os.path.join(mod.HERE, "mutant_request.schema.json"), mod.MUTANT_SCHEMA_PATHS)
        self.assertEqual(p.returncode, 0)    # found next to the script in the repo (../contracts/schemas)
        with mock.patch.object(mod, "MUTANT_SCHEMA_PATHS", [mod_env]), \
                mock.patch.object(mod.sys, "exit", side_effect=SystemExit) as ex:
            with self.assertRaises(SystemExit):
                mod.load_mutant_schema()
            self.assertTrue(ex.called)

    def test_submit_path_unchanged(self):
        p = self.run_submit("submit ../x.py", b"")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn(b"bad file name", p.stderr)

    def test_embedded_validator_agrees_with_jsonschema(self):
        import jsonschema
        mod = load_submit_module()
        with open(SCHEMA) as f:
            sch = json.load(f)
        base = request()
        variants = [base, request(test_case_ids=[]), request(test_case_ids=["REF_001", "REF_001"]),
                    request(test_case_ids=["ref_1"]), request(schema_version="2.0"), request(mutation_type="Bad-Type"),
                    request(selection={"method": "", "seed": 1}), request(selection={"method": "x", "seed": 1.5}),
                    request(selection={"method": "x", "seed": 1, "population": 0}),
                    request(base_version={"sut_id": "IFARLAB-QC", "version": "1.1", "source_sha256": "a" * 64}),
                    request(requested_at="2026"), request(requested_at="2026-11-26T10:00:00+03:00"),
                    request(diff={"format": "context", "text": DIFF, "sha256": "a" * 64}), {"mutant_id": 1}, [], "x"]
        for i, doc in enumerate(variants):
            with self.subTest(i=i):
                want = not list(jsonschema.Draft7Validator(sch).iter_errors(doc))
                got = not mod.schema_errors(sch, copy.deepcopy(doc))
                self.assertEqual(got, want, (doc, mod.schema_errors(sch, doc)))


class DispatcherRoutesMutantRequests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_mut_disp_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.box = os.path.join(self.tmp, "inbox")
        os.makedirs(os.path.join(self.box, "incoming"))
        self.cfg = {"submit_inbox": self.box}

    def drop(self, name, data=b"{}"):
        inc = os.path.join(self.box, "incoming")
        with open(os.path.join(inc, name), "wb") as f:
            f.write(data)
        open(os.path.join(inc, name + ".ready"), "w").close()

    def test_request_goes_to_the_mutant_pipeline(self):
        self.drop("M-2026-0007.mutant_request.json")
        seen = []
        fake = {"mutant_id": "M-2026-0007", "sut": {"version": "1.1.0-mut.0007"}, "runs": [("REF_001", "R-1", "")]}
        with mock.patch.object(mutant, "request", side_effect=lambda cfg, p: seen.append(p) or fake), \
                mock.patch("stlc_trace.submission.submit", side_effect=AssertionError("not a submission")):
            self.assertEqual(dispatcher.take_inbox(self.cfg, log=lambda m: None), 1)
        self.assertEqual([os.path.basename(p) for p in seen], ["M-2026-0007.mutant_request.json"])
        self.assertEqual(os.listdir(os.path.join(self.box, "incoming")), [])
        done = sorted(os.listdir(os.path.join(self.box, "processed")))
        self.assertTrue(any(n.endswith("__M-2026-0007.mutant_request.json") for n in done))

    def test_refused_request_is_recorded_not_retried(self):
        self.drop("M-2026-0008.mutant_request.json")
        with mock.patch.object(mutant, "request", side_effect=mutant.MutantError("base SUT not registered")):
            dispatcher.take_inbox(self.cfg, log=lambda m: None)
        done = os.listdir(os.path.join(self.box, "processed"))
        refused = [n for n in done if n.endswith(".refused.txt")]
        self.assertEqual(len(refused), 1)
        with open(os.path.join(self.box, "processed", refused[0])) as f:
            self.assertIn("base SUT not registered", f.read())
        self.assertEqual(os.listdir(os.path.join(self.box, "incoming")), [])

    def test_unknown_ready_file_is_left_alone(self):
        self.drop("notes.txt")
        with mock.patch("stlc_trace.submission.submit", side_effect=AssertionError("must not run")):
            self.assertEqual(dispatcher.take_inbox(self.cfg, log=lambda m: None), 0)
        self.assertIn("notes.txt", os.listdir(os.path.join(self.box, "incoming")))


if __name__ == "__main__":
    unittest.main()
