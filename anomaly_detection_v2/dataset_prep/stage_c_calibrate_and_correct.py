"""
stage_c_calibrate_and_correct.py
=================================
AŞAMA C: Aşama B'nin "ham" içsel kalıntısından (r_int) üç bilinen sistematik
hatayı çıkarır: sürtünme, senaryo ofseti ve senaryoya özgü EKSTRA YÜK.
Modele girecek son öznitelik tablosunu üretir.

ÖNEMLİ - KTS KARARI (Aşama C'nin ilk iki denemesinden sonra):
ur10e_tcp_fts_sensor fiziksel bir sensör değil; UR sürücüsü onu RTDE'nin
`actual_TCP_force` alanından dolduruyor (kontrolcünün eklem akımlarından ve AYARLI
payload'a göre kendi hesapladığı bir kuvvet tahmini). Payload ayarı gerçek takımla
uyuşmayan turlarda bu "kuvvet" statik pozda bile onlarca N sahte ofset veriyor ve
r_int = r_top - r_ext içine giriyor (tur-ortalaması std'si: r_ext 20,9 Nm, r_top 3,1 Nm).
Bu yüzden düzeltme ve modelin girdisi KTS'siz TOPLAM kalıntı r_top = τ_ölç - τ_model
üzerinden kuruluyor; wrench ve r_ext modele GİRMİYOR.

Neden gerekli?
--------------
Aşama B'de r_int = τ_ölç - τ_model - r_ext hesapladık, ama:

 1) SÜRTÜNME: FMU ters dinamiği sürtünmeyi modellemiyor, gerçek motor akımı ise
    içeriyor:  τ_sürtünme = Fc * tanh(qd/eps) + Fv * qd
    (Fc: kuru/Coulomb, Fv: viskoz. tanh, sign(qd)'nin yumuşak hâli.)

 2) EKSTRA YÜK: Senaryolara göre robota takılı takım (gripper, vidalama aleti,
    kamera...) farklı. FMU sabit bir yük varsayıyor; aradaki fark eklemlerde bir
    yerçekimi torku olarak kalıntıya kalıyor (ölçtük: HRC ve PICKPLACE'te J2'de
    ~-26 ve -35 Nm). Bu tork SABİT DEĞİL, kolun POZUNA bağlı: kol ne kadar
    uzanırsa tork o kadar büyük. Bu yüzden sabit bir ofset yetmedi (val/test'te
    PICKPLACE için J2'de +23 Nm kaydı). Doğru yol yükü fizikle modellemek.

 3) OFSET: geriye kalan sabit sapma (örn. akım->tork katsayısı hatası), senaryo
    başına.

Yük fiziği (neden regresyon DOĞRUSAL?)
--------------------------------------
Uç çerçevenin (flanş) orijininde, ondan c kadar (uç çerçevede) ötede duran m kütlesi
düşün. Onu havada tutmak için gereken eklem torku (τ = Jv(p)ᵀ · F, F = yukarı doğru
m·g):

    τ_i = m · A_i(q)  +  (m·c) · B_i(q)

  A_i(q) = g · (z_i × (o_n − o_i))_z          (kütlenin kendisi için, tek sayı)
  B_i(q) = Rᵀ · ( ĝ × z_i ) · g                (ağırlık merkezi ofseti için, 3'lü vektör)

z_i, o_i: i. eklemin dönme ekseni ve konumu (DH ileri kinematiğinden), o_n: flanş
konumu, R: flanşın taban çerçevesine göre dönüklüğü. A_i ve B_i SADECE q'ya bağlı ve
hesaplanabilir. Bilinmeyenler m (kg) ve u = m·c (kg·m, 3 sayı) -> senaryo başına 4
sayı, HEPSİ 6 eklem için ORTAK. Eklem başına ayrı sayılar aramıyoruz; bu, fiziksel
olarak kısıtlı ve genellemesi çok daha iyi bir model.

Toplam regresyon (en küçük kareler, yalnız TRAIN'de, 6 eklemin denklemleri üst üste):

    r_int[i] ≈ Fc[i]·tanh(qd[i]/eps) + Fv[i]·qd[i] + b[s,i] + m[s]·A_i + u[s]·B_i

Çıkan m, "FMU'nun varsaydığı yüke göre ETKİN ekstra kütle": negatif çıkması, o
senaryoda FMU'nun varsaydığından daha HAFİF bir takım olduğu anlamına gelir.

Neden yalnız TRAIN? Val/test'ten de öğrenseydik onlar "görülmemiş" olmaktan çıkar,
sonuçlar iyimser olurdu. Asıl sınav: düzeltme val/test'te de kalıntıyı küçültüyor mu?

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 stage_c_calibrate_and_correct.py
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from stage_b_prepare import DH_A, DH_ALPHA, DH_D, jacobian_and_rotation

HERE = Path(__file__).resolve().parent

# Deneme için ANOMALY_V2_STAGE_B_CSV ile başka bir girdi gösterilebilir; çıktı
# adları girdiden türetilir, deneme koşusu gerçek dosyaların üzerine yazmaz.
INPUT_CSV = Path(os.environ.get(
    "ANOMALY_V2_STAGE_B_CSV", str(HERE / "data" / "stage_b_features.csv")))
_tag = "_DEMO" if "DEMO" in INPUT_CSV.name else ""
OUTPUT_CSV = HERE / "data" / f"training_features{_tag}.csv"
OUTPUT_JSON = HERE / "data" / f"residual_calibration_v2{_tag}.json"

EPS = 0.02      # tanh yumuşaklık genişliği [rad/s] (eski friction_model.json ile aynı)
G = 9.81        # yerçekimi ivmesi [m/s²]
CHUNK = 400_000  # regresyonu bellek dostu olması için bu boyutta parçalarla topluyoruz
N_JOINTS = 6


# ───────────────────────── yük regresörleri ─────────────────────────

def payload_regressors(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Her satır için A (N,6) ve B (N,6,3) - yukarıdaki formüller.

    stage_b_prepare.jacobian_and_rotation ile AYNI ileri kinematik (aynı DH
    tablosu), ama N satırı tek seferde (numpy toplu matris çarpımı) işliyor:
    satır satır Python döngüsü ~8 dk sürerdi, bu birkaç saniye.
    """
    n = len(q)
    T = np.tile(np.eye(4), (n, 1, 1))          # (N,4,4) - her satır için kümülatif dönüşüm
    zs = np.empty((n, N_JOINTS, 3))            # her eklemin dönme ekseni (taban çerçevesinde)
    os_ = np.empty((n, N_JOINTS, 3))           # her eklem çerçevesinin orijini
    for i in range(N_JOINTS):
        zs[:, i] = T[:, :3, 2]
        os_[:, i] = T[:, :3, 3]
        ct, st = np.cos(q[:, i]), np.sin(q[:, i])
        ca, sa = np.cos(DH_ALPHA[i]), np.sin(DH_ALPHA[i])
        Ti = np.zeros((n, 4, 4))
        Ti[:, 0, 0] = ct;  Ti[:, 0, 1] = -st * ca; Ti[:, 0, 2] = st * sa; Ti[:, 0, 3] = DH_A[i] * ct
        Ti[:, 1, 0] = st;  Ti[:, 1, 1] = ct * ca;  Ti[:, 1, 2] = -ct * sa; Ti[:, 1, 3] = DH_A[i] * st
        Ti[:, 2, 1] = sa;  Ti[:, 2, 2] = ca;       Ti[:, 2, 3] = DH_D[i]
        Ti[:, 3, 3] = 1.0
        T = T @ Ti
    o_n = T[:, :3, 3]                          # flanş konumu
    R = T[:, :3, :3]                           # flanşın dönüklüğü
    jv = np.cross(zs, o_n[:, None, :] - os_)   # (N,6,3): Jacobian'ın doğrusal hız kısmı, sütun i
    A = G * jv[:, :, 2]                        # kütle terimi: yukarı yönlü kuvvetle noktası (z bileşeni)
    # ĝ × z_i, ĝ = (0,0,1):  (0,0,1)×(zx,zy,zz) = (-zy, zx, 0)
    v = G * np.stack([-zs[:, :, 1], zs[:, :, 0], np.zeros((n, N_JOINTS))], axis=2)
    B = np.einsum("nab,nia->nib", R, v)        # Rᵀ·v  (uç çerçeveye döndür)
    return A, B


def self_check_regressors(q: np.ndarray) -> None:
    """Toplu (vektörel) hesabın, satır satır yazılmış ve doğrulanmış
    jacobian_and_rotation ile AYNI sonucu verdiğini gösterir. Farklıysa dur."""
    A, B = payload_regressors(q)
    for k in range(len(q)):
        J, R = jacobian_and_rotation(q[k])
        A_ref = G * J[2, :]
        z = J[3:, :].T                                        # (6,3)
        v = G * np.stack([-z[:, 1], z[:, 0], np.zeros(6)], axis=1)
        B_ref = v @ R                                          # (Rᵀ v_i) = v_i @ R
        if not (np.allclose(A[k], A_ref, atol=1e-9) and np.allclose(B[k], B_ref, atol=1e-9)):
            raise AssertionError(f"toplu regresör, satır satır hesaptan farklı (satır {k})")


# ───────────────────────── regresyon ─────────────────────────

def _col_layout(S: int) -> dict:
    """Parametre vektörü θ'nın düzeni:
    [Fc(6) | Fv(6) | b(S×6) | (m, ux, uy, uz) her senaryo için (S×4)]"""
    return {"fc": 0, "fv": 6, "b": 12, "m": 12 + 6 * S, "P": 12 + 6 * S + 4 * S}


def _design(sid, qd_i, A_i, B_i, i, S, lay, payload=True):
    """Eklem i, bir satır bloğu için tasarım matrisi X (n × P). Her satırın
    yalnız KENDİ senaryosuna ait sütunları doludur (diğerleri 0)."""
    n = len(qd_i)
    X = np.zeros((n, lay["P"]))
    X[:, lay["fc"] + i] = np.tanh(qd_i / EPS)
    X[:, lay["fv"] + i] = qd_i
    for s in range(S):
        m = sid == s
        X[m, lay["b"] + s * 6 + i] = 1.0
        if payload:
            base = lay["m"] + s * 4
            X[m, base] = A_i[m]
            X[m, base + 1:base + 4] = B_i[m]
    return X


def fit_calibration(q, qd, r_int, sid, S, train_idx, payload=True):
    """Yalnızca train satırlarından θ'yı bulur. q, qd, r_int: (N,6); sid: (N,) senaryo no."""
    lay = _col_layout(S)
    P = lay["P"]
    # Her eklemin denklemini kendi kalıntı std'sine bölerek tartıyoruz; aksi
    # halde std'si büyük eklemler (J2, ~20 Nm) küçük olanları (bilekler, ~2 Nm) ezerdi.
    w = 1.0 / r_int[train_idx].std(axis=0)
    XtX = np.zeros((P, P))
    Xty = np.zeros(P)
    for start in range(0, len(train_idx), CHUNK):
        idx = train_idx[start:start + CHUNK]
        A, B = payload_regressors(q[idx])
        for i in range(N_JOINTS):
            X = _design(sid[idx], qd[idx, i], A[:, i], B[:, i], i, S, lay, payload)
            y = r_int[idx, i]
            XtX += (w[i] ** 2) * (X.T @ X)
            Xty += (w[i] ** 2) * (X.T @ y)
    # normal denklemler: (XᵀX)θ = Xᵀy. Küçük bir "ridge" (köşegene ihmal edilebilir
    # bir değer) tekil/kötü koşullu durumlarda çözümü kararlı tutar.
    ridge = 1e-9 * np.trace(XtX) / P
    theta = np.linalg.solve(XtX + ridge * np.eye(P), Xty)
    return {
        "Fc": theta[lay["fc"]:lay["fc"] + 6],
        "Fv": theta[lay["fv"]:lay["fv"] + 6],
        "b": theta[lay["b"]:lay["b"] + 6 * S].reshape(S, 6),
        "m": np.array([theta[lay["m"] + s * 4] for s in range(S)]),
        "u": np.array([theta[lay["m"] + s * 4 + 1:lay["m"] + s * 4 + 4] for s in range(S)]),
        "weights": w,
    }


def estimate(q, qd, sid, par):
    """Kalıntıdan çıkarılacak toplam tahmin (N,6): sürtünme + ofset + yük."""
    est = np.zeros((len(q), N_JOINTS))
    for start in range(0, len(q), CHUNK):
        sl = slice(start, start + CHUNK)
        A, B = payload_regressors(q[sl])
        s = sid[sl]
        for i in range(N_JOINTS):
            est[sl, i] = (par["Fc"][i] * np.tanh(qd[sl, i] / EPS) + par["Fv"][i] * qd[sl, i]
                          + par["b"][s, i] + par["m"][s] * A[:, i]
                          + np.einsum("nk,nk->n", par["u"][s], B[:, i]))
    return est


# ───────────────────────── ana akış ─────────────────────────

def main() -> None:
    if not INPUT_CSV.exists():
        raise FileNotFoundError(f"{INPUT_CSV} yok - önce stage_b_prepare.py çalışmalı.")

    # Çıktı, girdiden küçük (wrench/r_ext/r_int sütunları düşüyor).
    free = shutil.disk_usage(HERE).free
    need = INPUT_CSV.stat().st_size * 0.75
    if free < need:
        raise RuntimeError(
            f"Diskte yer yok: çıktı için ~{need/1e9:.1f} GB gerek, boş {free/1e9:.1f} GB.\n"
            f"  Eski/gereksiz çıktıları (örn. önceki stage_c_features.csv) silip tekrar dene.")

    rng = np.random.default_rng(0)
    self_check_regressors(rng.uniform(-np.pi, np.pi, (200, 6)))
    print("Toplu yük regresörleri, satır satır Jacobian ile doğrulandı.")

    print(f"Okunuyor: {INPUT_CSV} ...")
    keep = (["run_id", "t", "use_case", "task_run", "split"]
            + [f"{p}_{j}" for j in range(1, 7) for p in ("q", "qd", "tau", "r_int", "r_ext")])
    df = pd.read_csv(INPUT_CSV, usecols=keep)
    print(f"  {len(df):,} satır.")

    use_cases = sorted(df["use_case"].unique())
    S = len(use_cases)
    sid = pd.Categorical(df["use_case"], categories=use_cases).codes.astype(np.int64)
    q = df[[f"q_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)
    qd = df[[f"qd_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)
    # HEDEF: KTS'siz toplam kalıntı  r_top = r_int + r_ext = τ_ölç - τ_model
    r_top = (df[[f"r_int_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)
             + df[[f"r_ext_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64))
    split = df["split"].to_numpy()
    train_idx = np.flatnonzero(split == "train")

    # İki varyantı da çöz, val'de hangisi daha iyi genelleşiyor ölç: varsayım değil sonuç karar versin.
    variants = {}
    for name, use_payload in (("sabit ofset", False), ("yük fiziği", True)):
        print(f"\nRegresyon çözülüyor (yalnız train): {name} ...")
        par = fit_calibration(q, qd, r_top, sid, S, train_idx, payload=use_payload)
        r_new = r_top - estimate(q, qd, sid, par)
        val = split == "val"
        # eklem başına val std'sinin ham val std'sine oranı; küçük = iyi. Ortalaması skor.
        score = float(np.mean(r_new[val].std(0) / r_top[val].std(0)))
        variants[name] = (par, r_new, score)
        print(f"  val'de ortalama (SONRA/ÖNCE) std oranı: {score:.3f}   (küçük = iyi)")
    best = min(variants, key=lambda k: variants[k][2])
    par, r_new, _ = variants[best]
    print(f"\n>>> SEÇİLEN: {best}  (val skoru {variants[best][2]:.3f} vs "
          f"{min(v[2] for k, v in variants.items() if k != best):.3f}; "
          f"diğeri {[k for k in variants if k != best][0]!r})")

    # ── Rapor (seçilen varyant) ─────────────────────────────────────────
    print("\nSürtünme katsayıları (train'den):")
    print(f"  {'eklem':<6}{'Fc [Nm]':>10}{'Fv [Nm.s/rad]':>16}")
    for j in range(6):
        flag = "  <- NEGATİF, fiziksel değil" if (par["Fc"][j] < 0 or par["Fv"][j] < 0) else ""
        print(f"  J{j+1:<5}{par['Fc'][j]:>10.3f}{par['Fv'][j]:>16.3f}{flag}")

    if best == "yük fiziği":
        print("\nSenaryo başına ETKİN EKSTRA YÜK (FMU'nun varsaydığına göre):")
        print(f"  {'use_case':<24}{'m [kg]':>9}{'COG x':>9}{'COG y':>9}{'COG z':>9}   (COG: flanş çerçevesinde, m)")
        for s_, u in enumerate(use_cases):
            m = par["m"][s_]
            cog = par["u"][s_] / m if abs(m) > 0.05 else np.full(3, np.nan)
            print(f"  {u:<24}{m:>9.2f}{cog[0]:>9.3f}{cog[1]:>9.3f}{cog[2]:>9.3f}")

    print("\nSenaryo ofsetleri b [Nm]:")
    print(f"  {'use_case':<24}" + "".join(f"{'J'+str(j):>9}" for j in range(1, 7)))
    for s_, u in enumerate(use_cases):
        print(f"  {u:<24}" + "".join(f"{v:>9.2f}" for v in par["b"][s_]))

    print("\nToplam kalıntı r_top std'si [Nm]:  ÖNCE -> SONRA   (düşmesi = düzeltme işe yarıyor)")
    print(f"  {'eklem':<6}" + "".join(f"{s_:>22}" for s_ in ("train", "val", "test")))
    for j in range(6):
        cells = []
        for sp in ("train", "val", "test"):
            m = split == sp
            cells.append(f"{r_top[m, j].std():>8.2f} -> {r_new[m, j].std():<8.2f}")
        print(f"  J{j+1:<5}" + "".join(f"{c:>22}" for c in cells))

    print("\nDüzeltme SONRASI r_top ortalaması, val+test satırlarında (sıfıra yakın olmalı):")
    vt = split != "train"
    print(f"  {'use_case':<24}" + "".join(f"{'J'+str(j):>9}" for j in range(1, 7)))
    for s_, u in enumerate(use_cases):
        m = vt & (sid == s_)
        print(f"  {u:<24}" + "".join(f"{r_new[m, j].mean():>9.2f}" for j in range(6)))

    OUTPUT_JSON.write_text(json.dumps({
        "model": "r_top[i] ~ Fc*tanh(qd/eps) + Fv*qd + b[s,i]" +
                 (" + m[s]*A_i(q) + u[s].B_i(q)" if best == "yük fiziği" else ""),
        "selected_variant": best,
        "val_score_by_variant": {k: v[2] for k, v in variants.items()},
        "target": "r_top = tau_meas - tau_model (KTS'siz; KTS = UR kontrolcu tahmini, kullanilmiyor)",
        "eps": EPS, "g": G,
        "fitted_on": "train split only",
        "n_train_rows": int(len(train_idx)),
        "Fc": par["Fc"].tolist(), "Fv": par["Fv"].tolist(),
        "b_by_use_case": {u: par["b"][s_].tolist() for s_, u in enumerate(use_cases)},
        "payload_by_use_case": {u: {"m_kg": float(par["m"][s_]),
                                    "u_kg_m": par["u"][s_].tolist()}
                                for s_, u in enumerate(use_cases)},
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nYazıldı: {OUTPUT_JSON}")

    # ── Son eğitim tablosu: yalnız modelin kullanacağı sütunlar ────────────
    out = df[["run_id", "t", "use_case", "task_run", "split"]].copy()
    for j in range(1, 7):
        out[f"q_{j}"] = df[f"q_{j}"]
    for j in range(1, 7):
        out[f"qd_{j}"] = df[f"qd_{j}"]
    for j in range(1, 7):
        out[f"tau_{j}"] = df[f"tau_{j}"]
    for j in range(6):
        out[f"r_tot_{j+1}"] = r_new[:, j]      # kalıntı modelin 6 kanallı girdisi
    out.to_csv(OUTPUT_CSV, index=False, float_format="%.6f")
    print(f"Yazıldı: {OUTPUT_CSV}  ({len(out):,} satır, {len(out.columns)} sütun)")
    print("  kalıntı modeli girdisi : r_tot_1..6 (6 kanal)")
    print("  ham model girdisi      : q_1..6, qd_1..6, tau_1..6 (18 kanal)")


if __name__ == "__main__":
    main()
