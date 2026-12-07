"""IP2 measurement: 16 identical deterministic motions (REF_001: home -> intermediate_point,
Pilz PTP, scaling 0.1, ~17 s) run as 16 test case runs on 16 twins at the same time."""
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


def ptp(controller):
    m = controller.moveit2
    m.pipeline_id = "pilz_industrial_motion_planner"
    m.planner_id = "PTP"
    m.max_velocity = 0.1
    m.max_acceleration = 0.5
    m.allowed_planning_time = 3.0
    m.num_planning_attempts = 10
    assert controller.move_to_joint_angles(INTER, synchronous=True) is True


def test_ref_101_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_102_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_103_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_104_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_105_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_106_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_107_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_108_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_109_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_110_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_111_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_112_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_113_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_114_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_115_home_to_intermediate_ptp(controller):
    ptp(controller)


def test_ref_116_home_to_intermediate_ptp(controller):
    ptp(controller)
