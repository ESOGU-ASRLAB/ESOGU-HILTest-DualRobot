"""
export_figure_data.py
======================
Makale şekilleri (PR/ROC eğrisi, ağırlık taraması) için gerçek pencere-bazlı
skorları ve etiketleri dışa aktarır. `evaluate_faults.py`'nin AYNI fonksiyonlarını
kullanır (gather/inject/score/load_model) - tek doğruluk kaynağı; şekillerdeki
hiçbir sayı elle girilmez.

Çıktı: docs/figures/fig_data_v4.npz - residual/raw/fused skorlar + etiket +
log-normalizasyon parametreleri, test kümesi (temiz + 4 arıza x 1x şiddet,
%8 yaygınlık - fusion_v4/fusion_config.json ile AYNI kurulum).

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 export_figure_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from evaluate_faults import (FAULTS, PREVALENCE, SEED, gather, inject,
                             load_model, score)
from stage_b_prepare import load_fmu_solver
from train_ae import TRAIN_CSV, build_window_starts

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "anomaly_detection" / "docs" / "figures" / "fig_data_v4.npz"
LOG_EPS = 1e-9


def main() -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    m_res, meta_res = load_model("residual", device)
    m_raw, meta_raw = load_model("raw16", device)
    solver = load_fmu_solver()

    cols = ["run_id", "split"] + [f"{p}_{j}" for p in ("q", "qd", "tau", "r_tot")
                                  for j in range(1, 7)]
    df = pd.read_csv(TRAIN_CSV, usecols=cols)
    arrs = {p: df[[f"{p}_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)
            for p in ("q", "qd", "tau", "r_tot")}
    starts = build_window_starts(df["run_id"].to_numpy(), df["split"].to_numpy())

    rng = np.random.default_rng(SEED)
    test_starts = starts["test"]
    clean = gather(arrs, test_starts)
    s_res_clean = score(m_res, meta_res, clean, device)
    s_raw_clean = score(m_raw, meta_raw, clean, device)

    n_f = int(round(len(test_starts) * PREVALENCE / (1 - PREVALENCE) / len(FAULTS)))
    s_res_fault, s_raw_fault, fault_name = [], [], []
    for f in FAULTS:
        pick = rng.choice(len(test_starts), n_f, replace=False)
        base = {k: v[pick] for k, v in clean.items()}
        W = inject(f, 1.0, {k: v.copy() for k, v in base.items()}, solver, rng)
        s_res_fault.append(score(m_res, meta_res, W, device))
        s_raw_fault.append(score(m_raw, meta_raw, W, device))
        fault_name += [f] * n_f

    s_res = np.concatenate([s_res_clean] + s_res_fault)
    s_raw = np.concatenate([s_raw_clean] + s_raw_fault)
    y = np.concatenate([np.zeros(len(s_res_clean), bool),
                        np.ones(sum(len(x) for x in s_res_fault), bool)])
    names = np.array(["clean"] * len(s_res_clean) + fault_name)

    fc = json.loads((HERE.parent.parent / "anomaly_detection" / "fusion_v4"
                     / "fusion_config.json").read_text(encoding="utf-8"))
    ln = fc["log_norm"]
    z_res = (np.log10(s_res + LOG_EPS) - ln["residual"]["mean"]) / ln["residual"]["std"]
    z_raw = (np.log10(s_raw + LOG_EPS) - ln["raw"]["mean"]) / ln["raw"]["std"]
    w = fc["w_kal"]
    fused = w * z_res + (1 - w) * z_raw

    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez(OUT, y=y, s_res=s_res, s_raw=s_raw, z_res=z_res, z_raw=z_raw,
            fused=fused, fault_name=names, w=w)
    print(f"Yazıldı: {OUT}  ({len(y):,} pencere, %{100*y.mean():.1f} arızalı)")
    print(f"  temiz: {len(s_res_clean):,}  arıza türü başına: {n_f:,} x {len(FAULTS)}")


if __name__ == "__main__":
    main()
