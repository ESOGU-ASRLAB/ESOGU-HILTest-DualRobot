"""Task 1 (INT-03, TRC-02): the final JSON Schemas accept the examples and vector files
and reject broken ones (missing field, wrong type, unknown operator, malformed ids)."""
import copy
import glob
import json
import os
import subprocess
import sys
import unittest

import jsonschema

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACTS = os.path.join(HERE, "..", "contracts")
sys.path.insert(0, os.path.join(HERE, "..", "stlc_trace"))
import verdict_engine as ve  # noqa: E402

SCHEMAS = sorted(os.path.basename(p).split(".")[0]
                 for p in glob.glob(os.path.join(CONTRACTS, "schemas", "*.schema.json")))
REQUIRED_SCHEMAS = {"requirements", "manifest", "sut_release", "scenario_catalog", "twin_config", "env",
                    "metrics", "verdict", "result", "delivery", "twin_fidelity", "deployment",
                    "defect", "patch", "rc_report", "promotion", "run_meta", "requirement_report"}


def load(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return json.load(f)


def validator(name):
    s = load(CONTRACTS, "schemas", name + ".schema.json")
    jsonschema.Draft7Validator.check_schema(s)
    return jsonschema.Draft7Validator(s)


def example(name):
    return load(CONTRACTS, "examples", name + ".example.json")


class SchemaFiles(unittest.TestCase):
    def test_every_required_schema_exists(self):
        self.assertEqual(REQUIRED_SCHEMAS - set(SCHEMAS), set())

    def test_files_are_the_generator_output(self):
        sys.path.insert(0, CONTRACTS)
        import build_schemas
        for fn, text in build_schemas.render().items():
            with self.subTest(fn=fn), open(os.path.join(CONTRACTS, "schemas", fn), encoding="utf-8") as f:
                self.assertEqual(f.read(), text, "schema edited by hand; edit build_schemas.py and rerun it")

    def test_every_schema_is_draft7_and_has_schema_version(self):
        for name in SCHEMAS:
            with self.subTest(name=name):
                s = load(CONTRACTS, "schemas", name + ".schema.json")
                jsonschema.Draft7Validator.check_schema(s)
                self.assertIn("schema_version", s["properties"])

    def test_rule_sets_file_matches_engine(self):
        sets = load(CONTRACTS, "rule_sets.json")["rule_sets"]
        self.assertEqual(sets["1.0"], ve.RULE_SETS["1.0"])


class ValidFilesPass(unittest.TestCase):
    # sets released before 2026-11-24 (priority Z / I, now mandatory | desired): kept, never
    # edited (a QCR set is immutable), and invalid under today's schema on purpose
    EARLIER_SETS = ("requirements.QCR-2026-11-23.json",)
    INVALID_ON_PURPOSE = ("vectors/requirement/19_qcr_without_priority/requirements.json",)

    def test_examples_validate(self):
        for p in sorted(glob.glob(os.path.join(CONTRACTS, "examples", "*.json"))):
            name = os.path.basename(p).split(".")[0]
            with self.subTest(p=os.path.basename(p)):
                errs = [e.message for e in validator(name).iter_errors(load(p))]
                if os.path.basename(p) in self.EARLIER_SETS:
                    self.assertTrue(any("mandatory" in e for e in errs), errs)
                else:
                    self.assertEqual(errs, [])

    def test_every_schema_has_an_example(self):
        have = {os.path.basename(p).split(".")[0] for p in glob.glob(os.path.join(CONTRACTS, "examples", "*.json"))}
        self.assertEqual(set(SCHEMAS) - have, set())

    def test_vector_files_validate(self):
        pairs = [("requirements", "requirements.json"), ("manifest", "manifest.json"), ("metrics", "metrics.json"),
                 ("run_meta", "run_meta.json"), ("verdict", "expected_verdict.json"),
                 ("requirement_report", "expected_report.json")]
        n = 0
        for d in sorted(glob.glob(os.path.join(CONTRACTS, "vectors", "*", "*"))):
            files = pairs + [("verdict", os.path.join("results", os.path.basename(r)))
                             for r in glob.glob(os.path.join(d, "results", "*.json"))]
            for sch, fn in files:
                p = os.path.join(d, fn)
                if os.path.exists(p):
                    n += 1
                    with self.subTest(vector=os.path.relpath(d, CONTRACTS), file=fn):
                        errs = [e.message for e in validator(sch).iter_errors(load(p))]
                        if os.path.relpath(p, CONTRACTS) in self.INVALID_ON_PURPOSE:
                            self.assertEqual(errs, ["'priority' is a required property"])
                        else:
                            self.assertEqual(errs, [])
        self.assertGreater(n, 100)


class BrokenFilesFail(unittest.TestCase):
    def assertInvalid(self, name, doc):
        self.assertFalse(validator(name).is_valid(doc), json.dumps(doc)[:200])

    def mutate(self, name, fn):
        doc = copy.deepcopy(example(name))
        fn(doc)
        return doc

    def test_missing_field(self):
        for name, key in (("manifest", "sut"), ("manifest", "code_sha256"), ("verdict", "fail_cause"),
                          ("env", "twin_config"), ("sut_release", "source_sha256"), ("twin_config", "files"),
                          ("metrics", "measurements"), ("run_meta", "verification_level"), ("delivery", "status")):
            with self.subTest(name=name, key=key):
                self.assertInvalid(name, self.mutate(name, lambda d: d.pop(key)))
        with self.subTest("manifest test without test_case_version"):
            self.assertInvalid("manifest", self.mutate("manifest", lambda d: d["tests"][0].pop("test_case_version")))
        with self.subTest("measurement without clock"):
            self.assertInvalid("metrics", self.mutate("metrics", lambda d: d["measurements"][0].pop("clock")))

    def test_wrong_type(self):
        self.assertInvalid("manifest", self.mutate("manifest", lambda d: d["generation"].__setitem__("temperature", "hot")))
        self.assertInvalid("requirements", self.mutate(
            "requirements", lambda d: d["requirements"][0].__setitem__("acceptance", {"metric": "x"})))
        self.assertInvalid("verdict", self.mutate("verdict", lambda d: d.__setitem__("contradiction", "yes")))
        self.assertInvalid("run_meta", self.mutate("run_meta", lambda d: d.__setitem__("exit_code", "0")))

    def test_unknown_enum_values(self):
        self.assertInvalid("requirements", self.mutate(
            "requirements", lambda d: d["requirements"][0]["acceptance"][0].__setitem__("operator", "=~")))
        self.assertInvalid("requirements", self.mutate(
            "requirements", lambda d: d["requirements"][0]["acceptance"][0].__setitem__("clock", "cpu")))
        self.assertInvalid("verdict", self.mutate("verdict", lambda d: d.__setitem__("fail_cause", "robot")))
        self.assertInvalid("verdict", self.mutate("verdict", lambda d: d.__setitem__("verification_level", "lab")))
        self.assertInvalid("manifest", self.mutate(
            "manifest", lambda d: d["tests"][0].__setitem__("expected_outcome", "maybe")))
        self.assertInvalid("delivery", self.mutate("delivery", lambda d: d.__setitem__("status", "lost")))

    def test_malformed_ids(self):
        bad = [
            ("requirements", lambda d: d["requirements"][0].__setitem__("id", "FR-003")),
            ("requirements", lambda d: d["requirements"][0].__setitem__("id", "NFR-001")),
            ("manifest", lambda d: d["tests"][0].__setitem__("requirements", ["FR-003"])),
            ("manifest", lambda d: d.__setitem__("submission_id", "exec-0053d5624fdb42ed8efddb44c6d3b430")),
            ("manifest", lambda d: d.__setitem__("original_filename", "exec-0053d5624fdb42ed8efddb44c6d3b430.py")),
            ("manifest", lambda d: d["tests"][0].__setitem__("test_case_id", "TC-4")),
            ("manifest", lambda d: d["tests"][0].__setitem__("function", "test_pose3_left")),
            ("manifest", lambda d: d["tests"][0].__setitem__("scenario_id", "SC-17")),
            ("manifest", lambda d: d["sut"].__setitem__("version", "1.3")),
            ("verdict", lambda d: d.__setitem__("run_id", "R-2026-11-21-0032")),
            ("env", lambda d: d["twin_config"].__setitem__("version", "1.0.0")),
            ("sut_release", lambda d: d.__setitem__("fixes", ["BUG-7"])),
            ("defect", lambda d: d.__setitem__("defect_id", "D-26-7")),
            ("deployment", lambda d: d.__setitem__("deployment_id", "DEP-7")),
            ("rc_report", lambda d: d.__setitem__("rc_id", "RC-1.2-1")),
            ("result", lambda d: d.__setitem__("package", "exec-0053.result.tar")),
        ]
        for name, fn in bad:
            with self.subTest(name=name):
                self.assertInvalid(name, self.mutate(name, fn))

    def test_unavailable_measurement_must_be_null(self):
        def zero(d):
            m = d["measurements"][0]
            m["status"], m["value"] = "unavailable", 0
        self.assertInvalid("metrics", self.mutate("metrics", zero))

    def test_rejected_result_shape(self):
        self.assertInvalid("result",
                           self.mutate("result.rejected", lambda d: d.__setitem__("run_id", "R-20261121-0032")))
        self.assertInvalid("result", self.mutate("result.rejected", lambda d: d.pop("rejection")))
        self.assertInvalid("result", self.mutate("result.rejected",
                                                 lambda d: d.__setitem__("package", "S-2026-11-21-0009__R-20261121-0032.result.tar")))
        self.assertInvalid("result", self.mutate("result", lambda d: d.pop("twin_config_sha256")))

    def test_additional_property_rejected_where_closed(self):
        self.assertInvalid("manifest", self.mutate("manifest", lambda d: d.__setitem__("contract", "x")))
        self.assertInvalid("manifest", self.mutate("manifest", lambda d: d["tests"][0].__setitem__("oracle_params", {})))


class EngineAcceptsWhatSchemasAccept(unittest.TestCase):
    def test_acceptance_problems_on_examples(self):
        self.assertEqual(ve.acceptance_problems(example("requirements")), [])

    def test_cli_vectors(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "..", "stlc_trace", "verdict_engine.py"), "vectors",
                            os.path.join(CONTRACTS, "vectors"), "--rule-sets", os.path.join(CONTRACTS, "rule_sets.json")],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(p.returncode, 0, p.stdout.decode())


if __name__ == "__main__":
    unittest.main()
