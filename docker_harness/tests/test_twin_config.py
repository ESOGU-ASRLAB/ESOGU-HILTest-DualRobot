"""Task 4 (TWN-01, EXE-02, EXE-03): twin_config records, SUT install check, pre-run
check and the env.json fields. Mock tests on a fake install tree and a fake twin
state; no colcon build, no twin, no Docker (the image digest is passed in)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

import jsonschema

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
sys.path.insert(0, HERE)
import _isolation  # noqa: E402,F401  (id registry / production root of the tests)
from stlc_trace import archive, config, runenv, sut as sut_mod, sut_install, twin_config as tcfg  # noqa: E402
from stlc_trace import verdict_engine as ve  # noqa: E402

DIGEST = "sha256:" + "a" * 64
IMAGE = "ros2-exec-harness:0.3.2"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_tc_")
        self.cfg = config.load(os.path.join(self.tmp, "none.json"))
        for k, sub in (("runs_root", "runs"), ("sut_root", "sut"), ("submissions_root", "submissions"),
                       ("queue_path", "queue.sqlite"), ("index_path", "index.sqlite"),
                       ("scenario_catalog_path", "scenario_catalog.json")):
            self.cfg[k] = os.path.join(self.tmp, sub)
        self.cfg["twin_config_root"] = os.path.join(self.tmp, "twin_config")
        _isolation.per_test(self, self.tmp, self.cfg["runs_root"])
        pkgs = sorted({p for p, _r, _role in tcfg.KEY_FILES})
        self.cfg["sut"] = dict(self.cfg["sut"], packages={p: p for p in pkgs}, pinned_dependencies={})
        self.install = self.fake_install(os.path.join(self.tmp, "install"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_install(self, root, marker="v1"):
        for pkg, rel, _role in tcfg.KEY_FILES:
            p = os.path.join(root, pkg, "share", pkg, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write("%s %s\n" % (rel, marker))
        ompl = os.path.join(root, "sim_ifarlab_moveit_config", "share", "sim_ifarlab_moveit_config", "config",
                            "ompl_planning.yaml")
        with open(ompl, "w") as f:
            f.write("request_adapters: default_planner_request_adapters/AddTimeOptimalParameterization\n"
                    "start_state_max_bounds_error: 0.1\n"
                    "ur_manipulator:\n  default_planner_config: RRTConnectkConfigDefault\n"
                    "  planner_configs: [RRTConnectkConfigDefault]\n")
        return root

    def make_installed(self, version="1.0.0"):
        doc = {"schema_version": "1.0", "sut_id": "IFARLAB-QC", "version": version, "commit": None,
               "source_sha256": "1" * 64, "requirements_set_version": "QCR-2026-11-19", "previous_version": None,
               "fixes": []}
        d = sut_mod.version_dir(self.cfg, "IFARLAB-QC", version)
        os.makedirs(d)
        archive.write_once(os.path.join(d, "sut_release.json"), archive.dumps(doc).encode())
        meta = {"sut_id": "IFARLAB-QC", "version": version, "source_sha256": "1" * 64, "install": self.install,
                "tree_sha256": sut_install.tree_sha256(self.install)}
        archive.write_once(os.path.join(d, "install.json"), archive.dumps(meta).encode())
        return {"sut_id": "IFARLAB-QC", "version": version, "source_sha256": "1" * 64}

    def touch(self, rel, text="changed"):
        with open(os.path.join(self.install, rel), "a") as f:
            f.write(text)


class TwinConfigRecords(Base):
    def test_build_is_valid_write_once_and_current(self):
        doc = tcfg.build(self.cfg, "TWIN-1.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)
        with open(os.path.join(HARNESS, "contracts", "schemas", "twin_config.schema.json")) as f:
            jsonschema.validate(doc, json.load(f))
        self.assertEqual(doc["harness_image"], {"tag": IMAGE, "digest": DIGEST})
        roles = {f["role"] for f in doc["files"]}
        for r in ("world", "urdf", "srdf", "moveit", "controllers", "bridge", "launch", "fixture", "contract"):
            self.assertIn(r, roles)
        self.assertTrue(any("real_ifarlab_moveit_config" in n for n in doc["notes"]))
        self.assertEqual(tcfg.current_for(self.cfg, None)["twin_config_version"], "TWIN-1.0.0")
        with self.assertRaises(tcfg.TwinConfigError):
            tcfg.build(self.cfg, "TWIN-1.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)
        self.assertEqual(os.stat(tcfg.path_of(self.cfg, "TWIN-1.0.0")).st_mode & 0o222, 0)

    def test_sha256_is_deterministic_and_content_based(self):
        a = tcfg.collect(self.cfg, self.install, IMAGE, DIGEST)[0]
        other = self.fake_install(os.path.join(self.tmp, "install2"))
        b = tcfg.collect(self.cfg, other, IMAGE, DIGEST)[0]
        self.assertEqual(tcfg.config_sha256(a, DIGEST), tcfg.config_sha256(b, DIGEST))
        self.assertNotEqual(tcfg.config_sha256(a, DIGEST), tcfg.config_sha256(a, "sha256:" + "b" * 64))

    def test_symlinked_files_are_hashed_by_content(self):
        src = os.path.join(self.tmp, "src_world.sdf")
        with open(src, "w") as f:
            f.write("world v1\n")
        world = os.path.join(self.install, "mobile_manipulator_description", "share", "mobile_manipulator_description",
                             "worlds", "ifarlab.sdf")
        os.remove(world)
        os.symlink(src, world)
        doc = tcfg.build(self.cfg, "TWIN-1.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)
        self.assertEqual(tcfg.verify(self.cfg, doc, image_digest_value=DIGEST), [])
        with open(src, "a") as f:
            f.write("edited in src\n")                     # a symlink install sees src edits at once
        probs = tcfg.verify(self.cfg, doc, image_digest_value=DIGEST)
        self.assertIn("mobile_manipulator_description/worlds/ifarlab.sdf changed", probs)

    def test_verify_detects_changes(self):
        doc = tcfg.build(self.cfg, "TWIN-1.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)
        self.assertEqual(tcfg.verify(self.cfg, doc, image_digest_value=DIGEST), [])
        self.touch("sim_ifarlab_moveit_config/share/sim_ifarlab_moveit_config/config/joint_limits.yaml")
        probs = tcfg.verify(self.cfg, doc, image_digest_value=DIGEST)
        self.assertIn("sim_ifarlab_moveit_config/config/joint_limits.yaml changed", probs)
        self.assertIn("sim_ifarlab_moveit_config/ changed", probs)
        self.assertIn("release a new twin_config version", probs[0])
        self.assertTrue(any("harness image" in p for p in tcfg.verify(self.cfg, doc, image_digest_value="sha256:" + "c" * 64)))

    def test_bad_version_refused(self):
        with self.assertRaises(tcfg.TwinConfigError):
            tcfg.build(self.cfg, "1.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)


class SutInstallCheck(Base):
    def test_verify_install(self):
        self.make_installed()
        self.assertEqual(sut_install.verify(self.cfg, "IFARLAB-QC", "1.0.0"), [])
        self.touch("my_robot_cell_gz/share/my_robot_cell_gz/bridge/bridgos.yaml")
        self.assertTrue(sut_install.verify(self.cfg, "IFARLAB-QC", "1.0.0")[0].startswith(
            "SUT IFARLAB-QC 1.0.0 install changed after the build"))
        self.assertEqual(sut_install.verify(self.cfg, "IFARLAB-QC", "9.9.9"), ["SUT IFARLAB-QC 9.9.9 is not installed"])


class Preflight(Base):
    def setUp(self):
        super().setUp()
        self.ref = self.make_installed()
        tcfg.build(self.cfg, "TWIN-1.0.0", self.install, IMAGE, self.ref, image_digest_value=DIGEST)
        rid = archive.allocate_run_id(self.cfg["runs_root"])
        self.rf = archive.RunFolder(self.cfg["runs_root"], rid)
        self.rf.write_json("job.json", {"run_id": rid, "test_case_id": "MOTION_004", "function": "test_motion_004_x",
                                        "sut": self.ref})
        self.state = {"twin": 3, "sut_id": "IFARLAB-QC", "sut_version": "1.0.0", "install_root": self.install,
                      "gz_seed": None}

    def pre(self, state=None):
        return runenv.preflight(self.cfg, self.rf.run_id, 3, IMAGE, state=state or self.state,
                                image_digest_value=DIGEST)

    def test_ok(self):
        r = self.pre()
        self.assertEqual((r["status"], r["problems"]), ("ok", []))
        self.assertEqual(r["twin_config"]["version"], "TWIN-1.0.0")
        env = runenv.env_fields(self.cfg, r, IMAGE, DIGEST)
        self.assertEqual((env["twin"], env["ros_domain_id"], env["gz_partition"]), (3, 13, "twin3"))
        self.assertEqual(env["sut"], self.ref)
        self.assertEqual(env["seeds"], {"ompl": None, "gazebo": None})
        self.assertIn("not settable", env["seeds_note"])
        self.assertEqual(env["planner_params"]["default_planner_by_group"], {"ur_manipulator": "RRTConnectkConfigDefault"})
        self.assertEqual(env["verification_level"], "twin")

    def test_other_sut_on_twin_means_switch(self):
        r = self.pre(dict(self.state, sut_version="0.9.0"))
        self.assertEqual(r["status"], "switch")

    def test_changed_install_fails(self):
        self.touch("conveyorbelt_gz/share/conveyorbelt_gz/sdf/RedCube.sdf")
        r = self.pre()
        self.assertEqual(r["status"], "fail")
        self.assertTrue(any("install changed after the build" in p for p in r["problems"]))
        self.assertTrue(any("release a new twin_config version" in p for p in r["problems"]))

    def test_no_twin_config_fails(self):
        os.remove(os.path.join(self.cfg["twin_config_root"], "current.json"))
        r = self.pre()
        self.assertEqual(r["status"], "fail")
        self.assertTrue(any("no twin_config for SUT 1.0.0" in p for p in r["problems"]))

    def test_unknown_twin_state_fails(self):
        r = runenv.preflight(self.cfg, self.rf.run_id, 3, IMAGE, state=None, image_digest_value=DIGEST)
        # no state file for twin 3 in this test environment -> fail, never a guess
        if runenv.twin_state(3) is None:
            self.assertEqual(r["status"], "fail")

    def test_failed_preflight_makes_the_run_inconclusive(self):
        d = os.path.join(HARNESS, "contracts", "vectors", "test_case", "02_successful_trajectory")
        load = lambda n: json.load(open(os.path.join(d, n)))  # noqa: E731
        rm = dict(load("run_meta.json"), exit_code=None, infrastructure_problems=["SUT IFARLAB-QC 1.0.0 install changed"])
        v = ve.evaluate(load("requirements.json"), load("manifest.json"), load("metrics.json"), rm)
        self.assertEqual((v["verdict"], v["fail_cause"]), ("INCONCLUSIVE", None))
        self.assertIn("infrastructure: SUT IFARLAB-QC 1.0.0 install changed", v["reason"])


if __name__ == "__main__":
    unittest.main()


class HashCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="stlc_hc_")
        self.p = os.path.join(self.tmp, "f.bin")
        self.saved = (archive._HASH_CACHE_PATH, archive._HASH_CACHE)
        archive._HASH_CACHE_PATH = os.path.join(self.tmp, "cache.json")
        archive._HASH_CACHE = None

    def tearDown(self):
        archive._HASH_CACHE_PATH, archive._HASH_CACHE = self.saved
        os.chmod(self.p, 0o644)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, data, ro=True):
        if os.path.exists(self.p):
            os.chmod(self.p, 0o644)
        with open(self.p, "wb") as f:
            f.write(data)
        if ro:
            os.chmod(self.p, 0o444)

    def test_read_only_file_is_cached_and_changes_are_seen(self):
        import hashlib
        self.write(b"a")
        self.assertEqual(archive.sha256_file_cached(self.p), hashlib.sha256(b"a").hexdigest())
        archive.flush_hash_cache()
        self.assertTrue(os.path.exists(archive._HASH_CACHE_PATH))
        self.write(b"bb")                                     # other size/mtime -> hashed again
        self.assertEqual(archive.sha256_file_cached(self.p), hashlib.sha256(b"bb").hexdigest())

    def test_writable_file_is_never_cached(self):
        import hashlib
        self.write(b"a", ro=False)
        archive.sha256_file_cached(self.p)
        st = os.stat(self.p)
        with open(self.p, "r+b") as f:                        # same size, then restore mtime
            f.write(b"z")
        os.utime(self.p, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(archive.sha256_file_cached(self.p), hashlib.sha256(b"z").hexdigest())


class HashRules(Base):
    """2026-11-23: generated environment scripts leave the package hash (rule 2); records
    made with rule 1 keep verifying with rule 1 and are never rewritten."""

    def add_generated(self, root, marker):
        for pkg in self.cfg["sut"]["packages"]:
            d = os.path.join(root, pkg, "share", pkg)
            os.makedirs(os.path.join(d, "hook"), exist_ok=True)
            for name in ("local_setup.sh", "package.sh", os.path.join("hook", "x.dsv")):
                with open(os.path.join(d, name), "w") as f:
                    f.write("prefix=%s\n" % marker)

    def test_rule2_ignores_install_path_in_generated_scripts(self):
        self.add_generated(self.install, "/install/A")
        other = self.fake_install(os.path.join(self.tmp, "install_b"))
        self.add_generated(other, "/install/B")
        r1 = [tcfg.config_sha256(tcfg.collect(self.cfg, root, IMAGE, DIGEST, "1")[0], DIGEST) for root in (self.install, other)]
        r2 = [tcfg.config_sha256(tcfg.collect(self.cfg, root, IMAGE, DIGEST, "2")[0], DIGEST) for root in (self.install, other)]
        self.assertNotEqual(r1[0], r1[1])
        self.assertEqual(r2[0], r2[1])

    def test_rule2_still_sees_real_changes(self):
        doc = tcfg.build(self.cfg, "TWIN-2.0.0", self.install, IMAGE, None, image_digest_value=DIGEST)
        self.assertEqual(doc["hash_rule"], "2")
        self.touch("sim_ifarlab_moveit_config/share/sim_ifarlab_moveit_config/config/joint_limits.yaml")
        self.assertIn("sim_ifarlab_moveit_config/ changed", tcfg.verify(self.cfg, doc, image_digest_value=DIGEST))

    def test_old_records_verify_with_rule1_and_are_not_rewritten(self):
        self.add_generated(self.install, "/install/A")
        files, img = tcfg.collect(self.cfg, self.install, IMAGE, DIGEST, "1")
        old = {"schema_version": "1.0", "twin_config_version": "TWIN-1.0.0", "install_root": self.install,
               "twin_config_sha256": tcfg.config_sha256(files, DIGEST), "files": files, "harness_image": img,
               "created_at": "2026-11-23T10:00:00+03:00", "notes": []}
        os.makedirs(tcfg.root(self.cfg), exist_ok=True)
        archive.write_once(tcfg.path_of(self.cfg, "TWIN-1.0.0"), archive.dumps(old).encode())
        before = archive.sha256_file(tcfg.path_of(self.cfg, "TWIN-1.0.0"))
        rec = tcfg.get(self.cfg, "TWIN-1.0.0")
        self.assertNotIn("hash_rule", rec)
        self.assertEqual(tcfg.verify(self.cfg, rec, image_digest_value=DIGEST), [])        # rule 1 used
        new = tcfg.build(self.cfg, "TWIN-1.0.1", self.install, IMAGE, None, image_digest_value=DIGEST)
        self.assertEqual(new["hash_rule"], "2")
        self.assertNotEqual(new["twin_config_sha256"], old["twin_config_sha256"])
        self.assertEqual(tcfg.verify(self.cfg, new, image_digest_value=DIGEST), [])
        self.assertEqual(archive.sha256_file(tcfg.path_of(self.cfg, "TWIN-1.0.0")), before)    # untouched
        with open(os.path.join(HARNESS, "contracts", "schemas", "twin_config.schema.json")) as f:
            jsonschema.validate(rec, json.load(f))
            f.seek(0)
            jsonschema.validate(new, json.load(f))
