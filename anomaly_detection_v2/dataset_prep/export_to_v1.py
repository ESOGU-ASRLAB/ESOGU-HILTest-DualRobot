"""
export_to_v1.py
================
v2'de eğitilen modelleri ve ölçülen kalibrasyonu `anomaly_detection` (v1) paketine
taşır: residual_ae_v4/, raw_ae_v4/, fusion_v4/, current_to_torque.json,
residual_calibration.json.

v1'e taşınan 6 düzeltme:
  1. Veri: training_features.csv (Aşama A-C'den geçmiş, senaryo etiketli, tur-ayrık split)
  2. KTS çıkarıldı: residual 6 kanal (r_tot), ham 16 kanal (q_2..5, qd, tau) - wrench YOK
  3. current_to_torque: RTDE target_moment regresyonu (J2/J3 ölçüm, gerisi aile varsayımı)
  4. Sürtünme + ofset: SENARYO başına (stage_c: Fc/Fv + b[use_case] + yük fiziği[use_case])
  5. Birleşim ağırlığı: evaluate_faults.py'de log-normalizasyon ile ÖLÇÜLDÜ (0,90), önsel değil
  6. Eşik: bu script YALNIZCA OFFLINE (val) eşiği yazar - PLACEHOLDER, gerçek robotta
     yeniden kalibre edilmesi ŞART (fusion_config'te açıkça işaretli).

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 export_to_v1.py
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from train_ae import LSTMAutoencoder, MODELS, OUT_ROOT, WINDOW

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
V1 = HERE.parent.parent / "anomaly_detection"

RESIDUAL_MODEL = "residual"
RAW_MODEL = "raw16"
W_RESIDUAL = 0.90     # evaluate_faults.py: normalizasyon=log, val'de seçilen (raw16 ile ölçüldü)
LOG_EPS = 1e-9
QUANTILES = (97, 99, 99.9, 99.99)


def export_onnx(name: str, out_dir: Path) -> dict:
    """Modeli ONNX'e aktarır, PyTorch ile karşılaştırıp doğrular, metadata.json yazar."""
    md = OUT_ROOT / name
    meta = json.loads((md / "metadata.json").read_text(encoding="utf-8"))
    model = LSTMAutoencoder(len(meta["feature_cols"]), meta["hidden"], meta["latent"],
                            WINDOW, meta["dropout"])
    model.load_state_dict(torch.load(md / "model.pt", map_location="cpu"))
    model.eval()

    out_dir.mkdir(parents=True, exist_ok=True)
    dummy = torch.randn(1, WINDOW, len(meta["feature_cols"]))
    onnx_path = out_dir / "model.onnx"
    torch.onnx.export(model, dummy, str(onnx_path), input_names=["window"], output_names=["recon"],
                      dynamic_axes={"window": {0: "batch"}, "recon": {0: "batch"}},
                      opset_version=17, dynamo=False)

    import onnxruntime as ort
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    x = torch.randn(16, WINDOW, len(meta["feature_cols"]))
    with torch.no_grad():
        ref = model(x).numpy()
    out = sess.run(None, {"window": x.numpy()})[0]
    diff = float(np.abs(ref - out).max())
    print(f"  {name}: ONNX vs PyTorch max fark {diff:.2e}  {'OK' if diff < 1e-4 else 'SORUN!'}")
    if diff >= 1e-4:
        raise SystemExit(f"{name}: ONNX dışa aktarımı güvenilmez.")

    # v1'in detector.py'sinin OnnxAE sınıfı bu ANAHTARLARI okuyor (window_size, features,
    # threshold, friction_applied) - eski şemayla birebir uyumlu olsun diye ekleniyor.
    out_meta = dict(meta)
    out_meta["features"] = len(meta["feature_cols"])
    out_meta["friction_applied"] = True     # v2 hattında sürtünme+ofset+yük HER ZAMAN uygulanıyor
    (out_dir / "metadata.json").write_text(json.dumps(out_meta, indent=2), encoding="utf-8")
    return meta


def fused_regime_thresholds(res_we: pd.DataFrame, raw_we: pd.DataFrame, log_res: dict, log_raw: dict):
    """log-normalize edilmiş birleşik skorun (train'de değil VAL'de) rejim-koşullu persentilleri."""
    v_res = res_we[res_we.split == "val"].sort_values("start").reset_index(drop=True)
    v_raw = raw_we[raw_we.split == "val"].sort_values("start").reset_index(drop=True)
    assert (v_res.start.to_numpy() == v_raw.start.to_numpy()).all(), \
        "residual ve raw16 val pencereleri hizalı değil - aynı build_window_starts'tan gelmeli"
    z_res = (np.log10(v_res.error.to_numpy() + LOG_EPS) - log_res["mean"]) / log_res["std"]
    z_raw = (np.log10(v_raw.error.to_numpy() + LOG_EPS) - log_raw["mean"]) / log_raw["std"]
    fused = W_RESIDUAL * z_res + (1 - W_RESIDUAL) * z_raw
    moving = v_res.moving.to_numpy()
    thr = {}
    for regime, mask in (("static", ~moving), ("moving", moving)):
        thr[regime] = {f"p{q:g}": float(np.percentile(fused[mask], q)) for q in QUANTILES}
    return thr, float(moving.mean())


def log_norm_params(we: pd.DataFrame) -> dict:
    v = we[we.split == "val"]["error"].to_numpy()
    lv = np.log10(v + LOG_EPS)
    return {"mean": float(lv.mean()), "std": float(lv.std())}


def main() -> None:
    print("=== ONNX dışa aktarımı ===")
    meta_res = export_onnx(RESIDUAL_MODEL, V1 / "residual_ae_v4")
    meta_raw = export_onnx(RAW_MODEL, V1 / "raw_ae_v4")

    print("\n=== Birleşim kalibrasyonu (log-normalizasyon, val'den) ===")
    res_we = pd.read_csv(OUT_ROOT / RESIDUAL_MODEL / "window_errors.csv")
    raw_we = pd.read_csv(OUT_ROOT / RAW_MODEL / "window_errors.csv")
    log_res = log_norm_params(res_we)
    log_raw = log_norm_params(raw_we)
    thr, moving_frac = fused_regime_thresholds(res_we, raw_we, log_res, log_raw)
    print(f"  val pencerelerinin %{100*moving_frac:.1f}'i hareketli")
    for r in ("static", "moving"):
        print(f"  {r:<7}" + "  ".join(f"{k}={v:.4f}" for k, v in thr[r].items()))

    fusion_dir = V1 / "fusion_v4"
    fusion_dir.mkdir(parents=True, exist_ok=True)
    (fusion_dir / "fusion_config.json").write_text(json.dumps({
        "PROVISIONAL": True,
        "provisional_note": (
            "Bu esikler OFFLINE val kumesinden - GERCEK ROBOT KALIBRASYONU DEGIL. "
            "README'nin kendi kuralı: cevrimdisi esik donanima tasinmaz (21.08.2026, 26.08.2026 "
            "deneyimleri). Robotta calistirmadan once calibrate_cell.py ile (ya da esdegeriyle) "
            "yeniden olculmesi SART."),
        "norm": "log",
        "log_norm": {"residual": log_res, "raw": log_raw, "eps": LOG_EPS},
        "w_kal": W_RESIDUAL, "w_ham": round(1 - W_RESIDUAL, 4),
        "w_source": "measured (evaluate_faults.py, fiziksel-tutarlı arıza enjeksiyonu, "
                    f"3 normalizasyon x raw16/raw18/raw24 tarandı, secilen: raw16 + log)",
        "threshold_by_regime": thr,
        "regime_threshold": True,
        "motion_qd_min": 0.02,
        "moving_val_fraction": moving_frac,
        "residual": {"threshold": meta_res["threshold"]},
        "raw": {"threshold": meta_raw["threshold"]},
        "friction_applied": True,
        "kts_removed": True,
        "calibrated_on": "offline (training_features.csv, val split)",
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_models": {"residual": RESIDUAL_MODEL, "raw": RAW_MODEL},
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  Yazıldı: {fusion_dir / 'fusion_config.json'}")

    # SİLİNMİYOR, ARŞİVLENİYOR: bunlar gerçek robotta (21-26.08.2026, 15.627 karar)
    # kalibre edilmiş saha verisi ve hiç git'e commit edilmemiş - kaybı geri
    # alınamaz. backup_anomaly_detection/ zaten eski nesilleri böyle saklıyor
    # (README: "v2 artefaktları ... pakettten çıkarıldı; yedeğin altında durur").
    # ÖNCE arşivlenir, SONRA yeni dosyalar aynı isimle yazılır (current_to_torque.json
    # ismi tekrar kullanılıyor - sıra ters olursa yeni dosya "eski" diye arşivlenir).
    print("\n=== Eskiyen v3 dosya/dizinlerini arşivle (SİLİNMİYOR) ===")
    archive = V1 / "backup_anomaly_detection" / "anomaly_detection_v3_real_cell"
    archive.mkdir(parents=True, exist_ok=True)
    for p in [V1 / "fusion_v3", V1 / "residual_ae_v3", V1 / "raw_ae_v3",
              V1 / "current_to_torque.json", V1 / "friction_model.json",
              V1 / "residual_calibration_fric.json"]:
        if p.exists():
            dest = archive / p.name
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(p), str(dest))
            print(f"  arşivlendi: {p.name} -> {dest}")

    print("\n=== Kalibrasyon dosyalarını kopyala ===")
    shutil.copy(DATA / "current_to_torque_v2.json", V1 / "current_to_torque.json")
    print(f"  {V1 / 'current_to_torque.json'}")
    shutil.copy(DATA / "residual_calibration_v2.json", V1 / "residual_calibration.json")
    print(f"  {V1 / 'residual_calibration.json'}")

    print("\nTamam. Sırada: features.py / detector.py / detector_node.py / setup.py / "
          "launch / README güncellemesi.")


if __name__ == "__main__":
    main()
