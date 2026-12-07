"""pytest plugin loaded into the harness container by run_test.sh (-p stlc_timing).

Writes $STLC_TIMING_OUT (default /harness_out/timing.json): wall-clock start and
end of every test (setup + call + teardown) and its outcome. --stlc-only FUNCTION
deselects every other test: one container runs exactly one test case. IFARLAB cuts the
robot recording into test-case windows with these times. The file is only used
for windows; the pass/fail of the test itself comes from junit.xml, and every
robot measurement comes from the recording made outside the container.
"""
import json
import os
import time

_OUT = os.environ.get("STLC_TIMING_OUT", "/harness_out/timing.json")
_tests = {}
_session = {}


def pytest_addoption(parser):
    parser.addoption("--stlc-only", action="store", default=None,
                     help="run only this test function (one run = one test case); the others are deselected")


def pytest_collection_modifyitems(session, config, items):
    only = config.getoption("--stlc-only")
    if not only:
        return
    keep, drop = [], []
    for it in items:
        (keep if it.nodeid.split("::")[-1].split("[")[0] == only else drop).append(it)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
    _session["only"] = only
    _session["selected"] = [it.nodeid for it in keep]


def _write():
    tmp = _OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"session": _session, "tests": list(_tests.values())}, f, indent=1)
    os.replace(tmp, _OUT)


def pytest_sessionstart(session):
    _session["start_wall"] = time.time()


def pytest_runtest_logstart(nodeid, location):
    _tests[nodeid] = {"nodeid": nodeid, "function": nodeid.split("::")[-1].split("[")[0],
                      "start_wall": time.time(), "end_wall": None, "outcome": None}
    _write()


def pytest_runtest_logreport(report):
    t = _tests.get(report.nodeid)
    if t is None:
        return
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        t["outcome"] = report.outcome
    elif report.when == "teardown" and report.outcome == "failed" and t["outcome"] == "passed":
        t["outcome"] = "error"


def pytest_runtest_logfinish(nodeid, location):
    t = _tests.get(nodeid)
    if t is not None:
        t["end_wall"] = time.time()
        _write()


def pytest_sessionfinish(session, exitstatus):
    _session["end_wall"] = time.time()
    _session["exitstatus"] = int(exitstatus)
    _write()
