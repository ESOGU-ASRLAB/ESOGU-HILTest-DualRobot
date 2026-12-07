"""
export_runtime.py
==================
Eğitilmiş KALINTI modelini ve canlı sistemin ihtiyaç duyduğu HER ŞEYİ tek bir klasöre
toplar:  anomaly_detection_v2/runtime/

    residual.onnx         modelin ONNX hali (PyTorch olmadan, onnxruntime ile çalışır)
    runtime_config.json   normalizasyon (ortalama/std), rejim-koşullu eşikler, akım->tork
                          katsayıları, sürtünme, senaryo başına ofset + ekstra yük,
                          SG türev ayarı, delik eşiği...

Neden tek klasör? Canlı düğüm, eğitim dosyalarına (data/...) hiç bakmadan yalnız bunu
okur. Böylece "eğitimde hangi katsayıyı kullandım?" sorusu tek bir yerde durur.

Ayrıca iki doğrulama yapar:
  1) ONNX çıktısı PyTorch çıktısıyla aynı mı?
  2) Tek bir kararın ne kadar sürdüğü (canlı bütçe: 50 ms).

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 export_runtime.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from train_ae import LSTMAutoencoder, OUT_ROOT, WINDOW

HERE = Path(__file__).resolve().parent
RUNTIME = HERE.parent / "runtime"
DATA = HERE / "data"
MOVING_QD = 0.02           # evaluate_faults.py / analyze_errors.py'deki rejim tanımıyla AYNI
QUANTILES = (97, 99, 99.9, 99.99)


def main() -> None:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    md = OUT_ROOT / "residual"
    meta = json.loads((md / "metadata.json").read_text(encoding="utf-8"))
    cal = json.loads((DATA / "residual_calibration_v2.json").read_text(encoding="utf-8"))
    c2t = json.loads((DATA / "current_to_torque_v2.json").read_text(encoding="utf-8"))

    # Rejim-koşullu eşikler: VAL temiz pencerelerinin hataları, hareketli/durağan ayrı persentil.
    # (window_errors.csv analyze_errors.py'nin çıktısı; 'moving' = pencerede max|qd| > 0,02.)
    we = pd.read_csv(md / "window_errors.csv")
    val = we[we["split"] == "val"]
    thr = {}
    for regime, mask in (("static", ~val["moving"]), ("moving", val["moving"])):
        e = val.loc[mask, "error"]
        thr[regime] = {f"p{q:g}": float(np.percentile(e, q)) for q in QUANTILES}

    use_cases = {}
    for u, b in cal["b_by_use_case"].items():
        pl = cal["payload_by_use_case"][u]
        use_cases[u] = {"b": b, "m": pl["m_kg"], "u": pl["u_kg_m"]}

    cfg = {
        "onnx": "residual.onnx",
        "window": meta["window_size"], "stride": meta["stride"],
        "feature_cols": meta["feature_cols"], "mean": meta["mean"], "std": meta["std"],
        "moving_qd": MOVING_QD,
        "thresholds": thr,
        "nm_per_amp": c2t["nm_per_amp"],
        "friction": {"Fc": cal["Fc"], "Fv": cal["Fv"], "eps": cal["eps"]},
        "g": cal["g"],
        "use_cases": use_cases,
        "sg": {"window": 51, "poly": 3, "dt": 0.002},      # stage_b_prepare.py ile AYNI
        "run_break_s": 0.020,                              # stage_a_prepare.py RUN_BREAK_SECONDS ile AYNI
        "calibration_variant": cal.get("selected_variant"),
        "trained_on": meta["train_csv"], "best_epoch": meta["best_epoch"],
    }
    (RUNTIME / "runtime_config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

    # ── ONNX dışa aktarımı ──
    model = LSTMAutoencoder(len(meta["feature_cols"]), meta["hidden"], meta["latent"],
                            WINDOW, meta["dropout"])
    model.load_state_dict(torch.load(md / "model.pt", map_location="cpu"))
    model.eval()
    dummy = torch.randn(1, WINDOW, len(meta["feature_cols"]))
    onnx_path = RUNTIME / cfg["onnx"]
    torch.onnx.export(model, dummy, str(onnx_path), input_names=["window"], output_names=["recon"],
                      dynamic_axes={"window": {0: "batch"}, "recon": {0: "batch"}},
                      opset_version=17, dynamo=False)

    # ── Doğrulama 1: ONNX == PyTorch ──
    import onnxruntime as ort
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    x = torch.randn(16, WINDOW, len(meta["feature_cols"]))
    with torch.no_grad():
        ref = model(x).numpy()
    out = sess.run(None, {"window": x.numpy()})[0]
    diff = float(np.abs(ref - out).max())
    print(f"ONNX vs PyTorch, en büyük mutlak fark: {diff:.2e}  {'OK' if diff < 1e-4 else 'SORUN!'}")
    if diff >= 1e-4:
        raise SystemExit("ONNX çıktısı PyTorch ile uyuşmuyor - dışa aktarım güvenilmez.")

    # ── Doğrulama 2: tek karar gecikmesi (canlı bütçe: 50 ms / karar) ──
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    s1 = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    w = np.random.randn(1, WINDOW, len(meta["feature_cols"])).astype(np.float32)
    for _ in range(20):
        s1.run(None, {"window": w})
    t0 = time.perf_counter()
    for _ in range(200):
        s1.run(None, {"window": w})
    ms = (time.perf_counter() - t0) / 200 * 1e3
    print(f"ONNX (CPU, 1 iş parçacığı) karar başına: {ms:.2f} ms   (bütçe 50 ms)")

    print(f"\nYazıldı: {RUNTIME}")
    print("Rejim-koşullu eşikler (val temiz pencerelerden):")
    for r in ("static", "moving"):
        print(f"  {r:<7}" + "  ".join(f"{k}={v:.4f}" for k, v in thr[r].items()))
    print(f"Senaryolar: {sorted(use_cases)}")


if __name__ == "__main__":
    main()
