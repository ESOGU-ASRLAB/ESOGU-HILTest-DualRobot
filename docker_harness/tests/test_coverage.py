"""EXE-06: per test case coverage of the SUT's Python packages (twin coverage mode).
Mock: a fake SUT package and a real child Python process started with the twin's
sitecustomize hook; the coverage context is switched by signal like run_case.sh does."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from stlc_trace import coverage_report  # noqa: E402

MOD = '''def before():
    return 1


def during():
    x = 2
    return x


def after():
    return 3
'''
CHILD = '''import os, sys, time
sys.path.insert(0, sys.argv[1])
import mod
mod.before()
d = sys.argv[2]
open(os.path.join(d, "ready"), "w").close()
while not os.path.exists(os.path.join(d, "go")):
    time.sleep(0.05)
mod.during()
open(os.path.join(d, "done"), "w").close()
while not os.path.exists(os.path.join(d, "go2")):
    time.sleep(0.05)
mod.after()
time.sleep(60)
'''


def wait_for(path, timeout=20):
    t = time.time()
    while not os.path.exists(path):
        if time.time() - t > timeout:
            raise AssertionError("timeout waiting for %s" % path)
        time.sleep(0.05)


class Coverage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_cov_")
        self.install = os.path.join(self.tmp, "install")
        pkg = os.path.join(self.install, "pkg_a", "lib", "pkg_a")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "mod.py"), "w") as f:
            f.write(MOD)
        os.makedirs(os.path.join(self.install, "pkg_b", "share", "pkg_b", "launch"))
        with open(os.path.join(self.install, "pkg_b", "share", "pkg_b", "launch", "x.launch.py"), "w") as f:
            f.write("A = 1\nB = 2\n")
        self.pkg_dir = pkg
        self.cov = os.path.join(self.tmp, "cov")
        os.makedirs(os.path.join(self.cov, "pids"))
        with open(os.path.join(self.cov, "coveragerc"), "w") as f:
            f.write("[run]\nparallel = True\ndata_file = %s/.coverage\nsource =\n    %s/pkg_a\n    %s/pkg_b\n"
                    % (self.cov, self.install, self.install))
        with open(os.path.join(self.cov, "context"), "w") as f:
            f.write("twin_start")
        child = os.path.join(self.tmp, "child.py")
        with open(child, "w") as f:
            f.write(CHILD)
        env = dict(os.environ, COVERAGE_PROCESS_START=os.path.join(self.cov, "coveragerc"), STLC_COV_DIR=self.cov,
                   PYTHONPATH=os.path.join(HARNESS, "stlc_trace", "twin_cov"))
        self.p = subprocess.Popen([sys.executable, child, pkg, self.tmp], env=env)

    def tearDown(self):
        self.p.kill()
        self.p.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_only_the_runs_context_is_reported(self):
        wait_for(os.path.join(self.tmp, "ready"))
        self.assertEqual(coverage_report.mark(self.cov, "R-20261124-0001"), 1)     # the registered child
        time.sleep(0.5)
        open(os.path.join(self.tmp, "go"), "w").close()
        wait_for(os.path.join(self.tmp, "done"))
        coverage_report.mark(self.cov, "idle-after-R-20261124-0001")
        time.sleep(0.5)
        open(os.path.join(self.tmp, "go2"), "w").close()
        time.sleep(0.5)
        coverage_report.mark(self.cov, "idle")
        time.sleep(0.5)
        xml, covered, valid = coverage_report.build(self.cov, "R-20261124-0001", self.install, ["pkg_a", "pkg_b"])
        root = ET.fromstring(xml)
        hits = {}
        for c in root.iter("class"):
            for ln in c.iter("line"):
                hits[(c.get("name"), int(ln.get("number")))] = int(ln.get("hits"))
        # during(): lines 6-7 run inside the run's context; before()/after() bodies do not
        self.assertEqual((hits[("mod.py", 6)], hits[("mod.py", 7)]), (1, 1))
        self.assertEqual((hits[("mod.py", 2)], hits[("mod.py", 11)]), (0, 0))
        self.assertEqual(hits[("x.launch.py", 1)], 0)                 # never-imported file is listed, 0 hits
        self.assertEqual([p.get("name") for p in root.iter("package")], ["pkg_a", "pkg_b"])
        self.assertEqual(int(root.get("lines-covered")), covered)
        self.assertEqual(covered, 2)
        launch, _c, _v = coverage_report.build(self.cov, "twin_start", self.install, ["pkg_a", "pkg_b"])
        self.assertGreater(int(ET.fromstring(launch).get("lines-covered")), 0)   # import-time code
        self.assertEqual(xml, coverage_report.build(self.cov, "R-20261124-0001", self.install, ["pkg_a", "pkg_b"])[0])

    def test_unregistered_pids_are_never_signalled(self):
        open(os.path.join(self.cov, "pids", "999999"), "w").close()
        wait_for(os.path.join(self.tmp, "ready"))
        coverage_report.mark(self.cov, "x")
        self.assertFalse(os.path.exists(os.path.join(self.cov, "pids", "999999")))


if __name__ == "__main__":
    unittest.main()
