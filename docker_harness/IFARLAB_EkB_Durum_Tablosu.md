# Tasarım Ek B için IFARLAB durum tablosu (K8; 25 Kasım 2026)

Ek B'deki durum sözlüğü kullanıldı:
- IMPLEMENTED AND VERIFIED
- PARTIALLY IMPLEMENTED
- NOT IMPLEMENTED
- BLOCKED
- **DEFERRED (karar)**: bir kararla sonraya bırakılan; hangi karar olduğu yazılı.

**Kanıt türü.** Her satırda kanıtın türü ayrı yazıldı:
- **[twin]**: gerçek twin'de alınmış koşu;
- **[mock]**: birim testi ya da sentetik girdi;
- **[MOCK kayıt]**: ASRLab'ın üreteceği kaydın IFARLAB'da yazılmış MOCK'u.

**Arşivler.**
- Koşu kimlikleri 24–25 Kasım arşivindendir: `~/stlc_runs/k_20261124`, QCR seti `QCR-2026-11-24`.
- `R-2026112x-8NNN` biçimindekiler altın koşu arşivindendir: `~/stlc_runs/twin_health/archive`.
- 23 Kasım kimlikleri `ip1_acceptance` ve `ip3_acceptance` kökleri ile 16 paralel ölçümdendir.
- Commit'ler `docker_harness` yerel deposunun commit'leridir.

**Kapsam dışı kalanlar.** Gerçek hücre ve muayene bu aşamada yoktur (görev belgesi Bölüm 1.2, madde 2 ve 3).

## Kişi B isterleri

| ID | Durum | Kanıt | Kısa gerekçe |
|---|---|---|---|
| INT-05 | IMPLEMENTED AND VERIFIED | [mock] `tests/test_admission.py` Intake (aynı `submission_id` → yeni `run_id` yok; hiç başlamamış test case yeniden kuyruğa); [twin] `S-2026-11-24-0002` iki kez REJECTED, koşu açılmadı; commit `380b6af` | Gönderim idempotent; red ve tekrar gönderim ayrı kaydediliyor |
| TWN-01 | IMPLEMENTED AND VERIFIED | [twin] `TWIN-1.0.0/1.1.0/1.2.0`, mutantlar için `TWIN-1.2.0-mut.0001/0002`; ön kontrol her koşuda twin_config'i doğruluyor; AT-06 karşılığı (23 Kasım, kararlar STALE); commit `475a421`, `07f3451`, `aced87d` | Sürümlü, write-once kayıt; hash kuralı 2 |
| TWN-02 | DEFERRED (karar: muayene ertelendi, Bölüm 1.2 md. 3) | Şema `scenario_catalog.schema.json` var | Muayene düğümü ve senaryo kataloğu yok |
| TWN-03 | IMPLEMENTED AND VERIFIED | [twin] 16 twin'de altın koşu `R-20261125-8001…8016`. Twin 15 gerçek bir sorunla karantinaya düştü (`/sim/check_state_validity` 30 s cevap vermedi, INCONCLUSIVE); `R-…-8017` ile geri döndü. Twin 7 yapay bozuldu (JTC yol toleransı 0,0005 rad) → `R-…-8018` karantina; karantinadayken iş almadı; geri alınınca `R-…-8019` ile döndü. `env.json` `golden_run_id` bağı: `R-20261125-0001` → `R-20261125-8001`. [mock] `tests/test_golden.py`, `test_queue_dispatch.Quarantine`; commit `6791a9c` | Referans GOLD-1 (REF_001 17,25 s ±%1); tolerans IFARLAB'ın varsayımı (Bölüm 5) |
| TWN-04 | DEFERRED (karar: gerçek hücre kapsam dışı, Bölüm 1.2 md. 2) | Şema `twin_fidelity.schema.json`; `rc-check` C6 "out_of_scope" | Gerçek UR10e referans koşusu yok |
| TWN-05 | PARTIALLY IMPLEMENTED | Panel twin tablosu, kamera ve GUI düğmesi (İP5; `stlc_twins.py`). 25 Kasım'da tarayıcıda yalnız izlenebilirlik sekmesi görüldü (`~/stlc_runs/k_20261124/panel/izlenebilirlik_sekmesi.png`, headless Chrome, yalnız trace blueprint'i) | Tam panel (`app.py`) domain 0'a yayın yaptığı için açılmadı; STLC sekmesindeki kamera ve GUI kotası bugün görsel olarak doğrulanmadı |
| EXE-01 | IMPLEMENTED AND VERIFIED | [twin] REJECTED `S-2026-11-24-0002` (koddaki test manifest'te yok); AT-05 `S-2026-11-23-0004`; [mock] kabul kontrolü testleri (öncelik dahil, K1); commit `380b6af`, `173c12f` | |
| EXE-02 | IMPLEMENTED AND VERIFIED | [twin] Her koşuda container dışında `robot.mcap`, reset satırı, SUT kurulumu sürüm başına (1.0.0, 1.1.0, 1.2.0, mutantlar); `verify --all` 17/17 OK (k arşivi) | |
| EXE-03 | PARTIALLY IMPLEMENTED | Tek koşu kuralı (Karar 5) uygulanıyor. Seed'ler `env.json`'da `null` ve gerekçeli | SUT launch'ı `gz sim --seed` geçirmiyor; MoveIt 2.5.9 OMPL seed'i açmıyor. SUT değişikliği öneri olarak raporda |
| EXE-04 | IMPLEMENTED AND VERIFIED | [twin] Bütün koşularda sim saati (`gz:/world/ifarlab/stats`), `clock: sim | wall`, ölçülemeyen `unavailable` (örnek: twin 15, `R-20261125-8015`); vektörler 11, 22, 23 | |
| EXE-05 | DEFERRED (karar: muayene ertelendi) | — | Muayene çıktısı ve ground truth yok |
| EXE-06 | PARTIALLY IMPLEMENTED | Mekanizma çalışıyor (İP2, commit `e51b4eb`) | Bugünkü SUT'ta anlamsız (0/1176 Python satırı; SUT çoğunlukla config ve C++); 23 Kasım kararı |
| EXE-07 | IMPLEMENTED AND VERIFIED | [twin] AT-04 `R-20261123-0004` (twin çökmesi), `R-20261123-0005` (600 s); twin 15 INCONCLUSIVE (`R-20261125-8015`); vektörler 11–20, 25–26 (reset FAIL, Karar 14) | |
| FIX-03 | IMPLEMENTED AND VERIFIED (IFARLAB payı) | [twin] SUT 1.2.0 `fixes: D-2026-0001`; regresyon `S-2026-11-24-9002` → hepsi PASS; `defect-closure`: D-2026-0001 → P-2026-0001 → 1.2.0 → `R-20261124-0008` PASS. [MOCK kayıt] D/P | Onaylı yamayı üreten ve onaylayan ASRLab tarafı MOCK |
| REL-04 | DEFERRED (karar: gerçek hücre kapsam dışı) | — | Smoke testi ve sadakat yok |
| REL-05 | DEFERRED (karar: gerçek hücre kapsam dışı) | `deployment.schema.json` (`action: rollback`) | Geri alma çalıştırılmadı (kural) |
| REL-06 | DEFERRED (karar: gerçek hücre kapsam dışı) | [MOCK kayıt] DEP-2026-0001 ile ters sorgu ve AT-08 zincir raporu (23 Kasım, `demo_20261123_b`) | Sorgu hazır; gerçek kurulum kaydı yok |
| MON-01 | IMPLEMENTED AND VERIFIED | [twin arşivi] İzlenebilirlik sekmesi ekran görüntüsü (QCR seti, öncelik rozetleri, tür bazında oranlar, iki ayrı hedef satırı, matris, terfi kartı); kuyruk, SUT geçmişi, mutant ve yerel regresyon sorguları; API testi | Kamera görüntüsü TWN-05'te |
| NFR-01 | IMPLEMENTED AND VERIFIED | [twin] 600 s sınırı `R-20261123-0005` (exit 124); tam takım süresi `suite-duration` (örnek `S-2026-11-24-9001`: 3 koşu, 2 dk 10 s) | |
| NFR-02 | IMPLEMENTED AND VERIFIED | [twin] 16 paralel `S-2026-11-23-0023` 16/16 PASS (RTF 0,926–0,980); 25 Kasım 16 paralel altın koşu; twin çökmesi yalnız kendi koşusunu etkiledi (`R-20261123-0004`) | |

## Ortak isterlerde IFARLAB payı

| ID | Durum (IFARLAB payı) | Kanıt | Kısa gerekçe |
|---|---|---|---|
| INT-02 | IMPLEMENTED AND VERIFIED | [mock] `test_admission.SutRegistry` (aynı sürüm, başka sha256 → red); [twin] SUT deposu write-once, `already registered (same sha256)` | |
| INT-03 | IMPLEMENTED AND VERIFIED (IFARLAB payı); ortak kanıt BLOCKED | Sözleşme paketi `~/stlc_runs/contracts_dist/ifarlab-stlc-contracts-1.2.0.tar`, sha256 `8fbcb81e2d6f10ba272eba8205b6e5dc457b3c0783b2b34510e0a27bbf534322`; deterministik; paketteki motor 53/53 vektör; commit `fbf77bb` | ASRLab'ın aynı paketle aynı sonucu ürettiği henüz gösterilmedi |
| INT-04 | BLOCKED | `inbox/setup_stlc_account.sh` hazır, `inbox/YALNIZ_SSH.md`; `stlc` hesabı yok | ASRLab IP'si, public key'i ve gelen kutusu adresi bekleniyor |
| TRC-01 | IMPLEMENTED AND VERIFIED | QCR → test case → koşu → kanıt → karar; D → P → sürüm → koşu sorgusu [twin + MOCK kayıt]; PRM → … → QCR zinciri (23 Kasım) | |
| TRC-02 | IMPLEMENTED AND VERIFIED | write-once kayıtlar (koşu klasörü SHA256SUMS, SUT, twin_config, mutant, altın koşu); `verify --all`; [mock] testler | |
| TRC-04 | IMPLEMENTED AND VERIFIED | Matris QCR × test case × SUT sürümü (ekran görüntüsü); mutant koşuları matrise girmiyor | |
| TRC-05 | IMPLEMENTED AND VERIFIED | `tests-for-requirement`, `failing-requirements`, `defect-closure`, `deployment-evidence`, `promotion-evidence`, `model-of-test-case`, `requirements-without-tests` sorguları | |
| GEN-07 | DEFERRED (karar: muayene ertelendi) | Kabul kontrolü `scenario_id`'yi katalogda arıyor | Katalog boş |
| VRD-01 | IMPLEMENTED AND VERIFIED | Motor 2.6.0, 53 vektör, paket 1.2.0 | |
| VRD-02 | IMPLEMENTED AND VERIFIED | Vektörler 13–15, 25–27 (reset FAIL, Karar 14); ASRLab farkı README'de | |
| VRD-03 | IMPLEMENTED AND VERIFIED | 6 STALE tetikleyicisi (vektörler 07–12); set kuralı (18); [twin] AT-06 karşılığı (23 Kasım) | |
| VRD-04 | IMPLEMENTED AND VERIFIED | `verdict.json` `inputs` sha256'ları; sonuç paketinde dosya listesi ve sha256 | |
| VRD-05 | PARTIALLY IMPLEMENTED | Çelişki işaretleniyor ve panelde listeleniyor ([twin] `R-20261125-0001`: assert FAIL, robot PASS) | İnsan inceleme ve supersession iş akışı ASRLab'ın; IFARLAB'da kayıt biçimi yok |
| FIX-04 | IMPLEMENTED AND VERIFIED | [twin] AT-02 yeni yolla (K3): 1.0.0 PASS → 1.1.0 QCR-001 FAIL + gerileme (`R-20261124-0005`, 20,51 s) → 1.2.0 PASS; gönderimler kabul kontrolünden geçti (`S-2026-11-24-9001/9002`, origin `ifarlab_local`); mutantlar gerileme listesini değiştirmedi | Gerçek akışta regresyonu ASRLab başlatır |
| MON-03 | DEFERRED (karar: gerçek hücre kapsam dışı; `FND-` alanı iptal, Bölüm 1.2 md. 13) | — | Saha bulgusu yok |
| NFR-03 | PARTIALLY IMPLEMENTED | Tekrarlanabilirlik ölçüldü: REF_001 PTP, 16 twin 17,24–17,26 s; bugün 19 altın koşuda 17,24–17,25 s. Tolerans önerisi: PTP ≤ %1, OMPL ≤ %20 (bağlayıcı değil) | Seed ayarlanamıyor (EXE-03) |
| NFR-04 | PARTIALLY IMPLEMENTED | IFARLAB'da harness'tan dışarı HTTP yok (`test_delivery.OnlySsh`); SUT kaynağı yalnız IFARLAB içinde ve SSH ile ASRLab'a | Onaylı LLM (yerel model) kararı bekleniyor (Bölüm 5) |

## Mutant SUT sürümleri (Karar 25; GEN-06'nın IFARLAB payı)

| Konu | Durum | Kanıt |
|---|---|---|
| Mutant kaydı, ayrı install, yalnız istenen test case'ler, sonuç | IMPLEMENTED AND VERIFIED | [twin + MOCK istek] M-2026-0001 (UR eklem hızları yarıya) → **killed** (`R-20261124-0011`, REF_001 20,51 s); M-2026-0002 (Kawasaki eklem 1 hızı yarıya) → **survived** (`R-…-0014…0016`). 1.2.0'ın gereksinim kararları, gerileme listesi ve `rc-check` önce ve sonra aynı. Install dizinleri silindi; arşiv, diff ve hash'ler duruyor. Commit `aced87d`, `3907b10` |
| `mutant_request` / `mutant_result` şemaları | PARTIALLY IMPLEMENTED | İlk taslak pakette; ASRLab'la kesinleşecek |
