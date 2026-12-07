"""IP2 reference motions (happy path candidates). Every test starts at home (harness reset).
REF_001: home -> intermediate_point, Pilz PTP, velocity scaling 0.1 (deterministic path)
REF_002..005: home -> intermediate_point (Pilz PTP, 0.3), then -> target (OMPL RRTConnect, 0.1)
The planning study (23 Nov) found the direct OMPL plans from home valid only 40-100 % of the time
and direct PTP paths in collision; via intermediate_point the OMPL plans were 5/5 valid."""
import pytest
import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController

INTER = [1.0, 0.59987, -0.96761, -2.13105, -0.04136, 1.06448, 0.0]


@pytest.fixture(scope="module")
def controller():
    rclpy.init()
    try:
        yield CollisionAwareRobotController()
    finally:
        rclpy.shutdown()


def use(m, pipeline, planner, scaling):
    m.pipeline_id = pipeline
    m.planner_id = planner
    m.max_velocity = scaling
    m.max_acceleration = 0.5
    m.allowed_planning_time = 3.0
    m.num_planning_attempts = 10


def via_intermediate(controller, target):
    m = controller.moveit2
    use(m, "pilz_industrial_motion_planner", "PTP", 0.3)
    assert controller.move_to_joint_angles(INTER, synchronous=True) is True
    use(m, "ompl", "RRTConnectkConfigDefault", 0.1)
    assert controller.move_to_joint_angles(target, synchronous=True) is True


def test_ref_001_home_to_intermediate_ptp(controller):
    use(controller.moveit2, "pilz_industrial_motion_planner", "PTP", 0.1)
    assert controller.move_to_joint_angles(INTER, synchronous=True) is True


def test_ref_002_pose3_left_via_intermediate(controller):
    via_intermediate(controller, [1.0, 0.60319, -2.05478, -0.9334, -0.22846, 0.96028, 1.5708])


def test_ref_003_vl_middle_via_intermediate(controller):
    via_intermediate(controller, [0.055, 0.4393, -2.15635, -1.0636, 0.27803, 1.07774, -1.5708])


def test_ref_004_vr_middle_via_intermediate(controller):
    via_intermediate(controller, [1.9, -0.26861, -2.04465, -1.44566, 0.35221, 1.9333, 1.5708])


def test_ref_005_pose2_left_via_intermediate(controller):
    via_intermediate(controller, [1.0, -0.3379, -2.14134, -0.90408, -0.04381, 2.03209, 1.5708])
