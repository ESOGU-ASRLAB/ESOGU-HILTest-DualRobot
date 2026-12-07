# Sözleşme paketi değişiklik kaydı (IFARLAB)

Her satır bir paket sürümüne girer. Karar motoru sürümü `verdict_engine.ENGINE_VERSION`, kural seti `rule_sets.json` içindedir. Kural seti 1.0 hiç değişmedi.

## 1.2.3 — 25 Kasım 2026

- **Mutant şemaları ortak test için kanonik, v1.0.** `mutant_request` ve `mutant_result`'ta "TASLAK" kalktı; her alana anlamı (`description`) ve bir örneği (`examples`) eklendi. Alanlar, zorunluluklar ve kurallar 1.2.2 ile aynı.
- **Yeni belge `MUTANT_SEMA.md`.** Her alanın anlamı ve örneği, tam örnek dosyalar. ASRLab kendi şemasını bununla karşılaştırır, farkları öneri olarak gönderir.
- **README: "IFARLAB kararları (25 Kasım)".** Onaylı LLM, test case önekleri REF ve MOTION, altın koşu PTP toleransı ±%1, RTF 0,7, altın koşu her gün 08:30 ve 16 twin.
- **Neden yeni sürüm.** README paketin içinde olduğu için kararların eklenmesi paketin baytlarını değiştirdi.
- **Değişmeyenler.** Karar motoru 2.6.0, kural seti 1.0, vektörler (53) ve `robot_capabilities.json` (`9c0267b7…`) değişmedi.

## 1.2.2 — 25 Kasım 2026

- **`sut_release.schema.json`: isteğe bağlı `notes` alanı eklendi** (yayınlayan ekibin açıklaması). Örnek: SUT 1.1.0'ın enjekte hatalı bir sürüm olduğu. Karar motoru bu alanı okumaz.
- **Değişmeyenler.** Karar motoru (2.6.0), kural seti (1.0), vektörler ve `robot_capabilities.json` (`9c0267b7…`) değişmedi.

## 1.2.1 — 25 Kasım 2026

- **`robot_capabilities.json` onaylandı ve pakete girdi.**
  - Onay: `approved: true`, `approved_by: "[Cem Süha Yılmaz]"`, `approved_at: 2026-11-25`. Q1–Q5 açık kalıyor.
  - Yeni sha256: `9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0`; önceki `580d1637…`. Manifest'lerdeki `contract_sha256` artık bu olmalı; eski değerle gelen gönderim REJECTED olur.
  - `package.json` → `robot_contract` alanı sözleşmenin sha256'sını ve onay durumunu verir.
- **Sözleşmedeki 25 Kasım düzeltmeleri.**
  - `target_system.ros_domain`: twin N, `ROS_DOMAIN_ID = 10+N` ve `GZ_PARTITION = twinN` ile çalışır (N 1–16, domain 11–26). Domain 0 gerçek robot içindir. Üretilen kod bu iki değeri değiştirmez.
  - `timeouts.run_timeout_scope`: 600 s sınırı test case başınadır (Karar 10).
  - `exit_codes`: 3 ve 64 (altyapı, test koşmadı), 65 (REJECTED), 130 (operatör) eklendi.
  - `workspace.reference_motions`: REF_001, REF_002, REF_004 (planlayıcılar, ara nokta, ölçülen süreler, İP2). `pose2_joints_left` uyarısı da burada.
  - `meta.pinned_sources` canlı sistemden yeniden hesaplandı (image kimliği, image içindeki 4 dosya, workspace'teki 6 dosya). Hiçbiri değişmedi.
- **Değişmeyenler.** Şemalar, karar motoru (2.6.0), kural seti (1.0) ve vektörler değişmedi. Vektörler sabit bir örnek sözleşme sha256'sı (`580d1637…`) kullanır; sonuçları değişmez.

## 1.2.0 — 24 Kasım 2026 (onaylı tasarım `Izlenebilirlik_Tasarim_20112026_final_ASRLAB_review.docx`)

- **QCR önceliği (tasarım Bölüm 3, K1).** `requirements.schema.json`: `priority` zorunlu, değerler `mandatory` | `desired`, varsayılan yok. Eski `Z` / `İ` değerleri artık geçersiz. 23 Kasım seti (`requirements.QCR-2026-11-23.json`) silinmedi; bugünkü şemaya göre geçersizdir.
- **Karar motoru 2.4.0.** Gereksinim kararları değişmedi. Gereksinim raporuna şunlar eklendi:
  - her QCR satırında `priority` ve `type`;
  - `set_problems`: önceliği olmayan QCR'ler;
  - `mandatory_without_test_case` (GEN-01);
  - `release_candidate_exit` (REL-01): kapsama %100, kabul kriteri kapsaması %100 ve bütün `mandatory` QCR'ler PASS. `desired` QCR'ler listelenir ama engellemez.
- **Vektörler 19–21:** önceliği olmayan QCR; `desired` FAIL iken `mandatory` hepsi PASS (sürüm adayı engellenmez); `mandatory` FAIL (sürüm adayı engellenir). Bütün vektörlerde `priority: "Z"` → `"mandatory"` oldu; bu yüzden `requirements_sha256` değerleri ve beklenen çıktılar yeniden yazıldı. Karar değerleri değişmedi.
- **Karar motoru 2.5.0: oranlar tür bazında (tasarım Bölüm 6, K2).** `ratios.by_type` alanı eklendi: `functional` ve `non_functional` için kapsama, doğrulama ve kabul kriteri kapsaması ayrı paydalarla hesaplanıyor; toplam değer de duruyor.
  - Sorguda `targets` verilirse raporda `all_requirements_met` alanı da çıkar ("tüm gereksinimler karşılandı").
  - Hedefler rapor yapılandırmasıdır (IFARLAB'da `report_targets`: fonksiyonel 1.0, fonksiyonel olmayan 0.8). Kural setinde değildir, `rule_set_version`'ı değiştirmez.
  - Vektör 22: hedef sağlanmıyor. Vektör 23: hedefler sağlanıyor ama sürüm adayı çıkışı sağlanmıyor.
- **Mutant SUT sürümleri (Karar 25, K4).**
  - Yeni şemalar (TASLAK, ASRLab'la kesinleşecek): `mutant_request.schema.json` (ASRLab → IFARLAB) ve `mutant_result.schema.json` (IFARLAB → ASRLab).
  - `sut_release`: `kind` (`release` | `mutant`) eklendi. **Alanı taşımayan eski kayıtlar `release` sayılır.** Mutant kaydı ayrıca `base_version`, `mutant_id`, `mutation_type` ve `mutation` (diff ve istek sha256'ları) taşır; sürüm adı `<base>-mut.NNNN`, `previous_version` null, `fixes` boştur.
  - `twin_config` sürüm adı `TWIN-x.y.z-mut.NNNN` olabilir; mutantın kendi twin_config kaydı budur.
  - Karar motoru 2.6.0: `run_meta` ve `verdict.json`'a `mutant_id` eklendi. Mutant koşusu kendi test case kararını alır ama gereksinim kararına, regresyona, orana ve sürüm adayına girmez. `mutant_outcome()`: `killed` | `survived` | `inconclusive`.
  - Vektörler: test case 28; gereksinim 24–25.
  - Sonuç paketi adı `<mutant_id>__MUTANT.result.tar` (IFARLAB varsayımı; Bölüm 2.1'de tanımlı değil).
- **Örnek set** `requirements.QCR-2026-11-24.json`: QCR-001 ve QCR-002, ikisi de `mandatory`. Metinler ve eşikler 23 Kasım setiyle aynı.

## 1.1.0 — 23 Kasım 2026

- Karar motoru 2.3.0: geçerli QCR seti kuralı (`requirements_set_version`), önceki sürümün kendi kimliğiyle değerlendirilmesi (`previous_current`), gereksinim bazında sonuç (`requirement_outcome`).
- 18 şema; 45 vektör (28 test case + 17 gereksinim).

## 1.0.0 — 20 Kasım 2026

- İlk sözleşme: karar motoru 2.0, kural seti 1.0, şemalar ve vektörler.
