"""IFARLAB acceptance test (Gorev 7): a verified pose reached at a lowered velocity
scaling so the trajectory takes longer than NFR-001's 20 s. Expected verdict: FAIL
with reason "NFR-001: trajectory_duration_s ... > 20 s"; the test's own assertion
passes (it does not check the duration), so contradiction = true."""
import pytest
import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController


@pytest.fixture(scope="module")
def controller():
    rclpy.init()
    try:
        yield CollisionAwareRobotController()
    finally:
        rclpy.shutdown()


def test_motion_004_pose3_left_slow(controller):
    """MOTION_004 at velocity scaling 0.03 (inside (0, 1])."""
    target = [1.0, 0.60319, -2.05478, -0.9334, -0.22846, 0.96028, 1.5708]
    controller.moveit2.max_velocity = 0.03
    controller.moveit2.allowed_planning_time = 3.0
    controller.moveit2.num_planning_attempts = 10
    assert controller.move_to_joint_angles(target, synchronous=True) is True
