import time

import pytest
import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController


@pytest.fixture(scope="module")
def controller():
    """Create a controller connected only to the approved /sim interfaces."""
    rclpy.init()
    try:
        yield CollisionAwareRobotController()
    finally:
        rclpy.shutdown()


def assert_final_joint_state(controller, target):
    """Verify the observable /sim joint state after synchronous execution."""
    deadline = time.monotonic() + 5.0
    state = None
    while time.monotonic() < deadline:
        rclpy.spin_once(controller, timeout_sec=0.1)
        state = controller.moveit2.joint_state
        if state is not None and len(state.name) == len(target):
            break
    assert state is not None, "No /sim joint state was observed after motion"
    observed = dict(zip(state.name, state.position))
    ordered = [observed[name] for name in controller.moveit2.joint_names]
    tolerances = [0.005] + [0.01] * 6
    assert all(
        abs(actual - expected) <= tolerance
        for actual, expected, tolerance in zip(ordered, target, tolerances)
    ), f"Final joint state {ordered!r} did not match target {target!r}"


def test_motion_004_pose3_left(controller):
    """MOTION_004; FR-003/NFR-001; execute and observe an approved /sim target."""
    target = [1.0, 0.60319, -2.05478, -0.9334, -0.22846, 0.96028, 1.5708]
    # The default 0.5 s OMPL window is intentionally fast but can reject a
    # previously verified target stochastically. This changes planning effort
    # only; velocity, acceleration, collision checking and target stay intact.
    controller.moveit2.allowed_planning_time = 3.0
    controller.moveit2.num_planning_attempts = 10
    assert controller.move_to_joint_angles(target, synchronous=True) is True
    assert_final_joint_state(controller, target)
