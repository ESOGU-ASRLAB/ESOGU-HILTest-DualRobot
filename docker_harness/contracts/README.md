# IFARLAB sözleşme paketi (ASRLab ↔ IFARLAB) — paket 1.2.3

Esas belgeler:
- `Izlenebilirlik_Tasarim_20112026_final_ASRLAB_review.docx` (24 Kasım 2026, onaylı son sürüm): Karar 1–25, Bölüm 3 adlandırma ve öncelik, Bölüm 5 karar kuralları, Bölüm 6 oranlar.
- `STLC_IFARLAB_Dijital_Ikiz_Dogrulama_Gorev_Tanimi.docx` v0.1: Bölüm 6, VRD-01…05.

Bu paket iki ekibin aynı anda kullandığı **tek kaynaktır** (görev belgesi Bölüm 2.7, VRD-01, INT-03). İçinde şemalar, karar motoru (`verdict_engine.py`), kural seti, test vektörleri, örnek dosyalar, bu README, `CHANGELOG.md`, `package.json` ve her dosyanın sha256 listesi (`SHA256SUMS`) var. Hash'ler dosyanın tam baytları üzerinden sha256'dır.

ASRLab paketi değiştirmeden kullanır. Değişiklik gerekiyorsa IFARLAB'a öneri olarak gelir; IFARLAB yeni bir paket sürümü çıkarır.

## IFARLAB kararları (25 Kasım)

Bu kararları IFARLAB, QC ekibi olarak verdi (25 Kasım 2026). Hiçbiri kural seti değildir: `rule_set_version` 1.0 aynıdır, kararlar STALE olmaz.

| Konu | Karar | Nerede uygulanıyor |
|---|---|---|
| Onaylı LLM (Karar 24, NFR-04) | ASRLab'daki yerel LM Studio modeli. Adı ve sürümü ASRLab tarafından yazılı bildirilecek. SUT kaynak kodu yalnız bu modele gider; bulut sağlayıcılarına SUT kaynağı gitmez | ASRLab tarafı; manifest → `generation.provider/model/model_version` bu modeli göstermelidir. IFARLAB'da SUT kaynağı yalnız SSH ile ASRLab'a gider (HTTP yolu yok) |
| Test case önekleri | `REF`, `MOTION` onaylı | IFARLAB kabul kontrolü: başka önekli test case REJECTED (yapılandırma `allowed_test_case_prefixes`) |
| Altın koşu PTP toleransı | ±%1 onaylı | Referans GOLD-1: REF_001 17,25 s ±%1 (sim) |
| RTF eşiği | 0,7 onaylı | Kural seti 1.0 (`rtf_min_threshold` 0,7); değişmedi |
| Altın koşu zamanı | Her gün 08:30, 16 twin | `stlc-golden.timer` (08:30). Zamanlayıcı havuzu açmaz: 16 twin'in hepsinde koşabilmesi için havuz 08:30'da açık olmalı; kapalıysa atlanır ve kaydedilir |

## ASRLab: paketi doğrulama ve vektörleri koşma

```
mkdir contracts-1.2.3 && tar -xf ifarlab-stlc-contracts-1.2.3.tar -C contracts-1.2.3
cd contracts-1.2.3
sha256sum -c SHA256SUMS                                  # her satır OK olmalı
python3 verdict_engine.py vectors vectors                # beklenen: "vectors: 53 passed, 0 failed", exit 0
```

- **Python sürümü.** Python 3.8 veya üstü, yalnız standart kütüphane.
- **Beklenen sonuç.** Vektör sayısı `package.json` içindeki `vectors.total` alanındadır: 28 test case + 25 gereksinim = 53. Her vektörde çıktı, `expected_verdict.json` ya da `expected_report.json` ile **bayt bayt** aynı olmalıdır (`json.dumps(indent=2, sort_keys=True, ensure_ascii=False)` + satır sonu).
- **Kendi motorunu doğrulamak isteyen ASRLab.** Aynı girdileri kendi motoruna verir ve normalize edilmiş `verdict.json`'u (anahtarlar sıralı) beklenen dosyayla karşılaştırır. `engine_version` alanı bu karşılaştırmanın dışında tutulabilir; öteki bütün alanlar aynı olmalıdır.
- **Reset vektörleri bilinen bir fark gösterir (tasarım 10.3).** ASRLab'ın bugünkü motoru reset hatasını hâlâ INCONCLUSIVE sayıyor. Karar 14'e göre reset hatası **FAIL**'dir: robot home'a dönemediyse (`failed`) `fail_cause = sut`; yığın çöktüyse (`stack_down`) ya da zaman aşımı olduysa (`timeout`) `fail_cause = infrastructure`. Bu fark aşağıdaki vektörlerde görünür. ASRLab'ın motoru düzeltilene kadar bu vektörler orada **kalır**; kalmalıdır.

  | Vektör | Beklenen (Karar 14) | ASRLab bugün |
  |---|---|---|
  | `test_case/13_reset_failed` | FAIL · `sut` | INCONCLUSIVE |
  | `test_case/14_reset_stack_down_after_normal_test` | FAIL · `infrastructure` | INCONCLUSIVE |
  | `test_case/15_reset_timeout` | FAIL · `infrastructure` | INCONCLUSIVE |
  | `test_case/25_code_quality_fail_and_reset_failed` | FAIL · `test_artifact` (kod kalitesi önce) | INCONCLUSIVE olabilir |
  | `test_case/26_collision_and_reset_stack_down` | FAIL · `sut` (çarpışma önce) | INCONCLUSIVE olabilir |
  | `requirement/05_infrastructure_fail_not_verified` | gereksinim NOT_VERIFIED (reset `stack_down` → FAIL · `infrastructure`) | farklı olabilir |

  Test sırasında twin çökerse (`test_case/20_twin_crash_during_test`) karar INCONCLUSIVE'dir. Bu reset hatası değildir.
- **`robot_capabilities.json` (robot sözleşmesi) 1.2.1'den beri paketin içinde ve onaylı** (25 Kasım 2026).
  - sha256: `9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0` (`package.json` → `robot_contract`). Manifest'teki `contract_sha256` bu değer olmalı.
  - Q1–Q5 açık sorular olarak duruyor.
  - Vektörler sabit bir örnek değer (`580d1637…`) kullanır; sözleşme değişse de sonuçları değişmez.

## Kapsam (23–24 Kasım 2026 kararları)

- SUT = ikizde çalışan paketler. Upstream fork'lar (ros_gz, gz_ros2_control, UR driver …) sabitlenmiş bağımlılıktır:
  hash'leri `sut_release.packages[]` ve `twin_config.pinned_dependencies[]` içinde tutulur, kapsama ve mutasyon ölçülmez.
- İlk aşama yalnız hareket QCR'leri. Muayene metrikleri (`inspection_decision`, `false_accept_count`, …), senaryo kataloğu
  ve `accept` beklenen sonucu şemada tanımlıdır ama henüz ölçülmez: bunlara bağlı bir kontrol `unavailable` olur ve koşu
  INCONCLUSIVE sayılır (hiçbir zaman uydurma değer yazılmaz).
- Gerçek hücre sonraya kaldı. `twin_fidelity`, `deployment` şemaları ve `verification_level` alanı şimdiden vardır.
- Sim zamanı Gazebo `/world/ifarlab/stats`'tan alınır (`sim_clock_source: gz:/world/ifarlab/stats`); ROS `/clock` yedektir.
- Geçerli QCR seti `QCR-2026-11-24`: QCR-001 ve QCR-002, ikisi de `mandatory` (`examples/requirements.QCR-2026-11-24.json`).

## Şemalar (`schemas/`, JSON Schema draft-07, `schema_version` 1.0)

Dosyalar `build_schemas.py` ile üretilir; kimlik biçimleri her şemada aynı kalsın diye elle düzenlenmez
(`tests/test_contracts.py` farkı yakalar).

| Şema | Üreten | Not |
|---|---|---|
| `requirements` | IFARLAB QC ekibi | QCR listesi; kapsamanın paydası. Fonksiyonel gereksinim oracle'ı taşır (Karar 20). `priority` zorunlu: `mandatory` \| `desired`, varsayılan yok; alanı olmayan QCR geçersizdir |
| `manifest` | ASRLab | İzlenebilirliğin kaynağı; `sut`, `test_case_version`, `scenario_id` |
| `sut_release` | IFARLAB QC ekibi (mutantları IFARLAB) | Değiştirilemez SUT sürümü; `fixes` (FIX-03); `packages` (sut / pinned_dependency); `kind` `release` \| `mutant` — **`kind` alanı olmayan eski kayıt `release` sayılır** |
| `mutant_request` | ASRLab | **Kanonik v1.0** (ortak test; `MUTANT_SEMA.md`). Mutant isteği: `mutant_id`, `base_version`, `mutation_type`, diff ve sha256'sı, `test_case_ids`, seçim yöntemi ve seed |
| `mutant_result` | IFARLAB | **Kanonik v1.0** (ortak test; `MUTANT_SEMA.md`). Mutant başına `killed` \| `survived` \| `inconclusive` ve `run_id`'ler; `<mutant_id>__MUTANT.result.tar` ile döner |
| `scenario_catalog` | IFARLAB | Muayene ground truth'u (aşama 2) |
| `twin_config` | IFARLAB | `TWIN-x.y.z`; dosya listesi + harness image digest'i; `notes` (ikiz–gerçek farkları) |
| `env` | IFARLAB | Koşunun ortamı: twin, domain, image digest, SUT, twin_config, seed'ler, saat kaynağı |
| `metrics` | IFARLAB | Ölçüm kayıtları (aşağıda) |
| `run_meta` | IFARLAB | Karar motoru girdisi: exit code, junit sonucu, kanıt/reset durumu, çökme/zaman aşımı, ortam kimliği |
| `verdict` | IFARLAB karar motoru | Bir koşu = bir test case |
| `requirement_report` | IFARLAB indeks / ASRLab | SUT sürümü bazında gereksinim kararları, gerilemeler, oranlar (toplam + `by_type`), `mandatory_without_test_case`, `release_candidate_exit`, isteğe bağlı `all_requirements_met` |
| `result` | IFARLAB | Sonuç paketindeki `result.json`; `kind: result` ya da `kind: rejected` |
| `delivery` | IFARLAB | Teslim durumu (koşu klasöründeki tek değişebilir dosya) |
| `twin_fidelity`, `deployment` | IFARLAB | Gerçek hücre aşaması (henüz kullanılmıyor) |
| `defect`, `patch`, `rc_report`, `promotion` | ASRLab | Yalnız kimlik ve bağ alanları; içerik ASRLab'la kesinleşecek |

Kimlik biçimleri (Bölüm 3.1): `QCR-NNN`, `<ÖNEK>_NNN`, `SC-NNN`, `test_<tc küçük harf>_<kısa_ad>`, `S-YYYY-MM-DD-NNNN`,
`R-YYYYMMDD-NNNN`, SemVer (mutant: `<base>-mut.NNNN`), `TWIN-x.y.z` (mutant: `TWIN-x.y.z-mut.NNNN`), `M-YYYY-NNNN`, `D-/P-/PRM-/DEP-YYYY-NNNN`, `RC-<sürüm>-N`, test dosyası
`<submission_id>__<test_case_id>[+N]__<kısa_ad>.py`, paket `<submission_id>__<run_id|REJECTED>.result.tar`.
`FR-NNN`/`NFR-NNN` ve `exec-<uuid>` hiçbir şemada geçmez (eski yol şemaların dışındadır).

`requirements.json`'da `schema_version` isteğe bağlıdır (tasarım belgesindeki örnekte yok); varsa `1.0` olmalıdır.

## metrics.json

Her kayıt: `metric`, `value`, `unit`, `source`, `test_case_id`, `clock` (`sim` | `wall`), `run_id`, `status`
(`measured` | `unavailable`). Ölçülemeyen değer `value: null, status: unavailable`; asla 0. Süre metrikleri (birim `s`)
iki saatle yazılabilir; karar motoru kriterdeki `clock`'u (varsayılan `sim`, Karar 16) arar. Başka bir test case'in
kaydı yok sayılır (Karar 19).

| Metrik | Birim | Kaynak |
|---|---|---|
| `collision_count` | count | `/sim/check_state_validity` (koşu boyunca 10 Hz, container dışında; Karar 11) |
| `trajectory_planned_s`, `trajectory_duration_s`, `test_duration_s` | s | `/sim/display_planned_path`, `/sim/joint_states`, harness işaretleri |
| `tc_start_s`, `tc_end_s` | s | Harness işaretleri (sim) |
| `max_velocity_ratio`, `max_acceleration_ratio` | ratio | `/sim/joint_states` + sözleşmedeki eklem limitleri |
| `path_length` / `rail_path_length_m` | rad / m | `/sim/joint_states` |
| `position_limit_violation_count` | count | `/sim/joint_states` + sözleşme limitleri |
| `final_joint_error_rad`, `final_rail_error_m`, `tracking_error_rad` | rad, m | Son eklem durumu − hedef; kontrolcü durumu |
| `planning_time_s`, `moveit_error_code`, `rejection_reason` | s, code, enum | `/sim/move_action`, `/rosout` |
| `scene_clean`, `reset_status`, `reset_ok` | bool, enum, bool | Planning scene anlık görüntüleri, `[harness] reset:` satırı |
| `env_fingerprint`, `rtf_min` | sha256, ratio | env.json; Gazebo `/world/ifarlab/stats` (yedek ROS `/clock`) |
| `inspection_decision`, `false_accept_count`, `false_reject_count`, `defect_location_error_m`, `cycle_time_s` | enum, count, m, s | SUT çıktıları × ground truth (aşama 2) |

Tam liste, birim ve tür: `verdict_engine.METRICS`. Kabulde her `acceptance` buna göre denetlenir
(`acceptance_problems`: bilinmeyen metrik, yanlış birim, desteklenmeyen operatör, yanlış tip eşik, süre dışı metrikte `clock`).

## junit.xml eşlemesi

pytest `--junitxml` (`junit_family=xunit2`). Her koşu tek test case'i, yani tek test fonksiyonunu çalıştırır.

| junit.xml | `run_meta.junit[function]` | Assert |
|---|---|---|
| `testcase@name` (parametre eki `[...]` atılır) | anahtar = manifest `tests[].function` | — |
| `<failure>` | `failed` | FAIL |
| `<error>` (setup/teardown/toplama hatası) | `error` | FAIL |
| `<skipped>` | `skipped` | FAIL (test kendi assert'ini çalıştırmadı) |
| hiçbiri | `passed` | PASS |
| fonksiyon junit'te yok | (yok) → `missing` | FAIL |

Süre ve zaman junit'ten alınmaz; test penceresi harness eklentisiyle (`timing.json`) ölçülür.

## coverage.xml eşlemesi (EXE-06; IFARLAB toplar)

Cobertura XML (`coverage.py xml`; C++ için gcov/lcov → `lcov_cobertura`). Test case başına bir dosya; yalnız SUT paketleri
(`sut_release.packages[role=sut]`) ölçülür, sabitlenmiş bağımlılıklar ölçülmez.

| coverage.xml | Anlam |
|---|---|
| kök `coverage@line-rate`, `@branch-rate` | Test case'in SUT satır / dal kapsaması |
| `packages/package@name` | ROS 2 paketi (ölçülen paket listesi) |
| `classes/class@filename` + `lines/line@number,@hits,@branch,@condition-coverage` | Satır ve dal ayrıntısı |
| kök `sources/source` | Paketlerin install kökü (SUT sürümünün kapsama derlemesi) |

Dosya `runs/<run_id>/coverage.xml` olarak arşivlenir; koşuya ve test case'e bağı klasör ve `result.json` üzerinden kurulur.

## Karar motoru (`verdict_engine.py`, engine 2.6.0)

Bağımsız tek dosya: Python 3.8+ standart kütüphane, ROS yok, LLM yok, `eval()` yok.

```
python3 verdict_engine.py vectors vectors                    # tüm vektörler; uyuşmazlıkta exit 1
python3 verdict_engine.py evaluate --requirements R --manifest M --metrics X --run-meta RM
python3 verdict_engine.py report --requirements R --results <verdict.json klasörü> --query Q
```

Aynı girdi + aynı `rule_set_version` → bayt bayt aynı çıktı (saat yok, rastgelelik yok, sıralı anahtarlar).
`verdict.json` `inputs` alanında girdi dosyalarının sha256'larını taşır (VRD-04): ASRLab aynı dosyalarla kararı yeniden
hesaplayıp karşılaştırır.

### Kural seti (`rule_sets.json`, `rule_set_version` 1.0)

| Parametre | 1.0 |
|---|---|
| `rtf_min_threshold` | 0,7 (koşu boyunca `rtf_min` altındaysa INCONCLUSIVE; Karar 9) |
| `default_joint_tolerance_rad` / `default_rail_tolerance_m` | 0,01 / 0,005 (oracle'da yoksa) |
| `reject_max_path_length_rad` | 0,02 (reddedilen hedefte robot bundan fazla hareket etmemeli) |
| `max_velocity_ratio`, `max_acceleration_ratio` | 1,0 |

Kullanılmış bir sürüm değiştirilmez; eşik değişirse yeni sürüm eklenir (ör. RTF 0,6 → `1.1`).

### Test case kararı (VRD-02 sırası; ilk tutan satır karar verir)

| # | Durum | Karar | `fail_cause` |
|---|---|---|---|
| 1 | Container hiç koşmadı (exit null / 3 / 64) ya da twin **test sırasında** çöktü | INCONCLUSIVE | — |
| 2 | Öteki geçerlilik sorunları: 600 sn zaman aşımı (exit 124), kanıt eksik, gereken bir metrik yok (MoveIt çarpışması her zaman gerekir), `rtf_min` < eşik, birim/saat uyuşmazlığı — reset sorunu yoksa | INCONCLUSIVE | — |
| 3 | Aynı geçerlilik sorunları + reset sorunu (Karar 14: reset sorunu INCONCLUSIVE sayılmaz) | FAIL | kod kalitesi kaldıysa `test_artifact`, değilse reset sebebi |
| 4 | Kalan kontroller şu sırayla: kod kalitesi → genel kurallar (reset dahil) → beklenen sonuç (oracle) → kabul kriterleri → assert | FAIL | **ilk** kalanın sebebi; sonrakiler değiştirmez |
| 5 | Hepsi geçti | PASS | — |

Sebepler: kod kalitesi → `test_artifact`; sahnede nesne kaldı → `test_artifact`; reset `failed` → `sut`, `stack_down` /
`timeout` → `infrastructure` (test normal bittikten sonra); assert kaldı, kanıt geçti → `test_artifact`; öteki kontroller
→ `sut`.

Genel kurallar: `collision_count == 0`, `position_limit_violation_count == 0`, hız ve ivme oranı ≤ 1, `scene_clean`,
`reset_ok`. Beklenen sonuç: `reach` → `final_joint_error_rad` ≤ tolerans (ray hedefi varsa `final_rail_error_m` de);
`reject` → `rejection_reason == expected_reason` ve `path_length` ≤ 0,02 rad; muayenede (`scenario_id` varsa) ve
`accept`'te `inspection_decision`.

`contradiction` (VRD-05) = koşu geçerli ve assert ile robot değerlendirmesi farklı. Test sonrası kontroller (`scene_clean`,
`reset_ok`) çelişki hesabına girmez; assert onları göremez. Kontroller `verdict.json`'da kabul kriterleri, oracle, genel
kurallar sırasıyla listelenir; kalan her kontrol kendi `fail_cause`'unu taşır. `reason` karar veren sebebi başta verir:
`QCR-001: trajectory_duration_s 23.4 > 20 s`.

### Gereksinim kararı (VRD-03)

SUT sürümü, `verification_level` ve **geçerli QCR seti** (`requirements_set_version`) bazında, bağlı her test case'in **son koşusuna** bakılır. Önceki setlerin koşuları sayılmaz, `previous_sets` altında geçmiş olarak listelenir; set değişince tam takım yeniden koşulmalıdır. Bir QCR'nin anlamı değişirse QC ekibi sürümünü artırır ve o QCR'nin eski koşuları STALE olur (son = `finished_at`, eşitse
`run_id`). Her koşuda gereksinimin kendi **sonucu** (`outcome`) kullanılır, test case kararı değil: gereksinim yalnız kendi
kabul kriterlerinden biri ya da test case düzeyindeki ortak bir kontrol (kod kalitesi, genel kurallar, reset, oracle, testin
assert'i) kaldığında FAIL olur. Test case'in kararı değişmez. Örnek: MOTION_004, QCR-001 (süre) ve QCR-002'ye (hedef) bağlı;
yalnız süre kriteri kalırsa test case FAIL, QCR-001 FAIL, QCR-002 PASS. Öncelik:

`NOT_COVERED` (bu sürümde bağlı koşu yok) · `STALE` > `FAIL` (en az bir sonuç `sut` sebebiyle FAIL) > `NOT_VERIFIED`
(INCONCLUSIVE ya da `sut` dışı sebeple FAIL) > `PASS`.

STALE tetikleyicileri (o koşudan sonra değişen): gereksinim sürümü, sözleşme (`contract_sha256`), `twin_config_sha256`,
harness image digest'i, `test_case_version`, `rule_set_version`. Gerileme (FIX-04): önceki SUT sürümünde PASS, bu sürümde
FAIL; önceki sürüm kendi kimliğiyle (kendi twin_config'i) değerlendirilir, yoksa her yeni twin_config eski koşuları STALE yapıp gerilemeyi gizler. Oranlar: kapsama = NOT_COVERED olmayan / toplam; doğrulama = PASS / toplam; kabul kriteri kapsaması = geçerli bir
koşuda en az bir kez değerlendirilmiş `acceptance` öğesi / toplam. Payda IFARLAB'ın tam QCR listesidir.

### Öncelik ve sürüm adayı çıkışı (tasarım Bölüm 3, REL-01; engine 2.4.0)

- **Öncelik gereksinim kararını değiştirmez.** Raporda her QCR satırı `priority` ve `type` taşır.
- **`set_problems`.** Önceliği olmayan ya da geçersiz önceliği olan QCR'ler burada listelenir. Böyle bir set geçersizdir; IFARLAB kabul kontrolü bağlı QCR'si önceliksiz olan gönderimi REJECTED yapar.
- **`mandatory_without_test_case` (GEN-01).** Bu sürümde test case'i olmayan `mandatory` QCR'ler.
- **`release_candidate_exit` (REL-01).** Şu üç koşulun hepsi sağlanınca `met: true` olur:
  - gereksinim kapsaması %100;
  - kabul kriteri kapsaması %100 (kabul kriteri olmayan sette sağlanmış sayılır);
  - bütün `mandatory` QCR'ler PASS.

  `desired` QCR'lerin PASS olmayanları `desired_not_pass` altında listelenir ve sürüm adayını **engellemez**. `blocking`, engelleyen sebepleri yazar.

### Oranlar: fonksiyonel ve fonksiyonel olmayan (tasarım Bölüm 6; engine 2.5.0)

- **Ayrı paydalar.** `ratios` toplam değeri taşır. `ratios.by_type.functional` ve `ratios.by_type.non_functional` aynı üç oranı (kapsama, doğrulama, kabul kriteri kapsaması) her tür için kendi paydasıyla verir.
- **Hedefler kural değildir.** Fonksiyonel %100, fonksiyonel olmayan %80 (MATISSE KPI 3.4; danışman teyidinde). Hedefler sorguda (`query.targets`) gelir ve **kural setinde yoktur**; `rule_set_version`'ı değiştirmez, kararları STALE yapmaz.
- **`all_requirements_met`.** Hedef verilince hesaplanır. Her tür kendi hedefini kapsama ve doğrulamada sağlarsa `met: true` olur. Gereksinimi olmayan tür uygulanmaz sayılır (`met: null`) ve engellemez.
- **İki ifade ayrıdır.** "Tüm gereksinimler karşılandı" ancak `all_requirements_met.met` doğruysa söylenir. Sürüm adayı çıkış kriteri ayrıdır (`release_candidate_exit`); biri öbürünün yerine kullanılmaz.

### Mutant koşuları (Karar 25; engine 2.6.0)

- **İşaret.** Mutant SUT sürümündeki bir koşunun `run_meta`'sı ve `verdict.json`'u `mutant_id` taşır. Normal koşularda bu alan `null`'dur.
- **Kendi test case kararını alır.** Kural aynıdır. Ama `verdict.json`'unda gereksinim kararı yoktur (`requirements: []`).
- **Hiçbir hesaba girmez.** `latest_runs()` ve `ratios()` mutant koşularını atlar. Gereksinim kararlarına, gerilemeye, oranlara ve sürüm adayına girmez; sorgudaki SUT sürümü ne olursa olsun (gereksinim vektörleri 24–25).
- **`mutant_outcome(verdicts)`.**
  - `killed`: en az bir test case `fail_cause = sut` ile FAIL.
  - `survived`: hepsi PASS.
  - `inconclusive`: öteki durumlar.

  Mutasyon skorunu ASRLab hesaplar.

## Test vektörleri (`vectors/`)

`test_case/<ad>/`: `requirements.json`, `manifest.json` (eski tip koşuda yok), `metrics.json`, `run_meta.json` →
`expected_verdict.json`. `requirement/<ad>/`: `requirements.json`, `results/*.json` (verdict.json belgeleri), `query.json`
→ `expected_report.json`. Girdileri `build_vectors.py` yazar; beklenen çıktılar bir kez üretilip gözden geçirildi ve sabit
tutulur. Anlamları ayrıca `tests/test_verdict_engine.py`'de denetlenir.

| Test case vektörü | Karar · `fail_cause` · çelişki |
|---|---|
| 01 ilk kabul testi (23,4 sn) | FAIL · sut · evet |
| 02 başarılı trajectory | PASS |
| 03 süre aşımı, assert de kaldı | FAIL · sut · hayır |
| 04 tolerans aşımı | FAIL · sut · evet |
| 05 çarpışma | FAIL · sut |
| 06 hız limiti aşımı / 07 konum limiti aşımı | FAIL · sut · evet |
| 08 doğru red | PASS |
| 09 yanlış red sebebi | FAIL · sut · evet |
| 10 assert FAIL, kanıt PASS | FAIL · test_artifact · evet |
| 11 MoveIt çarpışma ölçümü yok / 12 kanıt eksik | INCONCLUSIVE |
| 13 reset `failed` / 14 `stack_down` (test normal bitti) / 15 `timeout` | FAIL · sut / infrastructure / infrastructure |
| 16 sahnede nesne kaldı | FAIL · test_artifact |
| 17 altyapı (exit 3) / 18 600 sn zaman aşımı / 19 RTF 0,62 / 20 twin test sırasında çöktü | INCONCLUSIVE |
| 21 kod kalitesi fail (robot PASS) | FAIL · test_artifact |
| 22 birim uyuşmazlığı | INCONCLUSIVE |
| 23 wall saatiyle tanımlı kriter | FAIL · sut (wall süresi değerlendirilir) |
| 24 manifest'siz (eski) | karar yok |
| 25 kod kalitesi fail + reset `failed` | FAIL · test_artifact (kod kalitesi önce) |
| 26 çarpışma + reset `stack_down` | FAIL · sut (genel kurallarda çarpışma resetten önce) |
| 27 sahnede nesne + süre aşımı | FAIL · test_artifact (genel kurallar kabul kriterlerinden önce) |
| 28 mutant koşusu (`mutant_id`, süre 27,3 sn) | FAIL · sut · evet; gereksinim kararı yok (`requirements: []`) |

| Gereksinim vektörü | Sonuç |
|---|---|
| 01 AT-01 mutlu yol + testsiz QCR | PASS; QCR-012 NOT_COVERED; kapsama %75 |
| 02 yalnız QCR-001'in kriteri kaldı | QCR-001 FAIL, QCR-002 PASS (test case FAIL) |
| 03 AT-03 test hatası | NOT_VERIFIED |
| 04 PASS + INCONCLUSIVE | NOT_VERIFIED |
| 05 altyapı kaynaklı FAIL (reset `stack_down`) | NOT_VERIFIED |
| 06 son koşu `finished_at`'e göre | daha sonra biten PASS geçerli |
| 07–12 STALE: gereksinim sürümü, sözleşme, twin_config, harness image, test_case_version, rule_set_version | STALE (sebebiyle) |
| 13 AT-02 enjekte hata (1.0.0 PASS → 1.1.0 FAIL) | QCR-001 FAIL + gerileme listesi |
| 14 AT-02 düzeltilmiş sürüm (1.2.0) | PASS, gerileme yok |
| 15 ortak kontrol (oracle) kaldı | bağlı iki gereksinim de FAIL |
| 16 kod kalitesi fail | bağlı gereksinimler NOT_VERIFIED |
| 17 AT-02, her SUT sürümünün kendi twin_config'i var | QCR-001 FAIL + gerileme (önceki sürüm kendi kimliğiyle değerlendirilir) |
| 18 yeni QCR seti | yalnız geçerli set altındaki koşular sayılır; önceki setin koşuları `previous_sets` geçmişi |
| 19 önceliği olmayan QCR | `set_problems` dolu; sürüm adayı çıkışı sağlanmaz (kararlar değişmez) |
| 20 `desired` QCR FAIL, `mandatory` hepsi PASS | `release_candidate_exit.met` true; `desired_not_pass` QCR-003 |
| 21 `mandatory` QCR FAIL | `release_candidate_exit.met` false; `blocking`: mandatory QCR-001 FAIL |
| 22 tür bazında oranlar, hedef sağlanmıyor | fonksiyonel 2/3, fonksiyonel olmayan 1/1; `all_requirements_met` false |
| 23 hedefler sağlanıyor, sürüm adayı çıkışı sağlanmıyor | NFR 4/5 = %80 ≥ hedef; kapsama 6/7 < %100 |
| 24–25 mutant koşuları | hiçbir gereksinim kararına, orana, sürüm adayı çıkışına girmez (25: sorguda SUT sürümü yok) |

Kabul senaryolarının vektör karşılıkları: AT-01 → test case 02 + gereksinim 01; AT-02 → gereksinim 13–14 (hareket
parametresiyle); AT-03 → test case 10 + gereksinim 03; AT-04 → test case 12, 19; AT-05 (REJECTED) kabul kontrolünün
işidir (`tests/test_admission.py`, İP1).

Muayene vektörleri (doğru red, yanlış kabul, yanlış ret) muayene düğümüyle birlikte eklenecek.
