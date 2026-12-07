"""K6 (task doc 2.7; VRD-01, INT-03): the contract package is complete, deterministic and
self-checking: its own engine reproduces every vector it ships."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HARNESS, "contracts"))
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
import build_package as bp  # noqa: E402


class ContractPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.paths = bp.build_bytes()

    def test_same_inputs_same_bytes(self):
        again, _ = bp.build_bytes()
        self.assertEqual(hashlib.sha256(again).hexdigest(), hashlib.sha256(self.data).hexdigest())

    def test_contents(self):
        p = set(self.paths)
        for must in ("verdict_engine.py", "rule_sets.json", "README.md", "CHANGELOG.md", "package.json", "SHA256SUMS",
                     "schemas/requirements.schema.json", "schemas/mutant_request.schema.json",
                     "schemas/mutant_result.schema.json", "examples/requirements.QCR-2026-11-24.json",
                     "vectors/test_case/13_reset_failed/expected_verdict.json",
                     "vectors/test_case/14_reset_stack_down_after_normal_test/expected_verdict.json",
                     "vectors/test_case/15_reset_timeout/expected_verdict.json"):
            self.assertIn(must, p)
        self.assertFalse([x for x in p if "__pycache__" in x or x.endswith(".pyc")])
        self.assertEqual(self.paths, sorted(self.paths))

    def test_members_are_normalized(self):
        with tarfile.open(fileobj=io.BytesIO(self.data)) as tar:
            for m in tar.getmembers():
                self.assertEqual((m.mtime, m.uid, m.gid, m.uname, m.gname, m.mode),
                                 (bp.SOURCE_DATE, 0, 0, "", "", 0o644), m.name)

    def test_sums_and_vectors_inside_the_package(self):
        d = tempfile.mkdtemp(prefix="stlc_pkg_")
        try:
            with tarfile.open(fileobj=io.BytesIO(self.data)) as tar:
                tar.extractall(d)
            r = subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=d, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
            self.assertEqual(r.returncode, 0, r.stdout)
            with open(os.path.join(d, "package.json")) as f:
                meta = json.load(f)
            r = subprocess.run([sys.executable, "-I", "verdict_engine.py", "vectors", "vectors"], cwd=d,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("vectors: %d passed, 0 failed" % meta["vectors"]["total"], r.stdout.decode())
            self.assertEqual(meta["version"], bp.PACKAGE_VERSION)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_version_is_written_once(self):
        d = tempfile.mkdtemp(prefix="stlc_pkg_")
        try:
            self.assertEqual(bp.main(["--out", d]), 0)
            self.assertEqual(bp.main(["--out", d]), 0)            # same bytes: no-op
            with open(os.path.join(d, bp.name()), "ab") as f:
                f.write(b"x")
            with self.assertRaises(SystemExit):
                bp.main(["--out", d])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
