# Ortak test kılavuzu — IFARLAB tarafı (25 Kasım 2026)

Bu kılavuz ASRLab ile ortak testte IFARLAB operatörünün yapacaklarını sırayla verir. Her adımda dört şey yazılıdır:
- **Yap:** IFARLAB'da ne yapılacağı;
- **İzle:** hangi komutla ve panelin neresinden izleneceği;
- **Beklenen:** doğru sonucun ne olduğu;
- **Başarısızsa:** sonuç beklenenden farklıysa ne yapılacağı.

**Ortak kurallar.**
- **Üretim kökü.** Bütün işler üretim kökünde yapılır: `~/stlc_runs/runs`, yapılandırma `~/stlc_runs/stlc_trace.json`. `STLC_TRACE_CONFIG` **tanımlı olmamalıdır**; tanımlıysa önce `unset STLC_TRACE_CONFIG`.
- **Teslim.** Deneme ve gösterim köklerinin sonuçları ASRLab'a hiçbir zaman gönderilmez; `deliver` bu kökleri reddeder.
- **Sınırlar.** Gerçek robota, domain 0'a ve `hil_test_whole_unified`'a dokunulmaz. Twin'ler domain 11–26'dadır.
- **Komutlar.** Komutlar `~/colcon_ws/src/docker_harness` içinde çalıştırılır. `trace` = `python3 -m stlc_trace`.
- **Panel.** `cd ~/colcon_ws/src/user_interface && python3 app.py --stlc`. Bu kip domain 0'a dokunmaz; `--stlc` olmadan bütün sekmeler açılır ve domain 0'a bağlanılır. Adres http://localhost:8080; sekmeler: **STLC Manager Digital Twin** ve **Traceability**.
- **Kimlikler.** `run_id` ve IFARLAB'ın ürettiği `submission_id`'ler makine genelindeki tek kayıt defterinden gelir (`trace ids show`). Aynı kimlik ikinci kez üretilmez.
- **Karar kuralları.** Her test case tek koşudur; otomatik tekrar yoktur. Elle istenen tekrar, ASRLab'ın **yeni bir gönderimiyle** yapılır.

## 0. Ön kontrol

| | |
|---|---|
| **Yap** | 1) `twins/twins.sh start 16 1 --sut IFARLAB-QC:1.0.0`; twin'lerin ayağa kalkması ~1 dk sürer. 2) Bugünün altın koşusu: `trace golden run --twins 1-16 --sut 1.0.0`. Zamanlayıcı her gün 08:30'da açık twin'lerde bunu kendisi de yapar. 3) `trace preflight` |
| **İzle** | `trace preflight` tablosu (10 kalem); `twins/twins.sh status`; panelde STLC sekmesi (16 twin `ready`, "SUT 1.0.0") |
| **Beklenen** | 10 kalemin hepsi OK ve "READY for the joint test". 25 Kasım'da dış girdi bekleyen iki kalem FAIL'dir: 7 (ASRLab gelen kutusu adresi) ve 8 (`stlc` hesabı, ASRLab'ın public key'i). Bu ikisi tamamlanmadan teste başlanmaz; ancak ASRLab gönderimi geçici olarak `scp` + `run_test.sh` ile yaparsa 8 beklenebilir |
| **Başarısızsa** | Satırdaki sebebi uygula. Twin karantinadaysa: aynı twin'de `trace golden run --twins N --sut 1.0.0`; yine geçmezse o twin'i bırak (`twins.sh` ile yeniden başlat). twin_config FAIL: `trace twin-config verify --sut V`; bir SUT dosyası değiştiyse yeni twin_config çıkar (`trace twin-config new TWIN-x.y.z --sut V`) ve sebebini kaydet. Sözleşme FAIL: `robot_capabilities.json`'a dokunulmuş demektir; dur, sorumluyu çağır |

## 1. AT-01 — ASRLab'ın referans takımı

| | |
|---|---|
| **Yap** | ASRLab REF_001, REF_002, REF_004'ü (QCR-001, QCR-002; SUT 1.0.0; `contract_sha256 = 9c0267b7…`) gönderir. İki yol: `stlc` hesabıyla `submit`, ya da hesap açılana kadar `scp` ile `~/stlc_runs/`'a ve `ssh ifarlab ~/colcon_ws/src/docker_harness/twins/run_test.sh <dosya>`. IFARLAB yalnız izler |
| **İzle** | `trace jobs` (kuyruk), `trace status --sut 1.0.0`, `trace query suite-duration`; panelde Traceability → SUT 1.0.0 (QCR'ler, matris, kuyruk kartı) |
| **Beklenen** | Kabul ACCEPTED; her test case ayrı `run_id` ile ayrı twin'de, paralel. QCR-001 PASS (REF_001 ≈ 17,25 s ≤ 20 s), QCR-002 PASS. Kapsama 2/2, doğrulama 2/2. "all requirements met: YES"; "release candidate exit: met". Her koşunun sonuç paketi `~/stlc_runs/outbox`'ta |
| **Sonra (bir kez)** | **Ortak testteki ilk REF_001 koşusu bittikten sonra `golden.env` üretim köküne çevrilir.** `~/.config/stlc/golden.env` içinde `STLC_TRACE_CONFIG=$HOME/stlc_runs/stlc_trace.json` yapılır; `GOLDEN_SUT=1.0.0` kalır. Bundan sonra altın koşular üretim kökündeki kabul edilmiş REF_001 kodunu kullanır. Kontrol: `grep STLC_TRACE_CONFIG ~/.config/stlc/golden.env`; ertesi gün `tail -1 ~/stlc_runs/twin_health/daily.jsonl` → `"config": "/home/ifarlab/stlc_runs/stlc_trace.json"`. Altın koşular yine ayrı arşivdedir ve teslim edilmez |
| **Başarısızsa** | **REF_002/REF_004 `INVALID_MOTION_PLAN` ile FAIL (sut):** OMPL'nin bilinen sorunu (SUT önerisi P1). Koşu olduğu gibi kalır. ASRLab isterse aynı test case'i **yeni bir gönderimle** yeniden yollar; karar son koşuya bakar. **INCONCLUSIVE:** `runs/<run_id>/verdict.json` → `validity_reasons` ve `env.json` → `preflight.problems` okunur. Altyapı sorunu giderilir, ASRLab yeni gönderim yapar. **REJECTED:** Adım 2'deki gibi okunur |

## 2. AT-05 — Eski `contract_sha256` ile kasıtlı red

| | |
|---|---|
| **Yap** | ASRLab bir gönderimi bilerek eski sözleşme hash'iyle yollar: `contract_sha256 = 580d1637d385c8602fd3ff1f4f12e913030b156eb0f0c146cdaf311db98001d9` |
| **İzle** | Çağrının çıktısı (`[harness] submission REJECTED (not run): …`, exit 65); `trace query rejected`; `ls ~/stlc_runs/rejected/`; panelde Traceability → "Rejected" listesi |
| **Beklenen** | REJECTED. Sebep: `contract_sha256 580d1637… != current robot_capabilities.json 9c0267b7…`. Koşu açılmaz, `run_id` üretilmez, twin kullanılmaz. `<submission_id>__REJECTED.result.tar` `outbox`'a düşer ve sonuç paketleriyle aynı yoldan gider |
| **Başarısızsa** | Gönderim kabul edildiyse: IFARLAB'ın `contract_path`'i yanlış dosyayı gösteriyor demektir (`trace preflight` satır 3). Test durdurulur; açılan koşu silinmez, raporda işaretlenir |

## 3. AT-02 — Enjekte hata, regresyon, düzeltme

**ASRLab'a yalnız 1.0.0 ve 1.1.0 verilir.** SUT 1.2.0 IFARLAB'da kayıtlıdır ama **teslim edilmez** (`~/stlc_runs/sut_dist/teslim_edilmez/`, `TESLIM.json`; 25 Kasım 2026 kararı). Düzeltme, ASRLab'ın açtığı hata kimliğiyle **aynı kaynaktan 1.2.1** olarak yayınlanır.

| | |
|---|---|
| **Yap** | **(a) Yayın.** QC ekibi 1.1.0'ı yayınlar: `~/stlc_runs/sut_dist/IFARLAB-QC-1.1.0.sut.tar`, enjekte hatalı sürüm. ASRLab paketi içe alır (INT-01). IFARLAB'da sürüm kayıtlı ve derli (`trace sut-list`). **(b) Regresyon.** ASRLab 1.1.0 için regresyonu başlatır: bütün test case'ler yeni `submission_id`'lerle, manifest'te `sut: 1.1.0` ile gelir. **(c) Hata kaydı.** ASRLab, QCR-001'in FAIL'i için `defect.json` açar (kimlik ör. `D-2026-NNNN`) ve IFARLAB'a gönderir. IFARLAB `trace record-add <defect.json>` ile alır. **(d) 1.2.1'in yayını.** QC ekibi 1.2.1'i aynı kaynaktan (1.0.0 ile bayt bayt aynı), **o hata kimliğiyle** yayınlar: `python3 tools/build_sut_dist.py --release 1.2.1 --fix D-2026-NNNN --from ~/stlc_runs/sut` → `~/stlc_runs/sut_dist/IFARLAB-QC-1.2.1.sut.tar` (`previous_version: 1.1.0`, `fixes: [D-2026-NNNN]`; `TESLIM.json`'a eklenir). IFARLAB kendi deposuna alır: paketi geçici bir dizine aç → `trace sut-register <dizin>/sut_release.json <dizin>/IFARLAB-QC-1.2.1.src.tar.gz` → `trace sut-install 1.2.1 --jobs 16` → `trace twin-config new TWIN-1.2.2 --sut 1.2.1 --note "SUT 1.2.1 (fix of D-2026-NNNN)"` → `trace twin-config verify --sut 1.2.1`. TWIN-1.2.2 adı SUT 1.2.1 içindir; TWIN-1.2.1 zaten 1.2.0'a ait. Kaynak aynı olduğu için hash'i `537e4ef8…` çıkmalı. Paket ASRLab'a verilir. ASRLab `patch.json`'u gönderir (`applied_in_version: 1.2.1`); IFARLAB `trace record-add` ile alır. **(e) Regresyon.** ASRLab 1.2.1 için regresyonu başlatır |
| **İzle** | `trace jobs`; panelde twin tablosu (twin'ler 1.1.0'a, sonra 1.2.1'e kendiliğinden geçer); `trace status --sut 1.1.0`; `trace regressions 1.1.0`; `trace status --sut 1.2.1`; `trace regressions 1.2.1`; `trace query defect-closure D-2026-NNNN`; `trace preflight` (satır 9: teslim listesinde 1.2.0 olmamalı); panelde Traceability → SUT 1.1.0 / 1.2.1 (REGRESSION rozeti, çelişki listesi, SUT geçmişi) |
| **Beklenen** | **1.1.0:** REF_001 FAIL (`fail_cause sut`, `trajectory_duration_s ≈ 20,51 s > 20 s`), QCR-001 FAIL, QCR-002 PASS. Gerileme: "QCR-001 PASS in 1.0.0, FAIL in 1.1.0". Sürüm adayı çıkışı sağlanmaz. **1.2.1:** hepsi PASS, 1.1.0'a göre gerileme yok. `defect-closure D-2026-NNNN` → `P-…` → `fixed_in 1.2.1` → 1.2.1'deki PASS koşusu. ASRLab'a giden SUT paketleri yalnız 1.0.0, 1.1.0 ve 1.2.1 |
| **Başarısızsa** | **1.1.0'da REF_001 PASS:** twin hâlâ 1.0.0'ı yüklüyor olabilir. `env.json` → `sut` ve `twin_config` (TWIN-1.1.1 olmalı) kontrol edilir; yanlışsa raporlanır, ASRLab yeni gönderim yapar. **Gerileme listesi boş:** 1.0.0'ın kararları STALE ya da başka bir QCR setine ait olabilir (`trace status --sut 1.0.0`). **`sut-register` 1.2.1'i reddetti:** `previous_version 1.1.0` kayıtlı değilse ya da 1.2.1 başka bir sha256 ile zaten kayıtlıysa (INT-02). Sürüm değiştirilmez; QC ekibi bir sonraki numarayı (1.2.2) yayınlar. **1.2.1 için twin_config hash'i `537e4ef8…` değil:** paket yanlış kaynaktan üretilmiş; durdur ve `sut_release.json` → `source_sha256`'yı 1.0.0'ınkiyle karşılaştır |

## 4. Mutant isteği ve sonucu

| | |
|---|---|
| **Yap** | ASRLab isteği (şema kanonik v1.0) `stlc` hesabıyla gönderir: `ssh -p 22 stlc@192.168.3.10 mutant <MUTANT_ID>.mutant_request.json < <MUTANT_ID>.mutant_request.json`. `stlc_submit` adı (`M-YYYY-NNNN.mutant_request.json`), boyutu (≤ 64 KB), JSON'u ve şemayı denetler ve `/var/lib/stlc/inbox/incoming`'e `NAME` + `NAME.ready` olarak yazar. `stlc-inbox.path` üretim dağıtıcısını başlatır; dağıtıcı isteği mutant hattına verir (`trace mutant-request` ile aynı). Reddedilen istek `/var/lib/stlc/inbox/processed/<zaman>__<ad>.refused.txt` olarak kaydedilir. Bütün koşular bitince dağıtıcı `mutant_result.json`'u ve `<M-id>__MUTANT.result.tar`'ı yazar; paket yalnız üretim kökünden teslim edilir. Elle yol hâlâ çalışır: `trace mutant-request <dosya> --wait`. Bittiğinde: `trace mutant-clean <M-id>`. Twin'ler başka bir sürüme geçmeden temizlik reddedilir; önce başka bir koşu yapılır ya da havuz durdurulur |
| **İzle** | Komut çıktısı (`<M-id> -> SUT IFARLAB-QC 1.2.0-mut.NNNN`, koşular, `KILLED` / `SURVIVED`); `trace query mutants`; panelde Traceability → "Mutants" düğmesi |
| **Beklenen** | Mutant `kind: mutant` olarak kaydedilir, kendi install'una derlenir (~20 s) ve kendi twin_config'ini alır (`TWIN-1.2.0-mut.NNNN`). Yalnız listelenen test case'ler koşar. `mutant_result.json` ve `<M-id>__MUTANT.result.tar` `outbox`'a düşer. 1.2.0'ın gereksinim kararları, gerileme listesi ve `rc-check` **değişmez** (`trace status --sut 1.2.0` önce/sonra aynı) |
| **Başarısızsa** | **"diff does not apply":** diff, baz sürümün arşivine göre değil; ASRLab'a geri bildirilir. **"base source_sha256 differs":** ASRLab yanlış baz paketi kullanmış. Hiçbir durumda baz sürüm ya da workspace değiştirilmez |

## 5. Aynı paketin iki kez gönderilmesi

| | |
|---|---|
| **Yap** | ASRLab Adım 1'deki gönderimin **aynı dosyasını ve aynı manifest'ini** (aynı `submission_id`, aynı kod) ikinci kez yollar. Ayrıca bir sonuç paketini ikinci kez içe almayı dener (ASRLab tarafı) |
| **İzle** | Çağrının çıktısı (`mode duplicate`, yeni `run_id` yok); önce/sonra `ls ~/stlc_runs/runs \| wc -l` ve `trace ids show --day <YYYYMMDD>`; `submissions/<id>/runs.jsonl` sonunda `{"event": "resent", "new_runs": []}` |
| **Beklenen** | Yeni koşu, yeni `run_id`, yeni karar ya da yeni kayıt oluşmaz (INT-05). Var olan `run_id`'ler raporlanır. ASRLab aynı `run_id`'yi ikinci kez içe almaz. Tek istisna: ilk gönderimde hiç başlamamış bir test case (exit 3/64) yeniden kuyruğa girer (tasarım 5) |
| **Başarısızsa** | Yeni bir `run_id` oluştuysa: `runs.jsonl` ve `admission.json` saklanır, test durdurulur, olay raporlanır. Aynı `submission_id` farklı kodla geldiyse REJECTED doğrudur (`code_sha256` çatışması) |

## 6. Sonuç paketlerinin ASRLab'a SSH ile ulaşması

| | |
|---|---|
| **Yap** | **Ön koşullar (25 Kasım'da eksik):** ASRLab gelen kutusunun adresi ve IFARLAB'ın teslim public key'inin ASRLab'daki kısıtlı hesaba eklenmesi. Adımlar: 1) `~/stlc_runs/stlc_trace.json` → `delivery` altında **yalnız** `host`, `user`, `remote_dir` yer tutucularını gerçek değerlerle değiştir. 2) ASRLab'ın host key parmak izini ASRLab'dan alıp doğrula, sonra `ssh-keyscan -t ed25519 <host> >> ~/.ssh/known_hosts`. 3) `trace preflight` satır 7 OK olmalı. 4) `trace deliver --pending` |
| **İzle** | `trace deliver --pending` çıktısı (her paket için `sent`); `runs/<run_id>/delivery.json` (`status`, `attempts`, `target`, `error`); panelde Traceability → koşular tablosunda teslim sütunu |
| **Beklenen** | Her paketin `status: sent` olması. ASRLab tarafı aynı paketin sha256'sını `delivery.json` → `package_sha256` ile aynı bulur, `result.json` içindeki dosya listesini doğrular ve içe alır. ASRLab onayı gelince `trace ack <run_id>` → `acknowledged` |
| **Başarısızsa** | `status: failed` ise `error` alanını oku. `Permission denied (publickey)`: ASRLab'da IFARLAB anahtarı eksik ya da `from=` kısıtı yanlış (IFARLAB IP'si 192.168.3.10). `Host key verification failed`: known_hosts eksik. Elle deneme: `sftp -i ~/.ssh/stlc_delivery_ed25519 -o BatchMode=yes <user>@<host>`. Sorun giderilince `trace deliver --pending` tekrarlanır. Teslimin tekrarı testi yeniden koşturmaz |

## Kapanış

1. `trace preflight` çıktısını, `trace status` (1.0.0, 1.1.0, 1.2.0) çıktılarını ve `trace query rejected` çıktısını rapora ekle.
2. `twins/twins.sh stop`: twin'ler ve dağıtıcılar durur.
3. `tools/stlc_backup.sh ortak_test`: yedek, kimlik kayıt defteri ve üretim kökü dahil.
