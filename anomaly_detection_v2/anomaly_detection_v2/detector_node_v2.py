"""
detector_node_v2.py
====================
ResidualDetector'ın (detector_v2.py) ince ROS 2 sarmalayıcısı. Mantığın tamamı çekirdekte;
burada yalnızca: /joint_states'ten örnek al, çekirdeğe ver, sonucu yayınla ve kaydet.

    /joint_states (sensor_msgs/JointState; effort = AMPER)
            │   eklem eşlemesi (isim kümesine göre), mükerrer/geri zaman damgası atlanır
            ▼
      ResidualDetector.push(t, q, qd, amper)   -> 20 Hz'de karar
            ▼
      ~/score  (Float32)          anomali skoru (yeniden yapılanma hatası)
      ~/alarm  (Bool)             ardışık k karar eşiği aştıysa True
      ~/detail (Float32MultiArray) [skor, eşik, hareketli, aştı, ardışık, alarm]

Kayıtlar (log_dir, varsayılan ~/anomali_kayit_v2/): skorlar_*.csv (her karar), olaylar_*.jsonl
(alarm başlangıç/bitiş), kosu_*.json (bu koşunun ayarları).
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, Float32, Float32MultiArray

from .detector_v2 import ResidualDetector

JOINT_SUFFIX = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
                "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]


def _default_runtime_dir() -> Path:
    """Kurulu paketin share/ dizini; yoksa kaynak ağacındaki runtime/."""
    try:
        from ament_index_python.packages import get_package_share_directory
        p = Path(get_package_share_directory("anomaly_detection_v2")) / "runtime"
        if p.exists():
            return p
    except Exception:
        pass
    return Path(__file__).resolve().parent.parent / "runtime"


class DetectorNodeV2(Node):
    def __init__(self):
        super().__init__("anomaly_detector_v2")
        p = self.declare_parameter
        p("joint_states_topic", "/joint_states")
        p("tf_prefix", "ur10e_")
        p("use_case", "UR10E_INSPECTION")     # HRC | MULTIROBOT_INSPECTION | PICKPLACE | UR10E_INSPECTION
        p("quantile", "p99.9")                # eşik persentili: p97 | p99 | p99.9 | p99.99
        p("consecutive", "3")                 # alarm için ardışık aşım sayısı (launch argümanı metin gelir)
        p("runtime_dir", "")
        p("log_dir", "")                       # boş = ~/anomali_kayit_v2
        p("enable_log", True)
        g = lambda k: self.get_parameter(k).value  # noqa: E731

        self.tf_prefix = str(g("tf_prefix"))
        runtime = Path(g("runtime_dir")) if g("runtime_dir") else _default_runtime_dir()
        self.det = ResidualDetector(runtime, str(g("use_case")), runtime / "solver",
                                    quantile=str(g("quantile")), consecutive=int(str(g("consecutive"))))
        self.use_case = str(g("use_case"))
        self.get_logger().info(
            f"Dedektör hazır: senaryo={self.use_case} eşik={g('quantile')} "
            f"(durağan {self.det.thr_static:.4f} / hareketli {self.det.thr_moving:.4f}) "
            f"ardışık k={int(str(g('consecutive')))}  gecikme ≈ {self.det.lag_seconds*1e3:.0f} ms")

        self.jidx_cache: dict = {}
        self.last_t: float | None = None
        self.n_samples = self.n_decisions = self.n_alarms = 0
        self.n_foreign = self.n_short = self.n_dup = 0
        self.alarm_active = False
        self.alarm_t0 = 0.0
        self.alarm_peak = 0.0
        self.f_scores = self.f_events = None
        self.t_flush = time.monotonic()
        if bool(g("enable_log")):
            self._open_logs(Path(g("log_dir")) if g("log_dir") else Path.home() / "anomali_kayit_v2", runtime)

        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                         history=HistoryPolicy.KEEP_LAST, depth=2000)
        self.pub_score = self.create_publisher(Float32, "~/score", 10)
        self.pub_alarm = self.create_publisher(Bool, "~/alarm", 10)
        self.pub_detail = self.create_publisher(Float32MultiArray, "~/detail", 10)
        self.create_subscription(JointState, str(g("joint_states_topic")), self.on_joint_states, qos)
        self.create_timer(5.0, self.on_health)
        self._health_last = (0, 0.0)

    # ── kayıt ──
    def _open_logs(self, d: Path, runtime: Path) -> None:
        d.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        self.f_scores = open(d / f"skorlar_{ts}.csv", "w", buffering=1)
        self.f_scores.write("t_ros,skor,esik,hareketli,asti,ardisik,alarm\n")
        self.f_events = open(d / f"olaylar_{ts}.jsonl", "w", buffering=1)
        cfg_path = runtime / "runtime_config.json"
        (d / f"kosu_{ts}.json").write_text(json.dumps({
            "zaman": ts, "use_case": self.use_case,
            "quantile": self.get_parameter("quantile").value,
            "consecutive": self.get_parameter("consecutive").value,
            "esik_duragan": self.det.thr_static, "esik_hareketli": self.det.thr_moving,
            "runtime_config_sha256": hashlib.sha256(cfg_path.read_bytes()).hexdigest(),
            "joint_states_topic": self.get_parameter("joint_states_topic").value,
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        self.get_logger().info(f"Kayıt dizini: {d}")

    def _event(self, kind: str, **kw) -> None:
        if self.f_events is not None:
            self.f_events.write(json.dumps({"zaman": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                            "olay": kind, **kw}, ensure_ascii=False) + "\n")

    # ── eklem eşlemesi: /joint_states'te birden çok yayıncı olabilir (UR, AGV, rayı...) ──
    def _resolve(self, names: tuple):
        want = [self.tf_prefix + s for s in JOINT_SUFFIX]
        lst = list(names)
        try:
            idx = [lst.index(n) for n in want]
        except ValueError:
            self.get_logger().warn(f"UR dışı yayıncı yok sayılıyor ({len(lst)} eklem): {lst}")
            return None
        self.get_logger().info(f"Eklem eşlemesi kuruldu {idx} <- {lst}")
        return idx

    def on_joint_states(self, msg: JointState) -> None:
        if not msg.velocity or not msg.effort:
            return
        key = tuple(msg.name)         # eşleme MESAJ BAŞINA, isim kümesine göre (körlemesine kalıcı değil)
        try:
            i = self.jidx_cache[key]
        except KeyError:
            i = self.jidx_cache[key] = self._resolve(key)
        if i is None:
            self.n_foreign += 1
            return
        if max(i) >= min(len(msg.position), len(msg.velocity), len(msg.effort)):
            self.n_short += 1
            return

        t = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        # Offline hatta mükerrer/aynı damgayı attık (stage_a); canlıda da geri giden ya da aynı damga atlanır.
        if self.last_t is not None and t <= self.last_t:
            self.n_dup += 1
            return
        self.last_t = t

        q = np.array([msg.position[k] for k in i], dtype=np.float64)
        qd = np.array([msg.velocity[k] for k in i], dtype=np.float64)
        amps = np.array([msg.effort[k] for k in i], dtype=np.float64)
        self.n_samples += 1
        r = self.det.push(t, q, qd, amps)
        if r is None:
            return
        self.n_decisions += 1
        alarm = r["alarm"]
        self.pub_score.publish(Float32(data=float(r["score"])))
        self.pub_alarm.publish(Bool(data=bool(alarm)))
        self.pub_detail.publish(Float32MultiArray(data=[
            float(r["score"]), float(r["threshold"]), float(r["moving"]),
            float(r["above"]), float(r["consecutive"]), float(alarm)]))
        if self.f_scores is not None:
            self.f_scores.write(f"{t:.4f},{r['score']:.6g},{r['threshold']:.6g},{int(r['moving'])},"
                                f"{int(r['above'])},{r['consecutive']},{int(alarm)}\n")

        if alarm and not self.alarm_active:
            self.alarm_active = True
            self.alarm_t0 = time.monotonic()
            self.alarm_peak = r["score"]
            self.n_alarms += 1
            self.get_logger().warn(
                f"ANOMALİ #{self.n_alarms}: skor {r['score']:.4f} > eşik {r['threshold']:.4f} "
                f"({'hareketli' if r['moving'] else 'durağan'}), {r['consecutive']} ardışık karar")
            self._event("anomali_basladi", t_ros=round(t, 4), sira=self.n_alarms,
                        skor=round(r["score"], 5), esik=round(r["threshold"], 5),
                        hareketli=bool(r["moving"]),
                        q=[round(float(v), 5) for v in q], qd=[round(float(v), 5) for v in qd],
                        akim=[round(float(v), 4) for v in amps])
        elif alarm:
            self.alarm_peak = max(self.alarm_peak, r["score"])
        elif self.alarm_active:
            self.alarm_active = False
            sure = time.monotonic() - self.alarm_t0
            self._event("anomali_bitti", t_ros=round(t, 4), sira=self.n_alarms,
                        sure_s=round(sure, 3), tepe=round(self.alarm_peak, 5))
            self.get_logger().info(f"Anomali sona erdi (#{self.n_alarms}, {sure:.2f} s, tepe {self.alarm_peak:.4f})")

    def on_health(self) -> None:
        """Yalnız DURUM DEĞİŞTİĞİNDE satır basar: açılışta bir kez ve veri kesilirse."""
        now = time.monotonic()
        n0, t0 = self._health_last
        rate = (self.n_samples - n0) / (now - t0) if t0 else 0.0
        self._health_last = (self.n_samples, now)
        if t0 and self.n_samples == n0:
            self.get_logger().warn("Veri gelmiyor - /joint_states'te UR eklemleri (effort dahil) yayınlanıyor mu?")
        elif t0 and rate < 400:
            self.get_logger().warn(f"Örnek hızı düşük: {rate:.0f} Hz (500 bekleniyor); "
                                   f"zaman deliği sıfırlaması: {self.det.extractor.n_gap_resets}")

    def close_logs(self) -> None:
        for f in (self.f_scores, self.f_events):
            if f is not None:
                f.close()
        self.get_logger().info(
            f"Özet: {self.n_samples:,} örnek, {self.n_decisions:,} karar, {self.n_alarms} alarm, "
            f"{self.det.extractor.n_gap_resets} zaman deliği sıfırlaması, {self.n_dup} mükerrer/geri damga, "
            f"{self.n_foreign} UR dışı mesaj")


def main(args=None):
    rclpy.init(args=args)
    node = DetectorNodeV2()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.close_logs()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
