# `robot_capabilities.json` onayı ve sözleşme paketi 1.2.1 (25 Kasım 2026)

## Sözleşmedeki değişiklikler

Hepsi kullanıcının 25 Kasım talimatıyla yapıldı.

| Alan | Değişiklik |
|---|---|
| `target_system.ros_domain` | Twin N (N = 1–16): `ROS_DOMAIN_ID = 10+N` (domain 11–26), `GZ_PARTITION = twinN`. Domain 0 gerçek robot içindir. Üretilen kod bu iki değeri değiştirmez |
| `execution_environment.timeouts.run_timeout_scope` | Her test case ayrı koşulur (Karar 10); 600 s sınırı test case başınadır |
| `execution_environment.exit_codes` | Eklendi: 3 ve 64 (altyapı; test koşmadı), 65 (REJECTED), 130 (operatör) |
| `workspace.reference_motions` | REF_001, REF_002, REF_004: planlayıcılar, `intermediate_point` ara noktası, ölçülen süreler (İP2). Uyarılar: `pose2_joints_left` ve home'dan doğrudan planlama |
| `meta.pinned_sources` | Canlı sistemden yeniden hesaplandı (aşağıda); `rehashed_at`, `rehash_note` eklendi |
| `meta.approval` | `approved: true`, `approved_by: "[Cem Süha Yılmaz]"`, `approved_at: "2026-11-25"`; `notes`: Q1–Q5 açık, onay 25 Kasım düzeltmeleriyle |
| `meta.status`, `meta.updated_at` | "DRAFT" ifadesi kaldırıldı (`APPROVED (2026-11-25) …`); `updated_at: 2026-11-25` |

Sözleşmenin sha256'sı `580d1637d385c8602fd3ff1f4f12e913030b156eb0f0c146cdaf311db98001d9` iken `9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0` oldu.

**`pose2_joints_left` notu.** Uyarı istenildiği gibi yazıldı: home'dan doğrudan güvenilir planlanmıyor, ara noktadan geçilmeli. Ölçümün bir ayrıntısı da uyarıya eklendi: İP2'de tam boru hattında ara noktadan geçen hareket de 3 denemenin 3'ünde başarısız oldu (bir çarpışma, bir plan reddi, bir reset hatası). Bu yüzden `pose2_joints_left` referans hareket değil.

## `pinned_sources`'ın yeniden hesaplanması: hiçbiri değişmedi

| Kaynak | Nasıl hesaplandı | Sonuç |
|---|---|---|
| Image `ros2-exec-harness:0.3.2` | `docker image inspect` → `sha256:abe5b706…1c6b` | aynı |
| `sim_robot_goal.py`, `sim_robot_joint_goal.py` (image) | Image içinde `sha256sum` (ağ kapalı, yalnız okuma) | aynı |
| `pymoveit2_sim/moveit2.py`, `robots/ur.py` (image; `/harness_ws/src/pymoveit2_sim/…`) | Aynı yol | aynı |
| 6 workspace dosyası: joint_limits, SRDF, moveit_controllers, ompl_planning, whole_cell_sim_controllers, ifarlab_digital_twin.launch.py | `~/colcon_ws/src`, `~/colcon_ws/install` ve SUT 1.2.0 install'u | üçü de aynı, sabitle aynı |

## Sözleşme paketi 1.2.1

- **Dosya.** `~/stlc_runs/contracts_dist/ifarlab-stlc-contracts-1.2.1.tar`
- **Arşiv sha256.** `59e75c710ecca047d4078a6c47d1fc41621b5f54dd3a5b24214efcfc5549c091` (334 dosya, 1 443 840 bayt).
- **Yeni içerik.** Onaylı `robot_capabilities.json` artık paketin içinde. `package.json` → `robot_contract` (sha256 ve `approved: true`).
- **Değişmeyenler.** Şemalar, motor 2.6.0, kural seti 1.0 ve vektörler aynı.
- **Paketten açılan kopyada doğrulama.** `sha256sum -c SHA256SUMS` OK; `python3 verdict_engine.py vectors vectors` → **vectors: 53 passed, 0 failed**.
- **Deterministik.** İki kez üretildi, `--check` aynı bayt.
- **Paket 1.2.0.** `contracts_dist`'te olduğu gibi duruyor; silinmedi.

## STALE olan kararlar (yeniden koşulmadı)

Her kararın sebebi `contract changed`. Sözleşme tetikleyicisi (VRD-03) bütün kararları STALE yapar. Bir arşivdeki her SUT sürümünde iki QCR (QCR-001, QCR-002) STALE oldu.

| Arşiv | QCR seti | SUT sürümleri | STALE |
|---|---|---|---|
| `~/stlc_runs/k_20261124` (bugünkü doğrulama arşivi) | QCR-2026-11-24 | 1.0.0, 1.1.0, 1.2.0 | 6 karar: 3 sürüm × QCR-001, QCR-002 |
| `~/stlc_runs/ip3_acceptance` | QCR-2026-11-23 | 1.0.0, 1.1.0, 1.2.0 | 6 (1.2.0'da ayrıca `twin_config changed`) |
| `~/stlc_runs/ip1_acceptance` | QCR-2026-11-23 | 1.0.0 | 2 |
| `~/stlc_runs/demo_20261123` | QCR-2026-11-23 | 1.0.0, 1.1.0, 1.2.0 | 6 |
| `~/stlc_runs/demo_20261123_b` | QCR-2026-11-23 | 1.0.0, 1.1.0, 1.2.0 | 6 (1.2.0'da ayrıca `twin_config changed`, `harness image changed`) |

- **Eski arşivlerin seti.** 23 Kasım arşivlerinin seti (`Z` önceliği) K1'den beri zaten geçersiz. Bu arşivler geçmiş kaydıdır.
- **Mutant ve altın koşular.** Gereksinim kararına girmedikleri için bu listede yoklar.
- **Sonraki koşular için gerekli adım (yapılmadı).** Sözleşme twin_config'in parçası olduğundan `TWIN-1.0.0/1.1.0/1.2.0` artık tutmuyor (`twin-config verify`: `robot_capabilities.json changed`). Yeni koşulardan önce yeni twin_config sürümleri çıkarılmalı. Yoksa koşular ön kontrolde INCONCLUSIVE (`infrastructure`) olur. Ayrıca:
  - ASRLab'ın yeni manifest'leri yeni `contract_sha256`'yı taşımalı;
  - altın koşu referansı GOLD-1 yeni twin_config ile yeniden doğrulanmalı.

## Bu işte bulunan ve düzeltilen iki hata

- **`index._add_run`.** 23 Kasım regresyon koşularında `admission.json` → `regression_of` düz bir `run_id` (string). K3'teki kod sözlük bekliyordu; indeks yeniden kurulurken eski arşivler (ip3, demo) boş kaldı. Düzeltildi ve teste bağlandı. Bütün arşivler yeniden indekslendi: ip1 115, ip3 9, demo 9 + 9, k 17 koşu.
- **`index.rebuild`.** Yarıda kalınca şema sürümü yazılmış boş bir indeks bırakıyordu. Artık hata olursa yarım indeksi siliyor ve hatayı yükseltiyor.

## IFARLAB kararları (25 Kasım)

Bu kararları IFARLAB, QC ekibi olarak verdi (25 Kasım 2026). Hiçbiri kural seti değildir: `rule_set_version` 1.0 aynıdır, kararlar STALE olmaz.

| Konu | Karar | Nerede uygulanıyor |
|---|---|---|
| Onaylı LLM (Karar 24, NFR-04) | ASRLab'daki yerel LM Studio modeli. Adı ve sürümü ASRLab tarafından yazılı bildirilecek. SUT kaynak kodu yalnız bu modele gider; bulut sağlayıcılarına SUT kaynağı gitmez | ASRLab tarafı; manifest → `generation.provider/model/model_version` bu modeli göstermelidir. IFARLAB'da SUT kaynağı yalnız SSH ile ASRLab'a gider (HTTP yolu yok) |
| Test case önekleri | `REF`, `MOTION` onaylı | IFARLAB kabul kontrolü: başka önekli test case REJECTED (yapılandırma `allowed_test_case_prefixes`) |
| Altın koşu PTP toleransı | ±%1 onaylı | Referans GOLD-1: REF_001 17,25 s ±%1 (sim) |
| RTF eşiği | 0,7 onaylı | Kural seti 1.0 (`rtf_min_threshold` 0,7); değişmedi |
| Altın koşu zamanı | Her gün 08:30, 16 twin | `stlc-golden.timer` (08:30). Zamanlayıcı havuzu açmaz: 16 twin'in hepsinde koşabilmesi için havuz 08:30'da açık olmalı; kapalıysa atlanır ve kaydedilir |
