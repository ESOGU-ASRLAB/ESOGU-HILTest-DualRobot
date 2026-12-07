# IFARLAB — 24–25 Kasım 2026 raporu (görev belgesi Bölüm 6, K0–K9)

**Esas belgeler.**
- `Izlenebilirlik_Tasarim_20112026_final_ASRLAB_review.docx` (onaylı tasarım);
- `IFARLAB_Izlenebilirlik_Uygulama_Gorevleri.md` (24 Kasım sürümü; Bölüm 1, 1.2, 2, 6).

**Çalışma.** 24 Kasım 17:04'te başladı. Twin'ler gece kapandığı için iş 25 Kasım sabahı twin'ler yeniden açılarak sürdü; 25 Kasım 11:50'de bitti.

**Sınırlar korundu.**
- Gerçek robota, gerçek hücreye, domain 0'a ve `hil_test_whole_unified.launch.py`'ye dokunulmadı.
- SUT paketleri, `~/colcon_ws/install`, harness image'ı (`ros2-exec-harness:0.3.2`) ve `robot_capabilities.json` değişmedi.
- `stlc` hesabı açılmadı; sözleşme onaylanmadı.
- Push yok, uzak depo yok.
- Silinen tek şey, bugün oluşturulan iki mutantın install, build ve src dizinleri.

**Kapanış durumu.** Twin'ler, container'lar ve dağıtıcılar kapalı. İki depoda commit edilmemiş değişiklik yok.

## 1. Kısa özet

| K | İş | Sonuç |
|---|---|---|
| K0 | Yedek | `~/stlc_backups/stlc_20261124_1704.tgz` + sha256; açma denendi. Her K'nin sonunda yenilendi (`tools/stlc_backup.sh`) |
| K1 | QCR önceliği | `priority` zorunlu (`mandatory` \| `desired`, varsayılan yok); kabul kontrolü, `rc-check`, rapor, panel. Set `QCR-2026-11-24`. **Gerçek twin:** AT-01 tam takım → iki QCR de PASS, kapsama %100 |
| K2 | Tür bazında oranlar | Fonksiyonel ve fonksiyonel olmayan için ayrı paydalar, toplam da görünür. Hedefler (%100 / %80) rapor yapılandırmasında, kural setinde değil. "Tüm gereksinimler karşılandı" ile sürüm adayı çıkışı ayrı gösteriliyor |
| K3 | Regresyon kabul kontrolünden geçer | `trace regress` yeni gönderim üretip kabul kontrolünden geçiriyor (`origin: ifarlab_local`, `regression_of`). **Gerçek twin:** AT-02 1.0.0 → 1.1.0 (gerileme) → 1.2.0 (PASS) |
| K4 | Mutant SUT sürümleri | Şemalar, kayıt (`kind: mutant`), ayrı install, yalnız istenen test case'ler, `mutant_result.json`. **Gerçek twin + MOCK istek:** M-2026-0001 killed, M-2026-0002 survived; kararlar ve gerileme listesi değişmedi |
| K5 | Yalnız SSH | HTTP aktarım yolu yok (doğrulandı, testle sabitlendi); `stlc` hesabı açılmadı; gerekli girdiler listelendi |
| K6 | Sözleşme paketi | `ifarlab-stlc-contracts-1.2.0.tar` deterministik; paketteki motor 53/53 vektörü üretiyor; README'de ASRLab'ın reset farkı |
| K7 | Açık kalanlar | Altın koşu ve karantina (16 twin; bir gerçek, bir yapay karantina); AT-03 gerçek twin'de; panel ekran görüntüsü; sözleşme onay listesi |
| K8 | Ek B tablosu | Kişi B ve ortak isterler, kanıtla (Bölüm 7) |
| K9 | Rapor | Bu belge ve `.docx` |

## 2. Her K için yapılanlar, testler ve commit'ler

Commit'ler yerel depolarda: `docker_harness` (D) ve `user_interface` (U).

### K0 — Yedek

- **İlk yedek.** `stlc_20261124_1704.tgz`; sha256 `9836533380426388f369b8aa66a718695f04659f8975b793fd1e127e0b3159c1`. Bir kez açıldı; iki deponun git geçmişi açılan kopyada sağlamdı.
- **Yedek betiği.** `tools/stlc_backup.sh [ETİKET]` yedeği alıyor, sha256'sını yazıyor ve açmayı deniyor. Eski yedekleri silmiyor.
- **K'lerin sonundaki yedekler.** `stlc_20261124_1713_K1`, `…1715_K2`, `…1723_K3`, `…1737_K4`, `…1738_K5`, `…1741_K6`, `stlc_20261125_1145_K7`. Son yedek bu raporla birlikte alındı (Bölüm 10).

### K1 — QCR önceliği (D `173c12f`, U `b00eaf4`)

- **Şema.** `requirements.schema.json`'da `priority` zorunlu, değerleri `mandatory` | `desired`. Eski `Z` / `İ` değerleri artık geçersiz.
- **Kabul kontrolü.** Test case'in bağlı olduğu her QCR'de `priority` aranıyor. Yoksa ya da değer geçersizse gönderim REJECTED olur ve sebep test case ile QCR adıyla yazılır. Örnek: `MOTION_010: linked QCR-003 has no priority`.
- **Karar motoru 2.4.0.** Gereksinim kararları değişmedi. Raporda yeni alanlar:
  - her QCR satırında `priority` ve `type`;
  - `set_problems`;
  - `mandatory_without_test_case` (GEN-01);
  - `release_candidate_exit` (REL-01): kapsama %100, kabul kriteri kapsaması %100 ve bütün `mandatory` QCR'ler PASS. `desired` QCR'ler listelenir, engellemez.
- **`rc-check`.** C1 artık "bütün `mandatory` QCR'ler PASS". Önceliksiz set C1'i kaldırır. `desired` QCR'lerin PASS olmayanları ayrıca listelenir.
- **Panel.** `mandatory` / `desired` / `no priority` rozeti, "test case'i olmayan mandatory QCR" listesi, terfi kartında `desired` PASS olmayanlar.
- **Yeni set ve vektörler.** Yeni set `contracts/examples/requirements.QCR-2026-11-24.json`. Eski `QCR-2026-11-23` dosyası silinmedi; bugünkü şemaya göre geçersiz olduğu testte açıkça denetleniyor. Vektörler 19 (önceliksiz QCR), 20 (`desired` FAIL, `mandatory` PASS → engellemez) ve 21 (`mandatory` FAIL → engeller).
- **Testler.** Kabul kontrolü 3, `rc-check` 2, motor 1 yeni test.
- **Gerçek twin.** Bölüm 5.1.

### K2 — Oranlar (D `59ba5bc`, U `d969d4d`)

- **Karar motoru 2.5.0.**
  - `ratios.by_type` alanı geldi: `functional` ve `non_functional` için kapsama, doğrulama ve kabul kriteri kapsaması ayrı paydalarla hesaplanıyor; toplam da duruyor.
  - Sorguda `targets` varsa rapor `all_requirements_met` alanını da veriyor.
- **Hedefler.** IFARLAB yapılandırmasında `report_targets: {functional: 1.0, non_functional: 0.8}` olarak duruyor. `rule_sets.json`'da değiller; `rule_set_version` 1.0 değişmedi.
- **`trace status`, rapor ve panel.** Üç satırlık oran tablosu (toplam, fonksiyonel, fonksiyonel olmayan) gösteriliyor. "Tüm gereksinimler karşılandı (hedefler)" ve "sürüm adayı çıkışı (REL-01)" ayrı satırlarda.
- **Vektörler.**
  - 22: hedef sağlanmıyor.
  - 23: hedefler sağlanıyor ama sürüm adayı çıkışı sağlanmıyor. Fonksiyonel olmayan 4/5 = %80, toplam kapsama 6/7.
- **Testler.** `test_index.RatiosByType`:
  - hedef değişince kararlar değişmiyor, STALE olmuyor;
  - `rule_sets.json`'da hedef yok;
  - iki satır ayrı yazılıyor.

### K3 — Regresyon yalnız kabul kontrolünden geçen gönderimlerle (D `e1b4ea9`)

- **Yeni yol.** `trace regress` artık koşu klasörü yazmıyor. Akış şöyle:
  1. Her test case'in son koşusunu tutan gönderimleri seçer. Her test case bir kez girer; dosyadaki bütün test fonksiyonları manifest'te kalır.
  2. Aynı kodla (aynı `code_sha256`) yeni bir gönderim kurar. Manifest'te yalnız `sut` değişir; `submission_id` de yenidir.
  3. Gönderimi `submission.submit()` → `admission.admit()` yolundan geçirir: bütün kabul kontrolleri koşar.
- **Kimlikler.** Yeni `submission_id`'ler `S-<gün>-9NNN` biçiminde (varsayım A6).
- **Köken kaydı.** IFARLAB'ın kaydındadır, manifest'te değil:
  - `admission.json`: `origin: ifarlab_local`, `regression_of: {submission_id, runs}`;
  - `job.json`: `regression_of`.
  - Bu paketler ASRLab'a gönderilmez (ASRLab o `submission_id`'yi hiç görmedi).
- **İndeks.** Şema 4: `submissions.origin`, `regression_of`; `local-regressions` sorgusu.
- **Gerileme listesi iki yolda aynı.** Liste karar motorunda koşuların SUT sürümlerinden hesaplanıyor. Motor `origin`'i girdi olarak almadığı için gönderimin nereden geldiği sonucu değiştiremez.
- **Testler.** `test_regression`'da 8 test:
  - aynı kod, yeni `submission_id` ve yeni SUT geçerli bir gönderimdir (K3.1);
  - kabul kontrolü atlanmıyor: eski set adıyla gelen manifest REJECTED oluyor;
  - 9xxx aralığı kullanılıyor;
  - yerel paket teslim edilmiyor.
- **Kullanım sınırı.** Komut yalnız yerel deneme ve gösterim içindir. Gerçek akışta regresyonu ASRLab başlatır.

### K4 — Mutant SUT sürümleri (D `aced87d`, `3907b10`; U `bacb3cf`)

- **Şemalar (TASLAK, ASRLab'la kesinleşecek).**
  - `mutant_request`: `mutant_id`, `base_version`, `mutation_type`, `diff.text` ve sha256'sı, `test_case_ids`, `selection` (yöntem, seed).
  - `mutant_result`: `outcome` `killed` | `survived` | `inconclusive`, `killed_by`, `run_ids`, `runs`.
- **`sut_release`.**
  - `kind` eklendi (`release` | `mutant`). **Bu alanı taşımayan eski kayıtlar `release` sayılır.**
  - Mutant kaydı ayrıca `base_version`, `mutant_id`, `mutation_type` ve `mutation` taşır.
  - Mutant sürüm adı `<base>-mut.NNNN`.
- **Karar motoru 2.6.0.** `run_meta` ve `verdict.json`'da `mutant_id` var. Mutant koşusu kendi test case kararını alır, ama hiçbir gereksinim kararına, regresyona, orana ve sürüm adayına girmez.
- **`stlc_trace/mutant.py`.**
  - Diff, baz sürümün kaynak arşivine `patch -p1` ile uygulanır; önce kuru deneme yapılır.
  - Arşiv deterministik olarak yeniden paketlenir ve `kind: mutant` olarak kaydedilir.
  - Mutant kendi install dizinine derlenir ve kendi twin_config'ini alır (`TWIN-1.2.0-mut.NNNN`).
  - Yalnız istekte listelenen test case'ler koşulur.
  - Sonuç `mutant_result.json` + `<mutant_id>__MUTANT.result.tar` olarak, sonuç paketiyle aynı SSH yolundan döner.
  - `mutant-clean` yalnız bu modülün kaydettiği mutantın dizinlerini siler, o mutantı bir twin yüklüyken silmeyi reddeder; kaynak arşivi, diff ve hash'ler kalır.
- **İndeks.** Şema 5: `runs.mutant_id`, `sut_releases.kind/base_version/mutant_id`, `mutants` tablosu. `latest_runs`, matris ve SUT sürüm listesi mutantları dışarıda bırakır.
- **Vektörler.** Test case 28; gereksinim 24–25.
- **Testler.** `tests/test_mutant.py` (6, MOCK akış) ve motor testleri.

### K5 — Yalnız SSH (D `475f114`)

- **Belge.** `inbox/YALNIZ_SSH.md`:
  - Gönderim (`scp`, `stlc_submit`) ve sonuç teslimi (`scp -s`) yalnız SSH'tır.
  - Harness'ta HTTP istemcisi ya da sunucusu yok.
  - Panelin Flask API'si yalnız iç gösterim içindir: test dosyası yükleyen bir uç yok, `/api/trace/file` yalnız gösterim içindir.
- **Test.** `tests/test_delivery.py::OnlySsh`.
- **`stlc` hesabı açılmadı** (`id stlc`: no such user). Gerekli girdiler Bölüm 4'te.
- **Panel için öneri.** Panel `0.0.0.0:8080`'e bağlanıyor ve kimlik doğrulaması yok; yalnız PC2'den kullanılacaksa `127.0.0.1`'e bağlanması önerilir. Değiştirilmedi.

### K6 — Ortak sözleşme paketi (D `fbf77bb`)

- **Paket.** `~/stlc_runs/contracts_dist/ifarlab-stlc-contracts-1.2.0.tar`:
  - sha256 `8fbcb81e2d6f10ba272eba8205b6e5dc457b3c0783b2b34510e0a27bbf534322`;
  - 333 dosya, 1 402 880 bayt;
  - yanında `.sha256` dosyası.
- **İçerik.** 20 şema, `verdict_engine.py` (2.6.0), `rule_sets.json` (1.0), 53 vektör (28 test case + 25 gereksinim; reset vektörleri dahil), 22 örnek, `README.md`, `CHANGELOG.md`, `package.json`, `SHA256SUMS`.
- **Deterministik.** Dosyalar sıralı; zaman damgası 2026-11-24 00:00 UTC; uid/gid 0; mod 0644; POSIX tar. Aynı girdiden iki kez üretildi, aynı bayt çıktı (`--check`). Aynı sürüm başka içerikle üretilmek istenirse betik reddeder.
- **README.** ASRLab'ın paketi nasıl doğrulayacağı (`sha256sum -c SHA256SUMS`) ve vektörleri nasıl koşacağı yazılı. Beklenen sonuç `vectors: 53 passed, 0 failed`.
- **Reset farkı.** Tasarım 10.3'e göre ASRLab'ın motoru reset hatasını hâlâ INCONCLUSIVE sayıyor. Bu fark vektörler 13, 14, 15, 25, 26 ve gereksinim vektörü 05'te görünür; ASRLab'ın motoru düzeltilene kadar bu vektörler orada kalır.
- **Testler.** `tests/test_contract_package.py`:
  - aynı bayt iki kez;
  - içerik listesi;
  - normalize edilmiş üyeler;
  - pakette `sha256sum -c` ve paketteki motorla vektörler.

### K7 — 23 Kasım raporunda açık kalanlar (D `6791a9c`, `a3d370e`, `ae9c3ab`)

1. **Altın koşu ve karantina (TWN-03).** `stlc_trace/golden.py`.
   - **Referans GOLD-1.** REF_001 süresi 17,25 s ±%1 (sim). Ek koşullar: son eklem hatası ≤ 0,01 rad, çarpışma yok, koşu VALID ve PASS. Kaynak koşular `R-20261124-0001` (SUT 1.0.0) ve `R-20261124-0008` (SUT 1.2.0; kaynakları 1.0.0 ile aynı).
   - **Koşular.** Her twin'e sabitlenmiş birer REF_001 koşusu, ayrı bir arşivde.
   - **Karantina.** Toleransı aşan twin karantinaya girer; dağıtıcı ona iş vermez. Yalnız ona sabitlenmiş altın koşu geçerse geri döner.
   - **`env.json` bağı.** `golden_run_id`, twin'in o günkü geçen altın koşusudur.
   - Gerçek twin sonuçları Bölüm 5.4'te.
2. **AT-03.** Gerçek twin'de koşuldu (Bölüm 5.5).
3. **Panel.** Tarayıcıda açıldı ve ekran görüntüsü alındı: `~/stlc_runs/k_20261124/panel/izlenebilirlik_sekmesi.png`. Varsayım A12 ve atlanan adım S5'e bakın.
4. **Sözleşme DRAFT.** Onaylanacak maddeler `SOZLESME_ONAY_LISTESI.md`'de; sözleşme onaylanmadı.
   - Workspace'teki 6 sabit dosyanın hash'i hâlâ tutuyor.
   - Q1–Q5 (ölçülmemiş davranışlar ve `compute_fk/ik` kararı) açık.
   - Referans hareketlerin sözleşmeye girip girmeyeceği ve test case önekleri de açık.
5. **Küçük düzeltme.** `suite-duration` sorgusu mutant koşularını gönderim süresine sayıyordu; düzeltildi.

### K8 — Ek B tablosu (D `caa8ed8`)

`IFARLAB_EkB_Durum_Tablosu.md`; tablonun tamamı Bölüm 7'de.

### K9 — Rapor

Bu belge ve aynı içerikle `IFARLAB_24112026_Rapor.docx` (`tools/md2docx.py`).

## 3. Kendi verdiğim varsayımlar ve kararlar

Bunlar belgelerde açıkça yazmayan noktalarda verdiğim kararlardır. Her biri geri alınabilir.

| # | Konu | Varsayım / karar | Gerekçe |
|---|---|---|---|
| A1 | Gerçek twin arşivi | 24 Kasım işleri yeni bir kökte: `~/stlc_runs/k_20261124`. SUT deposu (`ip1_acceptance/sut`) paylaşıldı; twin_config kökü yeni (TWIN-1.0.0/1.1.0/1.2.0 yeniden yazıldı) | Paylaşılan eski kökte 1.2.0'ın geçerli twin_config'i AT-06 gösteriminden kalma TWIN-1.2.1'di (image 0.3.1); yeni koşuları ona bağlamak yanlış olurdu |
| A2 | AT-01'de REF_002'nin ilk koşusu FAIL | `R-20261124-0002` olduğu gibi kaldı. Karar 5'e göre otomatik tekrar yok; elle istenen yeni koşu yeni gönderim olarak yapıldı (`S-2026-11-24-0003` → `R-20261124-0004` PASS). İlk deneme (`S-…-0002`) yanlış dosyayla REJECTED oldu | Hata, İP2'de bilinen OMPL `INVALID_MOTION_PLAN` sorunu (SUT önerisi P1). Karar "son koşu" kuralıyla PASS'e döndü; iki koşu da arşivde |
| A3 | "Tüm gereksinimler karşılandı" hesabı | Her tür (fonksiyonel, fonksiyonel olmayan) kendi hedefini kapsama ve doğrulamada sağlamalı. Gereksinimi olmayan tür uygulanmaz sayılır ve engellemez | Tasarım Bölüm 6 hedefi tanımlıyor, hangi orana uygulanacağını yazmıyor; doğrulama ≤ kapsama olduğundan pratikte doğrulama belirler |
| A4 | Sürüm adayı çıkışında kabul kriteri kapsaması | Kabul kriteri olmayan sette sağlanmış sayılır | 23 Kasım `rc-check` C3 ile aynı kural |
| A5 | Eski öncelik değerleri | `Z` / `İ` artık geçersiz; 23 Kasım set dosyası silinmedi ama bugünkü şemaya göre geçersiz | Görev K1: "varsayılan yok; alanı olmayan QCR geçersiz" |
| A6 | Yerel regresyon kimlikleri | `S-<gün>-9NNN` (9001'den başlar). Kapsama seçimi: kalan test case'lerin çoğunu kapsayan gönderim önce; dosya ve manifest bütün kalır | ASRLab'ın günlük sırasıyla çakışmasın; manifest'te yalnız `sut` değişsin diye dosya bölünmedi |
| A7 | Mutant ayrıntıları | (1) Sürüm `<base>-mut.NNNN`; NNNN, `mutant_id`'nin numarası. (2) twin_config `TWIN-<sürüm>`. (3) Paket adı `<mutant_id>__MUTANT.result.tar`. (4) Mutant koşuları, istenen test case'in son kabul edilmiş kodunu ve manifest'ini yeniden kullanır, yalnız `sut` değişir. Yeniden kabul kontrolü yapılmaz; yalnız QCR seti ve sözleşme kontrol edilir. (5) Mutant koşularının sonuç paketleri normal teslim edilir (ASRLab istedi), `verdict.json`'da `mutant_id` taşır. (6) MOCK isteklerde üç referans test case'in hepsi listelendi, `seed` 0 | Bölüm 2.1 ve 2.5 bu ayrıntıları vermiyor |
| A8 | Sözleşme paketi sürümü | 1.2.0 (Ek C, Faz 0 "contract bundle 1.2"); arşivde üst klasör yok; README'deki komutlar buna göre | Ek C ile aynı numara |
| A9 | Altın koşu | (1) Ayrı arşiv (`~/stlc_runs/twin_health/archive`) ve `R-<gün>-8NNN` kimlikleri: altın koşular gereksinim kararlarına girmez; motor ve sözleşme değişmez. (2) Tolerans PTP ±%1 (NFR-03 önerisi). (3) Karantina yalnız karantinadaki twin'i dışlar; o gün altın koşusu olmayan twin iş almaya devam eder. (4) Günlük zamanlayıcı kurulmadı (S6) | Tasarım 7 ve görev belgesi Bölüm 5: altın koşu toleransları IFARLAB tarafında |
| A10 | Twin'i yapay bozma | Çalışan twin 7'nin kontrolcüsünde yol toleransı `constraints.sim_ur10e_elbow_joint.trajectory` 0 → 0,0005 rad (`ros2 param set`, domain 17). SUT dosyası değişmedi; sonra 0'a geri alındı | MoveIt'te yürütme ölçeği parametresi tanımlı değil (ölçüldü); kontrolcü parametresi görev belgesindeki örneğe en yakın olandı |
| A11 | AT-03 | Yeni test case REF_005 (QCR-002'ye bağlı, REF_001 hareketi, assert bilerek ters), SUT 1.0.0'da | 1.2.0'ın temiz durumu (sürüm adayı kanıtı) bozulmasın. Sonuç: 1.0.0'da QCR-002 şimdi NOT_VERIFIED; beklenen budur |
| A12 | Panel ekran görüntüsü | `app.py` açılmadı; yalnız izlenebilirlik blueprint'i ile statik dosyaları sunan, 127.0.0.1'e bağlı bir önizleme sunucusu kuruldu, headless Chrome ile çekildi, sonra kapatıldı | `app.py` başlarken domain 0'a yayın yapan düğümler açıyor (`/testbed/use_case`); bu, gerçek robot tarafına dokunmak olurdu |
| A13 | Karar motoru sürümleri | 2.4.0 (öncelik), 2.5.0 (oranlar), 2.6.0 (mutant). Test case ve gereksinim kararları değişmedi; kural seti 1.0 aynı | Her biri rapora alan ekledi; sürüm, ASRLab karşılaştırmasında görünsün |

## 4. Atlanan adımlar ve sebepleri

| # | Adım | Sebep | Ne gerekiyor |
|---|---|---|---|
| S1 | `stlc` hesabının açılması (K5.3) | Dış girdi yok: ASRLab'ın IP'si ve public key'i; ayrıca "açma" kuralı | ASRLab PC1 IP'si, ed25519 public key; sonra `inbox/setup_stlc_account.sh IP KEY` (önce deneme, sonra `--apply`) |
| S2 | Sonuç paketlerinin ASRLab'a gönderilmesi | Dış girdi yok: ASRLab gelen kutusunun adresi. Bütün paketler `outbox`'ta, `delivery.json` `pending` | Host, port, kullanıcı, uzak dizin, host key parmak izi; IFARLAB'ın teslim anahtarının ASRLab'da yetkilendirilmesi; sonra `deliver --pending` |
| S3 | `robot_capabilities.json` onayı (K7.4) | Dış girdi / kural: onay insan kararıdır | `SOZLESME_ONAY_LISTESI.md`'deki 9 madde |
| S4 | `setup_stlc_account.sh`'nin deneme kipinde ("would run") çalıştırılması | İzin sınıflandırıcısı engelledi; hesap ve sistem dosyaları değişmedi | İsterseniz `! inbox/setup_stlc_account.sh <IP> <KEY>` ile kendiniz görebilirsiniz (yalnız yazdırır) |
| S5 | Tam panelin (`app.py`) açılması; STLC sekmesindeki kamera ve GUI'nin görsel kontrolü | `app.py` domain 0'a yayın yapıyor (gerçek robot tarafı) | Operatörün paneli açıp STLC sekmesine bakması |
| S6 | Altın koşunun her gün kendiliğinden çalışması | Twin'ler yalnız istek üzerine açılır (önceki kural); zamanlayıcı twin açardı | Karar: günlük saat ve twin sayısı. Komut hazır: `golden run --twins 1-16 --sut 1.2.0` |
| S7 | ASRLab'ın paketle aynı sonucu ürettiğinin gösterilmesi (INT-03, VRD-01) | ASRLab tarafı | Paketin ASRLab'a verilmesi ve 53 vektör sonucunun (reset farkı dahil) geri bildirilmesi |

## 5. Gerçek twin sonuçları

Bütün koşular IFARLAB twin havuzunda (domain 11–26, yalnız simülasyon), `ros2-exec-harness:0.3.2` ile, QCR seti `QCR-2026-11-24` altında. Arşiv `~/stlc_runs/k_20261124` (`verify --all`: 17/17 klasör OK).

### 5.1 K1 — AT-01, tam takım (SUT 1.0.0, TWIN-1.0.0)

| Koşu | Gönderim | Test case | Twin | Karar | Not |
|---|---|---|---|---|---|
| `R-20261124-0001` | `S-2026-11-24-0001` | REF_001 | 1 | PASS | 17,25 s |
| `R-20261124-0002` | `S-2026-11-24-0001` | REF_002 | 2 | FAIL · sut | MoveIt `INVALID_MOTION_PLAN` (OMPL; SUT önerisi P1) |
| `R-20261124-0003` | `S-2026-11-24-0001` | REF_004 | 3 | PASS | |
| — | `S-2026-11-24-0002` | — | — | REJECTED (×2) | Dosyada 3 test, manifest'te 1 (kabul kontrolü doğru çalıştı) |
| `R-20261124-0004` | `S-2026-11-24-0003` | REF_002 | 1 | PASS | Elle istenen yeni koşu (A2) |

**Sonuç.** QCR-001 PASS, QCR-002 PASS, ikisi de `mandatory`. Kapsama 2/2, doğrulama 2/2, kabul kriteri 1/1. Hedefler ve sürüm adayı çıkışı sağlandı. Tam takım süresi 43 s (3 twin paralel).

### 5.2 K3 — AT-02, kabul kontrolünden geçen gönderimlerle

| SUT | Gönderim (origin `ifarlab_local`) | Koşular | Sonuç |
|---|---|---|---|
| 1.1.0 (enjekte hata: UR eklem hızları yarıya) | `S-2026-11-24-9001`, `S-2026-11-24-0001`'i yeniden gönderir; kabul ✓ | `R-…-0005` REF_001 FAIL · sut (20,51 s > 20 s); `R-…-0006` REF_002 PASS; `R-…-0007` REF_004 PASS | QCR-001 FAIL, QCR-002 PASS; **gerileme: QCR-001** (1.0.0'da PASS) |
| — | **MOCK** D-2026-0001, P-2026-0001 (`mock_records/`) | — | ASRLab'ın kayıtları yerine |
| 1.2.0 (`fixes: D-2026-0001`) | `S-2026-11-24-9002`, `S-…-9001`'i yeniden gönderir; kabul ✓ | `R-…-0008/0009/0010` hepsi PASS | Gerileme yok; `defect-closure`: D-2026-0001 → P-2026-0001 → 1.2.0 → `R-20261124-0008` PASS |

İki gönderimin `code_sha256`'ı aynı (`133c9685…`); manifest'te yalnız `sut` ve `submission_id` farklı.

### 5.3 K4 — Mutantlar (SUT 1.2.0 üzerinde; istekler MOCK)

| Mutant | Değişiklik | Sürüm / twin_config | Koşular | Sonuç |
|---|---|---|---|---|
| M-2026-0001 | `joint_limits.yaml`: altı UR eklemine yarı hız limiti | `1.2.0-mut.0001` / `TWIN-1.2.0-mut.0001` | `R-…-0011` REF_001 FAIL · sut (20,51 s); `R-…-0012`, `R-…-0013` PASS | **killed** (beklenen) |
| M-2026-0002 | `joint_limits.yaml`: Kawasaki eklem 1 hız limiti yarıya (REF hareketleri Kawasaki'yi oynatmıyor) | `1.2.0-mut.0002` / `TWIN-1.2.0-mut.0002` | `R-…-0014/0015/0016` PASS | **survived** (beklenen) |

- **Kararlar değişmedi.** Mutantlardan önce ve sonra alınan 1.2.0 çıktıları aynı: `trace status --sut 1.2.0`, `trace regressions 1.2.0` ve `rc-check 1.2.0`. Dosyalar `k4_before_*` / `k4_after_*`.
- **Paneldeki görünüm.** Mutant sürümleri SUT listesinde ve matriste görünmüyor.
- **Disk.** İki install dizini (865 MB'tan) silindi. Kaynak arşivi (426 MB), diff, istek ve sonuç duruyor. M-0002, twin'ler onu yüklüyken silinmek istendi ve doğru şekilde reddedildi.

### 5.4 K7 — Altın koşu ve karantina (SUT 1.2.0, 16 twin, 25 Kasım)

| Adım | Koşu(lar) | Sonuç |
|---|---|---|
| 16 twin'de altın koşu | `R-20261125-8001…8016` | 15 twin OK (17,24–17,25 s). **Twin 15 karantina:** `/sim/check_state_validity` 30 s cevap vermedi → INCONCLUSIVE (gerçek bir bulgu, yapay değil) |
| Twin 15 yeniden | `R-…-8017` | OK (17,24 s) → havuza döndü |
| Twin 7 yapay bozuldu (A10) | `R-…-8018` | Yürütme ABORTED, son hata 2,13 rad → **karantina** |
| Karantinadaki twin iş almıyor | `R-20261125-0001` (AT-03 işi) | Twin 7 dışındaki 15 twin'in kilidi 60 s tutuldu: iş 40 s `pending` kaldı, boştaki twin 7 onu almadı. Kilitler bırakılınca twin 1'de koştu |
| Twin 7 eski hâline getirildi | `R-…-8019` | OK → havuza döndü |
| Son durum | `k7_golden_final_status.txt` | 16/16 twin `ok` |

### 5.5 K7 — AT-03 (SUT 1.0.0)

- **Gönderim.** `S-2026-11-25-0001`, REF_005: REF_001 hareketi, assert bilerek ters (`is False`).
- **Koşu.** `R-20261125-0001`, twin 1. `env.json` `golden_run_id = R-20261125-8001`.
- **Sonuç.**
  - Assert FAIL, robot değerlendirmesi PASS.
  - Karar **FAIL · `test_artifact`**, çelişki işaretli.
  - **QCR-002 NOT_VERIFIED.**
  - **Hata kaydı yok.** İndekste bu koşuya bağlı defect yok; tek kayıt K3'teki MOCK D-2026-0001.

### 5.6 K7 — Panel

İzlenebilirlik sekmesinin ekran görüntüsü, k arşivi üzerinden: `~/stlc_runs/k_20261124/panel/izlenebilirlik_sekmesi.png` (1600×4200). Görünenler:
- SUT 1.2.0, "after 1.1.0", QCR seti `QCR-2026-11-24`;
- "All requirements met (targets): yes (in the twin)" ve "Release candidate exit (REL-01): met" ayrı kutularda;
- toplam, fonksiyonel ve fonksiyonel olmayan oran satırları;
- `mandatory` rozetleri;
- matriste 1.0.0 / 1.1.0 / 1.2.0 ve REF_005;
- terfi kartında C1 "2 mandatory QCR, all PASS", C5 `not_measured`, C6 `out_of_scope`.

## 6. Mock ve birim test sonuçları

Gerçek twin olmadan çalışan otomatik testler: **199 test, hepsi geçti** (`python3 -m unittest discover -s tests`, 25 Kasım 11:46). Bugün eklenenler:

| Dosya / sınıf | Ne denetler | Tür |
|---|---|---|
| `test_verdict_engine` (vektörler + 4 yeni test) | 53 vektör bayt bayt; öncelik ve sürüm adayı çıkışı; hedefler ve sürüm adayı çıkışının ayrılığı; mutant koşularının hiçbir karara girmemesi; `mutant_outcome` | sentetik girdiler |
| `test_admission` (+3) | Önceliksiz QCR → REJECTED; eski `Z` → REJECTED; `desired` kabul | MOCK SUT deposu |
| `test_contracts` | Şemalar, örnekler, vektör dosyaları; 23 Kasım seti ve vektör 19 bilerek geçersiz | — |
| `test_index.RatiosByType` (3) | Tür bazında oranlar; hedefler kural değil (STALE yok); `status` satırları | sentetik koşular |
| `test_promotion` (+2) | `desired` FAIL engellemez, `mandatory` FAIL engeller; önceliksiz set C1'i kaldırır | MOCK RC/PRM |
| `test_regression` (8) | Yeni gönderim ve kabul; kabul atlanmıyor; 9xxx; yerel paket teslim edilmez; aynı kod + yeni SUT geçerli | sahte `finalize` |
| `test_mutant` (6) | Kayıt, yalnız istenen test case'ler, kararlar değişmez, sonuç belgesi, retler, temizlik sınırları | MOCK istek; derleme ve twin taklit |
| `test_delivery.OnlySsh` (2) | Harness'ta HTTP yok; teslim komutu `scp -s` | statik |
| `test_contract_package` (5) | Deterministik paket; içerik; `sha256sum -c`; paketteki motorla 53 vektör; sürüm bir kez yazılır | — |
| `test_golden` (5), `test_queue_dispatch.Quarantine` (2) | Referans, değerlendirme, karantina ve geri dönüş, `env.json` bağı, ayrı arşiv ve kimlik aralığı; karantinadaki twin iş almaz, sabitlenmiş iş yalnız kendi twin'inde | sahte twin'ler |

**MOCK kayıtlar** (ASRLab yerine IFARLAB'da yazıldı, dosyada "MOCK" diye işaretli):
- `~/stlc_runs/k_20261124/mock_records/D-2026-0001.json`, `P-2026-0001.json`;
- `~/stlc_runs/k_20261124/mock_mutants/M-2026-0001.mutant_request.json`, `M-2026-0002.mutant_request.json`.

## 7. K8 — Tasarım Ek B için IFARLAB durum tablosu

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

### Kişi B isterleri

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

### Ortak isterlerde IFARLAB payı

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

### Mutant SUT sürümleri (Karar 25; GEN-06'nın IFARLAB payı)

| Konu | Durum | Kanıt |
|---|---|---|
| Mutant kaydı, ayrı install, yalnız istenen test case'ler, sonuç | IMPLEMENTED AND VERIFIED | [twin + MOCK istek] M-2026-0001 (UR eklem hızları yarıya) → **killed** (`R-20261124-0011`, REF_001 20,51 s); M-2026-0002 (Kawasaki eklem 1 hızı yarıya) → **survived** (`R-…-0014…0016`). 1.2.0'ın gereksinim kararları, gerileme listesi ve `rc-check` önce ve sonra aynı. Install dizinleri silindi; arşiv, diff ve hash'ler duruyor. Commit `aced87d`, `3907b10` |
| `mutant_request` / `mutant_result` şemaları | PARTIALLY IMPLEMENTED | İlk taslak pakette; ASRLab'la kesinleşecek |

## 8. SUT için öneriler (SUT değiştirilmedi)

| # | Öneri | Kanıt |
|---|---|---|
| P1 | OMPL yolu MoveIt'in sonradan doğrulamasında geçersiz sayılabiliyor (`INVALID_MOTION_PLAN`). Planlama sahnesi ile doğrulama sahnesi arasındaki fark (şasi ve masa çarpışma modelleri, padding) incelenmeli ya da OMPL hareketleri için güvenli bir ara nokta zorunlu kılınmalı | `R-20261124-0002` (REF_002); İP2 planlama çalışması |
| P2 | `ifarlab_digital_twin.launch.py` `gz sim --seed` geçirebilmeli; OMPL seed'i açılabilir hâle gelmeli (Karar 21, EXE-03) | `env.json` seed'leri `null` |
| P3 | Twin 15'te `/sim/check_state_validity` 30 s cevap vermedi. Yük altında MoveIt servis gecikmesi ölçülmeli. Bu harness/altyapı tarafı olabilir; tekrarlarsa çarpışma izleyicisinin zaman aşımı gözden geçirilmeli | `R-20261125-8015` |

## 9. Kalan açık konular

- **SUT sınırının danışman onayı (tasarım 10.8).** Uygulamada A grubu geçerli.
- **Gerçek hücre (REL-04…06, TWN-04, MON-03, AT-06 sadakat kısmı, AT-07).** Kapsam dışı. Şemalar, `verification_level` ve MOCK DEP ile ters sorgu hazır.
- **Muayene.** Düğüm, senaryo kataloğu, muayene metrikleri (TWN-02, EXE-05, GEN-07) ertelendi; AT-02 hareket parametresiyle yapıldı.
- **`stlc` hesabı.** ASRLab IP'si ve public key'i bekleniyor (S1).
- **ASRLab gelen kutusu.** Adres, kullanıcı, host key bekleniyor; paketler `outbox`'ta, `pending` (S2).
- **Sözleşme DRAFT.** `robot_capabilities.json` onaylanmadı (S3, `SOZLESME_ONAY_LISTESI.md`).
- **Diğerleri.**
  - `mutant_request` / `mutant_result` şemalarının ASRLab'la kesinleşmesi;
  - test case önekleri;
  - onaylı LLM (NFR-04);
  - RTF eşiği 0,7 ve altın koşu toleransının (±%1) onayı;
  - günlük altın koşu zamanı (S6);
  - ASRLab'ın paketle uyum sonucu (S7);
  - panelin `0.0.0.0:8080` bağlantısı (K5 önerisi).

## 10. Dosyalar, arşivler ve yedekler

- **Raporlar.**
  - `docker_harness/IFARLAB_24112026_Rapor.md` ve `.docx` (bu belge);
  - `IFARLAB_EkB_Durum_Tablosu.md`;
  - `SOZLESME_ONAY_LISTESI.md`;
  - `inbox/YALNIZ_SSH.md`;
  - `contracts/README.md`, `contracts/CHANGELOG.md`.
- **Yeni kod.**
  - `stlc_trace/mutant.py`, `stlc_trace/golden.py`;
  - `contracts/build_package.py`;
  - `tools/stlc_backup.sh`.
- **Değişen kod.**
  - `stlc_trace/`: `verdict_engine.py` (2.6.0), `admission.py`, `submission.py`, `regression.py`, `index.py` (şema 5), `delivery.py`, `dispatcher.py`, `jobs.py`, `pipeline.py`, `runenv.py`, `promotion.py`, `twin_config.py`, `config.py`, `__main__.py`;
  - `contracts/build_schemas.py`, `build_vectors.py`, `build_examples.py`;
  - `demo/uctan_uca_gosterim.sh`, `demo/KILAVUZ.md`;
  - `user_interface/`: `stlc_trace_ui.py`, `static/js/trace.js`, `templates/index.html`.
- **Arşivler.**
  - `~/stlc_runs/k_20261124` (doğrulama arşivi, MOCK kayıtlar, mutant istekleri, panel görüntüsü, K4 önce/sonra çıktıları);
  - `~/stlc_runs/twin_health` (altın koşu arşivi, referans, durum);
  - `~/stlc_runs/contracts_dist` (sözleşme paketi).
  - SUT deposu `~/stlc_runs/ip1_acceptance/sut`: yeni mutant sürümleri; install dizinleri silindi.
- **Yedekler.** `~/stlc_backups/stlc_2026112*_*.tgz`, her birinin yanında `.sha256`. Son yedek bu raporla birlikte alındı: `~/stlc_backups/stlc_20261125_*_K9.tgz` (yanında `.sha256`).
