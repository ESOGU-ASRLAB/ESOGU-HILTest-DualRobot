#!/usr/bin/env python3
"""Writes contracts/schemas/*.schema.json (JSON Schema draft-07, schema_version 1.0).

The schema files are what both teams use; this script only keeps the shared
pieces (identifier formats, metric record, check record) identical in every
schema. Edit here, run `python3 contracts/build_schemas.py`, commit both.
tests/test_contracts.py fails if a schema file differs from this script's output.

Design: Izlenebilirlik_Tasarim_20112026_final.docx (section 3.1 = naming) and
STLC_IFARLAB_Dijital_Ikiz_Dogrulama_Gorev_Tanimi.docx v0.1 (section 6).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "schemas")
BASE = "https://ifarlab/stlc/contracts/"

# --------------------------------------------------------------------------- identifiers (section 3.1)

SHA256 = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
SHA256_OR_NULL = {"type": ["string", "null"], "pattern": "^[0-9a-f]{64}$"}
IMAGE_DIGEST = {"type": ["string", "null"], "pattern": "^sha256:[0-9a-f]{64}$"}
SEMVER = "^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?$"
YEAR_SEQ = "[0-9]{4}-[0-9]{4}$"
ID = {
    "requirement_id": {"type": "string", "pattern": "^QCR-[0-9]{3}$"},
    "test_case_id": {"type": "string", "pattern": "^[A-Z][A-Z0-9]*_[0-9]{3}$"},
    "test_case_version": {"type": "string", "pattern": "^[0-9]+\\.[0-9]+$"},
    "scenario_id": {"type": "string", "pattern": "^SC-[0-9]{3}$"},
    "function": {"type": "string", "pattern": "^test_[a-z][a-z0-9]*_[0-9]{3}_[a-z0-9_]{1,40}$"},
    "submission_id": {"type": "string", "pattern": "^S-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{4}$"},
    "run_id": {"type": "string", "pattern": "^R-[0-9]{8}-[0-9]{4}$"},
    "sut_id": {"type": "string", "pattern": "^[A-Z][A-Z0-9]*(-[A-Z0-9]+)*$"},
    "sut_version": {"type": "string", "pattern": SEMVER},
    "twin_config_version": {"type": "string",
                            "pattern": "^TWIN-(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)(-mut\\.[0-9]{4})?$",
                            "description": "TWIN-x.y.z; a mutant SUT version's own record is TWIN-<x.y.z>-mut.NNNN"},
    "mutant_id": {"type": "string", "pattern": "^M-[0-9]{4}-[0-9]{4}$"},
    "mutant_version": {"type": "string",
                       "pattern": "^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)-mut\\.[0-9]{4}$"},
    "defect_id": {"type": "string", "pattern": "^D-" + YEAR_SEQ},
    "patch_id": {"type": "string", "pattern": "^P-" + YEAR_SEQ},
    "rc_id": {"type": "string", "pattern": "^RC-(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)-[1-9][0-9]*$"},
    "promotion_id": {"type": "string", "pattern": "^PRM-" + YEAR_SEQ},
    "deployment_id": {"type": "string", "pattern": "^DEP-" + YEAR_SEQ},
    "requirements_set_version": {"type": "string", "minLength": 1, "maxLength": 64},
    "metric": {"type": "string", "pattern": "^[a-z][a-z0-9]*(_[a-z0-9]+)*$"},
    "test_file": {"type": "string",
                  "pattern": "^S-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{4}__[A-Z][A-Z0-9]*_[0-9]{3}(\\+[1-9][0-9]*)?__[a-z0-9_]{1,40}\\.py$"},
    "package": {"type": "string",
                "pattern": "^S-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{4}__(R-[0-9]{8}-[0-9]{4}|REJECTED)\\.result\\.tar$"},
}
TIMESTAMP = {"type": "string", "minLength": 10, "description": "ISO-8601 with offset"}
TIMESTAMP_OR_NULL = {"type": ["string", "null"], "minLength": 10}

OPERATOR = {"enum": ["==", "!=", "<", "<=", ">", ">="]}
UNIT = {"enum": ["s", "rad", "m", "ratio", "count", "bool", "enum", "code", "sha256"]}
CLOCK = {"enum": ["sim", "wall"]}
EXPECTED_OUTCOME = {"enum": ["reach", "reject", "accept"]}
REASON = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$",
          "description": "e.g. joint_limit, planning_timeout, surface_scratch"}
FAIL_CAUSE = {"enum": ["sut", "test_artifact", "infrastructure"]}
FAIL_CAUSE_OR_NULL = {"enum": ["sut", "test_artifact", "infrastructure", None]}
VERIFICATION_LEVEL = {"enum": ["twin", "hil", "physical"]}
THRESHOLD = {"type": ["number", "string", "boolean"]}
ORACLE = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "joint_tolerance_rad": {"type": "number", "exclusiveMinimum": 0},
        "rail_tolerance_m": {"type": "number", "exclusiveMinimum": 0},
    },
}
SUT_REF = {
    "type": "object", "required": ["sut_id", "version", "source_sha256"], "additionalProperties": False,
    "properties": {"sut_id": ID["sut_id"], "version": ID["sut_version"], "source_sha256": SHA256},
}
SUT_REF_OR_NULL = dict(SUT_REF, type=["object", "null"])
TWIN_REF = {
    "type": ["object", "null"], "required": ["version", "sha256"], "additionalProperties": False,
    "properties": {"version": ID["twin_config_version"], "sha256": SHA256},
}
SEEDS = {
    "type": "object", "additionalProperties": {"type": ["integer", "null"]},
    "description": "Planner and simulator seeds actually passed to the run (null = not settable / not set).",
    "properties": {"ompl": {"type": ["integer", "null"]}, "gazebo": {"type": ["integer", "null"]}},
}
ACCEPTANCE = {
    "type": "object", "required": ["metric", "operator", "threshold", "unit"], "additionalProperties": False,
    "properties": {
        "metric": ID["metric"], "operator": OPERATOR, "threshold": THRESHOLD, "unit": UNIT,
        "clock": dict(CLOCK, description="Only for unit s; default sim (decision 16)."),
    },
}
CHECK = {
    "type": "object",
    "required": ["metric", "actual", "operator", "threshold", "unit", "passed"],
    "additionalProperties": False,
    "properties": {
        "requirement_id": ID["requirement_id"],
        "source": {"enum": ["oracle", "general"]},
        "metric": {"type": "string"},
        "actual": {"type": ["number", "string", "boolean", "null"]},
        "operator": OPERATOR,
        "threshold": {"type": ["number", "string", "boolean", "null"]},
        "unit": {"type": "string"},
        "clock": CLOCK,
        "passed": {"type": ["boolean", "null"], "description": "null = not evaluated (see error)"},
        "fail_cause": FAIL_CAUSE,
        "error": {"type": "string"},
    },
    "oneOf": [{"required": ["requirement_id"]}, {"required": ["source"]}],
}


def schema(name, title, description, body):
    doc = {"$schema": "http://json-schema.org/draft-07/schema#", "$id": BASE + name + ".schema.json",
           "title": title, "description": description + " schema_version 1.0."}
    doc.update(body)
    return doc


def obj(required, props, additional=False, **extra):
    d = {"type": "object", "required": required, "additionalProperties": additional, "properties": props}
    d.update(extra)
    return d


SV = {"type": "string", "const": "1.0"}

# --------------------------------------------------------------------------- schemas

S = {}

S["requirements"] = schema(
    "requirements", "requirements.json (QCR list; IFARLAB QC team)",
    "The SUT requirements. The whole list is the denominator of coverage. acceptance.metric is always a "
    "metrics.json key. Functional requirements also carry the oracle (expected_outcome, expected_reason, "
    "tolerances); manifests must copy them unchanged (decision 20). schema_version is optional here because "
    "the design document's example omits it; when present it must be 1.0. priority (design section 3, "
    "2026-11-24) is required and has no default: mandatory (task definition Z) | desired (I); a QCR without "
    "it is invalid. Every mandatory QCR needs a test case (GEN-01); every mandatory QCR PASS is part of the "
    "release candidate exit criterion (REL-01); desired QCRs are reported and never block.",
    obj(["requirements_set_version", "requirements"], {
        "schema_version": SV,
        "requirements_set_version": ID["requirements_set_version"],
        "sut_id": ID["sut_id"],
        "requirements": {"type": "array", "minItems": 1, "items": obj(
            ["id", "version", "type", "priority", "text", "acceptance"], {
                "id": ID["requirement_id"],
                "version": {"type": "string", "pattern": "^[0-9]+\\.[0-9]+$"},
                "type": {"enum": ["functional", "non_functional"]},
                "priority": {"enum": ["mandatory", "desired"],
                             "description": "mandatory = Z, desired = I (task definition); required, no default. "
                                            "A priority change raises the QCR version."},
                "text": {"type": "string", "minLength": 1},
                "acceptance": {"type": "array", "items": ACCEPTANCE},
                "expected_outcome": EXPECTED_OUTCOME,
                "expected_reason": REASON,
                "oracle": ORACLE,
            },
            dependencies={"expected_reason": ["expected_outcome"], "oracle": ["expected_outcome"]})},
    }))

S["manifest"] = schema(
    "manifest", "manifest.json (ASRLab -> IFARLAB)",
    "Travels next to every test file as <same stem>.manifest.json; the source of traceability (decision 2). "
    "Legacy names are translated on read: oracle_params -> oracle, contract -> contract_sha256.",
    obj(["schema_version", "submission_id", "code_sha256", "requirements_set_version", "contract_sha256",
         "sut", "generation", "code_quality", "tests"], {
        "schema_version": SV,
        "submission_id": ID["submission_id"],
        "code_sha256": SHA256,
        "requirements_set_version": ID["requirements_set_version"],
        "contract_sha256": SHA256,
        "sut": SUT_REF,
        "generation": obj(["provider", "model", "model_version", "temperature", "prompt_sha256", "generated_at"], {
            "provider": {"type": "string", "minLength": 1},
            "model": {"type": "string", "minLength": 1},
            "model_version": {"type": ["string", "null"]},
            "temperature": {"type": ["number", "null"]},
            "prompt_sha256": SHA256_OR_NULL,
            "generated_at": TIMESTAMP,
            "attempts": {"type": "integer", "minimum": 1, "description": "GEN-04 regeneration count"},
        }, additional=True),
        "code_quality": obj(["validator", "lint", "verdict"], {
            "validator": {"enum": ["pass", "fail"]},
            "lint": {"enum": ["pass", "fail", "not_run"]},
            "verdict": {"enum": ["pass", "fail"]},
        }, additional=True),
        "tests": {"type": "array", "minItems": 1, "items": obj(
            ["function", "test_case_id", "test_case_version", "requirements", "expected_outcome"], {
                "function": ID["function"],
                "test_case_id": ID["test_case_id"],
                "test_case_version": ID["test_case_version"],
                "scenario_id": ID["scenario_id"],
                "requirements": {"type": "array", "minItems": 1, "items": ID["requirement_id"]},
                "expected_outcome": EXPECTED_OUTCOME,
                "expected_reason": REASON,
                "oracle": ORACLE,
            })},
        "original_filename": dict(ID["test_file"], description="Filled in by IFARLAB when archived."),
    }))

S["sut_release"] = schema(
    "sut_release", "sut_release.json (IFARLAB QC team)",
    "One immutable SUT version (decision 22). source_sha256 = sha256 of the source archive bytes. The same "
    "version with another sha256 is rejected. fixes lists the defects this version closes (FIX-03). "
    "packages lists the SUT packages (role sut) and the pinned dependencies (role pinned_dependency: hash "
    "recorded, no coverage or mutation). kind (2026-11-24, decision 25): release | mutant; a record WITHOUT "
    "kind (every record before 2026-11-24) is a release. A mutant is registered by IFARLAB from ASRLab's "
    "mutant_request.json: version <base_version>-mut.NNNN (NNNN = the mutant_id's number), base_version, "
    "mutant_id and mutation_type are required, previous_version is null and fixes is empty; it is built into "
    "its own install dir and never enters a requirement decision, regression, ratio or release candidate.",
    obj(["schema_version", "sut_id", "version", "commit", "source_sha256", "requirements_set_version",
         "previous_version", "fixes"], {
        "schema_version": SV,
        "sut_id": ID["sut_id"],
        "version": ID["sut_version"],
        "commit": {"type": ["string", "null"], "minLength": 1,
                   "description": "ROS 2 workspace commit; null while the workspace has no VCS."},
        "source_sha256": SHA256,
        "source_archive": {"type": "string", "minLength": 1},
        "requirements_set_version": ID["requirements_set_version"],
        "build": obj([], {"image": {"type": ["string", "null"]}, "image_digest": IMAGE_DIGEST}),
        "previous_version": {"anyOf": [ID["sut_version"], {"type": "null"}]},
        "fixes": {"type": "array", "items": ID["defect_id"], "uniqueItems": True},
        "packages": {"type": "array", "items": obj(["name", "role"], {
            "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
            "role": {"enum": ["sut", "pinned_dependency"]},
            "language": {"type": "string"},
            "sha256": SHA256,
        })},
        "released_at": TIMESTAMP,
        "kind": {"enum": ["release", "mutant"], "description": "absent = release (records before 2026-11-24)"},
        "notes": {"type": "array", "items": {"type": "string"},
                  "description": "free text of the releasing team (e.g. 'this version carries an injected fault'); "
                                 "never read by the verdict engine (2026-11-25)"},
        "base_version": ID["sut_version"],
        "mutant_id": ID["mutant_id"],
        "mutation_type": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
        "mutation": obj(["diff_sha256", "request_sha256"], {
            "diff_sha256": SHA256, "request_sha256": SHA256,
            "description": {"type": "string"}}),
    }, **{"if": {"properties": {"kind": {"const": "mutant"}}, "required": ["kind"]},
          "then": {"required": ["base_version", "mutant_id", "mutation_type", "mutation"],
                   "properties": {"version": ID["mutant_version"], "previous_version": {"type": "null"},
                                  "fixes": {"maxItems": 0}}},
          "else": {"properties": {"base_version": False, "mutant_id": False, "mutation": False}}}))

def F(base, description, example):
    """A field with its meaning and one example (canonical mutant schemas, 2026-11-25)."""
    return dict(base, description=description, examples=[example])


MUT_SHA = "3f0c9b2e7d4a1c5b8e6f0a2d4c6b8e0f1a3c5e7b9d1f3a5c7e9b1d3f5a7c9e1b"
S["mutant_request"] = schema(
    "mutant_request", "mutant_request.json (ASRLab -> IFARLAB) -- CANONICAL for the joint test, v1.0",
    "Canonical for the joint test, schema v1.0 (IFARLAB, 2026-11-25). ASRLab compares its own schema with this "
    "one and sends the differences to IFARLAB as proposals; a change makes a new contract package version. "
    "One mutant SUT version that STLC Manager generated and selected (decision 25). IFARLAB applies diff.text to "
    "the base version's source archive (patch -p1; paths relative to the archive root, e.g. "
    "a/sim_ifarlab_moveit_config/config/joint_limits.yaml), registers the result as SUT version "
    "<base_version.version>-mut.NNNN (kind mutant; NNNN = the number of mutant_id), builds it into its own install "
    "dir and runs ONLY test_case_ids (the latest admitted code of each). The runs never count for a requirement "
    "decision, a regression, a ratio or a release candidate. Meaning and example of every field: MUTANT_SEMA.md.",
    obj(["schema_version", "mutant_id", "base_version", "mutation_type", "diff", "test_case_ids", "selection"], {
        "schema_version": F(SV, "version of this schema; 1.0", "1.0"),
        "mutant_id": F(ID["mutant_id"], "ASRLab's id of the mutant, M-YYYY-NNNN; unique, never reused. IFARLAB names "
                       "the SUT version after its number", "M-2026-0007"),
        "base_version": F(SUT_REF, "the released SUT version the mutant is made from (sut_id, version, "
                          "source_sha256 exactly as registered at IFARLAB); never a mutant",
                          {"sut_id": "IFARLAB-QC", "version": "1.1.0", "source_sha256": "50df3181…(64 hex)"}),
        "mutation_type": F({"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                           "kind of change, snake_case; list agreed with ASRLab (e.g. config_parameter, "
                           "operator_replacement, constant_change)", "config_parameter"),
        "description": F({"type": "string"}, "one line for people; not used by any decision",
                         "UR10e joint velocity limits halved"),
        "diff": F(obj(["format", "text", "sha256"], {
            "format": F({"const": "unified"}, "always unified (diff -u / git diff), paths a/<pkg>/... b/<pkg>/...",
                        "unified"),
            "text": F({"type": "string", "minLength": 1}, "the whole diff as text; must apply with patch -p1 to the "
                      "base source archive, otherwise the request is refused", "--- a/pkg/f.yaml\n+++ b/pkg/f.yaml\n..."),
            "sha256": F(SHA256, "sha256 of the UTF-8 bytes of text; checked before anything else", MUT_SHA)}),
            "the change itself", {"format": "unified", "text": "--- a/…", "sha256": MUT_SHA}),
        "test_case_ids": F({"type": "array", "minItems": 1, "uniqueItems": True, "items": ID["test_case_id"]},
                           "the sampled test cases to run on the mutant (each once); a test case IFARLAB has no "
                           "admitted run of is reported in mutant_result.not_run", ["REF_001", "REF_002"]),
        "selection": F(obj(["method", "seed"], {
            "method": F({"type": "string", "minLength": 1}, "how ASRLab chose this mutant / these test cases",
                        "random sample of config_parameter mutants"),
            "seed": F({"type": ["integer", "string"]}, "seed of that choice (reproducibility)", 20261125),
            "population": F({"type": "integer", "minimum": 1}, "how many candidates the choice was made from", 40)},
            additional=True), "selection record (decision 25: the selection and its seed are recorded)",
            {"method": "random sample", "seed": 20261125, "population": 40}),
        "requested_at": F(TIMESTAMP, "when ASRLab made the request (ISO-8601 with offset)", "2026-11-26T10:00:00+03:00"),
        "requested_by": F({"type": "string"}, "who/what made it", "STLC Manager"),
    }))

S["mutant_result"] = schema(
    "mutant_result", "mutant_result.json (IFARLAB -> ASRLab) -- CANONICAL for the joint test, v1.0",
    "Canonical for the joint test, schema v1.0 (IFARLAB, 2026-11-25). Outcome of one mutant (decision 25): "
    "killed = at least one test case FAIL with fail_cause sut; survived = every test case PASS; inconclusive = "
    "otherwise (an INCONCLUSIVE run or a FAIL not caused by the SUT, and no sut FAIL). The mutation score is ASRLab's. "
    "Travels like a result package: <mutant_id>__MUTANT.result.tar over SSH. Meaning and example of every field: "
    "MUTANT_SEMA.md.",
    obj(["schema_version", "mutant_id", "sut", "base_version", "outcome", "run_ids", "runs"], {
        "schema_version": F(SV, "version of this schema; 1.0", "1.0"),
        "mutant_id": F(ID["mutant_id"], "the mutant_id of the request", "M-2026-0007"),
        "sut": F(SUT_REF, "the mutant SUT version IFARLAB registered (version <base>-mut.NNNN, kind mutant)",
                 {"sut_id": "IFARLAB-QC", "version": "1.1.0-mut.0007", "source_sha256": "9a1e…(64 hex)"}),
        "base_version": F(ID["sut_version"], "the base version of the request", "1.1.0"),
        "request_sha256": F(SHA256, "sha256 of the exact bytes of the mutant_request.json IFARLAB received", MUT_SHA),
        "outcome": F({"enum": ["killed", "survived", "inconclusive"]}, "killed | survived | inconclusive (rule above)",
                     "killed"),
        "killed_by": F({"type": "array", "items": ID["run_id"]}, "run_ids with a FAIL of fail_cause sut (empty unless "
                       "killed)", ["R-20261126-0041"]),
        "run_ids": F({"type": "array", "items": ID["run_id"]}, "every run made for this mutant",
                     ["R-20261126-0041", "R-20261126-0042"]),
        "runs": F({"type": "array", "items": obj(["run_id", "test_case_id", "verdict", "fail_cause"], {
            "run_id": ID["run_id"], "test_case_id": ID["test_case_id"],
            "verdict": {"enum": ["PASS", "FAIL", "INCONCLUSIVE", None]}, "fail_cause": FAIL_CAUSE_OR_NULL,
            "reason": {"type": "string"}})}, "one entry per run: its test case verdict (the run's own "
            "result package carries verdict.json with mutant_id)",
            [{"run_id": "R-20261126-0041", "test_case_id": "REF_001", "verdict": "FAIL", "fail_cause": "sut",
              "reason": "QCR-001: trajectory_duration_s 20.51 > 20 s"}]),
        "not_run": F({"type": "array", "items": obj(["test_case_id", "reason"], {
            "test_case_id": ID["test_case_id"], "reason": {"type": "string"}})},
            "requested test cases that were not run, with the reason",
            [{"test_case_id": "MOTION_009", "reason": "no admitted run of MOTION_009 to re-use"}]),
        "decided_at": F(TIMESTAMP, "when IFARLAB wrote the result", "2026-11-26T10:30:00+03:00"),
        "engine_version": F({"type": "string"}, "verdict engine version of the runs", "2.6.0"),
    }))

S["scenario_catalog"] = schema(
    "scenario_catalog", "scenario_catalog.json (IFARLAB)",
    "Known parts and scenes in the twin; the ground truth of inspection tests (decision 23). Phase 2: the "
    "first phase covers motion requirements only, the catalog may be empty.",
    obj(["schema_version", "catalog_version", "scenarios"], {
        "schema_version": SV,
        "catalog_version": {"type": "string", "minLength": 1},
        "scenarios": {"type": "array", "items": obj(["scenario_id", "part_model", "condition", "ground_truth"], {
            "scenario_id": ID["scenario_id"],
            "description": {"type": "string"},
            "part_model": {"type": "string", "minLength": 1},
            "condition": {"enum": ["good", "defective"]},
            "defect": obj(["type"], {
                "type": REASON, "size_m": {"type": "number", "exclusiveMinimum": 0},
                "location": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            }),
            "variation": obj([], {"lighting": {"type": "string"},
                                  "pose_offset": {"type": "array", "items": {"type": "number"}, "minItems": 6, "maxItems": 6}}),
            "ground_truth": obj(["inspection_decision"], {
                "inspection_decision": {"enum": ["accept", "reject"]},
                "defect_type": {"anyOf": [REASON, {"type": "null"}]},
            }),
        })},
    }))

S["twin_config"] = schema(
    "twin_config", "twin_config.json (IFARLAB)",
    "The versioned twin configuration (decision 15). twin_config_sha256 = sha256 of the UTF-8 text made of "
    "one line '<sha256>  <path>\\n' per entry of files[], sorted by path, followed by the line "
    "'<image digest>  harness_image\\n'. Any change of a listed file needs a new version before a run.",
    obj(["schema_version", "twin_config_version", "twin_config_sha256", "files", "harness_image"], {
        "schema_version": SV,
        "twin_config_version": ID["twin_config_version"],
        "twin_config_sha256": SHA256,
        "hash_rule": {"enum": ["1", "2"], "description": "package tree hash rule; absent = 1 (all files), "
                      "2 = without colcon/ament-generated environment scripts"},
        "created_at": TIMESTAMP,
        "sut": SUT_REF_OR_NULL,
        "install_root": {"type": ["string", "null"], "description": "install dir the record was taken from"},
        "files": {"type": "array", "minItems": 1, "items": obj(["path", "role", "sha256"], {
            "path": {"type": "string", "minLength": 1},
            "package": {"type": "string"},
            "role": {"enum": ["urdf", "srdf", "world", "model", "camera", "lighting", "fixture", "physics",
                              "moveit", "controllers", "bridge", "launch", "contract", "other"]},
            "sha256": SHA256,
        })},
        "harness_image": obj(["tag", "digest"], {"tag": {"type": "string"}, "digest": IMAGE_DIGEST}),
        "pinned_dependencies": {"type": "array", "items": obj(["name", "sha256"], {
            "name": {"type": "string"}, "version": {"type": ["string", "null"]}, "sha256": SHA256})},
        "notes": {"type": "array", "items": {"type": "string"},
                  "description": "e.g. known differences between the twin and the real cell configuration"},
    }))

S["env"] = schema(
    "env", "env.json (IFARLAB, one per run)",
    "Where and with what a run ran. Extra fields are allowed (diagnostics).",
    obj(["schema_version", "run_id", "twin", "ros_domain_id", "gz_partition", "harness_image", "sut",
         "twin_config", "seeds", "verification_level", "started_at", "finished_at"], {
        "schema_version": SV,
        "run_id": ID["run_id"],
        "submission_id": {"anyOf": [ID["submission_id"], {"type": "null"}]},
        "test_case_id": {"anyOf": [ID["test_case_id"], {"type": "null"}]},
        "twin": {"type": ["integer", "null"], "minimum": 1},
        "ros_domain_id": {"type": ["integer", "null"]},
        "gz_partition": {"type": ["string", "null"]},
        "container": {"type": ["string", "null"]},
        "harness_image": obj(["tag", "digest"], {"tag": {"type": "string"}, "digest": IMAGE_DIGEST}),
        "sut": SUT_REF_OR_NULL,
        "twin_config": TWIN_REF,
        "scenario_catalog_sha256": SHA256_OR_NULL,
        "seeds": SEEDS,
        "planner_params": {"type": "object"},
        "verification_level": VERIFICATION_LEVEL,
        "started_at": TIMESTAMP_OR_NULL,
        "finished_at": TIMESTAMP_OR_NULL,
        "sim_started_s": {"type": ["number", "null"]},
        "sim_finished_s": {"type": ["number", "null"]},
        "sim_clock_source": {"enum": ["gz:/world/ifarlab/stats", "ros:/clock", None]},
        "golden_run_id": {"anyOf": [ID["run_id"], {"type": "null"}]},
        "exit_code": {"type": ["integer", "null"]},
    }, additional=True))

MEASUREMENT = obj(["metric", "value", "unit", "source", "test_case_id", "clock", "run_id", "status"], {
    "metric": ID["metric"],
    "value": {"type": ["number", "string", "boolean", "null"]},
    "unit": UNIT,
    "source": {"type": "string", "minLength": 1, "description": "topic, service or file"},
    "test_case_id": {"anyOf": [ID["test_case_id"], {"type": "null"}],
                     "description": "null only for legacy runs without manifest"},
    "clock": CLOCK,
    "run_id": ID["run_id"],
    "status": {"enum": ["measured", "unavailable"]},
    "note": {"type": "string"},
}, allOf=[{"if": {"properties": {"status": {"const": "unavailable"}}},
           "then": {"properties": {"value": {"type": "null"}}}},
          {"if": {"properties": {"status": {"const": "measured"}}},
           "then": {"properties": {"value": {"type": ["number", "string", "boolean"]}}}}])

S["metrics"] = schema(
    "metrics", "metrics.json (IFARLAB, measured from the evidence)",
    "One record per measurement, taken from the test case window tc_start_s..tc_end_s (decision 19). A value "
    "that could not be measured is value null + status unavailable, never 0.",
    obj(["schema_version", "run_id", "test_case_id", "measurements"], {
        "schema_version": SV,
        "run_id": ID["run_id"],
        "test_case_id": {"anyOf": [ID["test_case_id"], {"type": "null"}]},
        "extractor_version": {"type": "string"},
        "sim_clock_source": {"enum": ["gz:/world/ifarlab/stats", "ros:/clock", None]},
        "measurements": {"type": "array", "items": MEASUREMENT},
    }, additional=True))

S["run_meta"] = schema(
    "run_meta", "run_meta.json (verdict engine input; IFARLAB)",
    "Run facts the verdict engine needs besides requirements, manifest and metrics: exit code, assertion "
    "outcome per function (from junit.xml), evidence and reset state, crash/timeout flags and the "
    "environment identity copied from env.json.",
    obj(["schema_version", "run_id", "test_case_id", "exit_code", "evidence_complete", "junit",
         "verification_level"], {
        "schema_version": SV,
        "run_id": ID["run_id"],
        "test_case_id": {"anyOf": [ID["test_case_id"], {"type": "null"}]},
        "exit_code": {"type": ["integer", "null"], "description": "null = container never started"},
        "timed_out": {"type": "boolean", "description": "600 s run limit hit"},
        "twin_crashed": {"type": "boolean", "description": "twin went down during the test window"},
        "evidence_complete": {"type": "boolean"},
        "evidence_problems": {"type": "array", "items": {"type": "string"}},
        "infrastructure_problems": {"type": "array", "items": {"type": "string"},
                                    "description": "why the run could not start (SUT install, twin_config ...)"},
        "reset_status": {"enum": ["already_home", "homed", "failed", "stack_down", "timeout", None]},
        "junit": {"type": "object",
                  "additionalProperties": {"enum": ["passed", "failed", "error", "skipped"]}},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "finished_at": TIMESTAMP_OR_NULL,
        "sut": SUT_REF_OR_NULL,
        "twin_config": TWIN_REF,
        "harness_image_digest": IMAGE_DIGEST,
        "seeds": SEEDS,
        "verification_level": VERIFICATION_LEVEL,
        "mutant_id": dict(ID["mutant_id"], description="set for a run on a mutant SUT version (decision 25)"),
    }))

REQ_VERDICT = obj(["requirement_id", "version", "status", "reason", "test_cases"], {
    "requirement_id": ID["requirement_id"],
    "version": {"type": ["string", "null"]},
    "status": {"enum": ["PASS", "FAIL", "NOT_VERIFIED", "NOT_COVERED", "STALE"]},
    "reason": {"type": "string"},
    "priority": {"enum": ["mandatory", "desired", None], "description": "copied from requirements.json"},
    "type": {"enum": ["functional", "non_functional", None], "description": "copied from requirements.json"},
    "sut_version": {"type": ["string", "null"]},
    "verification_level": VERIFICATION_LEVEL,
    "test_cases": {"type": "array", "items": obj(
        ["test_case_id", "run_id", "verdict", "fail_cause", "outcome", "outcome_fail_cause", "stale"], {
            "test_case_id": ID["test_case_id"], "test_case_version": {"type": ["string", "null"]},
            "run_id": ID["run_id"],
            "submission_id": {"anyOf": [ID["submission_id"], {"type": "null"}]},
            "verdict": {"enum": ["PASS", "FAIL", "INCONCLUSIVE"]},
            "fail_cause": FAIL_CAUSE_OR_NULL, "stale": {"type": "boolean"},
            "outcome": {"enum": ["PASS", "FAIL", "INCONCLUSIVE"],
                        "description": "this requirement's outcome in the run: its own acceptance criteria and the "
                                       "shared checks (code quality, general rules, reset, oracle, assertion)"},
            "outcome_fail_cause": FAIL_CAUSE_OR_NULL,
            "stale_reasons": {"type": "array", "items": {"type": "string"}},
        })},
})

S["verdict"] = schema(
    "verdict", "verdict.json (IFARLAB verdict engine, one per run = one test case)",
    "Status fields are kept apart (admission, validity, code_quality, assertion, robot_evaluation, verdict, "
    "fail_cause, verification_level). inputs holds the sha256 of the engine inputs so ASRLab can recompute. "
    "A legacy run without manifest has verdict null and no requirement link.",
    obj(["schema_version", "engine_version", "rule_set_version", "run_id", "submission_id", "test_case_id",
         "manifest", "admission", "validity", "validity_reasons", "code_quality", "assertion",
         "robot_evaluation", "verdict", "contradiction", "fail_cause", "verification_level", "sut_version",
         "twin_config_sha256", "seeds", "inputs", "checks", "evidence", "reason", "requirements"], {
        "schema_version": SV,
        "engine_version": {"type": "string"},
        "rule_set_version": {"type": "string"},
        "run_id": ID["run_id"],
        "submission_id": {"anyOf": [ID["submission_id"], {"type": "null"}]},
        "test_case_id": {"anyOf": [ID["test_case_id"], {"type": "null"}]},
        "test_case_version": {"type": ["string", "null"]},
        "function": {"type": ["string", "null"]},
        "scenario_id": {"anyOf": [ID["scenario_id"], {"type": "null"}]},
        "expected_outcome": {"enum": ["reach", "reject", "accept", None]},
        "linked_requirements": {"type": "array", "items": ID["requirement_id"]},
        "requirement_versions": {"type": "object", "additionalProperties": {"type": ["string", "null"]}},
        "requirements_set_version": {"type": ["string", "null"]},
        "contract_sha256": SHA256_OR_NULL,
        "manifest": {"type": "boolean"},
        "admission": {"const": "ACCEPTED"},
        "validity": {"enum": ["VALID", "INCONCLUSIVE"]},
        "validity_reasons": {"type": "array", "items": {"type": "string"}},
        "code_quality": {"enum": ["pass", "fail", None]},
        "assertion": {"enum": ["PASS", "FAIL", None]},
        "junit_outcome": {"enum": ["passed", "failed", "error", "skipped", "missing", None]},
        "robot_evaluation": {"enum": ["PASS", "FAIL", None]},
        "verdict": {"enum": ["PASS", "FAIL", "INCONCLUSIVE", None]},
        "contradiction": {"type": "boolean"},
        "fail_cause": FAIL_CAUSE_OR_NULL,
        "reset_status": {"enum": ["already_home", "homed", "failed", "stack_down", "timeout", None]},
        "verification_level": VERIFICATION_LEVEL,
        "sut_version": {"type": ["string", "null"]},
        "sut": SUT_REF_OR_NULL,
        "twin_config_version": {"type": ["string", "null"]},
        "twin_config_sha256": SHA256_OR_NULL,
        "harness_image_digest": IMAGE_DIGEST,
        "seeds": SEEDS,
        "finished_at": TIMESTAMP_OR_NULL,
        "inputs": obj([], {k: SHA256_OR_NULL for k in (
            "requirements_sha256", "manifest_sha256", "metrics_sha256", "run_meta_sha256")}),
        "checks": {"type": "array", "items": CHECK},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
        "mutant_id": {"anyOf": [ID["mutant_id"], {"type": "null"}],
                      "description": "engine >= 2.6.0: a mutant run (decision 25) has no requirement decision "
                                     "and never counts for a requirement, regression, ratio or release candidate"},
        "requirements": {"type": "array", "items": REQ_VERDICT},
    }))

RATIO_KEYS = ["requirements_total", "covered", "passed", "coverage", "verification",
              "acceptance_total", "acceptance_checked", "acceptance_coverage"]
RATIO_PROPS = {k: {"type": ["number", "null"]} for k in RATIO_KEYS}
RATIO_BLOCK = obj(RATIO_KEYS, RATIO_PROPS)

S["requirement_report"] = schema(
    "requirement_report", "Requirement report (verdict engine requirement_report())",
    "Requirement decisions of one SUT version from the latest run of every test case, regressions against "
    "the previous version (FIX-04) and the coverage ratios. Produced by IFARLAB's index and recomputable by "
    "ASRLab from the verdict.json files.",
    obj(["schema_version", "engine_version", "sut_version", "verification_level", "requirements", "regressions",
         "ratios"], {
        "schema_version": SV,
        "engine_version": {"type": "string"},
        "sut_version": {"type": ["string", "null"]},
        "previous_sut_version": {"type": ["string", "null"]},
        "verification_level": VERIFICATION_LEVEL,
        "requirements_set_version": ID["requirements_set_version"],
        "previous_sets": {"type": "object", "description": "runs of earlier QCR sets (history; not counted)",
                          "additionalProperties": obj(["runs", "test_cases", "verdicts"], {
                              "runs": {"type": "integer"}, "test_cases": {"type": "array", "items": {"type": "string"}},
                              "verdicts": {"type": "object", "additionalProperties": {"type": "integer"}}})},
        "requirements": {"type": "array", "items": REQ_VERDICT},
        "regressions": {"type": "array", "items": obj(["requirement_id", "previous_status", "status", "reason"], {
            "requirement_id": ID["requirement_id"], "previous_status": {"const": "PASS"},
            "status": {"const": "FAIL"}, "reason": {"type": "string"}})},
        "ratios": obj(RATIO_KEYS, dict(RATIO_PROPS, by_type=obj(["functional", "non_functional"], {
            "functional": RATIO_BLOCK, "non_functional": RATIO_BLOCK},
            description="design section 6: separate denominators for functional and non-functional QCRs"))),
        "all_requirements_met": obj(["targets", "by_type", "met"], {
            "targets": obj(["functional", "non_functional"], {
                "functional": {"type": ["number", "null"]}, "non_functional": {"type": ["number", "null"]}}),
            "by_type": {"type": "object", "additionalProperties": obj(["target", "coverage", "verification", "met"], {
                "target": {"type": ["number", "null"]}, "coverage": {"type": ["number", "null"]},
                "verification": {"type": ["number", "null"]}, "met": {"type": ["boolean", "null"]},
                "note": {"type": "string"}})},
            "met": {"type": "boolean"},
        }, description="present when the query gives targets (report configuration, NOT the rule set): "
                       "every type meets its target for coverage and verification. Separate from "
                       "release_candidate_exit."),
        "set_problems": {"type": "array", "items": {"type": "string"},
                         "description": "problems that make the QCR set invalid (e.g. a QCR without priority)"},
        "mandatory_without_test_case": {"type": "array", "items": ID["requirement_id"],
                                        "description": "GEN-01: mandatory QCRs with no test case run (NOT_COVERED)"},
        "release_candidate_exit": obj(
            ["requirement_coverage_100", "acceptance_coverage_100", "mandatory_all_pass", "mandatory_not_pass",
             "desired_not_pass", "blocking", "met"], {
                "requirement_coverage_100": {"type": "boolean"},
                "acceptance_coverage_100": {"type": "boolean"},
                "mandatory_all_pass": {"type": "boolean"},
                "mandatory_not_pass": {"type": "array", "items": obj(["requirement_id", "status"], {
                    "requirement_id": ID["requirement_id"], "status": {"type": "string"}})},
                "desired_not_pass": {"type": "array", "items": obj(["requirement_id", "status"], {
                    "requirement_id": ID["requirement_id"], "status": {"type": "string"}}),
                    "description": "reported, never blocking"},
                "blocking": {"type": "array", "items": {"type": "string"}},
                "met": {"type": "boolean"},
            }, description="REL-01 exit criterion: requirement and acceptance coverage 100 % and every mandatory "
                           "QCR PASS. Separate from the 'all requirements met' targets (report configuration)."),
    }))

FILE_HASH = obj(["name", "sha256"], {"name": {"type": "string"}, "sha256": SHA256})
S["result"] = schema(
    "result", "result.json (inside the result package; IFARLAB -> ASRLab)",
    "Result of one run (kind result) or of a rejected submission (kind rejected). files lists the sha256 of "
    "every other file in the package; ASRLab verifies them before import and imports a run_id only once. "
    "robot.mcap stays at IFARLAB; evidence[] gives its path and sha256.",
    {"type": "object",
     "required": ["schema_version", "kind", "package", "submission_id", "admission", "files"],
     "properties": {
         "schema_version": SV,
         "kind": {"enum": ["result", "rejected"]},
         "package": ID["package"],
         "submission_id": ID["submission_id"],
         "run_id": {"anyOf": [ID["run_id"], {"type": "null"}]},
         "admission": {"enum": ["ACCEPTED", "REJECTED"]},
         "rejection": obj(["reasons", "checks"], {
             "reasons": {"type": "array", "minItems": 1, "items": {"type": "string"}},
             "checks": {"type": "array", "items": obj(["check", "passed"], {
                 "check": {"type": "string"}, "passed": {"type": "boolean"}, "detail": {"type": "string"}})},
             "code_sha256": SHA256_OR_NULL, "checked_at": TIMESTAMP}),
         "rule_set_version": {"type": "string"},
         "test_case": {"type": "object"},
         "requirements": {"type": "array", "items": REQ_VERDICT},
         "sut": SUT_REF_OR_NULL,
         "twin_config_sha256": SHA256_OR_NULL,
         "verification_level": VERIFICATION_LEVEL,
         "run": {"type": "object"},
         "generation": {"type": "object"},
         "files": {"type": "array", "items": FILE_HASH},
         "evidence": {"type": "array", "items": obj(["path", "sha256", "in_package"], {
             "path": {"type": "string"}, "sha256": SHA256, "size_bytes": {"type": "integer"},
             "in_package": {"type": "boolean"}})},
     },
     "additionalProperties": False,
     "allOf": [
         {"if": {"properties": {"kind": {"const": "rejected"}}},
          "then": {"required": ["rejection"], "properties": {"admission": {"const": "REJECTED"},
                                                              "run_id": {"type": "null"},
                                                              "package": {"pattern": "__REJECTED\\.result\\.tar$"}}}},
         {"if": {"properties": {"kind": {"const": "result"}}},
          "then": {"required": ["run_id", "rule_set_version", "test_case", "requirements", "sut",
                                "twin_config_sha256", "verification_level", "run", "evidence"],
                   "properties": {"admission": {"const": "ACCEPTED"}}}},
     ]})

S["delivery"] = schema(
    "delivery", "delivery.json (IFARLAB; the only mutable file of a run folder)",
    "Delivery state of a result package, independent of the verdict. Re-delivery sends the same file under "
    "the same name and never re-runs the test.",
    obj(["schema_version", "package", "status", "attempts"], {
        "schema_version": SV,
        "run_id": {"anyOf": [ID["run_id"], {"type": "null"}]},
        "submission_id": ID["submission_id"],
        "package": ID["package"],
        "package_sha256": SHA256,
        "status": {"enum": ["pending", "sent", "acknowledged", "failed"]},
        "attempts": {"type": "integer", "minimum": 0},
        "target": {"type": ["string", "null"]},
        "error": {"type": ["string", "null"]},
        "note": {"type": ["string", "null"]},
        "updated_at": TIMESTAMP,
    }, additional=True))

# --- real cell (phase 3: schemas only, decision 18; not used yet)
S["twin_fidelity"] = schema(
    "twin_fidelity", "twin_fidelity.json (IFARLAB; real cell phase, not used yet)",
    "Same reference motion set run on the real UR10e and in the twin; per-metric deviation and limits.",
    obj(["schema_version", "twin_config_sha256", "reference_set_version", "date", "deviations", "within_limits"], {
        "schema_version": SV,
        "twin_config_version": ID["twin_config_version"],
        "twin_config_sha256": SHA256,
        "reference_set_version": {"type": "string"},
        "date": TIMESTAMP,
        "twin_run_ids": {"type": "array", "items": ID["run_id"]},
        "physical_run_ids": {"type": "array", "items": ID["run_id"]},
        "deviations": {"type": "array", "items": obj(["metric", "twin", "physical", "deviation", "limit", "within"], {
            "metric": ID["metric"], "twin": {"type": "number"}, "physical": {"type": "number"},
            "deviation": {"type": "number"}, "limit": {"type": "number"}, "within": {"type": "boolean"}})},
        "within_limits": {"type": "boolean"},
    }))

S["deployment"] = schema(
    "deployment", "deployment.json (IFARLAB; real cell phase, not used yet)",
    "One installation (or rollback) of a SUT version in the real cell. Append-only chain.",
    obj(["schema_version", "deployment_id", "cell", "sut", "promotion_id", "date", "action", "status"], {
        "schema_version": SV,
        "deployment_id": ID["deployment_id"],
        "cell": {"type": "string"},
        "sut": SUT_REF,
        "promotion_id": {"anyOf": [ID["promotion_id"], {"type": "null"}]},
        "date": TIMESTAMP,
        "action": {"enum": ["install", "rollback"]},
        "previous_deployment_id": {"anyOf": [ID["deployment_id"], {"type": "null"}]},
        "status": {"enum": ["planned", "installed", "verified", "rolled_back", "failed"]},
        "twin_fidelity_sha256": SHA256_OR_NULL,
    }))

# --- ASRLab records: identity and link fields only (content agreed with ASRLab later)
S["defect"] = schema(
    "defect", "defect.json (ASRLab STLC Manager)",
    "Identity and link fields only; IFARLAB stores and indexes it.",
    obj(["defect_id", "sut_version", "requirement_id", "test_case_id", "run_id", "fail_cause", "status"], {
        "schema_version": SV, "defect_id": ID["defect_id"], "sut_version": ID["sut_version"],
        "requirement_id": ID["requirement_id"], "test_case_id": ID["test_case_id"], "run_id": ID["run_id"],
        "scenario_id": ID["scenario_id"], "fail_cause": {"const": "sut"},
        "severity": {"enum": ["critical", "high", "medium", "low"]},
        "symptom": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}},
        "proposed_patch": ID["patch_id"], "status": {"enum": ["open", "fixed", "closed", "rejected"]},
    }, additional=True))
S["patch"] = schema(
    "patch", "patch.json (ASRLab STLC Manager)", "Identity and link fields only.",
    obj(["patch_id", "defect_id", "status"], {
        "schema_version": SV, "patch_id": ID["patch_id"], "defect_id": ID["defect_id"],
        "status": {"enum": ["proposed", "approved", "rejected", "applied"]},
        "approved_by": {"type": ["string", "null"]}, "applied_in_version": {"anyOf": [ID["sut_version"], {"type": "null"}]},
    }, additional=True))
S["rc_report"] = schema(
    "rc_report", "rc_report.json (ASRLab STLC Manager)", "Identity and link fields only.",
    obj(["rc_id", "sut_version"], {
        "schema_version": SV, "rc_id": ID["rc_id"], "sut_version": ID["sut_version"],
        "run_ids": {"type": "array", "items": ID["run_id"]},
        "closed_defects": {"type": "array", "items": ID["defect_id"]},
        "twin_fidelity_sha256": SHA256_OR_NULL,
    }, additional=True))
S["promotion"] = schema(
    "promotion", "promotion.json (ASRLab engineer)", "Identity and link fields only.",
    obj(["promotion_id", "rc_id", "rc_report_sha256", "approved_by", "date"], {
        "schema_version": SV, "promotion_id": ID["promotion_id"], "rc_id": ID["rc_id"],
        "rc_report_sha256": SHA256, "approved_by": {"type": "string", "minLength": 1}, "date": TIMESTAMP,
    }, additional=True))


def render():
    return {name + ".schema.json": json.dumps(doc, indent=2, ensure_ascii=False) + "\n" for name, doc in S.items()}


def main():
    os.makedirs(OUT, exist_ok=True)
    files = render()
    for fn, text in files.items():
        with open(os.path.join(OUT, fn), "w", encoding="utf-8") as f:
            f.write(text)
    stale = sorted(set(os.listdir(OUT)) - set(files))
    for fn in stale:
        os.remove(os.path.join(OUT, fn))
    print("wrote %d schemas%s" % (len(files), (", removed " + ", ".join(stale)) if stale else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
