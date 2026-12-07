"""Task 3 (EXE-01, INT-02, INT-04, INT-05, TRC-02, TRC-03, FIX-03): admission, SUT
registry, submission archive, split into test case runs, queue, REJECTED package and
the restricted submit command. Covers AT-05. No ROS, no twin, no Docker: run_test.sh is
only exercised on paths that stop before a twin is chosen."""
import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

import jsonschema

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import admission, archive, config, jobs, submission, sut  # noqa: E402

REQS = os.path.join(HARNESS, "contracts", "vectors", "test_case", "08_correct_reject", "requirements.json")
CONTRACT = os.path.join(HARNESS, "robot_capabilities.json")
SUBMIT = os.path.join(HARNESS, "inbox", "stlc_submit")
SID = "S-2026-11-23-0042"

TEST_010 = '''

def test_motion_010_reject_beyond_limit(controller):
    assert controller.move_to_joint_angles([1.0, 0.0, -1.5708, -3.2, -1.5708, 0.0, 0.0], synchronous=True) is False
'''
TEST_011 = '''

def test_motion_011_reject_wrist(controller):
    assert controller.move_to_joint_angles([1.0, 0.0, -1.5708, 0.0, -1.5708, 7.0, 0.0], synchronous=True) is False
'''
TEST_012 = '''

def test_motion_012_reject_shoulder(controller):
    assert controller.move_to_joint_angles([1.0, 7.0, -1.5708, 0.0, -1.5708, 0.0, 0.0], synchronous=True) is False
'''
HEADER = '''import pytest
import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController


@pytest.fixture(scope="module")
def controller():
    rclpy.init()
    try:
        yield CollisionAwareRobotController()
    finally:
        rclpy.shutdown()
'''
CODE = HEADER + TEST_010


def t(func, tc, **kw):
    d = {"function": func, "test_case_id": tc, "test_case_version": "1.0", "requirements": ["QCR-003"],
         "expected_outcome": "reject", "expected_reason": "joint_limit"}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_adm_")
        self.inbox = os.path.join(self.tmp, "inbox")
        os.makedirs(self.inbox)
        shutil.copy(REQS, os.path.join(self.inbox, "requirements.json"))
        self.cfg = config.load(os.path.join(self.tmp, "none.json"))
        for k, sub in (("runs_root", "runs"), ("rejected_root", "rejected"), ("index_path", "index.sqlite"),
                       ("outbox", "outbox"), ("requirements_archive", "requirements"), ("sut_root", "sut"),
                       ("submissions_root", "submissions"), ("queue_path", "queue.sqlite"),
                       ("scenario_catalog_path", "scenario_catalog.json")):
            self.cfg[k] = os.path.join(self.tmp, sub)
        self.cfg["inbox"] = self.inbox
        self.cfg["requirements_path"] = os.path.join(self.inbox, "requirements.json")
        self.cfg["twin_health_root"] = os.path.join(self.tmp, "twin_health")   # never the real one
        _isolation.per_test(self, self.tmp, self.cfg["runs_root"])
        self.sut_ref = self.make_sut("1.0.0")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_sut(self, version, content="v1", register=True):
        """A tiny fake workspace with two SUT packages, released and registered."""
        src = os.path.join(self.tmp, "src_" + version)
        for pkg in ("pkg_a", "pkg_b"):
            os.makedirs(os.path.join(src, pkg, "launch"), exist_ok=True)
            with open(os.path.join(src, pkg, "package.xml"), "w") as f:
                f.write("<package><name>%s</name></package>" % pkg)
            with open(os.path.join(src, pkg, "launch", "x.launch.py"), "w") as f:
                f.write("# %s %s\n" % (pkg, content))
        os.makedirs(os.path.join(src, "dep_c"), exist_ok=True)
        with open(os.path.join(src, "dep_c", "package.xml"), "w") as f:
            f.write("<package/>")
        self.cfg["src_root"] = src
        self.cfg["sut"] = dict(self.cfg["sut"], packages={"pkg_a": "pkg_a", "pkg_b": "pkg_b"},
                               pinned_dependencies={"dep_c": "dep_c"})
        out = os.path.join(self.tmp, "release_" + version)
        doc, path = sut.make_release(self.cfg, version, out, released_at="2026-11-23T10:00:00+03:00")
        if register:
            sut.register(self.cfg, os.path.join(out, "sut_release.json"), path)
        return {"sut_id": doc["sut_id"], "version": version, "source_sha256": doc["source_sha256"]}

    def manifest(self, code=CODE, tests=None, **over):
        m = {
            "schema_version": "1.0", "submission_id": SID,
            "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
            "requirements_set_version": "QCR-2026-11-19",
            "contract_sha256": archive.sha256_file(CONTRACT),
            "sut": dict(self.sut_ref),
            "generation": {"provider": "p", "model": "m", "model_version": None, "temperature": 0.2,
                           "prompt_sha256": None, "generated_at": "2026-11-23T10:00:00+03:00"},
            "code_quality": {"validator": "pass", "lint": "pass", "verdict": "pass"},
            "tests": tests or [t("test_motion_010_reject_beyond_limit", "MOTION_010")],
        }
        m.update(over)
        return m

    def write(self, man, code=CODE, name=SID + "__MOTION_010__reject_beyond_limit"):
        py = os.path.join(self.inbox, name + ".py")
        with open(py, "w") as f:
            f.write(code)
        with open(os.path.join(self.inbox, name + ".manifest.json"), "w") as f:
            json.dump(man, f)
        return py

    def admit(self, man, code=CODE, **kw):
        return admission.admit(self.write(man, code, **kw), self.cfg)

    def reasons(self, man, code=CODE, **kw):
        return self.admit(man, code, **kw).reasons

    def assertReason(self, reasons, text):
        self.assertTrue(any(text in r for r in reasons), reasons)


class AdmissionChecks(Base):
    def test_valid_submission(self):
        a = self.admit(self.manifest())
        self.assertEqual(a.reasons, [])
        self.assertTrue(all(c["passed"] for c in a.checks()))
        self.assertEqual({c["check"] for c in a.checks()}, set(admission.CHECKS))

    def test_wrong_hash(self):
        self.assertReason(self.reasons(self.manifest(code_sha256="0" * 64)), "code_sha256 mismatch")

    def test_wrong_file_name(self):
        self.assertReason(self.reasons(self.manifest(), name=SID + "__MOTION_099__reject_beyond_limit"),
                          "file name test_case_id MOTION_099")
        self.assertReason(self.reasons(self.manifest(), name=SID + "__MOTION_010__other_name"),
                          "file name short name other_name")
        self.assertReason(self.reasons(self.manifest(), name="exec-0123456789abcdef0123456789abcdef"),
                          "is not <submission_id>")

    def test_unknown_qcr(self):
        self.assertReason(self.reasons(self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010",
                                                              requirements=["QCR-999"])])),
                          "unknown requirement QCR-999")

    def test_test_case_without_qcr(self):
        r = self.reasons(self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010", requirements=[])]))
        self.assertReason(r, "manifest schema")

    def test_old_requirement_ids_rejected(self):
        self.assertReason(self.reasons(self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010",
                                                              requirements=["FR-003"])])), "manifest schema")

    def test_missing_test_function(self):
        m = self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                 t("test_motion_011_reject_wrist", "MOTION_011")])
        self.assertReason(self.reasons(m, name=SID + "__MOTION_010+1__reject_beyond_limit"),
                          "manifest test test_motion_011_reject_wrist not in code")

    def test_extra_test_function(self):
        code = CODE + TEST_011
        self.assertReason(self.reasons(self.manifest(code=code), code=code),
                          "code test test_motion_011_reject_wrist not in manifest")

    def test_duplicate_test_case_id(self):
        code = CODE + "\n\ndef test_motion_010_again(controller):\n    assert True\n"
        m = self.manifest(code=code, tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                            t("test_motion_010_again", "MOTION_010")])
        self.assertReason(self.reasons(m, code=code, name=SID + "__MOTION_010+1__reject_beyond_limit"),
                          "duplicate test_case_id in manifest: MOTION_010")

    def test_duplicate_function_in_code(self):
        code = CODE + TEST_010
        self.assertReason(self.reasons(self.manifest(code=code), code=code), "duplicate test function in code")

    def test_wrong_contract_hash(self):
        self.assertReason(self.reasons(self.manifest(contract_sha256="1" * 64)), "contract_sha256")

    def test_wrong_requirements_set_version(self):
        self.assertReason(self.reasons(self.manifest(requirements_set_version="QCR-2026-01-01")),
                          "requirements_set_version")

    def test_oracle_differs_from_qcr(self):
        self.assertReason(self.reasons(self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010",
                                                              expected_reason="planning_timeout")])),
                          "oracle differs from requirements.json")

    def test_unregistered_sut_version(self):
        self.assertReason(self.reasons(self.manifest(sut=dict(self.sut_ref, version="9.9.9"))),
                          "SUT IFARLAB-QC 9.9.9 is not registered")

    def test_sut_sha256_mismatch(self):
        self.assertReason(self.reasons(self.manifest(sut=dict(self.sut_ref, source_sha256="2" * 64))),
                          "source_sha256")

    def test_scenario_not_in_catalog(self):
        m = self.manifest(tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010", scenario_id="SC-017")])
        self.assertReason(self.reasons(m), "scenario SC-017 not in the scenario catalog")
        with open(self.cfg["scenario_catalog_path"], "w") as f:
            json.dump({"schema_version": "1.0", "catalog_version": "x", "scenarios": [
                {"scenario_id": "SC-017", "part_model": "p", "condition": "defective",
                 "ground_truth": {"inspection_decision": "reject"}}]}, f)
        self.assertEqual(self.reasons(m), [])

    def test_validator_runs_at_ifarlab(self):
        code = CODE.replace("import pytest", "import pytest\nimport socket")
        r = self.reasons(self.manifest(code=code), code=code)
        self.assertTrue(any("validate_generated.py failed" in x and "socket" in x for x in r), r)

    def test_unsafe_constructs(self):
        code = CODE + "\n\ndef helper():\n    return __import__('subprocess')\n"
        self.assertReason(self.reasons(self.manifest(code=code), code=code), "__import__")

    def test_legacy_field_names_are_translated(self):
        m = self.manifest()
        m["contract"] = m.pop("contract_sha256")
        self.assertEqual(self.reasons(m), [])

    def test_unknown_metric_in_requirements(self):
        with open(self.cfg["requirements_path"]) as f:
            d = json.load(f)
        d["requirements"][0]["acceptance"][0]["metric"] = "speed_kmh"
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(d, f)
        self.assertReason(self.reasons(self.manifest()), "unknown metric 'speed_kmh'")

    def _set_priority(self, rid, value):
        with open(self.cfg["requirements_path"]) as f:
            d = json.load(f)
        for r in d["requirements"]:
            if r["id"] == rid:
                if value is None:
                    r.pop("priority", None)
                else:
                    r["priority"] = value
        with open(self.cfg["requirements_path"], "w") as f:
            json.dump(d, f)

    def test_linked_qcr_without_priority_is_rejected(self):
        # K1 (design section 3): priority is required and has no default
        self._set_priority("QCR-003", None)
        r = self.reasons(self.manifest())
        self.assertReason(r, "MOTION_010: linked QCR-003 has no priority")
        self.assertReason(r, "requirements.json schema")

    def test_old_z_priority_value_is_rejected(self):
        self._set_priority("QCR-003", "Z")
        self.assertReason(self.reasons(self.manifest()), "MOTION_010: linked QCR-003 has priority 'Z'")

    def test_unapproved_test_case_prefix_is_rejected(self):
        # IFARLAB decision 2026-11-25: approved prefixes REF, MOTION
        self.cfg["allowed_test_case_prefixes"] = ["REF"]
        self.assertReason(self.reasons(self.manifest()), "prefix MOTION is not an approved prefix (REF")
        self.cfg["allowed_test_case_prefixes"] = ["REF", "MOTION"]
        self.assertEqual(self.reasons(self.manifest()), [])

    def test_desired_priority_is_accepted(self):
        self._set_priority("QCR-003", "desired")
        self.assertEqual(self.reasons(self.manifest()), [])


class SutRegistry(Base):
    def test_release_is_deterministic(self):
        a = self.make_sut("2.0.0", register=False)
        b = self.make_sut("2.0.0", register=False)
        self.assertEqual(a["source_sha256"], b["source_sha256"])
        c = self.make_sut("2.0.0", content="changed", register=False)
        self.assertNotEqual(a["source_sha256"], c["source_sha256"])

    def test_release_lists_sut_and_pinned_packages(self):
        doc = sut.get(self.cfg, "IFARLAB-QC", "1.0.0")
        self.assertEqual([(p["name"], p["role"]) for p in doc["packages"]],
                         [("pkg_a", "sut"), ("pkg_b", "sut"), ("dep_c", "pinned_dependency")])
        self.assertEqual(admission.schema_errors(self.cfg, "sut_release", doc), [])

    def test_same_version_other_sha256_is_refused(self):
        self.make_sut("1.0.0", content="changed", register=False)
        out = os.path.join(self.tmp, "release_1.0.0")
        with self.assertRaises(sut.SutError) as e:
            sut.register(self.cfg, os.path.join(out, "sut_release.json"),
                         os.path.join(out, "IFARLAB-QC-1.0.0.src.tar.gz"))
        self.assertIn("INT-02", str(e.exception))

    def test_register_same_bytes_again_is_a_no_op(self):
        out = os.path.join(self.tmp, "release_1.0.0")
        doc, created = sut.register(self.cfg, os.path.join(out, "sut_release.json"),
                                    os.path.join(out, "IFARLAB-QC-1.0.0.src.tar.gz"))
        self.assertFalse(created)

    def test_already_registered_version_is_indexed_for_this_config(self):
        from stlc_trace import index
        out = os.path.join(self.tmp, "release_1.0.0")
        os.remove(self.cfg["index_path"]) if os.path.exists(self.cfg["index_path"]) else None
        sut.register(self.cfg, os.path.join(out, "sut_release.json"), os.path.join(out, "IFARLAB-QC-1.0.0.src.tar.gz"))
        db = index.connect(self.cfg)
        self.assertEqual([r[0] for r in db.execute("SELECT version FROM sut_releases")], ["1.0.0"])
        db.close()

    def test_archive_sha_must_match(self):
        out = os.path.join(self.tmp, "release_3.0.0")
        self.make_sut("3.0.0", register=False)
        with open(os.path.join(out, "IFARLAB-QC-3.0.0.src.tar.gz"), "ab") as f:
            f.write(b"x")
        with self.assertRaises(sut.SutError):
            sut.register(self.cfg, os.path.join(out, "sut_release.json"), os.path.join(out, "IFARLAB-QC-3.0.0.src.tar.gz"))

    def test_store_is_write_once(self):
        d = sut.version_dir(self.cfg, "IFARLAB-QC", "1.0.0")
        self.assertEqual(os.stat(os.path.join(d, "sut_release.json")).st_mode & 0o222, 0)

    def test_fixes_and_previous_version(self):
        self.make_sut("1.1.0", content="v2", register=False)
        out = os.path.join(self.tmp, "release_1.1.0")
        doc, path = sut.make_release(self.cfg, "1.1.0", out, previous_version="1.0.0", fixes=["D-2026-0007"])
        sut.register(self.cfg, os.path.join(out, "sut_release.json"), path)
        self.assertEqual(sut.get(self.cfg, "IFARLAB-QC", "1.1.0")["fixes"], ["D-2026-0007"])
        doc, path = sut.make_release(self.cfg, "1.2.0", out + "b", previous_version="0.9.0")
        with self.assertRaises(sut.SutError):
            sut.register(self.cfg, os.path.join(out + "b", "sut_release.json"), path)


class Intake(Base):
    def test_accepted_submission_is_split_into_test_case_runs(self):
        code = CODE + TEST_011 + TEST_012
        m = self.manifest(code=code, tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                            t("test_motion_011_reject_wrist", "MOTION_011"),
                                            t("test_motion_012_reject_shoulder", "MOTION_012")])
        res = submission.submit(self.cfg, self.write(m, code, name=SID + "__MOTION_010+2__reject_beyond_limit"))
        self.assertEqual(res["mode"], "accepted")
        self.assertEqual(len(res["run_ids"]), 3)
        self.assertEqual(len(set(res["run_ids"])), 3)
        q = jobs.list_jobs(self.cfg)
        self.assertEqual([(j["run_id"], j["test_case_id"], j["state"]) for j in q],
                         list(zip(res["run_ids"], ["MOTION_010", "MOTION_011", "MOTION_012"], ["pending"] * 3)))
        for rid, func in zip(res["run_ids"], ["test_motion_010_reject_beyond_limit", "test_motion_011_reject_wrist",
                                              "test_motion_012_reject_shoulder"]):
            rf = archive.RunFolder(self.cfg["runs_root"], rid)
            for n in ("code.py", "manifest.json", "requirements.json", "admission.json", "job.json"):
                self.assertTrue(rf.exists(n), n)
            self.assertEqual(rf.read_json("job.json")["function"], func)
            self.assertEqual(rf.read_json("manifest.json")["original_filename"],
                             SID + "__MOTION_010+2__reject_beyond_limit.py")
            with self.assertRaises(archive.AlreadyExists):
                rf.write_text("code.py", "overwrite")
            self.assertEqual(os.stat(rf.p("code.py")).st_mode & 0o222, 0)
        sdir = submission.submission_dir(self.cfg, SID)
        for n in ("code.py", "manifest.json", "requirements.json", "admission.json", "runs.jsonl"):
            self.assertTrue(os.path.exists(os.path.join(sdir, n)), n)

    def test_same_submission_again_creates_no_run(self):
        py = self.write(self.manifest())
        first = submission.submit(self.cfg, py)
        rf = archive.RunFolder(self.cfg["runs_root"], first["run_ids"][0])
        rf.write_json("env.json", {"exit_code": 0})
        rf.write_json("verdict.json", {"run_id": rf.run_id})
        again = submission.submit(self.cfg, py)
        self.assertEqual((again["mode"], again["run_ids"], again["new_run_ids"]), ("duplicate", first["run_ids"], []))
        self.assertEqual(len([n for n in os.listdir(self.cfg["runs_root"]) if n.startswith("R-")]), 1)
        log = submission.submission_runs(self.cfg, SID)
        self.assertEqual(log[-1]["event"], "resent")

    def test_resend_while_queued_creates_no_run(self):
        py = self.write(self.manifest())
        first = submission.submit(self.cfg, py)
        again = submission.submit(self.cfg, py)
        self.assertEqual(again["new_run_ids"], [])
        self.assertEqual(len(jobs.list_jobs(self.cfg)), 1)
        self.assertEqual(first["run_ids"], again["run_ids"])

    def test_resend_after_never_started_queues_that_test_case_again(self):
        py = self.write(self.manifest())
        first = submission.submit(self.cfg, py)
        rf = archive.RunFolder(self.cfg["runs_root"], first["run_ids"][0])
        rf.write_json("env.json", {"exit_code": 3})
        rf.write_json("verdict.json", {"run_id": rf.run_id})
        again = submission.submit(self.cfg, py)
        self.assertEqual(len(again["new_run_ids"]), 1)
        self.assertNotIn(again["new_run_ids"][0], first["run_ids"])

    def test_same_submission_id_other_code_is_rejected(self):
        submission.submit(self.cfg, self.write(self.manifest()))
        code2 = CODE.replace("-3.2", "-3.3")
        res = submission.submit(self.cfg, self.write(self.manifest(code=code2), code=code2))
        self.assertEqual(res["mode"], "rejected")
        self.assertReason(res["reasons"], "already used for different code")

    def test_legacy_file_without_manifest(self):
        py = os.path.join(self.inbox, "exec-0123456789abcdef0123456789abcdef.py")
        with open(py, "w") as f:
            f.write(CODE)
        res = submission.submit(self.cfg, py)
        self.assertEqual(res["mode"], "legacy")
        rf = archive.RunFolder(self.cfg["runs_root"], res["run_ids"][0])
        self.assertFalse(rf.read_json("admission.json")["manifest"])
        self.assertIsNone(rf.read_json("job.json")["function"])
        self.assertEqual(len(jobs.list_jobs(self.cfg)), 1)

    def test_run_ids_are_sequential_and_unique(self):
        ids = [archive.allocate_run_id(self.cfg["runs_root"], "20261119") for _ in range(5)]
        self.assertEqual(ids, ["R-20261119-%04d" % i for i in range(1, 6)])

    def test_seal_and_verify(self):
        rid = archive.allocate_run_id(self.cfg["runs_root"])
        rf = archive.RunFolder(self.cfg["runs_root"], rid)
        rf.write_text("a.txt", "x")
        rf.seal()
        self.assertEqual(rf.verify(), [])
        os.chmod(rf.p("a.txt"), 0o644)
        with open(rf.p("a.txt"), "w") as f:
            f.write("tampered")
        self.assertEqual(rf.verify(), ["changed a.txt"])


class Rejected(Base):
    def cfgfile(self):
        p = os.path.join(self.tmp, "cfg.json")
        with open(p, "w") as f:
            json.dump(self.cfg, f)
        return p

    def test_rejected_is_archived_packaged_and_never_run(self):
        res = submission.submit(self.cfg, self.write(self.manifest(code_sha256="0" * 64)))
        self.assertEqual(res["mode"], "rejected")
        self.assertFalse(os.path.isdir(self.cfg["runs_root"]) and
                         [n for n in os.listdir(self.cfg["runs_root"]) if n.startswith("R-")])
        self.assertEqual(jobs.list_jobs(self.cfg, ("pending", "running", "done")), [])
        d = res["reject_dir"]
        doc = json.load(open(os.path.join(d, "admission.json")))
        self.assertEqual(doc["admission"], "REJECTED")
        pkg = os.path.join(d, SID + "__REJECTED.result.tar")
        with tarfile.open(pkg) as tar:
            self.assertEqual(tar.getnames(), ["result.json"])
            result = json.load(tar.extractfile("result.json"))
        with open(os.path.join(HARNESS, "contracts", "schemas", "result.schema.json")) as f:
            jsonschema.validate(result, json.load(f))
        self.assertEqual(result["kind"], "rejected")
        self.assertIn({"check": "code_sha256", "passed": False,
                       "detail": result["rejection"]["checks"][1]["detail"]}, result["rejection"]["checks"])
        self.assertTrue(os.path.exists(os.path.join(self.cfg["outbox"], SID + "__REJECTED.result.tar")))
        self.assertEqual(json.load(open(os.path.join(d, "delivery.json")))["status"], "pending")

    def test_run_test_sh_exits_65_without_running(self):
        py = self.write(self.manifest(code_sha256="0" * 64))
        env = dict(os.environ, STLC_TRACE_CONFIG=self.cfgfile())
        p = subprocess.run([os.path.join(HARNESS, "twins", "run_test.sh"), py], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        self.assertEqual(p.returncode, 65, p.stdout.decode())
        self.assertIn(b"REJECTED", p.stdout)
        self.assertNotIn(b"twin=", p.stdout)


class RestrictedSubmit(unittest.TestCase):
    """INT-04 on the forced command itself. The account is not created by the tests;
    the same refusals are then checked against the real account over SSH."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_submit_")
        self.inbox = os.path.join(self.tmp, "inbox")
        os.makedirs(os.path.join(self.inbox, "incoming"))
        self.name = SID + "__MOTION_010__reject_beyond_limit.py"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tar(self, members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for m in members:
                if isinstance(m, tarfile.TarInfo):
                    tar.addfile(m)
                else:
                    name, data = m
                    ti = tarfile.TarInfo(name)
                    ti.size = len(data)
                    tar.addfile(ti, io.BytesIO(data))
        return buf.getvalue()

    def run_submit(self, command, data=b""):
        env = dict(os.environ, STLC_INBOX=self.inbox, SSH_ORIGINAL_COMMAND=command)
        return subprocess.run([sys.executable, SUBMIT], input=data, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)

    def outside(self):
        """Every file under tmp except inside inbox/incoming."""
        out = []
        for dp, _dn, fns in os.walk(self.tmp):
            if os.path.commonpath([dp, os.path.join(self.inbox, "incoming")]) != os.path.join(self.inbox, "incoming"):
                out += [os.path.join(dp, f) for f in fns]
        return out

    def test_valid_submission_lands_in_inbox(self):
        man = self.name[:-3] + ".manifest.json"
        p = self.run_submit("submit " + self.name, self.tar([(self.name, b"x"), (man, b"{}")]))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(os.listdir(os.path.join(self.inbox, "incoming"))),
                         sorted([self.name, man, self.name + ".ready"]))

    def test_refusals_write_nothing_outside_the_inbox(self):
        man = self.name[:-3] + ".manifest.json"
        link = tarfile.TarInfo(self.name)
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        cases = [
            ("scp -t /tmp", b""),
            ("sftp-server", b""),
            ("bash -c id", b""),
            ("submit ../../" + self.name, b""),
            ("submit /etc/" + self.name, b""),
            ("submit evil.py", b""),
            ("submit " + self.name, self.tar([("../" + self.name, b"x"), (man, b"{}")])),
            ("submit " + self.name, self.tar([(self.name, b"x"), ("../../outside.txt", b"x")])),
            ("submit " + self.name, self.tar([(self.name, b"x"), ("/tmp/abs.txt", b"x")])),
            ("submit " + self.name, self.tar([link, (man, b"{}")])),
            ("submit " + self.name, self.tar([(self.name, b"x")])),           # manifest missing
            ("submit " + self.name, b"not a tar"),
        ]
        for cmd, data in cases:
            with self.subTest(cmd=cmd):
                p = self.run_submit(cmd, data)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(b"refused", p.stderr)
        self.assertEqual(os.listdir(os.path.join(self.inbox, "incoming")), [])
        self.assertEqual(self.outside(), [])

    def test_never_overwrites(self):
        man = self.name[:-3] + ".manifest.json"
        data = self.tar([(self.name, b"x"), (man, b"{}")])
        self.assertEqual(self.run_submit("submit " + self.name, data).returncode, 0)
        p = self.run_submit("submit " + self.name, self.tar([(self.name, b"changed"), (man, b"{}")]))
        self.assertNotEqual(p.returncode, 0)
        with open(os.path.join(self.inbox, "incoming", self.name), "rb") as f:
            self.assertEqual(f.read(), b"x")

    def test_symlinked_inbox_file_is_not_followed(self):
        target = os.path.join(self.tmp, "target.txt")
        os.symlink(target, os.path.join(self.inbox, "incoming", self.name[:-3] + ".manifest.json"))
        man = self.name[:-3] + ".manifest.json"
        p = self.run_submit("submit " + self.name, self.tar([(self.name, b"x"), (man, b"{}")]))
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
