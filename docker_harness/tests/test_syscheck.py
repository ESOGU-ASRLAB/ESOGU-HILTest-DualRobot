"""L6 (2026-11-25): `trace preflight` without arguments -- ten items in one table; a missing item
is FAIL with its reason, the exit code is non-zero. MOCK: temporary roots, no twin."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401
from stlc_trace import syscheck  # noqa: E402
from test_admission import Base  # noqa: E402


class SysCheck(Base):
    def test_ten_rows_and_reasons(self):
        with mock.patch.object(syscheck, "running_twins", lambda: []):
            rows = syscheck.run(self.cfg)
        self.assertEqual([r["no"] for r in rows], [str(i) for i in range(1, 11)])
        st = {r["item"]: r for r in rows}
        self.assertEqual(st["twin pool and health"]["status"], "FAIL")
        self.assertIn("twin pool is off", st["twin pool and health"]["detail"])
        self.assertEqual(st["delivery configuration"]["status"], "FAIL")      # no inbox / key in a test root
        for r in rows:
            self.assertTrue(r["detail"])
        text = syscheck.table(rows, color=True)
        self.assertIn("\033[1;31mFAIL", text)                                  # red
        self.assertIn("NOT READY", text)

    def test_qcr_set_ok_and_invalid(self):
        self.assertEqual(syscheck.check_qcr(self.cfg)[0], "OK")
        with open(self.cfg["requirements_path"], "w") as f:
            f.write('{"requirements_set_version": "X", "requirements": [{"id": "QCR-001"}]}')
        self.assertEqual(syscheck.check_qcr(self.cfg)[0], "FAIL")


if __name__ == "__main__":
    unittest.main()
