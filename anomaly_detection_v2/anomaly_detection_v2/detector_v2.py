"""
detector_v2.py
===============
ROS'tan BAĞIMSIZ dedektör çekirdeği. Akış:

  (t, q, qd, akım) @ 500 Hz
        │  OnlineResidualExtractor   (25 örnek = 50 ms gecikmeli 6 kanallı kalıntı r_tot)
        ▼
  100 satırlık kalıntı penceresi  ── her 25 satırda bir karar (20 Hz) ──►  ONNX özkodlayıcı
        │                                                                     │
        │  hareket rejimi (pencerede max|qd| > 0,02 mi?)                      ▼
        ▼                                                              yeniden yapılanma hatası (MSE)
  rejime göre eşik (durağan / hareketli, val'den)  ──►  eşik aşıldı mı?  ──►  ardışık k karar  ──►  ALARM

Ayrı tutulmasının sebebi test edilebilirlik: `verify_online_offline.py` bu SINIFIN kendisini
gerçek kayıttan geçirip offline sonuçla karşılaştırır (ROS düğümü bunun ince bir sarmalayıcısı olacak).

Yalnız KALINTI modeli var: değerlendirmede ham model hiçbir arızada fayda katmadı
(birleşim ağırlığı 3 farklı normalizasyonda da ~1'e gitti), bu yüzden canlı sistemde yok.
"""

from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path

import numpy as np

from .features_v2 import OnlineResidualExtractor


def load_solver(resources_dir: str | Path):
    """Doğrulanmış FMU ters dinamik çekirdeğini (ur10_solver_py .so) yükler."""
    rd = str(Path(resources_dir).resolve())
    if rd not in sys.path:
        sys.path.insert(0, rd)
    import ur10_solver_py
    return ur10_solver_py.InverseDynamicsSolverUR10()


class ResidualDetector:
    def __init__(self, runtime_dir: str | Path, use_case: str, resources_dir: str | Path,
                 quantile: str = "p99.9", consecutive: int = 3, providers=None, threads: int = 1):
        import onnxruntime as ort

        runtime_dir = Path(runtime_dir)
        self.cfg = json.loads((runtime_dir / "runtime_config.json").read_text(encoding="utf-8"))
        cfg = self.cfg
        self.window = int(cfg["window"])
        self.stride = int(cfg["stride"])
        self.mean = np.asarray(cfg["mean"], dtype=np.float32)
        self.std = np.asarray(cfg["std"], dtype=np.float32)
        self.moving_qd = float(cfg["moving_qd"])
        if quantile not in cfg["thresholds"]["static"]:
            raise ValueError(f"quantile {quantile!r} yok; geçerli: {sorted(cfg['thresholds']['static'])}")
        self.thr_static = float(cfg["thresholds"]["static"][quantile])
        self.thr_moving = float(cfg["thresholds"]["moving"][quantile])
        self.quantile = quantile
        self.need_consecutive = int(consecutive)

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads      # 500 Hz döngüsünü aç gözlülükten koru
        self.sess = ort.InferenceSession(str(runtime_dir / cfg["onnx"]), sess_options=opts,
                                         providers=providers or ["CPUExecutionProvider"])
        self.input_name = self.sess.get_inputs()[0].name

        self.extractor = OnlineResidualExtractor(load_solver(resources_dir), cfg, use_case)
        self._res: deque = deque(maxlen=self.window)
        self._qd_peak: deque = deque(maxlen=self.window)
        self._since = 0
        self.consecutive = 0
        # Doğrulama için: bir liste atanırsa her üretilen kalıntı satırı oraya eklenir.
        self.trace: list | None = None

    @property
    def lag_seconds(self) -> float:
        """Tespit gecikmesinin deterministik kısmı: SG gecikmesi + 100 örneklik pencere dolumu ihmal
        edilebilir; pencere sonu ile karar arasında en fazla stride kadar bekleme olur."""
        return self.extractor.lag_seconds + self.stride * self.extractor.dt

    def reset(self) -> None:
        self.extractor.reset()
        self._res.clear()
        self._qd_peak.clear()
        self._since = 0
        self.consecutive = 0

    def _score(self, window: np.ndarray) -> float:
        x = ((window - self.mean) / self.std).astype(np.float32)[None, ...]
        recon = self.sess.run(None, {self.input_name: x})[0]
        return float(np.mean((recon - x) ** 2))

    def push(self, t: float, q, qd, amps) -> dict | None:
        """Bir 500 Hz örnek ekler. Karar anı gelmediyse None; geldiyse karar sözlüğü."""
        f = self.extractor.push(t, q, qd, amps)
        if self.extractor.gap_flag:
            # Zaman deliği: eğitimde hiçbir pencere delikten geçmiyordu, canlıda da geçmesin.
            self._res.clear()
            self._qd_peak.clear()
            self._since = 0
            self.consecutive = 0
        if f is None:
            return None
        if self.trace is not None:
            self.trace.append(f["r_tot"])
        self._res.append(f["r_tot"])
        self._qd_peak.append(float(np.max(np.abs(f["qd"]))))
        self._since += 1
        if len(self._res) < self.window or self._since < self.stride:
            return None
        self._since = 0

        score = self._score(np.stack(self._res))
        moving = max(self._qd_peak) > self.moving_qd
        thr = self.thr_moving if moving else self.thr_static
        above = score > thr
        self.consecutive = self.consecutive + 1 if above else 0
        return {"score": score, "moving": moving, "threshold": thr, "above": bool(above),
                "consecutive": self.consecutive, "alarm": self.consecutive >= self.need_consecutive}
