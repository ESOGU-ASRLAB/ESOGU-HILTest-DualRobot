# IFARLAB — İzlenebilirlik ve dijital ikiz doğrulaması: gün sonu raporu (23 Kasım 2026)

Bu rapor bugünkü bütün işi özetler; ayrıntılar İP raporlarındadır ve burada tekrar edilmez:
- [`IFARLAB_IP0_IP1_RAPOR.md`](IFARLAB_IP0_IP1_RAPOR.md): sözleşme, karar motoru, kabul, kuyruk, kanıt, indeks, paket.
- [`IFARLAB_IP2_RAPOR.md`](IFARLAB_IP2_RAPOR.md): referans hareketler, kapsama, NFR-03, 16 twin ölçümü, QCR kararları.
- [`IFARLAB_IP3_RAPOR.md`](IFARLAB_IP3_RAPOR.md): SUT sürümü, regresyon, gerilemeler, AT-02.
- [`contracts/README.md`](contracts/README.md): şemalar, karar kuralları, vektörler.
- [`demo/KILAVUZ.md`](demo/KILAVUZ.md): uçtan uca gösterim.

**Yerler:**
- Gerçek twin kanıtları dört kökte: `~/stlc_runs/ip1_acceptance`, `~/stlc_runs/ip3_acceptance` ve iki gösterim kökü. `demo_20261123` ilk gösterim koşusudur ve iki hatayı ortaya çıkardı. `demo_20261123_b` düzeltmeden sonraki eksiksiz koşudur. Üretim arşivine (`~/stlc_runs/runs`) dokunulmadı.
- Commit'ler yerel git depolarında: `docker_harness` ve `user_interface`. Uzak depo yok, push yok.

**Etiketler:**
- **Gerçek twin:** gerçek bir dijital ikizde koşuldu (Gazebo + MoveIt, domain 10+N).
- **Mock / birim:** ROS ve twin olmadan, sentetik girdiyle otomatik test.
- **MOCK kayıt:** ASRLab'ın üreteceği bir kaydı IFARLAB yazdı; dosyanın içinde de "MOCK" yazar.

## 1. Özet

**Çalışanlar:**
- Sözleşme: 18 şema, karar motoru 2.3.0 ve 45 test vektörü.
- Kabul kontrolü (8 kontrol), REJECTED paketi.
- SUT sürüm deposu ve sürüm başına derleme; twin_config (hash kuralı 2).
- Test case başına koşu ve 16 twin'e paralel dağıtım.
- Container dışında kanıt kaydı; sim saatinde, test case penceresinde metrikler.
- SQLite indeksi; SUT sürümü bazında gereksinim kararları, gerilemeler, çıkış kriterleri, terfi kapısı kararı.
- Zincir raporları: PRM, DEP → QCR.
- Panel; sonuç paketi.
- Hepsi gerçek twin'lerde uçtan uca koşuldu:
  - AT-01 ve AT-02 gerçek twin'de geçti;
  - AT-04 ve AT-05 gerçek twin / gerçek boru hattında geçti;
  - 16 paralel koşuda 16/16 eksiksiz kanıt.
- Otomatik testler: **163 test, hepsi geçiyor** (mock / birim).

**MOCK olanlar:**
- ASRLab kayıtları: defect, patch, rc_report, promotion.
- Kurulum kaydı (deployment).
- Test dosyalarının üretimi: IFARLAB'da `make_submission.py` ile elle yazıldı.
- ASRLab gelen kutusuna teslim: hedef yok, paketler `pending`.

**Kapsam dışı ya da ertelenenler:**
- Gerçek hücre (kurulum, smoke testi, sadakat koşusu, geri alma, saha bulguları).
- Muayene: düğüm, senaryo kataloğu, muayene metrikleri.
- Altın koşu (Görev 10).
- Mutasyon skoru (ASRLab).
- `stlc` kısıtlı hesabı: betik hazır, hesap açılmadı.

## 2. İş paketleri

| İP | Yapılanlar | Çıkış ölçütü | Commit'ler (`docker_harness` / `user_interface`) |
|---|---|---|---|
| İP0 Sözleşmeler | 18 JSON Schema; karar motoru (VRD-02 sırası, `fail_cause`, gereksinim bazında sonuç, SUT sürümü, STALE, gerileme); vektörler | Kendi tarafımızda geçti: 45/45 vektör, `test_contracts` (16), `test_verdict_engine` (33). **ASRLab tarafında henüz koşulmadı** | `d892d36`, `d1da91e`; sonraki motor sürümleri `3ec93d2` (2.2.0), `77c7cb1` (2.3.0) |
| İP1 İskelet | Kabul + SUT kaydı + gönderim + kuyruk (G3), twin_config + SUT kurulumu + `env.json` (G4), kanıt ve metrikler (G6), paralel koşu (G7), indeks ve panel (G8), sonuç paketi ve teslim (G9) | **Geçti:** AT-04 ve AT-05 gerçek twin'de, AT-01 test vektörüyle | `380b6af`, `cb6a475`, `475a421`, `8a297c8`, `25bc216`, `57cda50`, `426594e`, `d1d934f`, `e5c84ec`, `5faabec` / `876487a`, `6b5864d` |
| İP2 Üretim ve ölçüm (muayene hariç) | Referans hareketler, planlama çalışması, kapsama mekanizması, NFR-03 ölçümü, 16 twin ölçümü, QCR seti | **Geçti:** AT-01 gerçek twin'de (ip3, gösterim). Muayene ertelendi | `e51b4eb`, `36e0e59`, `9692816`, `76739e3`, `c138af6`, `06eccdf` |
| İP3 Hata döngüsü (IFARLAB tarafı) | `fixes` ile SUT sürümü, tam takım regresyonu, gerileme listesi, D → P → sürüm sorgusu | **Geçti:** AT-02 gerçek twin'de (D/P MOCK). AT-03 yalnız test vektörüyle | `a3cd477`, `3ec93d2`, `06eccdf`, `77c7cb1`, `07f3451` / `cfe77a8` |
| İP4 Terfi (yalnız simülasyon) | Çıkış kriterleri (`rc-check`), terfi kapısı kararı, PRM zinciri sorgusu, indeksin şema değişince arşivden kendiliğinden yeniden kurulması | **Kısmen:** AT-06'nın simülasyon karşılığı geçti (STALE → kapı kapalı). AT-06'nın sadakat kaydı ve AT-07 kapsam dışı | `be6def0` |
| İP5 Gösterim | Panel eksikleri (twin başına SUT, terfi kartı, PRM zinciri), AT-08 zincir raporu, uçtan uca gösterim betiği ve kılavuzu (gerçek twin'de iki kez koşuldu), gün sonu raporu | **Kısmen:** AT-08'in simülasyon karşılığı geçti (MOCK DEP); gösterim `demo_20261123_b` exit 0 | `d658512`, `e1d25d9`, `b82fc96`, `88ea0fa`, bu rapor / `5557868` |

## 3. Kabul senaryoları

| AT | Durum | Kanıt |
|---|---|---|
| AT-01 mutlu yol | **Gerçek twin** + test vektörü | ip3: `S-2026-11-23-0040` → `R-20261123-0001/0002/0003` hepsi PASS, kapsama 2/2, doğrulama 2/2 (`trace status --sut 1.0.0`). Gösterim: gösterim `~/stlc_runs/demo_20261123_b`: `R-20261123-0001/0002/0003` PASS, kapsama 2/2. Vektörler: `requirement/01`, `test_case/02` |
| AT-02 enjekte hata | **Gerçek twin** (D/P **MOCK**) + vektör | ip3: 1.1.0 `R-20261123-0004` REF_001 FAIL `sut` (20,51 s > 20 s), gerileme QCR-001. 1.2.0 (`fixes: D-2026-0001`) `R-…-0007/8/9` PASS. `query defect-closure D-2026-0001`. Gösterim: gösterim `demo_20261123_b`: 1.1.0 `R-20261123-0004` FAIL (20,51 s), gerileme QCR-001; 1.2.0 `R-…-0007/8/9` PASS. Vektörler: `requirement/13`, `14`, `17` |
| AT-03 test hatası | **Test vektörü** | `test_case/10` (`test_artifact`, çelişki var), `requirement/03` (QCR NOT_VERIFIED). Gerçek twin'de bilinçli olarak yanlış assert'li bir test koşulmadı |
| AT-04 geçersiz koşu | **Gerçek twin** + vektör | ip1: `R-20261123-0004` twin test sırasında öldürüldü → INCONCLUSIVE, diğer koşular etkilenmedi; `R-20261123-0005` 600 s → exit 124 → INCONCLUSIVE. Otomatik tekrar yok. Vektörler: `test_case/12`, `17`–`20` |
| AT-05 red | **Gerçek boru hattı** + mock | ip1: `S-2026-11-23-0004` → exit 65, `rejected/S-2026-11-23-0004__…/S-2026-11-23-0004__REJECTED.result.tar`. `tests/test_admission.py` (41) |
| AT-06 twin_config değişti | **Simülasyon karşılığı** (RC/PRM **MOCK**) + mock | ip3: `GATE-1.2.0-20261123T152712603162` (PRM yok, CLOSED) → `…824219` (OPEN_SIMULATION_SCOPE) → TWIN-1.2.1 → `…978003` (CLOSED: QCR-001/002 STALE). Gösterim: gösterim `demo_20261123_b`: `GATE-1.2.0-20261123T154652635714` CLOSED → `…154652858487` OPEN_SIMULATION_SCOPE → TWIN-1.2.1 (harness image 0.3.2 → 0.3.1) → `…154653167494` CLOSED (QCR-001/002 STALE). `tests/test_promotion.py`. **Yeni twin_fidelity kaydı şartı kapsam dışı** |
| AT-07 gerçek hücrede smoke FAIL | **Kapsam dışı** | Gerçek hücre yok. Şemalar var: `deployment`, `twin_fidelity` |
| AT-08 gerçek robottaki sürümden geriye izleme | **Simülasyon karşılığı** (DEP **MOCK**) | `~/stlc_runs/demo_20261123_b/AT08_zincir_DEP-2026-0001.md`: DEP, PRM, RC **MOCK**; SUT 1.2.0 (fixes D-2026-0001); QCR-001/002 PASS; RC'nin listelediği koşular `R-20261123-0007/8/9` ve kanıtların sha256'ları. `tests/test_promotion.py::test_at08_chain_report`, `tests/test_index.py::test_at08_deployment_chain_with_mock_records` |

## 4. Görev tanımı isterleri

### 4.1 Kişi B isterleri

| İster | Durum | Kanıt | Gerekçe |
|---|---|---|---|
| INT-05 tekrar iletim yeni koşu başlatmaz | Karşılandı | `test_admission.py::Intake::test_same_submission_again_creates_no_run`, `…resend_while_queued…` | Yalnız hiç başlamamış (exit 3/64) test case yeniden kuyruğa girer (tasarım Bölüm 5) |
| TWN-01 twin_config sürümlü, değişince STALE | Karşılandı (simülasyon) | TWIN-1.0.0/1.1.0/1.2.0/1.2.1; `env.json`'da `twin_config`; AT-06 karşılığı; `test_twin_config.py` (17) | Hash kuralı 2 yeni kayıtlarda; eski kayıtlar kural 1 ile doğrulanıyor |
| TWN-02 senaryo kataloğu | Ertelendi | Şema `scenario_catalog`; kabulde `scenario_id` kontrolü (`test_admission`) | Muayene sonraya kaldı (karar) |
| TWN-03 altın koşu | Açık | — | Görev 10 yapılmadı; dağıtıcıda altın koşu kapısı yok |
| TWN-04 sadakat kaydı | Kapsam dışı | Şema `twin_fidelity`; `rc-check` C6 `out_of_scope` | Gerçek hücre yok |
| TWN-05 yalnız sunucu, kamera, GUI | Karşılandı | Panel STLC sekmesi (19 Kasım); twin tablosunda SUT (`5557868`) | — |
| EXE-01 kabul kontrolü | Karşılandı | AT-05 (ip1 `S-2026-11-23-0004`); `test_admission.py` | 8 kontrol ayrı kayıtlar + IFARLAB güvenlik kontrolü |
| EXE-02 SUT sha256 doğrulanarak kurulur, kanıt dışarıda, test case'ler tek tek, reset | Karşılandı | Her koşuda koşu öncesi kontrol (`runenv.py`); `env.json` SUT + sha256; reset satırı ve `reset_status` | SUT her sürüm için bir kez derleniyor; her koşu install'un değişmediğini doğruluyor |
| EXE-03 tek koşu, seed kaydı | Kısmen | `env.json` `seeds: null` + `seeds_note`; NFR-03 ölçümü (`repeat-stats`) | Otomatik tekrar yok. Seed'ler ayarlanamıyor (launch `--seed` geçirmiyor; MoveIt 2.5.9 OMPL seed'i yok); null ve sebebiyle kayıtlı |
| EXE-04 sim saati, test case, null | Karşılandı | `metrics.json` (`clock`, `test_case_id`, `status`); `test_evidence_metrics.py` (11) | Sim saati Gazebo stats'tan (karar) |
| EXE-05 muayene metrikleri | Ertelendi | Metrik adları tanımlı, ölçülmüyor | Muayene sonraya kaldı |
| EXE-06 kapsama | Kısmen | `coverage.xml` pakette; ip1 `R-20261123-0112`: 0/1176 | Mekanizma çalışıyor. **Bugünkü SUT'ta anlamsız**: test sırasında hiçbir SUT Python kodu çalışmıyor |
| EXE-07 RTF / kanıt eksik → INCONCLUSIVE | Karşılandı | Vektörler 12, 19; gerçek twin (twin çökmesi, 600 s) | RTF eşiği 0,7 (karar) |
| FIX-03 yeni sürüm `fixes` | Karşılandı | SUT 1.2.0 `fixes: [D-2026-0001]` (`trace sut-list`) | D kaydı MOCK |
| REL-04, REL-05, REL-06 | Kapsam dışı | Şemalar `deployment`, `twin_fidelity`; DEP MOCK yalnız zincir için | Gerçek hücre yok |
| MON-01 panel | Karşılandı (simülasyon) | Panel: twin durumu, kamera, kuyruk, matris, SUT geçmişi ve gerilemeler, çelişkiler, TRC-05, terfi kartı | Tarayıcıda ekran görüntüsü alınmadı; API Flask test istemcisiyle doğrulandı |
| NFR-01 600 s ve tam takım süresi | Karşılandı | `R-20261123-0005` (ip1) exit 124; `query suite-duration`; 3 test case 84,6 s | Sınır test case başına (tasarım Karar 10) |
| NFR-02 16 paralel, çökme izolasyonu | Karşılandı | 16 paralel 16/16 (`S-2026-11-23-0023`); twin öldürme (ip1 `R-20261123-0004`) | — |

### 4.2 Ortak isterlerin IFARLAB payı

| İster | Durum | Kanıt ve gerekçe |
|---|---|---|
| INT-02 değiştirilemez SUT sürümü | Karşılandı | `sut register`: aynı sürüm farklı sha256 ile reddediliyor (`test_admission::SutRegistry`) |
| INT-03 ortak şemalar | Kısmen | Şemalar ve vektörler hazır; **ASRLab tarafında aynı sonucun alındığı henüz gösterilmedi** |
| INT-04 kısıtlı hesaplar | Kısmen | `inbox/stlc_submit` komut düzeyinde test edildi; hesap açılmadı (karar: sonraya). Teslim `scp -s`, hedef yok |
| TRC-01 zincir | Karşılandı (simülasyon) | PRM/DEP zinciri (MOCK kayıtlarla) |
| TRC-02 yalnız ekleme | Karşılandı | write-once arşiv, kayıtlar, kapı kararları; `test_admission`, `test_index`, `test_promotion` |
| TRC-04 matris tek sorgu | Karşılandı | `QUERIES["matrix"]` |
| TRC-05 dört ters sorgu | Karşılandı | `tests-for-requirement`, `failing-requirements`, `defect-closure`, `deployment-evidence` (+ `promotion-evidence`); panel |
| GEN-07 senaryo | Ertelendi | Muayene |
| VRD-01 iki tarafta aynı `verdict.json` | Kısmen | Motor bağımsız ve belirlenimci; ASRLab tarafında koşulmadı |
| VRD-02 … VRD-05 | Karşılandı | Vektörler; gerçek twin kararları; çelişki listesi |
| FIX-04 regresyon, gerileme listesi | Karşılandı | `trace regress`, `trace regressions` (AT-02) |
| MON-03 saha bulguları | Kapsam dışı | Gerçek hücre |
| NFR-03 tekrar üretilebilirlik | Kısmen | Seed'siz ölçüldü; tolerans önerisi PTP ≤ %1, OMPL ≤ %20 ([İP2](IFARLAB_IP2_RAPOR.md) Bölüm 7) |
| NFR-04 kaynak kodun gizliliği (IFARLAB payı) | Karşılandı (IFARLAB tarafı) | IFARLAB kodu SUT kaynağını hiçbir dış servise göndermiyor; `manifest.generation` kaydediliyor |

## 5. Bugün verilen kararlar

### 5.1 Sizin kararlarınız

1. SUT = ikizde çalışan paketler (A grubu); upstream fork'lar sabitlenmiş bağımlılık. **[sapma: SUT tanımı daraltıldı]**
2. Gerçek hücre tamamen kapsam dışı; şemalar duruyor. **[sapma: Görev 12, REL-04…06, AT-06/07 ertelendi]**
3. `pymoveit2_*` harness'ın parçası.
4. İlk aşamada yalnız hareket QCR'leri; muayene sonraya. **[sapma: TWN-02, EXE-05, GEN-07, QCR-012]**
5. GitHub yok; yalnız yerel git.
6. Sim saati Gazebo `/world/ifarlab/stats`'tan, ROS `/clock` yedek. **[sapma: Karar 16 `/clock` diyordu]**
7. Sim ve real MoveIt farkı yalnız twin_config notu.
8. Bir gereksinim yalnız kendi kriteri ya da ortak bir kontrol kaldığında FAIL olur; test case kararı değişmez. **[tasarımdaki kuralın netleştirilmesi]**
9. Twin çökmesi test sırasındaysa INCONCLUSIVE; reset sırasındaysa FAIL `infrastructure`.
10. Karar sırası VRD-02'ye göre; ilk kalan kontrol `fail_cause`'u belirler.
11. Yedek `~/stlc_backups/`, yerel git, görev başına commit.
12. QCR seti `QCR-2026-11-23`: süre gereksinimi yalnız PTP hareketine (QCR-001 → REF_001 ≤ 20 s), QCR-002 → REF_001/002/004; ayrı çarpışma gereksinimi yok. **[sapma: QCR'ler örnek QC sistemi yerine hareket gereksinimleri]**
13. RTF eşiği 0,7 kalıyor.
14. OMPL çarpışma arızası için şimdilik bir şey yapılmıyor; SUT önerisi duruyor.
15. NFR-03 toleransı: PTP ≤ %1, OMPL ≤ %20.
16. Kapsama mekanizması kalıyor; bu SUT'ta anlamsız olduğu yazılıyor.
17. `stlc` hesabı sonraya.
18. Gereksinim kararı yalnız geçerli `requirements_set_version` altındaki koşulara bakar; önceki setler geçmiş; set değişince tam takım yeniden koşulur. **[sapma: tasarımda set kuralı yoktu]**
19. twin_config hash kuralı 2; eski kayıtlar eski kuralla doğrulanır.

### 5.2 Benim kararlarım (belgelerde yoktu)

1. Assert, testten sonraki `scene_clean` / `reset_ok` kontrollerini göremez; bu ikisi çelişki hesabına girmez.
2. Exit 124 (600 s) → INCONCLUSIVE.
3. `rule_set` 1.0 eşikleri değişmedi; motor sürümü 2.0 → 2.3 (her davranış değişikliğinde artırıldı).
4. `requirements.json`'da `schema_version` isteğe bağlı (tasarımdaki örnekte yok).
5. Aynı gönderim tekrar gelirse yeni koşu yok; yalnız hiç başlamamış test case'ler yeniden kuyruğa girer.
6. Seed'ler `env.json`'da null ve sebebiyle; uydurulmadı.
7. Kapsama zorunlu kanıt değil: üretilemezse koşu geçerli kalır.
8. Regresyon, en son koşunun kod ve manifest'iyle, kabul kontrolünden yeniden geçmeden kuyruğa girer (kayıtta `regression_of`).
9. Önceki SUT sürümü kendi kimliğiyle değerlendirilir (gerilemelerin görünmesi için).
10. Terfi kapısının en iyi kararı `OPEN_SIMULATION_SCOPE`; C5 (mutasyon) ve C6 (sadakat) hiçbir zaman PASS sayılmaz.
11. İndeks şeması değişince indeks arşivden kendiliğinden yeniden kurulur.
12. Kanıt kaydedicisinin başlama süresi 30 s; Gazebo stats kaydedicisi ilk mesaja kadar yeniden abone olur.
13. Koşu öncesi kontrolde salt okunur dosyalar için hash önbelleği; yazılabilir dosyalar hep yeniden hash'lenir.

## 6. Ölçümler (gerçek twin)

| Ölçüm | Değer | Kaynak |
|---|---|---|
| RTF, 16 twin + 16 paralel kayıt | min 0,926, medyan 0,951, max 0,980 (19 Kasım: 0,904–0,978) | `S-2026-11-23-0023` (ip1), [İP2](IFARLAB_IP2_RAPOR.md) Bölüm 5 |
| Disk yazma (bütün bölüm) | ortalama 10,7 MB/s, p95 52,5, tepe 104,6 MB/s; 46 s'de 493 MB | aynı |
| Kayıt boyutu | `robot.mcap` 13,4–17,7 MB (medyan 14,4) / ~33 s'lik koşu; klasör ortalama 14,7 MB | aynı |
| Sistem yükü | load1 en fazla 26,7 (32 iş parçacığı); boş bellek en az 14,4 GB | aynı |
| REF_001 (PTP 0,1) süresi | 17,24 s (sim), 3/3 ve 16/16 koşuda aynı | ip1 `R-20261123-0033/38/43`, `S-2026-11-23-0023` |
| REF_002 / REF_004 (OMPL) | 13,2–14,5 s / 17,4–18,9 s | ip1 `S-2026-11-23-0011…13` |
| NFR-03 sapma (cv) | PTP: süre 0 %, yol 0,02 %. OMPL: REF_002 %5,4; REF_004 %4,3; REF_003 %16,8 | `trace repeat-stats` |
| Planlama geçerliliği (home'dan, OMPL) | hedefe göre %40–100; süre ve deneme sayısı artırmak iyileştirmiyor | [İP2](IFARLAB_IP2_RAPOR.md) Bölüm 2.2 |
| Enjekte hatanın etkisi | REF_001 17,24 → 20,51 s | ip3 `R-20261123-0004` |
| Tam takım süresi | 3 test case paralel 84,6 s; 16 test case paralel ilk başlangıçtan son karara 42 s | `query suite-duration` |
| SUT sürümü disk payı | arşiv 446 MB + `src` 929 MB + install 865 MB ≈ 2,3 GB | `~/stlc_runs/ip1_acceptance/sut/` |
| Kapsama (REF_001) | koşu 0/1176 satır; twin açılışı 63/1176 | ip1 `R-20261123-0112` |

## 7. Bulunan ve düzeltilen hatalar

| Hata | Nasıl bulundu | Düzeltme (commit) |
|---|---|---|
| Panel bir dosyanın tek koşu verdiğini varsayıyordu | Görev 3 | `876487a` |
| `patch` kaydı `defect` sanılıyordu; `deployment` ise `promotion` | `test_index` | `25bc216` içinde |
| Hiç başlamamış koşuda SUT boş kalıyordu → gereksinim raporunda sayılmıyordu | `test_delivery` | `57cda50` içinde |
| `run_case.sh` iki koşu çalışırken düzenlendi; iki örnek takıldı, twin 5/7 kilitli kaldı (**benim hatam**) | 16 twin ölçümü | `9692816`: betik gövdeleri fonksiyon |
| Koşu öncesi kontrol her koşuda 865 MB hash'liyordu; 16 koşuda başlangıçlar 39 s yayıldı | 16 twin ölçümü | `9692816`: salt okunur dosyalar için önbellek |
| Gazebo stats kaydedicisi yük altında yayıncıyı keşfedemiyordu | 16 twin ölçümü | `76739e3`: yeniden abonelik |
| Gerileme listesi boştu: önceki sürüm yeni sürümün twin_config'iyle değerlendiriliyordu | AT-02 | `3ec93d2`: motor 2.2.0, vektör 17 |
| Eski QCR setinin koşuları yeni setin kararına giriyordu | AT-01 | `77c7cb1`: motor 2.3.0, vektör 18 (sizin kararınız) |
| Aynı kaynaktan iki install farklı twin_config hash'i veriyordu | AT-02 (1.0.0 ≠ 1.2.0) | `07f3451`: hash kuralı 2 (sizin kararınız) |
| `chain_markdown` eklenmemişti | `test_promotion` | `d658512` |
| Gösterim kökünün indeksinde SUT sürümleri yoktu: paylaşılan depoda zaten kayıtlıydı → gerileme listesi boş ("previous None") | İlk gösterim koşusu (`demo_20261123`) | `b82fc96`: `register` her durumda bu yapılandırmanın indeksine ekliyor |
| AT-06 adımı kapıyı kapatmadı: değişmemiş yapılandırmanın yeni kaydı kural 2'de aynı sha256'yı veriyor | İlk gösterim koşusu | `b82fc96`: gösterimde gerçek bir değişiklik (harness image); `twin-config new` aynı yapılandırmada uyarıyor |
| Gösterimden sonra iki dağıtıcı boşta çalışır kaldı | Kapanış kontrolü | `88ea0fa`: `twins.sh stop` dağıtıcıları da durduruyor |

## 8. SUT için öneriler (QC ekibinin kararı; hiçbiri uygulanmadı)

1. **OMPL çarpışma çözünürlüğü:** `ompl_planning.yaml`'da `longest_valid_segment_fraction` 0,005'ten 0,001'e. MoveIt'in son denetiminde yolun çarpışmalı bulunması (twin loglarında 127 kez) rastgele FAIL üretiyor. Etkisi ayrı bir SUT sürümünde ölçülmeli.
2. **Sim ve real MoveIt farkı:**
   - gerçek hücrede OMPL `request_adapters` içinde `FixStartStateBounds/Collision/WorkspaceBounds` var, ikizde yok;
   - `moveit_controllers.yaml` farklı;
   - URDF farklı: `whole_cell_sim` / `whole_cell_real`.

   Gözlenen arızaya bu adaptörlerin etkisi yok (loglarda başlangıç durumu yüzünden red yok), ama ikizin gerçek hücreyi temsili için eşitlenmeleri gerçek hücre aşamasında konuşulmalı.
3. **Seed:** twin launch'ına `gz_seed` argümanı (`gz sim --seed` var). Etkisi yalnız SICK kamera gürültüsüne olur; OMPL seed'i MoveIt 2.5.9'da yok.
4. **Doğrulanmış pozlar şasiye çok yakın:** pose2_left yolları masaya veya şasiye değiyor; PTP ile düz yol çoğu hedefte çarpışmalı. Referans setinde ara noktalı yollar ya da pozların gözden geçirilmesi.
5. **Test API'sinin varsayılan hız ölçeği 0,05:** `sim_robot_joint_goal`'ün varsayılanıyla süre gereksinimleri kalıyor (37,5 s). Varsayılanın ve sözleşmedeki önerinin gözden geçirilmesi.

## 9. ASRLab ile ortak çalışma için hazırlık

### 9.1 ASRLab'ın IFARLAB'dan alacakları

| Ne | Yer |
|---|---|
| Şemalar (18), örnekler, kural seti | `docker_harness/contracts/` (`schemas/`, `examples/`, `rule_sets.json`, `README.md`) |
| Karar motoru (tek dosya, standart kütüphane) ve 45 vektör | `docker_harness/stlc_trace/verdict_engine.py`, `contracts/vectors/` (`python3 verdict_engine.py vectors contracts/vectors`) |
| QCR seti | `contracts/examples/requirements.QCR-2026-11-23.json` |
| Sonuç paketi biçimi | `contracts/schemas/result.schema.json`; kabul ve red örnekleri `contracts/examples/result*.example.json` |
| Örnek paketler (gerçek twin) | ip3 `outbox/` (AT-01, AT-02 koşuları), ip1 `outbox/S-2026-11-23-0004__REJECTED.result.tar` |
| Gönderim biçimi | `<submission_id>__<TC>[+N]__<kısa_ad>.py` + `.manifest.json`; örnek `stlc_trace/make_submission.py` |
| Sözleşme | `docker_harness/robot_capabilities.json` (hâlâ DRAFT) |

### 9.2 IFARLAB'ın ASRLab'dan beklediği

1. Gelen kutusu adresi ve hesabı (SFTP, `internal-sftp`). IFARLAB `delivery` yapılandırması buna göre doldurulacak; ardından `trace deliver --pending`.
2. `stlc` hesabı için ASRLab'ın IP'si ve public key'i (`inbox/setup_stlc_account.sh IP KEY --apply`).
3. Gerçek `defect`, `patch`, `rc_report`, `promotion` şemaları. Bugünkü şemalar yalnız kimlik ve bağ alanlarını denetliyor.
4. Test case önekleri (bugün REF, MOTION).
5. Karar motorunun ve vektörlerin ASRLab'da koşulup aynı sonucun alındığının teyidi (INT-03, VRD-01).
6. Mutasyon skoru ve optimizasyon raporu (C5).

### 9.3 MOCK parçalar ve gerçeği gelince değişecekler

| MOCK | Bugün | Gerçeği gelince |
|---|---|---|
| Test dosyası ve manifest üretimi | IFARLAB `make_submission.py` | ASRLab STLC Manager; gönderim `run_test.sh` ya da `stlc submit` ile. IFARLAB kodu değişmez |
| `defect.json`, `patch.json` | `ip3_acceptance/mock_records/`, gösterim `mock_records/` | ASRLab'ın dosyaları `trace record-add` ile alınır; şemalar ASRLab'la kesinleşir |
| `rc_report.json`, `promotion.json` | Aynı | Aynı; kapı aynı mantıkla karar verir |
| `deployment.json` | Gösterim `DEP-2026-0001` (`status: planned`) | Gerçek hücre aşamasında IFARLAB üretir (kapsam dışı) |
| Teslim | Paketler outbox'ta `pending` | `delivery` hedefi yazılır; `deliver --pending` |
| SUT sürümlerinin yayını | IFARLAB `sut-release` ile workspace'ten (1.1.0 enjekte kopya) | QC ekibi yayınlar (`sut_release.json` + arşiv) |

### 9.4 Ortak uçtan uca senaryo önerisi

`demo/uctan_uca_gosterim.sh`'teki akış, MOCK adımları ASRLab'ın gerçek parçalarıyla:

1. IFARLAB QC: SUT 1.0.0 + `QCR-2026-11-23`.
2. ASRLab: referans takımı üretir ve gönderir.
3. IFARLAB: koşar; sonuç paketi gelen kutusuna gider.
4. ASRLab: paketleri içe alır, kararları kendi motoruyla yeniden hesaplayıp karşılaştırır (VRD-01).
5. QC ekibi: enjekte hatalı 1.1.0'ı yayınlar (bir hareket parametresi).
6. ASRLab: regresyonu gönderir ve FAIL'i görür; gerçek `defect.json`.
7. Yama, 1.2.0, regresyon.
8. ASRLab: `rc_report.json` ve `promotion.json` üretir.
9. IFARLAB: `rc-check` ve terfi kapısı.
10. AT-08 zincir raporu.

Her adım ve teslim iki tarafta kayıt ve sha256 ile karşılaştırılır.

## 10. Açık konular ve riskler

| Konu | Durum ve risk |
|---|---|
| Muayene düğümü | SUT'ta yok; QCR-012 türü gereksinimler, senaryo kataloğu ve muayene metrikleri ertelendi |
| Kapsama | Mekanizma var; bugünkü SUT'ta anlamsız (0/1176). Kapsamaya dayalı seçim ve çıkış kriteri bu SUT'la kullanılmamalı |
| Gerçek hücre | Kapsam dışı. Sadakat kaydı yok, bu yüzden hiçbir sürüm terfiye uygun değil (C6) |
| Sözleşme `robot_capabilities.json` | Hâlâ "DRAFT – requires manual approval"; `contract_sha256` kontrolü onaylanmamış dosyaya bağlı |
| Altın koşu (TWN-03) | Yapılmadı; 16 twin'in eşdeğerliği yalnız ölçümle görüldü (REF_001 16/16 aynı süre) |
| OMPL planlarının rastgeleliği | Tek koşu kuralıyla rastgele FAIL; süre gereksinimleri yalnız PTP'ye bağlandı |
| Seed'ler | Ayarlanamıyor; NFR-03 yalnız seed'siz ölçüldü |
| `stlc` hesabı ve gelen kutusu | Yok; INT-04 kısmen |
| Yerel git | `src` GitHub'dan yeniden klonlanırsa `docker_harness/.git` ve `user_interface/.git` silinir. Yedek `~/stlc_backups/` yalnız İP0 öncesini tutuyor |
| SUT sürümü disk payı | Her sürüm yaklaşık 2,3 GB; bugün 3 sürüm |
| Panel | Tarayıcıda görsel kontrol yapılmadı (yalnız API) |
| Kabul kökleri | Gerçek twin kanıtları dört kökte (ip1, ip3, iki gösterim); üretim arşivi boş |
