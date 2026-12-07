# IFARLAB — İP3 raporu, IFARLAB tarafı (23 Kasım 2026)

Kapsam:
- yeni SUT sürümünün `fixes` alanıyla kaydı (FIX-03);
- regresyonun tam takımla koşması (FIX-04);
- gerileme listesinin indekste üretilmesi;
- AT-02: hareket parametresiyle enjekte hata.

Gerçek twin denemeleri `~/stlc_runs/ip3_acceptance` kökünde yapıldı. SUT deposu ve twin_config kayıtları `ip1_acceptance` ile paylaşılıyor. Workspace'teki SUT dosyalarına dokunulmadı.

## 1. Commit'ler (`docker_harness`)

| Commit | İçerik | Doğrulama |
|---|---|---|
| `a3cd477` | `trace regress VERSION`: tam takım, en son koşunun kodu ve manifest'iyle yeni SUT sürümüne karşı kuyruğa giriyor (`regression_of`). `trace regressions VERSION`. `sut-release --src-root` | mock: `test_regression.py` (4) |
| `3ec93d2` | Düzeltme (motor 2.2.0): gerileme hesabında önceki sürüm **kendi** kimliğiyle (kendi twin_config'iyle) değerlendiriliyor. Gereksinim vektörü 17 | mock: vektörler (44) |

Bu turda yeni twin özelliği yok. Otomatik testler: 150 test, hepsi geçiyor (mock).

## 2. Akış (IFARLAB tarafı)

1. QC ekibi yeni sürümü yayınlıyor: `trace sut-release VERSION --previous ÖNCEKİ --fix D-YYYY-NNNN [--src-root AĞAÇ]`. `sut_release.json`'da `fixes` ve `previous_version` var.
2. IFARLAB kaydediyor: `trace sut-register`. Aynı sürüm farklı sha256 ile reddediliyor; önceki sürüm kayıtlı olmalı.
3. Derleme ve twin yapılandırması: `trace sut-install VERSION` ve `trace twin-config new TWIN-x.y.z --sut VERSION`.
4. Regresyon: `trace regress VERSION --wait`. Koşu öncesi kontrol twin'leri yeni sürüme geçiriyor.
5. Gerilemeler: `trace regressions VERSION`. Önceki sürümde PASS olup bu sürümde FAIL'e dönen QCR'ler panelde ve `trace status`'ta da görünüyor.
6. D → P → sürüm → karar zinciri: `trace query defect-closure D-…`. D ve P kayıtları ASRLab'ın; IFARLAB yalnız saklıyor ve bağlıyor (`trace record-add`).

## 3. AT-02 — gerçek twin

**Enjekte hata:**
- SUT'un bir kopyasında (`ip3_acceptance/sut_src/1.1.0`, hardlink kopya) `sim_ifarlab_moveit_config/config/joint_limits.yaml`'a UR eklemleri için `max_velocity` = URDF hızının yarısı eklendi. Bu bir hareket parametresi.
- Dosya yeni bir inode olarak yazıldı; workspace'teki dosya değişmedi (diff'te enjekte satır yok).

| SUT | Kayıt | Regresyon koşuları | QCR-001 | QCR-002 | Gerileme |
|---|---|---|---|---|---|
| 1.0.0 | `61f3a5ad…`, previous yok | (AT-01) R-…-0001/2/3 hepsi PASS | PASS (17,24 s) | PASS | — |
| 1.1.0 (enjekte) | `50df3181…`, previous 1.0.0 | R-…-0004 REF_001 **FAIL `sut`**: 20,51 s > 20 s; REF_002 ve REF_004 PASS | **FAIL** | PASS | **QCR-001: PASS in 1.0.0, FAIL in 1.1.0** |
| 1.2.0 (düzeltme) | `61f3a5ad…`, previous 1.1.0, **`fixes: [D-2026-0001]`** | R-…-0007/8/9 hepsi PASS | PASS | PASS | yok |

- Hız limitleri yarıya indiği hâlde süre 17,24'ten yalnız 20,51 s'ye çıktı. 0,1 ölçekte hareketin büyük kısmı ivme sınırlı.
- D-2026-0001 ve P-2026-0001 **MOCK** kayıtlar. ASRLab'ın rolünü IFARLAB yazdı; bu, kayıtların içinde de belirtiliyor.
- D → P → sürüm → karar zinciri (tek sorgu):
  ```
  D-2026-0001  QCR-001  REF_001  found_in_run R-20261123-0004 (1.1.0)  P-2026-0001 applied  fixed_in 1.2.0  run R-20261123-0007  PASS / PASS
  ```
- 9 koşunun hepsinde `SHA256SUMS` doğrulanıyor. Twin'ler kapatıldı.

## 4. Bulunan ve düzeltilen hata

İlk gerileme sorgusu boş çıktı. Sebebi: her SUT sürümünün kendi twin_config'i var (TWIN-1.1.0 ≠ TWIN-1.0.0). Önceki sürüm yeni sürümün kimliğiyle değerlendirildiği için bütün koşuları STALE sayılıyordu. Düzeltildi (`3ec93d2`); bu durum için vektör 17 eklendi.

## 5. Gözlem ve öneri

- **twin_config hash'i:** 1.2.0'ın kaynağı 1.0.0 ile aynı (`61f3a5ad…`), ama TWIN-1.2.0 ≠ TWIN-1.0.0. Anahtar dosyaların hepsi aynı. Fark yalnız colcon'un her pakete yazdığı ortam betiklerinden (`local_setup.sh`, `package.sh` …) geliyor; bunlar install yolunu içeriyor.
  - Öneri: bu üretilmiş betikler paket ağacı hash'inden çıkarılsın. Böylece aynı yapılandırma aynı twin_config sha256'sını verir.
  - Mevcut kayıtların doğrulanmasını değiştirdiği için yapılmadı; kararınızı bekliyor.
- **Regresyon kabul kontrolünden yeniden geçmiyor.** Kod ve manifest o test case'in son koşusundan alınıyor; o koşu kabul edildiğinde denetlenmişti. Sözleşme ya da QCR seti o tarihten sonra değiştiyse koşu STALE değerlendiriliyor.
- **AT-02'nin ASRLab tarafı** (hata kaydının açılması, yama önerisi, onay) bu raporun kapsamı dışında.
