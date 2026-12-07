"""K4 / decision 25 (MOCK: no twin, no colcon build): a mutant request is registered as its
own SUT version (kind mutant), only the requested test cases are queued, the runs carry
mutant_id and never change requirement decisions, regressions, ratios or rc-check; one
mutant_result.json per mutant; only the mutant's own install dir can be deleted."""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, index, jobs, mutant, pipeline, promotion, sut, sut_install  # noqa: E402
from stlc_trace import twin_config as tcfg  # noqa: E402
from test_admission import Base, CODE, SID, TEST_011, t  # noqa: E402
from stlc_trace import submission  # noqa: E402

DIFF = ("--- a/pkg_a/launch/x.launch.py\n+++ b/pkg_a/launch/x.launch.py\n@@ -1 +1 @@\n"
        "-# pkg_a v1\n+# pkg_a v1 MUTATED\n")


class Mutant(Base):
    def setUp(self):
        super().setUp()
        code = CODE + TEST_011
        m = self.manifest(code=code, tests=[t("test_motion_010_reject_beyond_limit", "MOTION_010"),
                                            t("test_motion_011_reject_wrist", "MOTION_011")])
        self.res = submission.submit(self.cfg, self.write(m, code, name=SID + "__MOTION_010+1__reject_beyond_limit"))
        for rid in self.res["run_ids"]:
            self.finish(rid)
        # no colcon build and no twin in a unit test: install and twin_config are stubbed
        self._install, self._build = sut_install.install, tcfg.build
        sut_install.install = lambda cfg, sid, v, jobs=None: {"install": os.path.join(self.tmp, "fake_install", v)}
        tcfg.build = lambda *a, **k: None

    def tearDown(self):
        sut_install.install, tcfg.build = self._install, self._build
        super().tearDown()

    def finish(self, rid, exit_code=0):
        jobs.claim(self.cfg, rid, 1)
        pipeline.finalize(self.cfg, rid, exit_code, None, None, None, None, "2026-11-24T10:0%s:00+03:00" % rid[-1],
                          "manifest")

    def request_file(self, mid="M-2026-0007", diff=DIFF, tcs=("MOTION_010",), **over):
        doc = {"schema_version": "1.0", "mutant_id": mid, "base_version": dict(self.sut_ref),
               "mutation_type": "config_parameter", "description": "MOCK mutant (unit test)",
               "diff": {"format": "unified", "text": diff, "sha256": hashlib.sha256(diff.encode()).hexdigest()},
               "test_case_ids": list(tcs), "selection": {"method": "MOCK", "seed": 7}}
        doc.update(over)
        p = os.path.join(self.tmp, "%s.request.json" % mid)
        with open(p, "w") as f:
            json.dump(doc, f)
        return p

    def test_registered_as_its_own_sut_version(self):
        r = mutant.request(self.cfg, self.request_file())
        self.assertEqual(r["sut"]["version"], "1.0.0-mut.0007")
        d = sut.get(self.cfg, "IFARLAB-QC", "1.0.0-mut.0007")
        self.assertEqual((d["kind"], d["base_version"], d["mutant_id"], d["mutation_type"]),
                         ("mutant", "1.0.0", "M-2026-0007", "config_parameter"))
        self.assertIsNone(d["previous_version"])
        self.assertNotEqual(d["source_sha256"], self.sut_ref["source_sha256"])
        self.assertEqual(d["mutation"]["diff_sha256"], hashlib.sha256(DIFF.encode()).hexdigest())
        # the release record written before 2026-11-24 has no kind: it counts as a release
        self.assertNotIn("kind", sut.get(self.cfg, "IFARLAB-QC", "1.0.0"))
        self.assertTrue(os.path.exists(os.path.join(mutant.folder(self.cfg, "M-2026-0007"), "mutation.diff")))

    def test_only_requested_test_cases_run(self):
        r = mutant.request(self.cfg, self.request_file(tcs=("MOTION_010",)))
        new = [rid for _tc, rid, _n in r["runs"] if rid]
        self.assertEqual([tc for tc, _r, _n in r["runs"]], ["MOTION_010"])
        self.assertEqual(len(new), 1)
        j = archive.RunFolder(self.cfg["runs_root"], new[0]).read_json("job.json")
        self.assertEqual((j["mutant_id"], j["sut"]["version"], j["function"]),
                         ("M-2026-0007", "1.0.0-mut.0007", "test_motion_010_reject_beyond_limit"))

    def test_runs_never_change_decisions(self):
        db = index.connect(self.cfg)
        before = index.requirement_report(self.cfg, "1.0.0", db)
        rc_before = promotion.rc_check(self.cfg, "1.0.0", db)
        db.close()
        r = mutant.request(self.cfg, self.request_file(tcs=("MOTION_010", "MOTION_011")))
        for _tc, rid, _n in r["runs"]:
            self.finish(rid, exit_code=1)              # the mutant's runs FAIL
        db = index.connect(self.cfg)
        after = index.requirement_report(self.cfg, "1.0.0", db)
        rc_after = promotion.rc_check(self.cfg, "1.0.0", db)
        self.assertEqual(index.sut_versions(db), ["1.0.0"])          # the mutant is not a SUT version here
        matrix_versions = {row["sut_version"] for row in db.execute(index.QUERIES["matrix"][1])}
        db.close()
        strip = lambda rep: json.dumps({k: rep[k] for k in ("requirements", "regressions", "ratios",  # noqa: E731
                                                            "release_candidate_exit")}, sort_keys=True)
        self.assertEqual(strip(before), strip(after))
        self.assertEqual([c["status"] for c in rc_before["criteria"]], [c["status"] for c in rc_after["criteria"]])
        self.assertEqual(matrix_versions, {"1.0.0"})
        for _tc, rid, _n in r["runs"]:
            v = archive.RunFolder(self.cfg["runs_root"], rid).read_json("verdict.json")
            self.assertEqual((v["mutant_id"], v["requirements"]), ("M-2026-0007", []))

    def test_result_document(self):
        r = mutant.request(self.cfg, self.request_file(tcs=("MOTION_010", "MOTION_011")))
        rids = [rid for _tc, rid, _n in r["runs"]]
        with self.assertRaises(mutant.MutantError):
            mutant.finish(self.cfg, "M-2026-0007")                   # runs not finished
        for rid in rids:
            self.finish(rid)
        doc = mutant.finish(self.cfg, "M-2026-0007")
        self.assertEqual(doc["run_ids"], rids)
        self.assertIn(doc["outcome"], ("killed", "survived", "inconclusive"))
        d = mutant.folder(self.cfg, "M-2026-0007")
        self.assertTrue(os.path.exists(os.path.join(d, "M-2026-0007__MUTANT.result.tar")))
        self.assertEqual(mutant.finish(self.cfg, "M-2026-0007"), doc)            # written once
        db = index.connect(self.cfg)
        rows = [dict(x) for x in db.execute(index.QUERIES["mutants"][1])]
        db.close()
        self.assertEqual([(x["mutant_id"], x["outcome"]) for x in rows], [("M-2026-0007", doc["outcome"])])

    def test_refusals(self):
        with self.assertRaises(mutant.MutantError):         # diff sha256 does not match
            p = self.request_file()
            with open(p) as f:
                d = json.load(f)
            d["diff"]["sha256"] = "0" * 64
            with open(p, "w") as f:
                json.dump(d, f)
            mutant.request(self.cfg, p)
        with self.assertRaises(mutant.MutantError):         # unknown base
            mutant.request(self.cfg, self.request_file(mid="M-2026-0008", base_version=dict(self.sut_ref, version="9.9.9")))
        with self.assertRaises(mutant.MutantError):         # the diff does not apply
            mutant.request(self.cfg, self.request_file(mid="M-2026-0009", diff=DIFF.replace("v1", "v9")))
        mutant.request(self.cfg, self.request_file())
        with self.assertRaises(mutant.MutantError):         # same mutant_id, other request
            mutant.request(self.cfg, self.request_file(tcs=("MOTION_011",)))

    def test_clean_only_own_mutant_and_not_while_loaded(self):
        mutant.request(self.cfg, self.request_file())
        p = sut_install.paths(self.cfg, "IFARLAB-QC", "1.0.0-mut.0007")
        os.makedirs(os.path.join(p["install"], "pkg_a"))
        with self.assertRaises(mutant.MutantError):
            mutant.clean(self.cfg, "M-2026-0007", twin_states=[{"twin": 3, "sut_version": "1.0.0-mut.0007"}])
        removed = mutant.clean(self.cfg, "M-2026-0007", twin_states=[])
        self.assertEqual(removed, [p["install"]])
        self.assertTrue(os.path.exists(os.path.join(p["dir"], "sut_release.json")))   # archive and hashes stay
        self.assertTrue(os.path.exists(os.path.join(p["dir"], "IFARLAB-QC-1.0.0-mut.0007.src.tar.gz")))
        with self.assertRaises(mutant.MutantError):         # never anything that is not a mutant registered here
            mutant.clean(self.cfg, "M-2026-0099", twin_states=[])


if __name__ == "__main__":
    unittest.main()
