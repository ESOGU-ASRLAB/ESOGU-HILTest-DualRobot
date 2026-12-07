#!/usr/bin/env python3
"""MoveIt collision monitor of one run, on the host, outside the test container.

Runs in the twin's ROS domain while the test (and the reset) runs. At --hz it
asks /sim/check_state_validity whether the UR10e's *current* state (latest
/sim/joint_states) is valid in move_group's planning scene, and records every
answer (valid, contact pairs, joint state stamp) to a JSONL file and to the topic
/stlc/collision_check (std_msgs/String, JSON) so the answers are also in robot.mcap.

collision_count is derived from these answers only (decision 11). If the service
never answers in a test window, collision_count is "unavailable" -> INCONCLUSIVE;
it is never written as 0.

    collision_monitor.py --out collisions.jsonl [--hz 10]     (stop with SIGINT/SIGTERM)
"""
import argparse
import json
import signal
import sys
import threading
import time

import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data

from moveit_msgs.msg import RobotState
from moveit_msgs.srv import GetStateValidity
from sensor_msgs.msg import JointState
from std_msgs.msg import String

GROUP = "sim_ur10e"
SERVICE = "/sim/check_state_validity"
UR_JOINTS = ["sim_ur10e_base_to_robot_mount", "sim_ur10e_shoulder_pan_joint",
             "sim_ur10e_shoulder_lift_joint", "sim_ur10e_elbow_joint", "sim_ur10e_wrist_1_joint",
             "sim_ur10e_wrist_2_joint", "sim_ur10e_wrist_3_joint"]


class Monitor(Node):
    def __init__(self, out, hz):
        super().__init__("stlc_collision_monitor")
        self.out = open(out, "a", buffering=1)
        self.pub = self.create_publisher(String, "/stlc/collision_check", 10)
        self.cli = self.create_client(GetStateValidity, SERVICE)
        self.latest = None
        self.lock = threading.Lock()
        self.pending = False
        self.create_subscription(JointState, "/sim/joint_states", self.on_js, qos_profile_sensor_data)
        self.create_timer(1.0 / hz, self.tick)
        self.write({"event": "start", "hz": hz, "service": SERVICE, "group": GROUP})

    def write(self, rec):
        rec["wall"] = time.time()
        line = json.dumps(rec, sort_keys=True)
        self.out.write(line + "\n")
        msg = String()
        msg.data = line
        self.pub.publish(msg)

    def on_js(self, msg):
        idx = {n: i for i, n in enumerate(msg.name)}
        if all(j in idx for j in UR_JOINTS):
            with self.lock:
                self.latest = (msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
                               [msg.position[idx[j]] for j in UR_JOINTS])

    def tick(self):
        if self.pending:
            return
        with self.lock:
            latest = self.latest
        if latest is None:
            return
        if not self.cli.service_is_ready():
            self.write({"event": "check", "ok": False, "error": "service not ready"})
            return
        stamp, q = latest
        req = GetStateValidity.Request()
        req.group_name = GROUP
        req.robot_state = RobotState(is_diff=True)
        req.robot_state.joint_state.name = list(UR_JOINTS)
        req.robot_state.joint_state.position = list(q)
        sent = time.time()
        self.pending = True
        fut = self.cli.call_async(req)

        def done(f, stamp=stamp, q=q, sent=sent):
            self.pending = False
            try:
                resp = f.result()
            except Exception as e:  # noqa: BLE001
                self.write({"event": "check", "ok": False, "error": str(e), "sent": sent})
                return
            self.write({"event": "check", "ok": True, "sent": sent, "sim_stamp": stamp,
                        "valid": bool(resp.valid), "q": [round(x, 5) for x in q],
                        "contacts": sorted({"%s|%s" % tuple(sorted((c.contact_body_1, c.contact_body_2)))
                                            for c in resp.contacts})})

        fut.add_done_callback(done)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--hz", type=float, default=10.0)
    a = ap.parse_args()
    rclpy.init()
    node = Monitor(a.out, a.hz)
    ex = MultiThreadedExecutor(num_threads=2)
    ex.add_node(node)
    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    t = threading.Thread(target=ex.spin, daemon=True)
    t.start()
    stop.wait()
    node.write({"event": "stop"})
    node.out.close()
    ex.shutdown(timeout_sec=1.0)
    rclpy.try_shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
