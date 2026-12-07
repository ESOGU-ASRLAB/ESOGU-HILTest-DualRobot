"""
evaluate_faults.py
===================
İki özkodlayıcıyı (residual, raw) ve skor düzeyinde birleşimlerini SENTETİK
ARIZALARLA değerlendirir. Gerçek arıza etiketimiz olmadığı için (245.pdf gibi)
arızaları normal verinin üzerine biz ekliyoruz.

Protokolün 245.pdf'den FARKLARI (bilerek):
 1) FİZİKSEL TUTARLI enjeksiyon: arıza GERÇEK sinyale (tork tau veya konum q)
    eklenir; hangi model o değişikliği görüyorsa görür. Bildiride her modele ayrı
    genlik verilip "tamamlayıcılık" tasarlanmıştı; burada ortaya çıkarsa doğal çıkar.
      - tork arızası: tau_j'ye eklenen Δ, r_tot_j'ye AYNI miktarda girer
        (çünkü r_tot = tau - tau_model - düzeltme, tau'ya göre doğrusal).
      - enkoder arızası: q_5'e adım eklenir; r_tot'taki etkisini FMU'dan
        (yerçekimi torku farkı) hesaplıyoruz.
 2) ŞİDDET taraması (0,5x / 1x / 2x): tek bir keyfi genliğe bağlı kalmamak için.
 3) Birleşim ağırlığı VAL kümesinde seçilir, sonuçlar TEST'te raporlanır
    (bildiride min-max sınırları arızalı test kümesinden alınıyordu: sızıntı).
 4) Yanlış alarm "saatte kaç" olarak raporlanır (20 karar/sn @ stride 25, 500 Hz).

Arıza tipleri (KTS olmadığı için çarpışma tork darbesi olarak modellenir):
  drift     motor kayması: J3 torkuna rampa                    (0 -> 15 Nm x şiddet)
  collision çarpışma: tüm eklemlerde Gauss tork darbesi         (limitlerin ~%12'si x şiddet)
  noise     tork/akım ölçüm gürültüsü: tüm tau kanalları        (σ = 3,3,2,1,1,1 Nm x şiddet)
  encoder   J5 enkoder adımı: q_5'e sabit sıçrama               (0,3 rad x şiddet)

Etiketleme (bildiri gibi): pencerenin en az %10'u arıza maskesiyle örtüşüyorsa
"arızalı". Burada her arıza pencerenin en az %30'unu kapsıyor.

Çalıştırma:
    cd ~/colcon_ws/src/anomaly_detection_v2/dataset_prep
    python3 evaluate_faults.py
"""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

from stage_b_prepare import load_fmu_solver
from train_ae import OUT_ROOT, TRAIN_CSV, WINDOW, LSTMAutoencoder, build_window_starts

SEED = 0
PREVALENCE = 0.08          # bildirideki gibi ~%8 arızalı pencere (PR-AUC bu orana duyarlı)
SEVERITIES = (0.5, 1.0, 2.0)
DECISIONS_PER_HOUR = 500 / 25 * 3600   # stride 25 @ 500 Hz = 20 karar/sn
FAULTS = ("drift", "collision", "noise", "encoder")

TAU_LIMIT = np.array([330, 330, 150, 56, 56, 56], dtype=float)   # UR10e eklem tork limitleri [Nm]
COLLISION_AMP = 0.12 * TAU_LIMIT                                  # ~[40,40,18,6.7,6.7,6.7]
NOISE_SIGMA = np.array([3, 3, 2, 1, 1, 1], dtype=float)
DRIFT_AMP = 15.0
ENCODER_STEP = 0.3
MOVING_QD = 0.02      # bir pencerede max|qd| bunu aşarsa "hareketli" rejim [rad/s]


# ───────────────────────── pencere toplama ─────────────────────────

def gather(arrs: dict, starts: np.ndarray) -> dict:
    """Her dizi (N, k) için başlangıç indekslerinden (n, T, k) pencereleri keser (KOPYA döner)."""
    idx = starts[:, None] + np.arange(WINDOW)[None, :]
    return {k: v[idx].copy() for k, v in arrs.items()}


# ───────────────────────── arıza enjeksiyonu ─────────────────────────

def inject(fault: str, sev: float, W: dict, solver, rng) -> dict:
    """W: {'q','qd','tau','r_tot'} her biri (n,T,6). Yerinde değiştirir ve döndürür."""
    n = len(W["q"])
    t = np.arange(WINDOW)[None, :]                     # (1, T)
    if fault == "drift":
        ramp = sev * DRIFT_AMP * np.clip((t - 30) / 69.0, 0, 1)      # 30. örnekten 99'a 0 -> A
        W["tau"][:, :, 2] += ramp
        W["r_tot"][:, :, 2] += ramp
    elif fault == "collision":
        c = rng.integers(30, 71, size=(n, 1))                        # darbe merkezi
        sign = rng.choice([-1.0, 1.0], size=(n, 1, 1))
        pulse = np.exp(-0.5 * ((t - c) / 10.0) ** 2)[:, :, None]     # (n,T,1) Gauss, σ=10 örnek (~20 ms)
        delta = sign * sev * COLLISION_AMP[None, None, :] * pulse
        W["tau"] += delta
        W["r_tot"] += delta
    elif fault == "noise":
        noise = rng.normal(size=(n, WINDOW, 6)) * (sev * NOISE_SIGMA)[None, None, :]
        W["tau"] += noise
        W["r_tot"] += noise
    elif fault == "encoder":
        s0 = rng.integers(30, 71, size=n)
        after = (t >= s0[:, None])                                    # (n,T) adımdan sonraki örnekler
        delta = sev * ENCODER_STEP
        # r_tot'a etkisi: FMU'nun yerçekimi torku, q_5 yanlış okununca değişir.
        # (qd=qdd=0 ile - yalnız gravite; adım anında hız/ivme etkisi ihmal.)
        rows, cols = np.nonzero(after)
        q_old = W["q"][rows, cols]
        q_new = q_old.copy()
        q_new[:, 4] += delta
        z = [0.0] * 6
        g_old = np.array([solver.getTorques(list(a), z, z) for a in q_old])
        g_new = np.array([solver.getTorques(list(a), z, z) for a in q_new])
        W["r_tot"][rows, cols] -= (g_new - g_old)
        W["q"][:, :, 4] += delta * after
    else:
        raise ValueError(fault)
    return W


# ───────────────────────── model skorlama ─────────────────────────

def load_model(name, device):
    d = OUT_ROOT / name
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    m = LSTMAutoencoder(len(meta["feature_cols"]), meta["hidden"], meta["latent"],
                        WINDOW, meta["dropout"]).to(device)
    m.load_state_dict(torch.load(d / "model.pt", map_location=device))
    m.eval()
    return m, meta


@torch.no_grad()
def score(model, meta, W: dict, device) -> np.ndarray:
    """(n,T,·) ham pencerelerden model girdisini kur, eğitimdeki normalizasyonu uygula,
    pencere başına MSE döndür."""
    cols = meta["feature_cols"]
    parts = []
    for c in cols:                                   # kanal sırası metadata ile birebir
        if c.startswith("sin_q_"):
            parts.append(np.sin(W["q"][:, :, int(c.rsplit("_", 1)[1]) - 1]))
        elif c.startswith("cos_q_"):
            parts.append(np.cos(W["q"][:, :, int(c.rsplit("_", 1)[1]) - 1]))
        else:
            key, j = c.rsplit("_", 1)
            parts.append(W[key][:, :, int(j) - 1])
    X = np.stack(parts, axis=2)
    X = ((X - np.array(meta["mean"])) / np.array(meta["std"])).astype(np.float32)
    out = []
    for i in range(0, len(X), 1024):
        x = torch.tensor(X[i:i + 1024], device=device)
        out.append(((model(x) - x) ** 2).mean(dim=(1, 2)).cpu())
    return torch.cat(out).numpy()


# ───────────────────────── metrikler ─────────────────────────

def best_f1(y, s):
    p, r, _ = precision_recall_curve(y, s)
    return float(np.max(2 * p * r / np.maximum(p + r, 1e-12)))


def metrics(clean, faulty):
    y = np.r_[np.zeros(len(clean)), np.ones(len(faulty))]
    s = np.r_[clean, faulty]
    return dict(auc=roc_auc_score(y, s), pr=average_precision_score(y, s), f1=best_f1(y, s))


def main() -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    t0 = time.time()
    m_res, meta_res = load_model("residual", device)
    m_raw, meta_raw = load_model("raw24", device)
    th_res, th_raw = meta_res["threshold"], meta_raw["threshold"]     # her modelin val P97'si
    solver = load_fmu_solver()

    print(f"Okunuyor: {TRAIN_CSV} ...")
    cols = ["run_id", "split"] + [f"{p}_{j}" for p in ("q", "qd", "tau", "r_tot") for j in range(1, 7)]
    df = pd.read_csv(TRAIN_CSV, usecols=cols)
    arrs = {p: df[[f"{p}_{j}" for j in range(1, 7)]].to_numpy(dtype=np.float64)
            for p in ("q", "qd", "tau", "r_tot")}
    starts = build_window_starts(df["run_id"].to_numpy(), df["split"].to_numpy())

    rng = np.random.default_rng(SEED)
    data = {}    # split -> {'clean_res','clean_raw', 'fault': {(f,sev): (res, raw)}}
    for sp in ("val", "test"):
        st = starts[sp]
        clean = gather(arrs, st)
        mov = np.abs(clean["qd"]).max(axis=(1, 2)) > MOVING_QD     # pencere hareketli mi?
        d = {"mov_clean": mov, "clean_res": score(m_res, meta_res, clean, device),
             "clean_raw": score(m_raw, meta_raw, clean, device), "fault": {}}
        n_f = int(round(len(st) * PREVALENCE / (1 - PREVALENCE)))
        pick = rng.choice(len(st), n_f, replace=False)      # arıza eklenecek pencereler (aynı pencereler her tipte)
        d["mov_fault"] = mov[pick]
        base = {k: v[pick] for k, v in clean.items()}
        for f in FAULTS:
            for sev in SEVERITIES:
                W = inject(f, sev, {k: v.copy() for k, v in base.items()}, solver, rng)
                d["fault"][(f, sev)] = (score(m_res, meta_res, W, device), score(m_raw, meta_raw, W, device))
        data[sp] = d
        print(f"  {sp}: {len(st):,} temiz + {n_f:,} arızalı pencere x {len(FAULTS)*len(SEVERITIES)} senaryo "
              f"({time.time()-t0:.0f} sn)")

    v, te = data["val"], data["test"]
    ws = np.round(np.arange(0, 1.0001, 0.05), 2)

    # ── Birleşim normalizasyonları. İki modelin skoru farklı ölçeklerde; toplamadan önce
    # ortak bir ölçeğe çekmek gerekir. Üç yöntem, hepsi yalnız VAL TEMİZ skorlarından öğrenilir:
    #   theta : s / θ_P97                        (bildirinin mantığı; ağır kuyruktan etkilenir)
    #   log   : log10(s) standartlaştırılmış     (kuyruğu sıkıştırır)
    #   rank  : -log10(1 - F_val(s))             (val'de o skora eşit/küçük pencerelerin oranı)
    def make_norm(kind):
        cr, cw = v["clean_res"], v["clean_raw"]
        if kind == "theta":
            return (lambda x: x / th_res), (lambda x: x / th_raw)
        if kind == "log":
            lr, lw = np.log10(cr + 1e-9), np.log10(cw + 1e-9)
            return ((lambda x: (np.log10(x + 1e-9) - lr.mean()) / lr.std()),
                    (lambda x: (np.log10(x + 1e-9) - lw.mean()) / lw.std()))
        sr, sw = np.sort(cr), np.sort(cw)
        def surv(srt, x):
            F = np.searchsorted(srt, x, side="right") / (len(srt) + 1)
            return -np.log10(1.0 - F)
        return (lambda x: surv(sr, x)), (lambda x: surv(sw, x))

    norms = {k: make_norm(k) for k in ("theta", "log", "rank")}

    def fuse(kind, res, raw, w):
        fr, fw = norms[kind]
        return w * fr(res) + (1 - w) * fw(raw)

    print("\n=== Birleşim normalizasyonları: w VAL'de seçildi (ortalama BestF1), sonuç TEST ortalaması ===")
    print(f"{'normalizasyon':<14}{'w_kalıntı':>10}{'val F1':>9}{'test AUC':>10}{'test PR-AUC':>13}{'test F1':>9}")
    best = {}
    for kind in norms:
        curve = [np.mean([metrics(fuse(kind, v["clean_res"], v["clean_raw"], w), fuse(kind, *v["fault"][k], w))["f1"]
                          for k in v["fault"]]) for w in ws]
        w_k = float(ws[int(np.argmax(curve))])
        mt = pd.DataFrame([metrics(fuse(kind, te["clean_res"], te["clean_raw"], w_k), fuse(kind, *te["fault"][k], w_k))
                           for k in te["fault"]]).mean()
        best[kind] = (w_k, max(curve), mt)
        print(f"{kind:<14}{w_k:>10.2f}{max(curve):>9.3f}{mt.auc:>10.3f}{mt.pr:>13.3f}{mt.f1:>9.3f}")
    ref_res = pd.DataFrame([metrics(te["clean_res"], te["fault"][k][0]) for k in te["fault"]]).mean()
    ref_raw = pd.DataFrame([metrics(te["clean_raw"], te["fault"][k][1]) for k in te["fault"]]).mean()
    print(f"{'yalnız kalıntı':<14}{'1.00':>10}{'':>9}{ref_res.auc:>10.3f}{ref_res.pr:>13.3f}{ref_res.f1:>9.3f}")
    print(f"{'yalnız ham':<14}{'0.00':>10}{'':>9}{ref_raw.auc:>10.3f}{ref_raw.pr:>13.3f}{ref_raw.f1:>9.3f}")
    kind_best = max(best, key=lambda k: best[k][1])          # val F1'e göre en iyi normalizasyon
    w_best = best[kind_best][0]
    print(f"\n>>> Seçilen birleşim: normalizasyon={kind_best}, w_kalıntı={w_best:.2f} "
          f"(w=1 ise birleşim = yalnız kalıntı demektir)")

    # ── Karşılaştırılacak yöntemler: (val temiz, test temiz, {arıza: test skor (şiddet 1x)}) ──
    methods = {
        "kalıntı": (v["clean_res"], te["clean_res"], {f: te["fault"][(f, 1.0)][0] for f in FAULTS}),
        "ham": (v["clean_raw"], te["clean_raw"], {f: te["fault"][(f, 1.0)][1] for f in FAULTS}),
        f"birleşim({kind_best})": (fuse(kind_best, v["clean_res"], v["clean_raw"], w_best),
                                    fuse(kind_best, te["clean_res"], te["clean_raw"], w_best),
                                    {f: fuse(kind_best, *te["fault"][(f, 1.0)], w_best) for f in FAULTS}),
    }
    mv_c, mt_c, mt_f = v["mov_clean"], te["mov_clean"], te["mov_fault"]

    def regime_thr(cv, q):
        """(durağan eşik, hareketli eşik). Bir rejimde hiç pencere yoksa global persentile döner."""
        g = np.percentile(cv, q)
        return (np.percentile(cv[~mv_c], q) if (~mv_c).any() else g,
                np.percentile(cv[mv_c], q) if mv_c.any() else g)
    print(f"\nRejim payı (test temiz pencereler): hareketli %{100*mt_c.mean():.1f}, durağan %{100*(1-mt_c).mean():.1f}")

    print("\n=== ÇALIŞMA NOKTALARI (şiddet 1x): tek global eşik  vs  rejim-koşullu eşik ===")
    print(f"{'P':>6} {'yöntem':<24}{'eşik':<9}{'yanlış alarm/saat':>18}" + "".join(f"{f:>11}" for f in FAULTS))
    for q in (97, 99, 99.9, 99.99):
        for name, (cv, ct, fs) in methods.items():
            g_thr = np.percentile(cv, q)
            r_thr = regime_thr(cv, q)   # (durağan, hareketli)
            for label, thr_c, thr_f in (
                    ("global", g_thr, lambda mov: g_thr),
                    ("rejim", None, lambda mov: np.where(mov, r_thr[1], r_thr[0]))):
                t_c = thr_f(mt_c)
                fa = float((ct > t_c).mean() * DECISIONS_PER_HOUR)
                rec = [float((fs[f] > thr_f(mt_f)).mean()) for f in FAULTS]
                print(f"{q:>6} {name:<24}{label:<9}{fa:>18,.0f}" + "".join(f"{r:>11.2f}" for r in rec))

    print("\n=== Rejim bazında ARIZA YAKALAMA (rejim-koşullu eşik P99.9, şiddet 1x): durağan / hareketli pencere ===")
    print(f"{'yöntem':<24}" + "".join(f"{f+' dur':>16}{f+' hrk':>14}" for f in FAULTS))
    for name, (cv, ct, fs) in methods.items():
        thr = regime_thr(cv, 99.9)
        cells = ""
        for f in FAULTS:
            hit = fs[f] > np.where(mt_f, thr[1], thr[0])
            cells += f"{hit[~mt_f].mean() if (~mt_f).any() else float('nan'):>16.2f}{hit[mt_f].mean():>14.2f}"
        print(f"{name:<24}{cells}")
    print(f"  (arızalı test penceresi: durağan {int((~mt_f).sum())}, hareketli {int(mt_f.sum())})")

    rows = []
    for (f, sev), (fr, fw) in te["fault"].items():
        for name, c, x in (("kalıntı", te["clean_res"], fr), ("ham", te["clean_raw"], fw),
                           (f"birleşim({kind_best},w={w_best})",
                            fuse(kind_best, te["clean_res"], te["clean_raw"], w_best), fuse(kind_best, fr, fw, w_best))):
            rows.append(dict(ariza=f, siddet=sev, model=name, **metrics(c, x)))
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print("\n=== TEST ROC-AUC (satır: arıza x şiddet) ===")
    print(res.pivot_table(index=["ariza", "siddet"], columns="model", values="auc").round(3).to_string())
    res.to_csv(OUT_ROOT / "eval_results.csv", index=False)
    print(f"\nKaydedildi: {OUT_ROOT / 'eval_results.csv'}   (toplam {time.time()-t0:.0f} sn)")


if __name__ == "__main__":
    main()
