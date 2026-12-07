"""Configuration of the IFARLAB traceability pipeline.

Defaults below; override any key in a JSON file given by $STLC_TRACE_CONFIG or,
if that is not set, ~/stlc_runs/stlc_trace.json (created by nobody: optional).
Nested dicts (delivery, camera ...) are merged key by key.
"""
import copy
import json
import os

HOME = os.path.expanduser("~")
HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    # where STLC puts the files today (scp) and where everything is archived
    "inbox": os.path.join(HOME, "stlc_runs"),
    # accepted submissions (code, manifest, admission; one folder per submission_id)
    "submissions_root": os.path.join(HOME, "stlc_runs", "submissions"),
    # registered SUT versions: sut/<sut_id>/<version>/ (sut_release.json + source archive)
    "sut_root": os.path.join(HOME, "stlc_runs", "sut"),
    # persistent run queue (one job = one test case run)
    "queue_path": os.path.join(HOME, "stlc_runs", "queue.sqlite"),
    # scenario catalog (phase 2: inspection); absent = no scenario is known
    "scenario_catalog_path": os.path.join(HOME, "stlc_runs", "scenario_catalog.json"),
    "runs_root": os.path.join(HOME, "stlc_runs", "runs"),
    "rejected_root": os.path.join(HOME, "stlc_runs", "rejected"),
    "index_path": os.path.join(HOME, "stlc_runs", "index.sqlite"),
    "outbox": os.path.join(HOME, "stlc_runs", "outbox"),
    # the current QCR set (owned by the IFARLAB QC team, decision 3) and the
    # immutable copies of every set version ever seen
    "requirements_path": os.path.join(HOME, "stlc_runs", "requirements.json"),
    "requirements_archive": os.path.join(HOME, "stlc_runs", "requirements"),
    "contract_path": os.path.join(HARNESS, "robot_capabilities.json"),
    "validator_path": os.path.join(HARNESS, "validate_generated.py"),
    "schemas_dir": os.path.join(HARNESS, "contracts", "schemas"),
    "rule_sets_path": os.path.join(HARNESS, "contracts", "rule_sets.json"),
    # The SUT (2026-11-23 decision): the packages that run in the twin. Upstream forks
    # the twin needs are pinned dependencies (hash recorded, no coverage / mutation).
    # Paths are relative to src_root.
    "src_root": os.path.dirname(HARNESS),
    "sut": {
        "sut_id": "IFARLAB-QC",
        "packages": {
            "my_robot_cell_control": "Universal_Robots_ROS2_Tutorials/my_robot_cell/my_robot_cell_control",
            "my_robot_cell_description": "Universal_Robots_ROS2_Tutorials/my_robot_cell/my_robot_cell_description",
            "my_robot_cell_gz": "Universal_Robots_ROS2_Tutorials/my_robot_cell/my_robot_cell_gz",
            "mobile_manipulator_description": "mobile_manipulator_description",
            "ur_description": "Universal_Robots_ROS2_Description",
            "rs005l_description": "rs005l_description",
            "sim_ifarlab_moveit_config": "sim_ifarlab_moveit_config",
            "conveyorbelt_gz": "IFRA_ConveyorBelt/conveyorbelt_gz",
            "conveyorbelt_msgs": "IFRA_ConveyorBelt/conveyorbelt_msgs",
            "ros2_conveyorbelt": "IFRA_ConveyorBelt/ros2_conveyorbelt",
        },
        "pinned_dependencies": {
            "gz_ros2_control": "gz_ros2_control/gz_ros2_control",
            "ros_gz_sim": "ros_gz/ros_gz_sim",
            "ros_gz_bridge": "ros_gz/ros_gz_bridge",
            "ros_gz_interfaces": "ros_gz/ros_gz_interfaces",
        },
        # EXE-06: the IFARLAB Python packages whose code coverage is measured (upstream forks
        # ur_description and conveyorbelt_* are SUT packages but not measured)
        "coverage_packages": ["my_robot_cell_control", "my_robot_cell_description", "my_robot_cell_gz",
                              "mobile_manipulator_description", "rs005l_description", "sim_ifarlab_moveit_config"],
        # never part of a source archive
        "exclude_dirs": [".git", "__pycache__", "build", "install", "log"],
    },
    "rule_set_version": "1.0",
    # Approved test case prefixes (IFARLAB decision 2026-11-25; task doc 2.1: the list is ASRLab's,
    # agreed for the joint test). A test case with another prefix is REJECTED at admission.
    # None or [] = no prefix check.
    "allowed_test_case_prefixes": ["REF", "MOTION"],
    # Report targets (design section 6, MATISSE KPI 3.4; advisor confirmation pending, 10.8):
    # "all requirements met" is said only when functional QCRs reach 100 % and non-functional
    # QCRs 80 % (coverage and verification, each type with its own denominator). These are
    # REPORT configuration, deliberately NOT in contracts/rule_sets.json: they are not decision
    # rules, and a rule set change would make every decision STALE. The release candidate exit
    # criterion (coverage 100 % and every mandatory QCR PASS) is separate and not configurable.
    "report_targets": {"functional": 1.0, "non_functional": 0.8},
    # robot evidence
    "recording": {
        "storage": "mcap",
        "topics": [
            "/sim/joint_states",
            "/sim/sim_scaled_joint_trajectory_controller/controller_state",
            "/sim/display_planned_path",
            "/sim/motion_plan_request",
            "/sim/move_action/_action/status",
            "/sim/move_action/_action/feedback",
            "/sim/execute_trajectory/_action/status",
            "/sim/sim_scaled_joint_trajectory_controller/follow_joint_trajectory/_action/status",
            "/sim/sim_scaled_joint_trajectory_controller/joint_trajectory",
            "/sim/trajectory_execution_event",
            "/sim/collision_object",
            "/sim/attached_collision_object",
            "/sim/kawasaki_controller/controller_state",
            "/sim/ota_base_controller/odom",
            "/CONVEYORSTATE",
            "/clock",
            "/rosout",
            "/stlc/collision_check",
        ],
        "start_timeout_s": 30,   # 16 runs starting together: 15 s was too short (23 Nov)
        "stop_timeout_s": 20,
    },
    "collision_monitor_hz": 10.0,
    # result delivery to ASRLab (scp). host None = not configured yet: the package
    # is only exported to the local outbox and delivery.json stays "pending".
    "delivery": {
        "host": None,
        "user": None,
        "port": 22,
        "identity_file": None,
        "remote_dir": None,
        "sftp_mode": True,          # scp -s: works with an internal-sftp-only account at ASRLab
        "max_attempts": 5,
        "backoff_s": [30, 60, 120, 300, 600],
        "connect_timeout_s": 15,
    },
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path=None):
    path = path or os.environ.get("STLC_TRACE_CONFIG") or os.path.join(HOME, "stlc_runs", "stlc_trace.json")
    cfg = copy.deepcopy(DEFAULTS)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg = _merge(cfg, json.load(f))
        cfg["_config_path"] = os.path.abspath(path)
    for k in ("inbox", "runs_root", "rejected_root", "index_path", "outbox", "requirements_path",
              "requirements_archive", "contract_path", "validator_path", "submissions_root", "sut_root",
              "queue_path", "scenario_catalog_path", "src_root"):
        cfg[k] = os.path.expanduser(cfg[k])
    return cfg
