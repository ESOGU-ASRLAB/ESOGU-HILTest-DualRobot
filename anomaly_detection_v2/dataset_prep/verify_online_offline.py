"""
verify_online_offline.py
=========================
"ONLINE = OFFLINE" DOĞRULAMASI. Canlı dedektörün (anomaly_detection_v2/detector_v2.py) gerçek
kayıtlı veriden hesapladıklarının, eğitimde kullandığımız tablolarla AYNI olduğunu gösterir.

Neden şart? Model, eğitimde gördüğü kalıntının dağılımına göre "normal"i öğrendi. Canlı
hesap eğitim hesabından milimetrik bile farklıysa (bir katsayı, bir gecikme, bir işaret),
model o farkı anomali sanır ve sahada hiçbir eşik anlamını korumaz. Robotta denemeden ÖNCE
bunu sayısal olarak kanıtlıyoruz.

Ne yapar?
  1) val/test'ten birkaç oturum seçer (her senaryodan bir tane, mümkünse).
  2) O oturumların HAM satırlarını (stage_a_clean.csv: t, q, qd, akım) canlı dedektöre sırayla
     verir, tıpkı 500 Hz akan veri gibi.
  3) Karşılaştırır:
       a) canlı kalıntı r_tot   vs   training_features.csv'deki r_tot          (satır satır)
       b) canlı pencere skoru   vs   window_errors.csv'deki hata               (pencere pencere)
       c) hareketli/durağan bayrağı ve eşik kararı

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 verify_online_offline.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from anomaly_detection_v2.detector_v2 import ResidualDetector  # noqa: E402

RUNTIME = HERE.parent / "runtime"
RESOURCES = HERE.parent.parent / "anomaly_detection" / "resources"
DATA = HERE / "data"
N_RUNS_PER_USE_CASE = 1
MIN_ROWS, MAX_ROWS = 1500, 6000        # kısa ama en az birkaç pencere üretecek oturumlar


def main() -> None:
    print("Okunuyor: training_features.csv (r_tot + etiketler) ...")
    tf_cols = ["run_id", "split", "use_case", "t"] + [f"r_tot_{j}" for j in range(1, 7)]
    tf = pd.read_csv(DATA / "training_features.csv", usecols=tf_cols)
    sizes = tf.groupby("run_id").agg(n=("t", "size"), split=("split", "first"), uc=("use_case", "first"))
    cand = sizes[(sizes.split != "train") & sizes.n.between(MIN_ROWS - 50, MAX_ROWS)]
    picks = []
    for uc, g in cand.groupby("uc"):
        picks += list(g.index[:N_RUNS_PER_USE_CASE])
    if not picks:
        raise SystemExit("Uygun oturum bulunamadı.")
    print(f"  seçilen oturumlar (run_id): {picks}")

    print("Okunuyor: stage_a_clean.csv (ham q, qd, akım) ...")
    a_cols = (["run_id", "t"] + [f"q_{j}" for j in range(1, 7)] + [f"qd_{j}" for j in range(1, 7)]
              + [f"effort_amps_{j}" for j in range(1, 7)])
    sa = pd.read_csv(DATA / "stage_a_clean.csv", usecols=a_cols)
    sa = sa[sa["run_id"].isin(picks)]

    we = pd.read_csv(DATA / "models" / "residual" / "window_errors.csv")

    print(f"\n{'run_id':>7} {'senaryo':<22}{'satır':>6}{'max|Δr_tot| [Nm]':>18}"
          f"{'pencere':>9}{'max|Δskor|':>12}{'rel.Δskor':>11}{'rejim uyumu':>13}")
    worst_r, worst_s = 0.0, 0.0
    for rid in picks:
        rows_a = sa[sa["run_id"] == rid]
        rows_t = tf[tf["run_id"] == rid]
        uc = rows_t["use_case"].iloc[0]
        det = ResidualDetector(RUNTIME, uc, RESOURCES, quantile="p99.9", consecutive=3)
        det.trace = []
        q = rows_a[[f"q_{j}" for j in range(1, 7)]].to_numpy()
        qd = rows_a[[f"qd_{j}" for j in range(1, 7)]].to_numpy()
        am = rows_a[[f"effort_amps_{j}" for j in range(1, 7)]].to_numpy()
        t = rows_a["t"].to_numpy()

        decisions = []
        for i in range(len(rows_a)):
            d = det.push(t[i], q[i], qd[i], am[i])
            if d is not None:
                decisions.append(d)

        # a) r_tot: canlı vs eğitim tablosu
        online_r = np.array(det.trace)
        offline_r = rows_t[[f"r_tot_{j}" for j in range(1, 7)]].to_numpy()
        if online_r.shape != offline_r.shape:
            print(f"{rid:>7} {uc:<22} SATIR SAYISI FARKLI: canlı {online_r.shape[0]} vs eğitim {offline_r.shape[0]}")
            continue
        dr = float(np.abs(online_r - offline_r).max())

        # b) pencere skorları: canlı vs window_errors.csv (aynı satır aralığı)
        r0 = int(rows_t.index[0]); r1 = int(rows_t.index[-1]) + 1
        w = we[(we["start"] >= r0) & (we["start"] < r1)].sort_values("start")
        on_s = np.array([d["score"] for d in decisions])
        if len(w) != len(on_s):
            print(f"{rid:>7} {uc:<22} PENCERE SAYISI FARKLI: canlı {len(on_s)} vs offline {len(w)}")
            continue
        off_s = w["error"].to_numpy()
        ds = float(np.abs(on_s - off_s).max())
        rel = float((np.abs(on_s - off_s) / np.maximum(off_s, 1e-6)).max())
        reg = float((np.array([d["moving"] for d in decisions]) == w["moving"].to_numpy()).mean())
        worst_r, worst_s = max(worst_r, dr), max(worst_s, rel)
        print(f"{rid:>7} {uc:<22}{len(rows_t):>6}{dr:>18.2e}{len(w):>9}{ds:>12.2e}{rel:>11.2e}{reg:>13.3f}")

    print(f"\nEn kötü |Δr_tot| = {worst_r:.2e} Nm   en kötü göreli skor farkı = {worst_s:.2e}")
    ok = worst_r < 1e-3 and worst_s < 1e-2
    print("SONUÇ:", "ONLINE = OFFLINE (canlı hesap eğitim hesabıyla uyumlu)" if ok else
          "UYUMSUZLUK VAR - robotta denemeden önce kaynağını bulmak gerekir")


if __name__ == "__main__":
    main()
