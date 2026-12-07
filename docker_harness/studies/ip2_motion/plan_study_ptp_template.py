"""IP2 planning study 2: Pilz PTP (legacy run, no verdict): how often does MoveIt return a VALID plan
from home to TARGET_NAME, per planning time / attempts, and how long is the planned
trajectory per velocity scaling. Plans only; nothing is executed. One JSON line per plan."""
import json
import time

import rclpy

from sim_robot_joint_goal import CollisionAwareRobotController

TARGET_NAME = "__NAME__"
TARGET = __TARGET__
SETTINGS = [(3.0, 1)]   # Pilz PTP is deterministic: one attempt
TRIALS = 10


def main():
    rclpy.init()
    c = CollisionAwareRobotController()
    m = c.moveit2
    m.pipeline_id = "pilz_industrial_motion_planner"
    m.planner_id = "PTP"
    t0 = time.time()
    while m.joint_state is None and time.time() - t0 < 20:
        rclpy.spin_once(c, timeout_sec=0.1)
    for pt, att in SETTINGS:
        for scaling in (0.05, 0.1, 0.3):
            for i in range(TRIALS):
                m.allowed_planning_time = pt
                m.num_planning_attempts = att
                m.max_velocity = scaling
                m.max_acceleration = 0.5
                ts = time.time()
                traj = m.plan(joint_positions=TARGET)
                dt = time.time() - ts
                dur = None
                if traj is not None and traj.points:
                    last = traj.points[-1].time_from_start
                    dur = last.sec + last.nanosec * 1e-9
                print("STUDY " + json.dumps({"target": TARGET_NAME, "plan_time": pt, "attempts": att,
                                            "scaling": scaling, "trial": i, "planner": "pilz_ptp", "ok": traj is not None,
                                            "planned_s": dur, "wall_plan_s": round(dt, 3)}), flush=True)
    c.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
