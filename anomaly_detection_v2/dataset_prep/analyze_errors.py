"""
analyze_errors.py
==================
Eğitilmiş bir özkodlayıcının (residual veya raw) val ve test pencerelerindeki
yeniden yapılanma hatalarını (anomali skorlarını) senaryo / tur / hareket
durumuna göre döker. Amaç: hata dağılımının ağır kuyruğunun NEREDEN geldiğini
ve eşiğin yeni verilerde ne kadar yanlış alarm ürettiğini görmek.

    python3 analyze_errors.py residual
    python3 analyze_errors.py raw

Hiçbir modeli/veriyi DEĞİŞTİRMEZ. Pencere hatalarını
data/models/<model>/window_errors.csv dosyasına da yazar (sonradan grafik/inceleme için).

Yorumlama ipucu: eşik val hatalarının %97'lik dilimi (P97) olduğundan, val'de
pencerelerin ~%3'ü eşiği zaten aşar (tanım gereği). Test'te bu oran %3'ten
çok büyükse, test verisi val'e benzemiyor demektir (dağılım kayması).
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
import torch

from train_ae import (MODELS, OUT_ROOT, TRAIN_CSV, WINDOW, LSTMAutoencoder,
                      batch_windows, build_window_starts, window_errors)

MOVING_QD = 0.02   # bir pencerede max|qd| bunu aşarsa "hareketli" pencere [rad/s]


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in MODELS:
        raise SystemExit("Kullanım: python3 analyze_errors.py residual|raw")
    name = sys.argv[1]
    model_dir = OUT_ROOT / name
    meta = json.loads((model_dir / "metadata.json").read_text(encoding="utf-8"))
    cols = meta["feature_cols"]
    theta = meta["threshold"]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # "raw24" gibi türetilmiş modellerde CSV'de olmayan kanallar (sin_q_*, cos_q_*) var -
    # gerçekte OKUNAN sütunlar train_ae.py'deki read_cols/transform ile aynı olmalı.
    read_cols_model = MODELS[name].get("read_cols", cols)
    qd_cols = [f"qd_{j}" for j in range(1, 7)]
    read_cols = list(dict.fromkeys(["run_id", "split", "use_case", "task_run"] + read_cols_model + qd_cols))
    df = pd.read_csv(TRAIN_CSV, usecols=read_cols)

    # Eğitimdeki normalizasyonun AYNISI (metadata'daki ortalama/std): yeniden hesaplamıyoruz.
    data = MODELS[name]["transform"](df) if "transform" in MODELS[name] else df[cols].to_numpy(dtype=np.float64)
    X = torch.tensor(((data - np.array(meta["mean"])) / np.array(meta["std"])).astype(np.float32),
                     device=device)
    qd_abs = df[qd_cols].abs().max(axis=1).to_numpy()

    starts = build_window_starts(df["run_id"].to_numpy(), df["split"].to_numpy())
    model = LSTMAutoencoder(len(cols), meta["hidden"], meta["latent"], WINDOW, meta["dropout"]).to(device)
    model.load_state_dict(torch.load(model_dir / "model.pt", map_location=device))
    offs = torch.arange(WINDOW, device=device)

    frames = []
    for sp in ("train", "val", "test"):
        st = starts[sp]
        if sp == "train" and len(st) > 40_000:      # train'i de görmek için, hızlı olsun diye örnekle
            st = np.random.default_rng(0).choice(st, 40_000, replace=False)
        err = window_errors(model, X, torch.tensor(st, device=device), offs, device)
        # Pencerenin hareketli olup olmadığı: 100 satırın max |qd|'sinin maksimumu.
        # (Ucuz yol: her pencere için qd_abs'in pencere maksimumunu tek seferde alıyoruz.)
        idx = st[:, None] + np.arange(WINDOW)[None, :]
        moving = qd_abs[idx].max(axis=1) > MOVING_QD
        frames.append(pd.DataFrame({
            "split": sp, "use_case": df["use_case"].to_numpy()[st],
            "task_run": df["task_run"].to_numpy()[st], "start": st,
            "moving": moving, "error": err}))
    res = pd.concat(frames, ignore_index=True)
    res["above"] = res["error"] > theta
    res.to_csv(model_dir / "window_errors.csv", index=False)

    pd.set_option("display.width", 200)
    print(f"\nModel: {name}   eşik θ (val P97) = {theta:.4f}   [val kaybı {meta['best_val_loss']:.4f}]")

    def block(g):
        e = g["error"]
        return pd.Series({"n": len(g), "medyan": e.median(), "P90": e.quantile(.9),
                          "P99": e.quantile(.99), "θ_üstü_%": 100 * g["above"].mean()})

    print("\n=== Bölüm bazında (θ_üstü_% : eşiği aşan pencere yüzdesi; val'de ~3 olmalı) ===")
    print(res.groupby("split").apply(block, include_groups=False).loc[["train", "val", "test"]].round(3).to_string())

    print("\n=== Hareket durumuna göre (val+test) ===")
    vt = res[res["split"] != "train"]
    print(vt.groupby("moving").apply(block, include_groups=False).round(3).to_string())

    print("\n=== Senaryo x bölüm (θ_üstü_%) ===")
    print((res.groupby(["use_case", "split"])["above"].mean() * 100).unstack().round(1)
          [["train", "val", "test"]].to_string())

    print("\n=== En yüksek hatalı turlar (val+test, θ_üstü_% sırasıyla ilk 12) ===")
    t = vt.groupby(["use_case", "task_run", "split"]).apply(block, include_groups=False).reset_index()
    t["task_run"] = t["task_run"].str[:34]
    print(t.sort_values("θ_üstü_%", ascending=False).head(12).round(3).to_string(index=False))
    print(f"\nPencere hataları kaydedildi: {model_dir / 'window_errors.csv'}")


if __name__ == "__main__":
    main()
