"""
train_ae.py
============
LSTM özkodlayıcı (LSTM Autoencoder, LSTM-AE) eğitir. İki model var:

    python3 train_ae.py residual   # kalıntı modeli: 6 kanal (r_tot_1..6)
    python3 train_ae.py raw        # ham model: 18 kanal (q, qd, tau; her biri 6 eklem)

Özkodlayıcı nedir? (kısaca)
---------------------------
Bir sinir ağı, girdisi olan 0,2 saniyelik bir sinyal penceresini (100 örnek x
kanal sayısı) önce küçük bir "özet vektöre" (kodlayıcı, encoder) sıkıştırır,
sonra o özetten pencereyi geri kurmaya çalışır (kodçözücü, decoder). SADECE
NORMAL veriyle eğitilir. Normal davranışı iyi yeniden kurmayı öğrenir; hiç
görmediği anormal bir davranış gelince yeniden kurma hatası (MSE) büyür ->
"anomali skoru" bu hata.

Eşik (θ): doğrulama (val) pencerelerinin hatalarının %97'lik dilimi (P97),
245.pdf ile aynı. (P99 ve P99,9 da metadata'ya kaydediliyor, ileride gerekirse.)

Pencereler (T=100, stride=25) diske yazılmaz: tüm özellik tablosu normalize edilip
GPU belleğine konur, pencere "şu satırdan başlayan 100 satır" diye anında kesilir.
Bir pencere ancak 100 satırın hepsi aynı run_id VE aynı split'e aitse geçerlidir
(oturum sınırı veya train/val/test sınırı asla bir pencerenin içinden geçmez).

Çıktılar (data/models/<residual|raw>/):
    model.pt          en iyi (val kaybı en düşük) ağırlıklar
    metadata.json     kanal sırası, normalizasyon (ortalama/std), eşikler, hiperparametreler
    training_log.csv  epoch başına train/val kaybı
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn

HERE = Path(__file__).resolve().parent
TRAIN_CSV = Path(os.environ.get("ANOMALY_V2_TRAIN_CSV", str(HERE / "data" / "training_features.csv")))
OUT_ROOT = Path(os.environ.get("ANOMALY_V2_MODEL_DIR", str(HERE / "data" / "models")))

# ── 245.pdf ile aynı hiperparametreler ──
WINDOW = 100          # T: pencere uzunluğu (100 örnek = 0,2 sn @ 500 Hz)
STRIDE = 25           # pencere adımı (%75 örtüşme)
BATCH = 256
LR = 1e-3
DROPOUT = 0.15
CLIP_NORM = 1.0       # gradyan kırpma
SCHED_FACTOR, SCHED_PATIENCE = 0.5, 8      # ReduceLROnPlateau
EARLY_STOP_PATIENCE = 25
MAX_EPOCHS = int(os.environ.get("ANOMALY_V2_MAX_EPOCHS", "300"))
# Deneme koşuları için eğitim penceresi sayısını sınırlar (0 = sınırsız).
MAX_TRAIN_WINDOWS = int(os.environ.get("ANOMALY_V2_MAX_TRAIN_WINDOWS", "0"))
SEED = int(os.environ.get("ANOMALY_V2_SEED", "0"))

# Modele göre kanallar ve boyutlar. hidden = LSTM'lerin gizli boyutu, latent = özet vektörün boyutu.
MODELS = {
    "residual": dict(cols=[f"r_tot_{j}" for j in range(1, 7)], hidden=128, latent=32),
    "raw": dict(cols=([f"q_{j}" for j in range(1, 7)] + [f"qd_{j}" for j in range(1, 7)]
                      + [f"tau_{j}" for j in range(1, 7)]), hidden=256, latent=64),
    # 16 kanal: q_1 (dikey eksen) ve q_6 (bilek 3, sınırsız dönen eksen) çıkarıldı. İkisi de
    # yerçekimi torkuna girmiyor - yalnızca "kol o an nereye bakıyor"yu taşıyor, arıza sinyali
    # değil. Ölçülen: "raw" (18 kanal) modelinde iki TUR neredeyse tamamen "anomali" çıkmıştı
    # (UR10E test %28,8, PICKPLACE val %19,2 pencere eşik üstü) - sebebi q_6'nın o turlarda
    # eğitim aralığının %44'ü ve %12'si dışına çıkması, gerçek bir arıza değil. "raw16" bu
    # gürültü kaynağını çıkarıp genelleşmenin düzelip düzelmediğini sınamak için.
    "raw16": dict(cols=([f"q_{j}" for j in range(2, 6)] + [f"qd_{j}" for j in range(1, 7)]
                        + [f"tau_{j}" for j in range(1, 7)]), hidden=256, latent=64),
    # 24 kanal: q, ham açı yerine (sin q, cos q) çifti olarak kodlanıyor. Neden: q_6 (bilek 3)
    # sınırsız dönen bir eksen - "0,3 rad fazla" ile "0,3 rad fazla + 2π" FİZİKSEL olarak aynı
    # poz ama ham açı sayısal olarak tamamen farklı; z-skor normalizasyonu bunu "eğitim
    # aralığının dışı" sanıp modeli bozuyordu (raw16'da hafifledi ama sürüyordu). sin/cos her
    # zaman [-1,1]'de, dönüş sayısından bağımsız - problem kanalı ATMADAN çözülüyor, enkoder
    # arızasının ihtiyaç duyduğu poz bilgisi de kaybolmuyor.
    "raw24": dict(
        read_cols=[f"q_{j}" for j in range(1, 7)] + [f"qd_{j}" for j in range(1, 7)]
                  + [f"tau_{j}" for j in range(1, 7)],
        cols=([f"sin_q_{j}" for j in range(1, 7)] + [f"cos_q_{j}" for j in range(1, 7)]
              + [f"qd_{j}" for j in range(1, 7)] + [f"tau_{j}" for j in range(1, 7)]),
        transform=lambda df: np.concatenate([
            np.sin(df[[f"q_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)),
            np.cos(df[[f"q_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)),
            df[[f"qd_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64),
            df[[f"tau_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64),
        ], axis=1),
        hidden=256, latent=64),
}


class LSTMAutoencoder(nn.Module):
    """Kodlayıcı: 2 katmanlı LSTM -> son adımın gizli durumu -> Linear -> özet vektör (latent).
    Kodçözücü: özet vektörü T kez KOPYALA (RepeatVector) -> 2 katmanlı LSTM -> Linear -> girdi boyutu.
    """

    def __init__(self, n_ch: int, hidden: int, latent: int, window: int, dropout: float):
        super().__init__()
        self.window = window
        self.encoder = nn.LSTM(n_ch, hidden, num_layers=2, batch_first=True, dropout=dropout)
        self.to_latent = nn.Linear(hidden, latent)
        self.decoder = nn.LSTM(latent, hidden, num_layers=2, batch_first=True, dropout=dropout)
        self.out = nn.Linear(hidden, n_ch)

    def forward(self, x):                              # x: (B, T, C)
        _, (h, _) = self.encoder(x)                    # h: (2, B, hidden) - her katmanın son gizli durumu
        z = self.to_latent(h[-1])                      # (B, latent) - üst katmanın özeti
        z_rep = z.unsqueeze(1).repeat(1, self.window, 1)   # (B, T, latent): aynı özet her zaman adımına
        dec, _ = self.decoder(z_rep)                   # (B, T, hidden)
        return self.out(dec)                           # (B, T, C): yeniden kurulmuş pencere


def build_window_starts(run_id: np.ndarray, split: np.ndarray):
    """Her split için geçerli pencerelerin BAŞLANGIÇ satır indekslerini döndürür.

    Fikir: satırları (run_id, split) çiftinin değiştiği yerlerde "segment"lere ayırırız;
    her segmentin içinde stride adımıyla, 100 satırın sığdığı her yerden pencere başlatırız.
    """
    change = np.ones(len(run_id), dtype=bool)
    change[1:] = (run_id[1:] != run_id[:-1]) | (split[1:] != split[:-1])
    seg_start = np.flatnonzero(change)
    seg_len = np.diff(np.append(seg_start, len(run_id)))
    starts = {"train": [], "val": [], "test": []}
    for s0, ln in zip(seg_start, seg_len):
        if ln < WINDOW:
            continue
        starts[str(split[s0])].append(s0 + np.arange(0, ln - WINDOW + 1, STRIDE))
    return {k: (np.concatenate(v) if v else np.empty(0, dtype=np.int64)) for k, v in starts.items()}


def batch_windows(X: torch.Tensor, starts: torch.Tensor, offs: torch.Tensor) -> torch.Tensor:
    """X: (N, C) tüm satırlar (GPU'da). starts: (B,) başlangıç indeksleri. -> (B, T, C).
    starts[:, None] + offs[None, :] -> her pencere için 100 ardışık satır indeksi."""
    return X[starts[:, None] + offs[None, :]]


@torch.no_grad()
def window_errors(model, X, starts, offs, device) -> np.ndarray:
    """Her pencere için MSE (tüm T x C üzerinden ortalama). Anomali skoru budur."""
    model.eval()
    errs = []
    for i in range(0, len(starts), 1024):
        st = starts[i:i + 1024]
        x = batch_windows(X, st, offs)
        errs.append(((model(x) - x) ** 2).mean(dim=(1, 2)).cpu())
    return torch.cat(errs).numpy()


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in MODELS:
        raise SystemExit("Kullanım: python3 train_ae.py residual|raw")
    name = sys.argv[1]
    cfg = MODELS[name]
    cols = cfg["cols"]
    out_dir = OUT_ROOT / name
    out_dir.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Model: {name}  kanal: {len(cols)}  cihaz: {device}")

    # "raw24" gibi türetilmiş modellerde CSV'den OKUNAN sütunlar (q, qd, tau) ile modele giren
    # NİHAİ kanallar (sin q, cos q, qd, tau) farklı - transform ikisi arasındaki köprü.
    read_cols = cfg.get("read_cols", cols)
    print(f"Okunuyor: {TRAIN_CSV} ...")
    df = pd.read_csv(TRAIN_CSV, usecols=["run_id", "split"] + read_cols)
    run_id = df["run_id"].to_numpy()
    split = df["split"].to_numpy()
    data = cfg["transform"](df) if "transform" in cfg else df[cols].to_numpy(dtype=np.float64)
    if not np.isfinite(data).all():
        raise ValueError("Veride NaN/inf var - eğitime başlanmıyor.")
    print(f"  {len(df):,} satır.")

    # Normalizasyon: kanal başına z-skor ((x - ortalama) / std). İstatistikler
    # YALNIZCA train satırlarından: val/test'ten öğrenirsek sızıntı olur.
    tr_rows = split == "train"
    mean = data[tr_rows].mean(axis=0)
    std = data[tr_rows].std(axis=0)
    std[std < 1e-8] = 1.0
    X = torch.tensor(((data - mean) / std).astype(np.float32), device=device)

    starts_np = build_window_starts(run_id, split)
    for k, v in starts_np.items():
        print(f"  {k:>5}: {len(v):,} pencere")
    if len(starts_np["train"]) == 0 or len(starts_np["val"]) == 0:
        raise ValueError("train veya val için hiç geçerli pencere yok.")
    tr_starts = starts_np["train"]
    if MAX_TRAIN_WINDOWS and len(tr_starts) > MAX_TRAIN_WINDOWS:
        tr_starts = np.random.default_rng(SEED).choice(tr_starts, MAX_TRAIN_WINDOWS, replace=False)
        print(f"  (deneme: eğitim penceresi {MAX_TRAIN_WINDOWS:,} ile sınırlandı)")
    tr_starts_t = torch.tensor(tr_starts, device=device)
    val_starts_t = torch.tensor(starts_np["val"], device=device)
    offs = torch.arange(WINDOW, device=device)

    model = LSTMAutoencoder(len(cols), cfg["hidden"], cfg["latent"], WINDOW, DROPOUT).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    print(f"  parametre sayısı: {n_params:,}  (bildiri: kalıntı 478.892 / ham 1.907.032; "
          f"tam mimari ayrıntısı bilinmediği için birebir aynı olması beklenmez)")

    opt = torch.optim.Adam(model.parameters(), lr=LR, betas=(0.9, 0.999))
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(
        opt, mode="min", factor=SCHED_FACTOR, patience=SCHED_PATIENCE)
    loss_fn = nn.MSELoss()

    best_val, best_epoch, bad = float("inf"), 0, 0
    log = []
    for epoch in range(1, MAX_EPOCHS + 1):
        t0 = time.time()
        model.train()
        perm = tr_starts_t[torch.randperm(len(tr_starts_t), device=device)]
        run_loss, n_seen = 0.0, 0
        for i in range(0, len(perm), BATCH):
            x = batch_windows(X, perm[i:i + BATCH], offs)
            loss = loss_fn(model(x), x)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), CLIP_NORM)
            opt.step()
            run_loss += loss.item() * len(x)
            n_seen += len(x)
        train_loss = run_loss / n_seen
        val_loss = float(window_errors(model, X, val_starts_t, offs, device).mean())
        sched.step(val_loss)
        lr_now = opt.param_groups[0]["lr"]
        log.append(dict(epoch=epoch, train_loss=train_loss, val_loss=val_loss, lr=lr_now))
        improved = val_loss < best_val
        if improved:
            best_val, best_epoch, bad = val_loss, epoch, 0
            torch.save(model.state_dict(), out_dir / "model.pt")
        else:
            bad += 1
        print(f"  epoch {epoch:>3}  train {train_loss:.4f}  val {val_loss:.4f}  "
              f"lr {lr_now:.1e}  {time.time()-t0:.0f} sn {'*' if improved else ''}")
        if bad >= EARLY_STOP_PATIENCE:
            print(f"  erken durdurma: {EARLY_STOP_PATIENCE} epoch iyileşme yok.")
            break

    # En iyi ağırlıkları geri yükle, val hatalarının persentillerinden eşikleri çıkar.
    model.load_state_dict(torch.load(out_dir / "model.pt", map_location=device))
    val_err = window_errors(model, X, val_starts_t, offs, device)
    thr = {f"p{p}": float(np.percentile(val_err, p)) for p in (97, 99, 99.9)}
    print(f"\nEn iyi epoch: {best_epoch}  val kaybı: {best_val:.4f}")
    print(f"Eşikler (val hata persentilleri): {thr}")

    pd.DataFrame(log).to_csv(out_dir / "training_log.csv", index=False)
    (out_dir / "metadata.json").write_text(json.dumps({
        "model": name, "feature_cols": cols,
        "window_size": WINDOW, "stride": STRIDE,
        "hidden": cfg["hidden"], "latent": cfg["latent"], "dropout": DROPOUT,
        "n_params": n_params, "seed": SEED,
        "mean": mean.tolist(), "std": std.tolist(),
        "threshold": thr["p97"], "thresholds": thr,
        "best_epoch": best_epoch, "best_val_loss": best_val,
        "n_windows": {k: int(len(v)) for k, v in starts_np.items()},
        "train_csv": TRAIN_CSV.name,
    }, indent=2), encoding="utf-8")
    print(f"Kaydedildi: {out_dir}")


if __name__ == "__main__":
    main()
