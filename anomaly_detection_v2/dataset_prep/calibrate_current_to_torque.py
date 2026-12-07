"""
calibrate_current_to_torque.py
===============================
RTDE kaydında `actual_current` (ölçülen motor akımı, A) ile `target_moment`
(kontrolcünün hesapladığı hedef tork, Nm) arasında eklem başına doğrusal bir
ilişki kurar:

        actual_current[j]  ≈  a[j] * target_moment[j] + c[j]

Buradan  nm_per_amp[j] = 1 / a[j]  çıkar. Bu sayı Aşama B'de
`tau = effort_amps * nm_per_amp` hesabında kullanılır (ROS `/joint_states`
effort alanı da AMPER, yani aynı büyüklük).

Neden `target_moment`? RTDE'de "ölçülmüş gerçek tork" alanı yok. `target_moment`
kontrolcünün kendi dinamik modelinden gelen tork - yerçekimi + atalet +
Coriolis'i HER rejimde içeriyor. Eski yöntem (yalnız durağan pozlarda
yerçekimi regresyonu) yerçekimi torku olmayan eklemlerde (J1, J4, J5, J6)
çalışmıyordu; hareket sırasında bu eklemlerde de tork değişiyor.

Çıktı: data/current_to_torque_v2.json  (Aşama B'nin varsayılan olarak aradığı
dosya). Katsayısı güvenilir çıkmayan eklem "trusted": false işaretlenir;
Aşama B'ye geçmeden önce bu bayraklara BİRLİKTE bakacağız.

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 calibrate_current_to_torque.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
INPUT_CSV = HERE / "ur-rtde-data.csv"
OUTPUT_JSON = HERE / "data" / "current_to_torque_v2.json"

JOINT_NAMES = ["shoulder_pan", "shoulder_lift", "elbow",
               "wrist_1", "wrist_2", "wrist_3"]

# Güvenilirlik çıtası. Eski dosyadaki R² >= 0.3 çok gevşekti. Ek olarak
# eğim (a) çok küçükse 1/a patlar (smoke testte wrist_3'te -134 Nm/A çıkmıştı),
# o yüzden fiziksel olarak makul bir nm_per_amp aralığı da şart koşuyoruz.
MIN_R2_TRUSTED = 0.7
NM_PER_AMP_PLAUSIBLE = (0.5, 40.0)   # UR10e motor+redüktör: kabaca birkaç ~ 15 Nm/A

SAFETY_MODE_NORMAL = 1   # RTDE safety_mode: 1 = NORMAL

# Güvenilir ölçülemeyen eklemler için "aile" varsayımı. Ölçüm sonucu: yalnızca
# J2 ve J3'te tork sinyali yeterince büyük (std 63 ve 32 Nm); J1 (dikey eksen,
# yerçekimi yok, std 1 Nm) ve bileklerde (std 0,1-2,5 Nm) akım gürültüsü sinyali
# eziyor, R² ~0. Aynı ailedeki aktüatörlerin Nm/A'sı yakın olduğundan:
#   J1 (shoulder_pan)      -> J2 (shoulder_lift) ile aynı aile (büyük eklemler)
#   J4, J5, J6 (bilekler)  -> hepsi aynı boyut (56 Nm limitli); referans wrist_1,
#                             çünkü bilekler arasında tek gerçek ilişki (R²~0,5)
#                             görülen o.
# {eklem indeksi: referans eklem indeksi}. Bu bir VARSAYIM, ölçüm değil; JSON'da
# ve makalede açıkça öyle işaretlenir.
FAMILY_REFERENCE = {0: 1, 3: 3, 4: 3, 5: 3}
MIN_R2_FAMILY_REFERENCE = 0.5   # referans eklemin en az bu R² ile ölçülmüş olması şart


def parse_vec6(series: pd.Series) -> np.ndarray:
    """'[1.0, 2.0, ...]' biçimindeki metin sütununu (N, 6) sayı dizisine çevirir.
    Metin geçerli bir JSON listesi olduğu için json.loads yeterli (ve güvenli)."""
    return np.asarray([json.loads(s) for s in series], dtype=np.float64)


def main() -> None:
    if not INPUT_CSV.exists():
        raise FileNotFoundError(f"{INPUT_CSV} yok.")

    print(f"Okunuyor: {INPUT_CSV} (~4 GB, birkaç dakika sürebilir)...")
    # 400'den fazla sütundan yalnızca 4'ünü okuyoruz.
    df = pd.read_csv(INPUT_CSV, usecols=[
        "data.actual_current", "data.target_moment",
        "data.safety_mode", "data.timestamp"])
    n_read = len(df)
    print(f"  {n_read:,} satır okundu.")

    df = df.dropna()
    df = df[df["data.safety_mode"] == SAFETY_MODE_NORMAL]
    print(f"  {len(df):,} satır kaldı (boş olmayan + safety_mode=NORMAL).")

    actual_current = parse_vec6(df["data.actual_current"])   # (N, 6)
    target_moment = parse_vec6(df["data.target_moment"])     # (N, 6)
    ts = df["data.timestamp"].to_numpy(dtype=np.float64)
    print(f"  kayıt süresi (kontrolcü saati): {(ts.max() - ts.min())/60:.1f} dk "
          f"(ara boşluklar dahil)")

    nm_per_amp = np.zeros(6)
    per_joint = []
    print(f"\n{'eklem':<14}{'a [A/Nm]':>10}{'c [A]':>9}{'R²':>8}"
          f"{'nm_per_amp':>12}{'tork std [Nm]':>15}  güvenilir")
    for j in range(6):
        x = target_moment[:, j]
        y = actual_current[:, j]
        # y ≈ a*x + c : en küçük kareler. a = eğim, c = kesişim.
        a, c = np.polyfit(x, y, 1)
        y_pred = a * x + c
        ss_res = float(np.sum((y - y_pred) ** 2))
        ss_tot = float(np.sum((y - y.mean()) ** 2))
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
        nm = float(1.0 / a) if abs(a) > 1e-9 else float("nan")
        plausible = bool(np.isfinite(nm) and
                         NM_PER_AMP_PLAUSIBLE[0] <= abs(nm) <= NM_PER_AMP_PLAUSIBLE[1]
                         and nm > 0)
        trusted = bool(r2 >= MIN_R2_TRUSTED and plausible)
        nm_per_amp[j] = nm
        per_joint.append({
            "joint": JOINT_NAMES[j], "a_amp_per_nm": float(a), "c_amp": float(c),
            "r2": r2, "nm_per_amp": nm, "target_moment_std_nm": float(x.std()),
            "plausible_range": plausible, "trusted": trusted,
        })
        print(f"{JOINT_NAMES[j]:<14}{a:>+10.5f}{c:>+9.3f}{r2:>8.3f}"
              f"{nm:>+12.3f}{x.std():>15.3f}  {trusted}")

    # ── Güvenilmeyen eklemleri aile katsayısıyla doldur ──────────────────
    nm_used = nm_per_amp.copy()
    source = []
    for j in range(6):
        if per_joint[j]["trusted"]:
            source.append("measured")
            continue
        ref = FAMILY_REFERENCE.get(j)
        ref_ok = (ref is not None and per_joint[ref]["plausible_range"]
                  and per_joint[ref]["r2"] >= MIN_R2_FAMILY_REFERENCE)
        if not ref_ok:
            raise RuntimeError(
                f"{JOINT_NAMES[j]} güvenilmez ve aile referansı da yetersiz - "
                f"kalibrasyonu elle gözden geçir.")
        nm_used[j] = nm_per_amp[ref]
        source.append("measured_weak" if ref == j else f"assumed_family:{JOINT_NAMES[ref]}")
    for j in range(6):
        per_joint[j]["nm_per_amp_measured"] = per_joint[j]["nm_per_amp"]
        per_joint[j]["nm_per_amp_used"] = float(nm_used[j])
        per_joint[j]["source"] = source[j]

    print("\nKULLANILACAK katsayılar:")
    for j in range(6):
        print(f"  {JOINT_NAMES[j]:<14} nm_per_amp={nm_used[j]:>7.3f}  ({source[j]})")

    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps({
        "method": "RTDE actual_current ~ a * target_moment + c (tum rejimler)",
        "source_csv": INPUT_CSV.name,
        "n_samples": int(len(df)),
        "min_r2_trusted": MIN_R2_TRUSTED,
        "nm_per_amp_plausible_range": list(NM_PER_AMP_PLAUSIBLE),
        "nm_per_amp": nm_used.tolist(),              # Aşama B BUNU okur
        "nm_per_amp_measured": nm_per_amp.tolist(),  # ham regresyon sonucu
        "source": source,
        "trusted": [p["trusted"] for p in per_joint],  # ÖLÇÜMÜN güvenilirliği
        "per_joint": per_joint,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nYazıldı: {OUTPUT_JSON}")
    n_ok = sum(p["trusted"] for p in per_joint)
    print(f"{n_ok}/6 eklemde ölçüm güvenilir; kalanlar aile varsayımıyla dolduruldu "
          f"(yukarıdaki 'source' sütunu).")


if __name__ == "__main__":
    main()
