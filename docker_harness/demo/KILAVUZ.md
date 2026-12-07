# Uçtan uca gösterim kılavuzu (İP5)

Betik: `demo/uctan_uca_gosterim.sh`. Gerçek twin'lerde çalışır (domain 11–13, yalnız simülasyon), yaklaşık 15 dakika sürer. Gerçek robota, domain 0'a ve `hil_test_whole_unified`'a dokunmaz.

```
cd ~/colcon_ws/src/docker_harness
PAUSE=1 DEMO_ROOT=~/stlc_runs/demo_gosterim demo/uctan_uca_gosterim.sh
```

Paneli aynı arşivle açmak için `user_interface/app.py --stlc`'yi `STLC_TRACE_CONFIG=$DEMO_ROOT/stlc_trace.json` ile başlatın (port 8080). Sekmeler:
- **STLC:** twin tablosu ve kamera.
- **İzlenebilirlik:** SUT seçimi, gereksinimler, matris, terfi, çelişkiler, TRC-05, kuyruk, SUT geçmişi.

Her gösterim yeni bir `DEMO_ROOT` kullanır: koşular, indeks, kuyruk, kayıtlar ve twin_config ayrıdır. SUT deposu değiştirilemez olduğu için `SUT_ROOT` ile paylaşılır; aynı baytlar yeniden kaydedilmez ("already registered").

| Adım | Ne olur | Panelde nereye bakılır | MOCK mu? Gerçeği gelince ne değişir |
|---|---|---|---|
| 0 | QCR seti `QCR-2026-11-24` (QCR-001 ve QCR-002 mandatory), SUT 1.0.0 (workspace'ten paketlenir, kaydedilir, derlenir), TWIN-1.0.0 | SUT geçmişi: 1.0.0 | QCR seti ve SUT sürümünü IFARLAB QC ekibi yayınlar; betikteki `release` adımının yerini QC ekibinin `sut_release.json` + arşivi alır |
| 1 | 3 twin SUT 1.0.0 ile açılır | STLC sekmesi, twin tablosu: `ready`, "SUT 1.0.0"; Camera düğmesi | — |
| 2 | AT-01: REF_001 (PTP), REF_002, REF_004 → 3 koşu, 3 twin'de paralel | Kuyruk kartı (`running`), sonra QCR-001/002 PASS, kapsama %100, matris | **Test dosyası ve manifest** bugün IFARLAB'da `make_submission.py` ile yazılıyor. Gerçekte ASRLab'ın STLC Manager'ı üretir ve `scp` + `run_test.sh` ya da `stlc` hesabıyla `submit` ile gönderir. Betikte `make_submission.py` satırı kalkar |
| 3 | Enjekte hata: SUT 1.1.0 = UR eklem hız limitleri yarıya indirilmiş kopya (`demo/inject_fault.py`; workspace değişmez) | SUT geçmişi: 1.1.0 (önceki 1.0.0) | Gerçekte hata enjekte edilmez; yeni sürümü QC ekibi yayınlar |
| 4 | Tam takım 1.1.0'da regresyon → REF_001 FAIL (`sut`), QCR-001 FAIL, gerileme | Twin tablosu "SUT 1.1.0" (twin'ler kendiliğinden geçer); SUT 1.1.0 → REGRESSION rozeti; çelişki listesinde REF_001 | Regresyonu bugün IFARLAB başlatıyor (`trace regress`, yalnız yerel deneme ve gösterim için). Komut önceki koşunun kodundan yeni bir gönderim üretir (`S-<gün>-9NNN`, manifest'te yalnız `sut` değişir) ve onu kabul kontrolünden geçirir; kayıtta `origin: ifarlab_local` ve `regression_of` yazar, paketler ASRLab'a gönderilmez. Gerçek akışta regresyonu ASRLab başlatır: yeni sürüm için bütün test case'ler yeni `submission_id`'lerle gelir. Gerileme listesi iki yolda aynı hesaplanır |
| 5 | **MOCK** D-2026-0001 ve P-2026-0001 | TRC-05 "Closed by which patch" | ASRLab'ın `defect.json` ve `patch.json` kayıtları gelir, `trace record-add` ile alınır. Betikteki `mock D…`/`mock P…` satırları kalkar |
| 6 | SUT 1.2.0 (`fixes: D-2026-0001`) + regresyon → hepsi PASS | SUT geçmişi: 1.2.0 fixes D-2026-0001; 1.2.0 hepsi PASS; defect-closure → `fixed_in 1.2.0`, PASS | 1.2.0'ı QC ekibi onaylı yamayla yayınlar |
| 7 | `rc-check`: C1–C4 met, C5 ölçülmedi, C6 kapsam dışı. Kapı: PRM yokken CLOSED; **MOCK** RC + PRM ile OPEN_SIMULATION_SCOPE | Terfi kartı: kriterler, kapı kararları | `rc_report.json` (STLC Manager) ve `promotion.json` (doğrulama mühendisi) ASRLab'dan gelir. `mock RC…`/`mock PRM…` satırları kalkar |
| 8 | **MOCK** DEP-2026-0001 → AT-08 zincir raporu `$DEMO_ROOT/AT08_zincir_DEP-2026-0001.md` | Terfi kartında DEP bağlantısı; "Evidence behind this deployment?" | `deployment.json` gerçek hücre aşamasında IFARLAB'da üretilir (kapsam dışı). Şimdi `status: planned`, kurulum yok |
| 9 | AT-06 karşılığı: TWIN-1.2.1 → kararlar STALE → kapı CLOSED | SUT 1.2.0: QCR'ler STALE; Terfi kartı: son karar CLOSED ve sebebi | Gerçek hücrede bu adımda yeni bir `twin_fidelity` kaydı da istenir (kapsam dışı) |
| 10 | Twin'ler durur; `verify --all` | — | — |

Gösterimden sonra tekrar `PASS` görmek için `trace regress 1.2.0 --again --wait` çalıştırılır: yeni twin_config ile yeni koşular üretilir; eski koşular silinmez.
