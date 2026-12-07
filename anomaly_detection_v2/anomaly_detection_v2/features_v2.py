"""
features_v2.py
===============
ÇEVRİMİÇİ öznitelik motoru: 500 Hz akan (q, qd, akım) örneklerinden, eğitimde
kullandığımız kalıntıyı r_tot üretir. Offline hattın (stage_b_prepare.py +
stage_c_calibrate_and_correct.py) AYNI hesabıdır:

    τ_ölç   = amper * nm_per_amp
    q̈       = merkezli Savitzky-Golay türevi (51 örnek, qd üzerinden)   <- 25 örnek (50 ms) GECİKME
    τ_model = FMU ters dinamik (q, qd, q̈)
    tahmin  = Fc·tanh(qd/eps) + Fv·qd + b[senaryo] + m[senaryo]·A(q) + u[senaryo]·B(q)
              (sürtünme + senaryo ofseti + senaryoya özgü ekstra yük)
    r_tot   = τ_ölç - τ_model - tahmin

NEDEN AYRI, KOPYA BİR MODÜL? Anomali tespitinde en sinsi hata, eğitim verisini
üreten hesabın canlı hesaptan milimetrik farklı olmasıdır: model o farkı anomali
sanır. Bu yüzden `dataset_prep/verify_online_offline.py` bu sınıfı gerçek kayıtlı
veriden geçirip eğitim tablosuyla SAYISAL olarak karşılaştırır (hedef: fark ~1e-6).

Ayrıca eğitim verisi, art arda iki örnek arası 20 ms'yi aşan "deliklerde" oturumlara
bölünmüştü (hiçbir pencere delikten geçmiyordu). Canlıda da aynısı yapılır: `push`
içine verilen zaman damgaları arasında delik varsa tampon SIFIRLANIR.
"""

from __future__ import annotations

from collections import deque

import numpy as np
from scipy.signal import savgol_coeffs

# UR10e resmi DH parametreleri (standart DH) - dataset_prep/stage_b_prepare.py ile AYNI tablo.
DH_A = np.array([0.0, -0.6127, -0.57155, 0.0, 0.0, 0.0])
DH_D = np.array([0.1807, 0.0, 0.0, 0.17415, 0.11985, 0.11655])
DH_ALPHA = np.array([np.pi / 2, 0.0, 0.0, np.pi / 2, -np.pi / 2, 0.0])


def jacobian_and_rotation(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Tek poz için (taban çerçevesi geometrik Jacobian 6x6, flanş dönüklüğü R 3x3)."""
    T = np.eye(4)
    zs = np.empty((6, 3))
    os_ = np.empty((6, 3))
    for i in range(6):
        zs[i] = T[:3, 2]
        os_[i] = T[:3, 3]
        ct, st = np.cos(q[i]), np.sin(q[i])
        ca, sa = np.cos(DH_ALPHA[i]), np.sin(DH_ALPHA[i])
        T = T @ np.array([
            [ct, -st * ca,  st * sa, DH_A[i] * ct],
            [st,  ct * ca, -ct * sa, DH_A[i] * st],
            [0.0, sa,       ca,      DH_D[i]],
            [0.0, 0.0,      0.0,     1.0],
        ])
    o_n = T[:3, 3]
    J = np.empty((6, 6))
    for i in range(6):
        J[:3, i] = np.cross(zs[i], o_n - os_[i])
        J[3:, i] = zs[i]
    return J, T[:3, :3]


class OnlineResidualExtractor:
    """500 Hz örnek alır; her örnekte (tampon dolduktan sonra) 25 örnek geriden
    (pencerenin ORTASINDAKİ örnek için) 6 kanallı kalıntıyı üretir.

    cfg: runtime_config.json içeriği; use_case: hangi görevin çalıştığı (senaryo
    parametreleri - ofset ve ekstra yük - buna göre seçilir).
    """

    def __init__(self, solver, cfg: dict, use_case: str):
        if use_case not in cfg["use_cases"]:
            raise ValueError(f"bilinmeyen use_case {use_case!r}; geçerli: {sorted(cfg['use_cases'])}")
        sg = cfg["sg"]
        self.solver = solver
        self.dt = float(sg["dt"])
        self.win = int(sg["window"])
        self.half = self.win // 2
        # Merkezli SG türev çekirdeği: q̈ = coeffs · qd[pencere]. use="dot" -> np.dot ile doğrudan uygulanır.
        self.sg = savgol_coeffs(self.win, int(sg["poly"]), deriv=1, delta=self.dt, use="dot")
        self.run_break = float(cfg["run_break_s"])
        self.g = float(cfg["g"])
        self.nm_per_amp = np.asarray(cfg["nm_per_amp"], dtype=np.float64)
        fr = cfg["friction"]
        self.fc = np.asarray(fr["Fc"], dtype=np.float64)
        self.fv = np.asarray(fr["Fv"], dtype=np.float64)
        self.eps = float(fr["eps"])
        uc = cfg["use_cases"][use_case]
        self.b = np.asarray(uc["b"], dtype=np.float64)
        self.m = float(uc["m"])
        self.u = np.asarray(uc["u"], dtype=np.float64)
        self.use_case = use_case
        self._buf: deque = deque(maxlen=self.win)
        self._last_t: float | None = None
        self.n_gap_resets = 0
        self.gap_flag = False      # son push, bir zaman deliği yüzünden tamponu sıfırladı mı?

    @property
    def ready(self) -> bool:
        return len(self._buf) == self.win

    @property
    def lag_seconds(self) -> float:
        return self.half * self.dt

    def reset(self) -> None:
        self._buf.clear()
        self._last_t = None

    def payload_terms(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """A (6,), B (6,3): ekstra yükün eklem torkuna katkısı τ_i = m·A_i + u·B_i (bkz. stage_c)."""
        J, R = jacobian_and_rotation(q)
        A = self.g * J[2, :]
        z = J[3:, :].T
        v = self.g * np.stack([-z[:, 1], z[:, 0], np.zeros(6)], axis=1)
        return A, v @ R

    def push(self, t: float, q, qd, amps) -> dict | None:
        """Bir örnek ekler. Tampon dolmadıysa None; dolduysa pencere ORTASINDAKİ örneğin
        kalıntısı ({'r_tot': (6,), 'qd': (6,)}). Delik yüzünden sıfırlandıysa `gap_flag` True olur."""
        gap = False
        self.gap_flag = False
        if self._last_t is not None and (t - self._last_t) > self.run_break:
            self.reset()
            self.n_gap_resets += 1
            gap = self.gap_flag = True
        self._last_t = t
        self._buf.append((np.asarray(q, np.float64).copy(), np.asarray(qd, np.float64).copy(),
                          np.asarray(amps, np.float64).copy()))
        if len(self._buf) < self.win:
            return None

        QD = np.stack([s[1] for s in self._buf])           # (51, 6)
        qdd = self.sg @ QD                                  # merkez örneğin q̈'si
        q_c, qd_c, amps_c = self._buf[self.half]
        tau = amps_c * self.nm_per_amp
        tau_model = np.asarray(self.solver.getTorques(list(q_c), list(qd_c), list(qdd)),
                               dtype=np.float64).ravel()
        A, B = self.payload_terms(q_c)
        est = (self.fc * np.tanh(qd_c / self.eps) + self.fv * qd_c + self.b
               + self.m * A + B @ self.u)
        return {"r_tot": tau - tau_model - est, "qd": qd_c}
