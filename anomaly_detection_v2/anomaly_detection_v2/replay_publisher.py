"""
replay_publisher.py
====================
Kaydedilmiş oturumları (stage_a_clean.csv) /joint_states'e canlı akış gibi yayınlar, robot
olmadan dedektörü uçtan uca (ROS dahil) denemek için. Zaman damgaları (header.stamp) KAYITTAKİ
gerçek damgalardır; dedektör yalnız damgaya baktığı için yayın hızı (2 ms zamanlayıcı) sonucu
değiştirmez, ROS zamanlayıcısı biraz yavaş/dalgalı olsa bile.

    ros2 run anomaly_detection_v2 replay_v2 --ros-args -p use_case:=HRC -p max_runs:=2
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import rclpy
from builtin_interfaces.msg import Time
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.node import Node
from sensor_msgs.msg import JointState

JOINTS = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
          "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]


class ReplayPublisher(Node):
    def __init__(self):
        super().__init__("replay_publisher_v2")
        p = self.declare_parameter
        default_csv = Path(__file__).resolve().parent.parent / "dataset_prep" / "data" / "stage_a_clean.csv"
        p("csv", str(default_csv))
        p("topic", "/joint_states")
        p("tf_prefix", "ur10e_")
        p("use_case", "HRC")
        # run_ids: örn. "104255,104905"; boşsa use_case'e uyan ilk max_runs oturum. Tek bir sayı verilirse ROS onu
        # TAMSAYI sanır; dynamic_typing bunu kabul ettirir, aşağıda metne çeviriyoruz.
        self.declare_parameter("run_ids", "", ParameterDescriptor(dynamic_typing=True))
        p("max_runs", 2)
        p("period", 0.002)
        # Alarm yolunu robotsuz denemek için: fault_joint (1-6) ekleminin AKIMINA, fault_from..fault_to
        # örnek aralığında fault_amps [A] eklenir (gerçek bir tork arızasını taklit eder). 0 = kapalı.
        p("fault_joint", 0)
        p("fault_amps", 0.0)
        p("fault_from", 0)
        p("fault_to", 0)
        g = lambda k: self.get_parameter(k).value  # noqa: E731

        cols = (["run_id", "t", "use_case"] + [f"q_{j}" for j in range(1, 7)]
                + [f"qd_{j}" for j in range(1, 7)] + [f"effort_amps_{j}" for j in range(1, 7)])
        self.get_logger().info(f"Okunuyor: {g('csv')} (birkaç on saniye sürebilir)...")
        df = pd.read_csv(g("csv"), usecols=cols)
        if str(g("run_ids")):
            ids = [int(x) for x in str(g("run_ids")).split(",")]
        else:
            sz = df[df.use_case == g("use_case")].groupby("run_id").size()
            ids = list(sz[sz.between(1500, 6000)].index[: int(g("max_runs"))])
        df = df[df.run_id.isin(ids)].sort_values(["run_id", "t"])
        self.get_logger().info(f"Yayınlanacak oturumlar: {ids}  ({len(df):,} örnek)")
        self.t = df["t"].to_numpy()
        self.q = df[[f"q_{j}" for j in range(1, 7)]].to_numpy()
        self.qd = df[[f"qd_{j}" for j in range(1, 7)]].to_numpy()
        self.am = df[[f"effort_amps_{j}" for j in range(1, 7)]].to_numpy()
        self.names = [str(g("tf_prefix")) + j for j in JOINTS]
        self.i = 0
        self.pub = self.create_publisher(JointState, str(g("topic")), 100)
        self.create_timer(float(g("period")), self.tick)

    def tick(self) -> None:
        if self.i >= len(self.t):
            self.get_logger().info("Yayın bitti.")
            raise SystemExit
        m = JointState()
        t = float(self.t[self.i])
        m.header.stamp = Time(sec=int(t), nanosec=int(round((t - int(t)) * 1e9)))
        m.name = self.names
        m.position = self.q[self.i].tolist()
        m.velocity = self.qd[self.i].tolist()
        eff = self.am[self.i].copy()
        j = int(self.get_parameter("fault_joint").value)
        if j and int(self.get_parameter("fault_from").value) <= self.i < int(self.get_parameter("fault_to").value):
            eff[j - 1] += float(self.get_parameter("fault_amps").value)
        m.effort = eff.tolist()
        self.pub.publish(m)
        self.i += 1


def main(args=None):
    rclpy.init(args=args)
    node = ReplayPublisher()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
