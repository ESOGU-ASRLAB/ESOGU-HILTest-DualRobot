# İP2 — hareket çalışması (23 Kasım 2026)

Gerçek twin'lerde (SUT IFARLAB-QC 1.0.0, TWIN-1.0.0), `~/stlc_runs/ip1_acceptance` kökünde.

| Dosya | Ne yapar |
|---|---|
| `plan_study_template.py` | Home'dan bir hedefe yalnız planlama (OMPL RRTConnect): 3 ayar × 10 deneme, hız ölçeği 0,05 / 0,3. Eski tip (manifest'siz) koşu olarak çalışır |
| `plan_study_ptp_template.py` | Aynısı, Pilz PTP ile (0,05 / 0,1 / 0,3) |
| `chain_study_from_intermediate.py` | `intermediate_point`'e PTP ile gerçekten gidip oradan 8 hedefe OMPL ×5 ve PTP ×1 planlar |
| `summarize.py` | `STUDY` satırlarından geçerlilik oranı ve planlanan süre tablosu |
| `ref_motions.py` | 5 referans hareket (REF_001–REF_005); manifest'li gönderim olarak 3 kez koşuldu |
| `ref_table.py` | Referans hareketlerin metrikleri ve koşular arası sapma (NFR-03). Aynısı: `python3 -m stlc_trace repeat-stats REF_00N` |

Sonuçlar ve öneriler: `../../IFARLAB_IP2_RAPOR.md`.
