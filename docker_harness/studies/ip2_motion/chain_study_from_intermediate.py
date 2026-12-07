"""IP2 planning study 3 (legacy run): from intermediate_point (reached by a Pilz PTP motion
that is executed), how often is a plan to each target valid -- OMPL x5 and Pilz PTP x1.
Plans only for the targets; the robot then returns home by PTP."""
import json
import time

import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController

INTER = [1.0, 0.59987, -0.96761, -2.13105, -0.04136, 1.06448, 0.0]
HOME = [1.0, 0.0, -1.5708, 0.0, -1.5708, 0.0, 0.0]
TARGETS = {
 "pose2_joints_left": [
  1.0,
  -0.3379,
  -2.14134,
  -0.90408,
  -0.04381,
  2.03209,
  1.5708
 ],
 "pose3_joints_left": [
  1.0,
  0.60319,
  -2.05478,
  -0.9334,
  -0.22846,
  0.96028,
  1.5708
 ],
 "pose5_joints_left": [
  1.0,
  0.80791,
  -2.60735,
  -1.77657,
  1.24756,
  0.85608,
  1.5708
 ],
 "pose6_joints_left": [
  1.0,
  -0.41399,
  -2.59391,
  -1.84411,
  1.2247,
  1.94517,
  1.5708
 ],
 "vr_middle": [
  1.9,
  -0.26861,
  -2.04465,
  -1.44566,
  0.35221,
  1.9333,
  1.5708
 ],
 "vl_middle": [
  0.055,
  0.4393,
  -2.15635,
  -1.0636,
  0.27803,
  1.07774,
  -1.5708
 ],
 "below_intermediate_point": [
  1.0,
  1.09275,
  -2.54923,
  -2.10557,
  1.52332,
  0.57125,
  0.0
 ],
 "pose2_joints_downwards": [
  1.0,
  -0.3379,
  -2.14134,
  -0.90408,
  -0.04381,
  2.03209,
  0.0
 ]
}


def setp(m, pipeline, planner, scaling=0.1):
    m.pipeline_id = pipeline
    m.planner_id = planner
    m.max_velocity = scaling
    m.max_acceleration = 0.5
    m.allowed_planning_time = 3.0
    m.num_planning_attempts = 10


def main():
    rclpy.init()
    c = CollisionAwareRobotController()
    m = c.moveit2
    t0 = time.time()
    while m.joint_state is None and time.time() - t0 < 20:
        rclpy.spin_once(c, timeout_sec=0.1)
    setp(m, "pilz_industrial_motion_planner", "PTP", 0.3)
    ok = c.move_to_joint_angles(INTER, synchronous=True)
    print("STUDY3 " + json.dumps({"step": "home->intermediate PTP 0.3", "ok": bool(ok)}), flush=True)
    for name, q in TARGETS.items():
        for planner, pipe, n in (("RRTConnectkConfigDefault", "ompl", 5), ("PTP", "pilz_industrial_motion_planner", 1)):
            for i in range(n):
                setp(m, pipe, planner)
                traj = m.plan(joint_positions=q)
                dur = None
                if traj is not None and traj.points:
                    last = traj.points[-1].time_from_start
                    dur = last.sec + last.nanosec * 1e-9
                print("STUDY3 " + json.dumps({"target": name, "planner": planner, "trial": i, "ok": traj is not None,
                                             "planned_s_at_0.1": dur}), flush=True)
    setp(m, "pilz_industrial_motion_planner", "PTP", 0.3)
    print("STUDY3 " + json.dumps({"step": "intermediate->home PTP 0.3", "ok": bool(c.move_to_joint_angles(HOME, synchronous=True))}), flush=True)
    c.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
