# IFARLAB — İzlenebilirlik: İP0 ve İP1 teslim raporu (23 Kasım 2026)

Esas belgeler: `IFARLAB_Izlenebilirlik_Uygulama_Gorevleri.md`, `Izlenebilirlik_Tasarim_20112026_final.docx` ve `STLC_IFARLAB_Dijital_Ikiz_Dogrulama_Gorev_Tanimi.docx` (v0.1). 19 Kasım raporu (`IFARLAB_IZLENEBILIRLIK_UYGULAMA.md`) eski sözleşmeyi anlatır; tarihçe olarak duruyor.

## 0. Kararlar ve kapsam (23 Kasım)

| # | Karar |
|---|---|
| 1 | SUT = ikizde çalışan paketler: `my_robot_cell_control`, `my_robot_cell_description`, `my_robot_cell_gz`, `mobile_manipulator_description`, `ur_description`, `rs005l_description`, `sim_ifarlab_moveit_config`, `conveyorbelt_gz` (+ `conveyorbelt_msgs`, `ros2_conveyorbelt`). Upstream fork'lar (`gz_ros2_control`, `ros_gz_sim`, `ros_gz_bridge`, `ros_gz_interfaces`) sabitlenmiş bağımlılıktır: hash tutulur, kapsama ve mutasyon ölçülmez. Liste `stlc_trace/config.py` içinde `sut.packages` ve `sut.pinned_dependencies` anahtarlarında. |
| 2 | Gerçek hücre (Görev 12) sonraya kaldı. `verification_level`, `twin_config`, `twin_fidelity` ve `deployment` şemaları şimdiden var. |
| 3 | `pymoveit2_*` harness'ın parçası; twin_config'e harness image digest'iyle girer. |
| 4 | İlk aşamada yalnız hareket QCR'leri. Muayene düğümü, parça modelleri ve muayene metrikleri sonraya kaldı. AT-02 bir hareket parametresiyle yapılacak. |
| 5 | GitHub yok. `docker_harness` ve `user_interface` için yalnız yerel git deposu var: uzak depo yok, push yok. |
| 6 | Sim zamanı Gazebo `/world/ifarlab/stats`'tan alınıyor; kaynak kayıtta (`sim_clock_source`). ROS `/clock` yedek. |
| 7 | Sim ve real MoveIt yapılandırması arasındaki fark yalnız twin_config'te not olarak kayıtlı. |
| İP0-a | Gereksinim kararı: bir gereksinim yalnız kendi kabul kriterleri ya da test case düzeyindeki ortak bir kontrol kaldığında FAIL olur. Ortak kontroller: kod kalitesi, genel kurallar, reset, oracle ve testin assert'i. Test case'in kendi kararı değişmez. |
| İP0-b | Twin test sırasında çökerse sonuç INCONCLUSIVE. Test normal bittikten sonra reset sırasında `stack_down` olursa sonuç FAIL (`infrastructure`). |
| İP0-c | Karar sırası VRD-02'ye göre: geçerlilik → kod kalitesi → genel kurallar (reset dahil) → oracle → kabul kriterleri → assert. `fail_cause`'u ilk kalan kontrol belirler, sonrakiler değiştirmez. |

Benim kararlarım (belgelerde yok):
- Assert, testten sonraki `scene_clean` ve `reset_ok` kontrollerini göremez; bu yüzden bu ikisi çelişki hesabına girmez.
- Exit 124 (600 sn) sonucu INCONCLUSIVE.
- `rule_set` 1.0'ın eşikleri aynı kaldı, motor sürümü 2.1.0 oldu.
- 19 Kasım kabul arşivi (`~/stlc_runs/acceptance`) eski biçimde kalıyor, dönüştürülmedi.
- `requirements.json`'da `schema_version` isteğe bağlı, çünkü tasarımdaki örnekte yok.
- Aynı gönderim tekrar gelirse yeni `run_id` açılmaz. İstisna: hiç başlamamış (exit 3/64 ya da container açılmamış) test case'ler yeni `run_id` ile yeniden kuyruğa girer. Tasarım Bölüm 5 bunu ikinci koşu saymıyor; olay `runs.jsonl`'a yazılıyor.

## 1. Commit'ler (yerel git)

`docker_harness`:

| Commit | İçerik |
|---|---|
| `d892d36` | İlk durum (İP0 bitmiş, dondurulmuş `legacy_v1` dahil) |
| `d1da91e` | İP0 düzeltmeleri: VRD-02 sırası, gereksinim bazında sonuç, vektörler |
| `380b6af` | Görev 3: kabul kontrolü, SUT kaydı, gönderim, kuyruk, REJECTED paketi, kısıtlı submit hesabının betikleri |
| `cb6a475` | Görev 4: twin_config, sürüm başına SUT kurulumu, koşu öncesi kontrol, `env.json` |
| `475a421` | Görev 6: sim saatinde, test case penceresinde metrikler; finalize final motorla |
| `8a297c8` | Görev 7: kalıcı kuyruktan paralel test case koşuları, twin çökmesi |
| `25bc216` | Görev 8: SQLite indeksi, zincir kayıtları, SUT sürümü bazında raporlar |
| `57cda50` | Görev 9: sonuç paketi ve teslim (koşular ve REJECTED aynı yoldan) |
| `426594e` | `legacy_v1` silindi |
| `d1d934f` | `make_submission.py` final manifest biçiminde |

`user_interface`:

| Commit | İçerik |
|---|---|
| `19b5c2c` | İlk durum |
| `876487a` | Görev 3: "Run tests" bir dosyanın birden çok koşusunu görüyor |
| `6b5864d` | Görev 8: izlenebilirlik sekmesi SUT sürümü bazında |

Değişiklik öncesi yedek: `~/stlc_backups/docker_harness_before_IP0_2026-11-23.tgz` (sha256 `c6f692fc…24a01`, `.sha256` dosyası yanında).

## 2. Görev özetleri

- **Görev 1 (şemalar):**
  - `contracts/schemas/`: 18 şema, draft-07, `schema_version` 1.0, tek üreteçten (`build_schemas.py`).
  - Kimlik biçimleri regex ile denetleniyor; `FR-`/`NFR-` ve `exec-…` reddediliyor.
  - Her şemanın örneği `examples/` altında (`build_examples.py`). `junit.xml` ve `coverage.xml` eşlemesi `contracts/README.md`'de.
- **Görev 2 (karar motoru 2.1.0):**
  - Tek dosya, yalnız standart kütüphane, `eval` yok.
  - `fail_cause`, SUT sürümü bazında karar, `finished_at`'e göre son koşu, 6 STALE tetikleyicisi, gerileme ve üç oran var.
  - `inputs` alanı girdi sha256'larını taşıyor; vektör ve rapor için ayrı CLI'lar var.
  - 27 test case vektörü ve 16 gereksinim vektörü (`contracts/vectors/`).
- **Görev 3:**
  - Kabul kontrolündeki 8 kontrol ayrı kayıtlar olarak tutuluyor; buna IFARLAB'ın güvenlik kontrolü ekleniyor.
  - SUT deposu tek yazımlık; aynı sürüm farklı sha256 ile gelirse reddediliyor (INT-02).
  - Kabul edilen gönderim `submissions/<sid>/` altına tek yazımlık arşivleniyor, test case başına bir koşuya ayrılıyor ve kuyruğa giriyor.
  - Mükerrer gönderim yeni koşu açmıyor (INT-05). Red, `<sid>__REJECTED.result.tar` olarak dönüyor.
  - `inbox/stlc_submit` (yalnız `submit` kabul eden zorunlu komut) ve `inbox/setup_stlc_account.sh` yazıldı. **Hesap açılmadı**; betik varsayılan olarak yalnız yapacaklarını yazdırıyor.
- **Görev 4:**
  - Sürüm başına SUT derlemesi: `sut-install`, ayrı `src/build/install`, salt okunur.
  - twin_config kaydı (TWIN-x.y.z): anahtar dosyalar, paket ağaçları, sözleşme, image digest'i, notlar; dosya **içeriği** hash'leniyor.
  - `twin_start.sh` istenen SUT sürümünü yüklüyor, `twin_sut.sh` sürüm değiştiriyor, `twins.sh start --sut` var.
  - Koşu öncesi kontrol tutmazsa koşu başlamıyor ve INCONCLUSIVE (`infrastructure`) oluyor.
  - `env.json`'da SUT, twin_config, seed'ler (null ve sebebiyle), planlayıcı parametreleri ve `verification_level` var.
- **Görev 6:**
  - Süreler sim saatinde (`joint_states` başlık zamanı + Gazebo stats eşlemesi) ölçülüyor; aynı süre `clock: wall` ile ayrı kayıt olarak da yazılıyor.
  - `tc_start_s` / `tc_end_s` sim saatinde. `scene_clean` = test bir nesne bırakmadı **ve** pencere sonunda robot çarpışmada değil.
  - Finalize final motoru kullanıyor; `verdict.json` girdi hash'lerini taşıyor.
- **Görev 7:**
  - Dağıtıcı ihtiyaç anında transient user unit olarak başlıyor ve kalıcı kuyruktan işleri boş ve sağlıklı twin'lere veriyor. Twin kilidi işçiye devrediliyor.
  - Yarım kalan koşular INCONCLUSIVE kapatılıyor; dağıtıcı kısıtlı hesabın gelen kutusunu da okuyor.
  - Twin, test bitmeden çökerse INCONCLUSIVE; yalnız reset sırasında çökerse FAIL (`infrastructure`).
  - `run_test.sh` gönderip bekliyor; `run=` ve karar satırlarını yazdırıyor.
- **Görev 8:**
  - İndeks: koşular, gereksinim bazında sonuçlar, kontroller, metrikler, kanıt, SUT sürümleri, zincir kayıtları (D, P, RC, PRM, DEP).
  - Matris (TRC-04) tek bir SQL sorgusu. TRC-05'in dört sorgusu, AT-08 zinciri (`trace chain DEP-…`) ve SUT sürümü bazında rapor (STALE her zaman güncel) var.
  - Panel sekmesi: SUT seçimi, oranlar, gerilemeler, matris, çelişkiler, TRC-05, kuyruk, SUT geçmişi, koşu ayrıntısı (`fail_cause`, saat).
- **Görev 9:**
  - Final `result.json`; paketteki dosyaların sha256 listesi; kanıt referansları (`robot.mcap` IFARLAB'da kalıyor).
  - Paket `coverage.xml`'i de taşıyor (varsa).
  - Teslim `scp -s` ile; koşu ve red paketleri aynı yoldan gidiyor. Yeniden deneme sınırlı, teslim testi asla yeniden koşturmuyor.
  - Hedef yapılandırılmamışsa paket `pending` bekliyor; adres uydurulmuyor.

## 3. Otomatik testler (mock / birim; ROS ve twin yok)

141 test, hepsi geçiyor (`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q -p no:cacheprovider tests`):

| Dosya | Test | Kapsam |
|---|---|---|
| `test_contracts.py` | 16 | Şemalar üreteçle aynı; örnekler ve vektör dosyaları geçerli; bozuk dosyalar reddediliyor |
| `test_verdict_engine.py` | 32 | 43 vektör bayt bayt aynı; her vektörün anlamı ayrıca denetleniyor; belirlenimcilik, girdi hash'leri, karar sırası, motor bağımsız |
| `test_admission.py` | 41 | AT-05; Görev 3'ün kabul listesi; SUT kaydı; bölme ve kuyruk; INT-05; kısıtlı submit komutu (INT-04, komut düzeyinde) |
| `test_twin_config.py` | 12 | twin_config kaydı ve doğrulaması, symlink install, koşu öncesi kontrol, `env.json` alanları |
| `test_evidence_metrics.py` | 11 | Sim/duvar süreleri, pencere, `scene_clean`, ölçülemeyen değerin null kalması, uçtan uca finalize |
| `test_queue_dispatch.py` | 9 | Kuyruk; sahte twin'lerle paralel atama; kilit; yarım koşu; çökme zamanı; gelen kutusu |
| `test_index.py` | 12 | Matris, TRC-05, AT-02 gerilemesi, STALE, AT-08 zinciri (**mock kayıtlarla**), yeniden kurma |
| `test_delivery.py` | 8 | Paket, hash listesi, belirlenimcilik, `pending` / `failed` / `sent` / `acknowledged`, red paketi, `scp -s` (scp mock) |

## 4. Gerçek twin testleri (23 Kasım, `~/stlc_runs/ip1_acceptance`)

Ortam:
- SUT 1.0.0 bugünkü workspace'ten paketlendi: `source_sha256 61f3a5ad…`, 446 MB.
- Kaydedildi ve derlendi: 10 paket 11 s; install 865 MB.
- `TWIN-1.0.0` (`f27a1b2a…`, 25 kayıt) oluşturuldu.
- 4 twin `--sut IFARLAB-QC:1.0.0` ile açıldı. Twin'ler dünyayı SUT install dizininden yüklüyor; bu, state dosyasından ve süreç komut satırından doğrulandı.

| Deneme | Sonuç |
|---|---|
| 3 test case'li dosya (S-…-0001) | 3 koşu (`R-…-0001/2/3`), 3 twin'de, 3 ayrı container'da, aynı saniyede başladı; `--stlc-only` her container'da yalnız kendi testini koşturdu ("1 passed, 2 deselected"). Tam takım süresi 84,6 s |
| MOTION_004 (ölçek 0,03) | FAIL `sut`, çelişki var: `QCR-001: trajectory_duration_s 53.51 > 20 s` (sim). QCR-002 PASS (hedef hatası 0,0012 rad) |
| MOTION_005 (varsayılan ölçek) | FAIL `sut`: 37,52 s > 20 s. Test API'sinin varsayılan hız ölçeği yaklaşık 0,05 |
| MOTION_010 (eklem limiti dışı) | PASS: red sebebi `joint_limit`, yol 0, çarpışma 0, QCR-003 PASS |
| AT-05 (manifest hash'i yanlış) | exit 65, koşu yok; `S-…-0004__REJECTED.result.tar` (yalnız `result.json`, kalan kontrol `code_sha256`); outbox'ta `pending` |
| NFR-02 / AT-04 (twin 3, MOTION_030 sırasında SIGKILL) | MOTION_030 INCONCLUSIVE, "infrastructure: twin crashed during the test"; diğer 3 koşu etkilenmedi; twin kendiliğinden geri geldi; otomatik tekrar yok |
| 600 sn sınırı (import'ta asılı kalan dosya, `R-20261123-0005`) | Harness 600. saniyede SIGINT gönderdi; exit 124 (13:54:57 → 14:05:03). Karar INCONCLUSIVE, ilk sebep "run time limit (600 s) exceeded". Bağlı QCR-001 NOT_VERIFIED oldu. Reset `already_home`, arşiv mühürü sağlam, otomatik tekrar yok |
| MOTION_006 (0,3) / MOTION_007 (0,1) | İkisi de FAIL `sut`: MoveIt `INVALID_MOTION_PLAN` (-2), robot hareket etmedi (oracle hatası 1,57 rad), assert de kaldı. Başlangıç durumu limitler içinde ve home'da. MOTION_004'ten sonraki reset'in ilk denemesi de -2 almış (`tiers=moveit(-2),moveit`). Bu, tek denemede planlayıcı rastgeleliği; boru hattının hatası değil (Bölüm 6) |

Kayıtlar:
- `sim_clock_source` = `gz:/world/ifarlab/stats`; `rtf_min` 0,99.
- Sim ve duvar süreleri ayrı kayıtlarda (37,52 / 37,67 s).
- `env.json`'da SUT 1.0.0, TWIN-1.0.0, image digest'i, seed'ler (null + sebep) var.
- Biten koşuların hepsinde `SHA256SUMS` doğrulanıyor; sonuç paketleri outbox'ta, teslim `pending`.
- İndeks `trace reindex` ile arşivden yeniden kuruldu (7 koşu). SUT 1.0.0, indeks fonksiyonundan önce kaydedildiği için ancak bu adımda SUT geçmişine girdi; indeksin arşivden yeniden kurulabildiğinin pratik kanıtı.
- SUT 1.0.0 raporu: QCR-001 FAIL, QCR-002 FAIL (MOTION_006/007'nin oracle hatası, `sut`), QCR-003 PASS, QCR-012 NOT_COVERED. Kapsama %75, doğrulama %25, kabul kriteri kapsaması 1/2.

## 5. İP1 çıkış ölçütü

- **AT-04:** gerçek twin'de geçti (twin çökmesi; yukarıda).
- **AT-05:** gerçek boru hattında geçti.
- **AT-01:** test vektörüyle geçti (gereksinim vektörü 01, test case vektörü 02). Gerçek twin'de mutlu yol İP2'nin işi.

## 6. Açık konular ve sınırlamalar

1. **Kısıtlı `stlc` hesabı açılmadı.** Betik hazır; INT-04 yalnız zorunlu komut düzeyinde test edildi. Hesabı açmak (sudo) ve ASRLab IP'si için onayınız gerekiyor.
2. **ASRLab gelen kutusu yok.** Paketler outbox'ta `pending` bekliyor. Adres gelince `stlc_trace.json`'daki `delivery` bloğu doldurulup `trace deliver --pending` çalıştırılacak.
3. **Seed'ler ayarlanamıyor.**
   - Gazebo: `gz sim --seed` var, ama SUT'un launch dosyası bu seçeneği dışarı açmıyor. QC ekibine öneri: `gz_seed` launch argümanı.
   - OMPL: MoveIt 2.5.9 seed'i dışarı açmıyor.
   - NFR-03 (aynı koşulda 3 koşunun yeniden üretilmesi) henüz ölçülmedi.
4. **Planlayıcı rastgeleliği:** bu poza tek denemede `INVALID_MOTION_PLAN` geldi. AT-01'in gerçek twin'de mutlu yolu için güvenilir planlanan referans hareketler ya da daha fazla planlama denemesi gerekecek (İP2).
5. **Kapsama (`coverage.xml`):** paket ve arşiv hazır, ama toplama yapılmıyor (İP2).
6. **Ölçek:** her SUT sürümü yaklaşık 2,3 GB tutuyor (arşiv 446 MB + `src` 929 MB + install 865 MB).
7. **`src` yeniden klonlanırsa** `docker_harness/.git` ve `user_interface/.git` silinir. Yerel depo GitHub'a gitmediği sürece bu risk sürüyor.
8. **Görev 10 (altın koşu)** yapılmadı; dağıtıcı henüz altın koşu kapısı uygulamıyor (İP4).
