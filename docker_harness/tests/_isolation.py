"""Imported by every test module that makes ids or deliveries: the machine-wide id registry
(stlc_trace/ids.py) and the production-root check must never touch the real ones."""
import os
import tempfile

_DIR = tempfile.mkdtemp(prefix="stlc_ids_")
os.environ["STLC_ID_REGISTRY"] = os.path.join(_DIR, "ids.sqlite")
os.environ["STLC_ID_REGISTRY_NO_SEED"] = "1"
os.environ["STLC_PRODUCTION_RUNS_ROOT"] = os.path.join(_DIR, "no-production-root-in-tests")


def per_test(testcase, tmp, runs_root):
    """A fresh registry per test, and runs_root treated as the production root."""
    from unittest import mock
    p = mock.patch.dict(os.environ, {"STLC_ID_REGISTRY": os.path.join(tmp, "ids.sqlite"),
                                     "STLC_ID_REGISTRY_NO_SEED": "1",
                                     "STLC_PRODUCTION_RUNS_ROOT": runs_root})
    p.start()
    testcase.addCleanup(p.stop)
