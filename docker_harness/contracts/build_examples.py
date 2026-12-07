#!/usr/bin/env python3
"""Writes contracts/examples/*.example.json: one valid example per schema.

The run-related examples are copied from test vector 01 (the 23.4 s scenario) and the
AT-02 requirement vector, the others are written here. Rerun after build_vectors.py.
"""
import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import json, sys, hashlib, copy
sys.path.insert(0, "../stlc_trace"); import verdict_engine as ve
V="vectors/test_case/01_first_acceptance_23_4s"
L=lambda p: json.load(open(p))
h=lambda t: hashlib.sha256(t.encode()).hexdigest()
ex={}
ex["requirements"]=L(V+"/requirements.json")
ex["manifest"]=L(V+"/manifest.json"); ex["manifest"]["original_filename"]="S-2026-11-21-0003__MOTION_004__pose3_left.py"
ex["metrics"]=L(V+"/metrics.json"); ex["run_meta"]=L(V+"/run_meta.json"); ex["verdict"]=L(V+"/expected_verdict.json")
ex["requirement_report"]=L("vectors/requirement/13_at02_regression_injected_fault/expected_report.json")
sut=ex["manifest"]["sut"]; twin=ex["run_meta"]["twin_config"]; img=ex["run_meta"]["harness_image_digest"]
ex["sut_release"]={"schema_version":"1.0","sut_id":"IFARLAB-QC","version":"1.0.0","commit":None,
 "source_sha256":sut["source_sha256"],"source_archive":"IFARLAB-QC-1.0.0.tar.gz","requirements_set_version":"QCR-2026-11-19",
 "build":{"image":None,"image_digest":None},"previous_version":None,"fixes":[],
 "packages":[{"name":"my_robot_cell_control","role":"sut","language":"Python, C++","sha256":h("pkg1")},
             {"name":"sim_ifarlab_moveit_config","role":"sut","language":"config","sha256":h("pkg2")},
             {"name":"gz_ros2_control","role":"pinned_dependency","language":"C++","sha256":h("pkg3")}],
 "released_at":"2026-11-20T17:00:00+03:00"}
ex["scenario_catalog"]={"schema_version":"1.0","catalog_version":"SC-CAT-0.1","scenarios":[
 {"scenario_id":"SC-016","description":"good part","part_model":"door_panel_v1","condition":"good",
  "ground_truth":{"inspection_decision":"accept","defect_type":None}},
 {"scenario_id":"SC-017","description":"2 mm scratch","part_model":"door_panel_v1","condition":"defective",
  "defect":{"type":"surface_scratch","size_m":0.002,"location":[0.12,0.05,0.0]},
  "variation":{"lighting":"nominal","pose_offset":[0,0,0,0,0,0]},
  "ground_truth":{"inspection_decision":"reject","defect_type":"surface_scratch"}}]}
ex["twin_config"]={"schema_version":"1.0","twin_config_version":"TWIN-1.0.0","twin_config_sha256":twin["sha256"],
 "created_at":"2026-11-23T12:00:00+03:00","sut":sut,
 "files":[{"path":"mobile_manipulator_description/worlds/ifarlab.sdf","package":"mobile_manipulator_description","role":"world","sha256":h("w")},
          {"path":"sim_ifarlab_moveit_config/config/whole_cell_sim.srdf","package":"sim_ifarlab_moveit_config","role":"srdf","sha256":h("s")},
          {"path":"docker_harness/robot_capabilities.json","role":"contract","sha256":ve.__dict__.get("X",h("c"))}],
 "harness_image":{"tag":"ros2-exec-harness:0.3.2","digest":img},
 "pinned_dependencies":[{"name":"gz_ros2_control","version":None,"sha256":h("gz")}],
 "notes":["real cell uses real_ifarlab_moveit_config: OMPL request adapters differ (Fix* adapters only on the real side)"]}
ex["env"]={"schema_version":"1.0","run_id":"R-20261121-0032","submission_id":"S-2026-11-21-0003","test_case_id":"MOTION_004",
 "twin":7,"ros_domain_id":17,"gz_partition":"twin7","container":"stlc-twin7-R-20261121-0032",
 "harness_image":{"tag":"ros2-exec-harness:0.3.2","digest":img},"sut":sut,"twin_config":twin,
 "scenario_catalog_sha256":None,"seeds":{"ompl":42,"gazebo":7},"planner_params":{"planning_time":5.0,"planner_id":"RRTConnectkConfigDefault"},
 "verification_level":"twin","started_at":"2026-11-21T10:04:20+03:00","finished_at":"2026-11-21T10:05:00+03:00",
 "sim_started_s":98.1,"sim_finished_s":131.5,"sim_clock_source":"gz:/world/ifarlab/stats","golden_run_id":None,"exit_code":0}
ex["delivery"]={"schema_version":"1.0","run_id":"R-20261121-0032","submission_id":"S-2026-11-21-0003",
 "package":"S-2026-11-21-0003__R-20261121-0032.result.tar","package_sha256":h("tar"),"status":"pending","attempts":0,
 "target":None,"error":None,"note":"ASRLab inbox not configured","updated_at":"2026-11-21T10:05:02+03:00"}
v=ex["verdict"]
ex["result"]={"schema_version":"1.0","kind":"result","package":"S-2026-11-21-0003__R-20261121-0032.result.tar",
 "submission_id":"S-2026-11-21-0003","run_id":"R-20261121-0032","admission":"ACCEPTED","rule_set_version":"1.0",
 "test_case":{k:v[k] for k in ("test_case_id","function","verdict","fail_cause","contradiction","assertion","robot_evaluation","validity","reason")},
 "requirements":v["requirements"],"sut":sut,"twin_config_sha256":twin["sha256"],"verification_level":"twin",
 "run":{"exit_code":0,"twin":7,"started_at":"2026-11-21T10:04:20+03:00","finished_at":"2026-11-21T10:05:00+03:00"},
 "generation":ex["manifest"]["generation"],
 "files":[{"name":n,"sha256":h(n)} for n in ("verdict.json","metrics.json","junit.xml","coverage.xml")],
 "evidence":[{"path":"runs/R-20261121-0032/robot.mcap","sha256":h("mcap"),"size_bytes":35000000,"in_package":False}]}
ex["result.rejected"]={"schema_version":"1.0","kind":"rejected","package":"S-2026-11-21-0009__REJECTED.result.tar",
 "submission_id":"S-2026-11-21-0009","run_id":None,"admission":"REJECTED",
 "rejection":{"reasons":["code_sha256 mismatch"],"checks":[{"check":"code_sha256","passed":False,"detail":"manifest 9f1c..., file 77ab..."}],
   "code_sha256":h("code"),"checked_at":"2026-11-21T11:00:00+03:00"},"files":[]}
ex["twin_fidelity"]={"schema_version":"1.0","twin_config_version":"TWIN-1.0.0","twin_config_sha256":twin["sha256"],
 "reference_set_version":"REF-0.1","date":"2026-12-01T10:00:00+03:00","twin_run_ids":["R-20261201-0001"],"physical_run_ids":["R-20261201-0002"],
 "deviations":[{"metric":"trajectory_duration_s","twin":18.0,"physical":18.4,"deviation":0.4,"limit":1.0,"within":True}],"within_limits":True}
ex["deployment"]={"schema_version":"1.0","deployment_id":"DEP-2026-0001","cell":"IFARLAB QC cell","sut":sut,"promotion_id":"PRM-2026-0001",
 "date":"2026-12-02T09:00:00+03:00","action":"install","previous_deployment_id":None,"status":"planned","twin_fidelity_sha256":h("tf")}
ex["defect"]={"schema_version":"1.0","defect_id":"D-2026-0007","sut_version":"1.1.0","requirement_id":"QCR-001","test_case_id":"MOTION_004",
 "run_id":"R-20261122-0001","fail_cause":"sut","severity":"high","symptom":"trajectory_duration_s 27.9 > 20 s",
 "evidence":["runs/R-20261122-0001/robot.mcap"],"proposed_patch":"P-2026-0007","status":"open"}
ex["patch"]={"schema_version":"1.0","patch_id":"P-2026-0007","defect_id":"D-2026-0007","status":"applied","approved_by":"engineer","applied_in_version":"1.2.0"}
ex["rc_report"]={"schema_version":"1.0","rc_id":"RC-1.2.0-1","sut_version":"1.2.0","run_ids":["R-20261123-0001"],"closed_defects":["D-2026-0007"],"twin_fidelity_sha256":None}
ex["promotion"]={"schema_version":"1.0","promotion_id":"PRM-2026-0001","rc_id":"RC-1.2.0-1","rc_report_sha256":h("rc"),"approved_by":"engineer","date":"2026-12-01T16:00:00+03:00"}
# K4 (decision 25): a mutant of 1.2.0 and its result (DRAFT schemas, agreed with ASRLab later)
DIFF=("--- a/sim_ifarlab_moveit_config/config/joint_limits.yaml\n+++ b/sim_ifarlab_moveit_config/config/joint_limits.yaml\n"
      "@@ -1,3 +1,3 @@\n default_velocity_scaling_factor: 0.1\n-default_acceleration_scaling_factor: 0.1\n"
      "+default_acceleration_scaling_factor: 0.05\n joint_limits:\n")
base={"sut_id":"IFARLAB-QC","version":"1.2.0","source_sha256":h("IFARLAB-QC 1.2.0 source (example)")}
ex["mutant_request"]={"schema_version":"1.0","mutant_id":"M-2026-0007","base_version":base,
 "mutation_type":"config_parameter","description":"default acceleration scaling halved",
 "diff":{"format":"unified","text":DIFF,"sha256":hashlib.sha256(DIFF.encode()).hexdigest()},
 "test_case_ids":["REF_001","REF_002"],"selection":{"method":"random sample of config_parameter mutants","seed":20261124,"population":40},
 "requested_at":"2026-11-24T10:00:00+03:00","requested_by":"STLC Manager (example)"}
ex["mutant_result"]={"schema_version":"1.0","mutant_id":"M-2026-0007",
 "sut":{"sut_id":"IFARLAB-QC","version":"1.2.0-mut.0007","source_sha256":h("IFARLAB-QC 1.2.0-mut.0007 source (example)")},
 "base_version":"1.2.0","request_sha256":h("request"),"outcome":"killed","killed_by":["R-20261124-0101"],
 "run_ids":["R-20261124-0101","R-20261124-0102"],
 "runs":[{"run_id":"R-20261124-0101","test_case_id":"REF_001","verdict":"FAIL","fail_cause":"sut","reason":"QCR-001: trajectory_duration_s 27.3 > 20 s"},
         {"run_id":"R-20261124-0102","test_case_id":"REF_002","verdict":"PASS","fail_cause":None,"reason":"all checks passed"}],
 "not_run":[],"decided_at":"2026-11-24T10:30:00+03:00","engine_version":ve.ENGINE_VERSION}
ex["sut_release.mutant"]=dict(ex["sut_release"],version="1.2.0-mut.0007",kind="mutant",base_version="1.2.0",
 mutant_id="M-2026-0007",mutation_type="config_parameter",source_sha256=ex["mutant_result"]["sut"]["source_sha256"],
 source_archive="IFARLAB-QC-1.2.0-mut.0007.src.tar.gz",
 mutation={"diff_sha256":ex["mutant_request"]["diff"]["sha256"],"request_sha256":h("request"),"description":"default acceleration scaling halved"})
ex["sut_release"]["kind"]="release"
os.makedirs("examples",exist_ok=True)
for k,d in ex.items():
    open("examples/%s.example.json"%k,"w").write(json.dumps(d,indent=2,ensure_ascii=False,sort_keys=True)+"\n")
print("wrote %d examples" % len(ex))
