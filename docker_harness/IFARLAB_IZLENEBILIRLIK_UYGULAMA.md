# IFARLAB — İzlenebilirlik uygulaması: teslim raporu (19 Kasım 2026)

Kaynak: `IFARLAB_Izlenebilirlik_Uygulama_Gorevleri.md` (görevler) ve `Izlenebilirlik_Tasarim_18112026.docx` (esas
tasarım). Görev 1–8'in hepsi uygulandı. Bu belgedeki bölüm numaraları görev belgesinin "5. Teslim edilecekler"
listesini izler.

**Kısa durum**
- Kabul kontrolü, değiştirilemez koşu arşivi ve container dışında kanıt kaydı çalışıyor. Kayıt bileşenleri: MCAP
  rosbag, MoveIt çarpışma izleyicisi ve Gazebo istatistikleri.
- Bunların üstünde çalışanlar: karar motoru, SQLite indeksi, paneldeki İzlenebilirlik sekmesi, sonuç paketi ve
  teslim akışı.
- Gerçek twin'deki 23,4 sn senaryosu beklenen sonucu verdi: FAIL, `NFR-001: trajectory_duration_s 57.216 > 20 s`,
  `contradiction: true`.
- 16 paralel koşu kanıtları eksiksiz kaydetti; en düşük RTF 0,90.
- Testler: 76 otomatik birim/entegrasyon testi ve 17 test vektörü geçiyor.

---

## 1. Mevcut yapının değerlendirmesi

**Yeniden kullanılanlar (değişmedi)**
- Twin havuzu: `twins.sh`, `twin@.service`, `twin_start.sh`.
- `ifarlab_digital_twin.launch.py`.
- Harness image `ros2-exec-harness:0.3.2`. Yeni etiket gerekmedi: junit ve zamanlama eklentisi image'a dokunmadan,
  container argümanı ve salt-okunur mount ile veriliyor.
- `entrypoint.sh`, `reset_home.py`, `validate_generated.py`, `robot_capabilities.json`.
- `run_test.sh`'ın twin seçme, kilit ve reset sonrası yeniden başlatma mantığı aynen korundu.

**Eksik olan ve eklenenler**
- Manifest ve gereksinim listesi.
- Kabul kontrolü.
- `run_id` ve değiştirilemez arşiv.
- Container dışında robot kanıtı.
- Metrikler.
- Gerekçeli karar.
- İndeks.
- Sonuç paketi.
- Panelde izlenebilirlik.

**Bulunan riskler**

| Risk | Durum |
|---|---|
| `validate_generated.py` `__import__("subprocess")`, `exec`, `eval`, `getattr` gibi dinamik yapıları yakalamıyor (yalnız import listesine bakıyor). Container host ağında olduğu için bu, test kodunun gerçek UR10e'ye (192.168.3.5) ulaşabilmesi demek | IFARLAB kabulüne ayrı bir **güvenlik kontrolü** eklendi (`admission.unsafe_constructs`). Validator'ın kendisi değiştirilmedi (hash ile sabit) |
| Twin'lerin bir kısmında ROS köprüsü `/clock`'u yeni abonelere iletmiyor (16 twin'de 4 twin: 2, 6, 7, 9). Gazebo'nun kendisi normal çalışıyor | RTF'nin kaynağı tasarımdaki gibi **Gazebo istatistikleri** yapıldı (`gz_stats_recorder.py`); `/clock` yedek kaynak. Köprü sorunu ayrıca incelenmeli (Bölüm 8) |
| MoveIt (move_group) red sebebini `/rosout`'a yazmıyor; istemci yalnız `Planning failed! Error code: FAILURE` görüyor | `rejection_reason` hedefin sözleşme limitlerine göre konumundan ve MoveIt hata kodundan sınıflandırılıyor (Bölüm 3) |
| Web kamerası abone varken 1920×1080 / 30 Hz render ediyor; izlenen twin'de +1,5 çekirdek | Önizleme tek twin ile sınırlı (Bölüm 7) |

---

## 2. Değişen dosyalar ve görev özetleri

`~/colcon_ws/src` bir git deposu değil. Bu yüzden görev belgesinin istediği commit'ler yapılamadı ve hiçbir şey
GitHub'a gönderilmedi. Değişen dosyaların özgün halleri karşılaştırma için
`/tmp/claude-1000/-home-ifarlab-colcon-ws-src/6af381d3-8ec1-4388-9189-b9172139d750/scratchpad/orig/` altında duruyor
(geçici klasör).

### Yeni dosyalar

| Dosya | Görev |
|---|---|
| `docker_harness/contracts/schemas/{requirements,manifest,metrics,verdict,result,run_meta}.schema.json` | 1 — JSON Schema (draft-07), `schema_version` 1.0 |
| `docker_harness/contracts/README.md` | 1–2 — junit eşlemesi, kural seti, öncelik, metrik listesi, vektör tablosu |
| `docker_harness/contracts/rule_sets.json` | 1 — `rule_set_version` 1.0 (RTF 0,7 vb.) |
| `docker_harness/contracts/vectors/01…17/` + `build_vectors.py` | 1–2 — 17 test vektörü (girdi + beklenen `verdict.json`) |
| `docker_harness/contracts/examples/*.example.json` | 1 — şema örnekleri |
| `docker_harness/stlc_trace/verdict_engine.py` | 2 — bağımsız karar motoru (yalnız standart kütüphane) |
| `docker_harness/stlc_trace/admission.py` | 3 — kabul kontrolü (6 kontrol + güvenlik kontrolü) |
| `docker_harness/stlc_trace/archive.py` | 3, 5 — `run_id`, tek seferlik atomik yazma, SHA256SUMS, doğrulama |
| `docker_harness/stlc_trace/evidence.py` | 4 — kayıt bileşenlerini başlatıp durdurma |
| `docker_harness/stlc_trace/collision_monitor.py` | 4 — `/sim/check_state_validity` izleyicisi (10 Hz) |
| `docker_harness/stlc_trace/gz_stats_recorder.py` | 4 — Gazebo `/world/ifarlab/stats` kaydı (RTF) |
| `docker_harness/stlc_trace/harness_plugin/stlc_timing.py` | 4 — pytest eklentisi: test pencereleri (`timing.json`) |
| `docker_harness/stlc_trace/metrics.py` | 4 — kanıttan `metrics.json` |
| `docker_harness/stlc_trace/pipeline.py` | 3–6 — prepare / finalize akışı |
| `docker_harness/stlc_trace/index.py` | 5 — SQLite indeksi, gereksinim durumu, adlandırılmış sorgular |
| `docker_harness/stlc_trace/delivery.py` | 6 — sonuç paketi, scp teslimi, yeniden deneme, `delivery.json` |
| `docker_harness/stlc_trace/config.py`, `__main__.py`, `__init__.py` | yapılandırma ve komut satırı (`python3 -m stlc_trace …`) |
| `docker_harness/stlc_trace/make_submission.py` | manifest'li gönderim üretici (IFARLAB testleri için ve ASRLab'a örnek olarak) |
| `docker_harness/stlc_trace/acceptance/motion_004_slow.py`, `motion_004_reach.py` | 7, 4 — kabul ve ölçüm testleri |
| `docker_harness/tests/test_contracts.py`, `test_verdict_engine.py`, `test_admission.py`, `test_delivery_index.py` | otomatik testler |
| `user_interface/stlc_trace_ui.py`, `static/js/trace.js`, `static/css/trace.css` | 5 — İzlenebilirlik sekmesi (salt-okunur) |
| `~/stlc_runs/acceptance/` (`stlc_trace.json`, `inbox/requirements.json`, `measure_parallel.sh`, `runs/`) | 4, 7 — IFARLAB kabul arşivi ve ölçüm betiği |

### Değişen dosyalar

| Dosya | Değişiklik |
|---|---|
| `docker_harness/twins/run_test.sh` | Akışın sırası: `prepare` (kabul, `run_id`) → twin seçimi (aynı) → `evidence-start` → container (`stlc-twinN-<run_id>`, junit ve zamanlama eklentisi) → `finalize`. REJECTED = exit 65; aynı gönderim tekrar gelirse yeniden koşmuyor; SSH koparsa (SIGHUP) koşu sürüyor; Ctrl+C testi panel gibi SIGINT ile durduruyor. `<dosya>.twinN.log` kalktı |
| `user_interface/stlc_twins.py` | GStreamer pencere yakalama kaldırıldı. Yerine twin'in web kamerası geldi (gz-transport, 960×540, 10 fps, `/stream/twin_camera`). GUI penceresi açma eklendi: görev çubuğunda küçültülmüş "twinN — Gazebo", RAM kontrolü, en fazla 4 pencere (`/api/stlc/gui`). Koşan test ve son sonuç artık `runs/<run_id>/`'dan okunuyor (eski log'lar da hâlâ okunuyor); Run tests manifest'li dosyaları da görüyor ve kararı gösteriyor |
| `user_interface/static/js/stlc.js`, `static/css/stlc.css`, `templates/index.html` | Kamera, GUI düğmeleri, karar rozetleri; İzlenebilirlik sekmesi görünümü; karşılama rehberinde yeni sekme |
| `user_interface/app.py` | `stlc_trace_ui` blueprint'i (2 satır) |
| `user_interface/static/js/analytics.js` | `TABS` listesine `trace` ve sekme geçişi |

Diğer sekmelere ve `twins.sh`'a dokunulmadı.

### Görev özetleri

1. **Şemalar ve vektörler.** 6 şema, junit eşlemesi, `rule_set_version` 1.0 ve 17 vektör hazır. Şemalar örnekleri
   kabul ediyor; eksik alan, yanlış tip, bilinmeyen operatör, kısa hash ve `unavailable` + sayı değer içeren
   dosyaları reddediyor.
2. **Karar motoru.** Görev belgesindeki sırayı ve öncelikleri uyguluyor. İlk kabul testinin özeti alan alan
   tasarım belgesindeki örnekle aynı. Belgede istenen 15 durumun hepsi testlerde var (Bölüm 6).
3. **Kabul, arşiv, adlandırma.** Kabul 6 kontrolün hepsini ve bir güvenlik kontrolünü yapıyor. Kabul edilen
   gönderim `runs/<run_id>/`'a alınıyor. Aynı `submission_id` ile aynı kodun tekrar gelmesi yeni koşu başlatmıyor;
   önceki deneme exit 3/64 ile hiç başlamadıysa yeniden koşuluyor. Aynı id farklı kodla gelirse REJECTED.
   Manifest'siz `exec-<uuid>.py` dosyaları eskisi gibi koşuyor ve "manifest yok" olarak kaydediliyor.
4. **Kanıt ve metrikler.** Kanıt container dışında, twin'in domain'inde ve partition'ında kaydediliyor. Ölçülemeyen
   metrik `null` + `unavailable` olarak yazılıyor. Kayıt eksikse kısmi kanıt korunuyor, `evidence_complete=false`
   oluyor ve karar INCONCLUSIVE çıkıyor.
5. **Arşiv, indeks, panel.** Koşu klasörü, SHA256SUMS, arşivden yeniden kurulabilen SQLite indeksi ve İzlenebilirlik
   sekmesi hazır. Sekme gereksinim × test case matrisini, gerekçeleri, kontrolleri, kanıt bağlantılarını, modeli ve
   kimlikleri gösteriyor.
6. **Sonuç paketi.** `<submission_id>__<run_id>.result.tar` üretiliyor (`result.json`, `verdict.json`,
   `metrics.json`, `junit.xml`). `robot.mcap` IFARLAB'da kalıyor; yolu ve sha256'sı `result.json`'da. Teslim
   ayarlanabilir; ASRLab gelen kutusu henüz olmadığı için paket yerel çıkış klasöründe ve durum `pending`. Başarısız
   teslim sınırlı sayıda yeniden deneniyor; tekrar teslim testi asla yeniden koşturmuyor.
7. **Gerçek twin kabul testi.** Beklendiği gibi FAIL (Bölüm 6.2).
8. **Twin izleme.** Kamera önizlemesi ve görev çubuğuna küçültülen GUI pencereleri hazır; maliyetleri ölçüldü
   (Bölüm 7). GStreamer ile ekran yakalama kaldırıldı.

---

## 3. Şemalar, vektörler, karar kuralları

Ayrıntı `docker_harness/contracts/README.md` içinde. Özet:

**Test case kararı (sırayla)**
0. Reset sorunu (`failed` / `stack_down` / `timeout`) → **FAIL**.
1. Geçersizlik → **INCONCLUSIVE**. Sebepleri: exit 3/64; kanıt eksik; `rtf_min` yok ya da 0,7'nin altında; bir
   kontrolün metriği ölçülemedi (özellikle `collision_count`); birim uyuşmazlığı.
2. Kod kalitesi `fail` → **FAIL**.
3. Genel kurallar: çarpışma yok; konum, hız ve ivme limiti aşılmadı; sahne temiz; reset başarılı.
4. Beklenen sonuç: `reach` → tolerans içinde ulaşıldı; `reject` → reddedildi, sebep beklenenle aynı ve robot
   hareket etmedi.
5. Kabul kriterleri.
6. Assert × robot karşılaştırması; ikisi farklıysa `contradiction`.

**Gereksinim kararı.** Her test case'in son koşusuna bakılır. Öncelik:
NOT_COVERED → STALE > FAIL > NOT_VERIFIED > PASS.

**Uydurmadığım ama yorumladığım noktalar** (görev belgesindeki "varsayımını yaz" kuralı gereği):

| # | Varsayım / yorum | Neden |
|---|---|---|
| V1 | Reset sorunu, geçerlilik sorunuyla birlikte olsa bile FAIL sayılıyor | Karar 14 "INCONCLUSIVE sayılmaz" diyor; görev belgesindeki sıra ise önce geçerliliği koyuyor. Karar 14 esas alındı |
| V2 | Ek metrikler: `reset_ok` (bool), `position_limit_violation_count`, `rail_path_length_m`, `final_rail_error_m` | "Limit aşılmadı" ve "reset başarılı" kurallarını mevcut operatörlerle (`==`, `<=`) yazabilmek için. Hepsi birim sonekli ve `METRICS` listesinde |
| V3 | `trajectory_duration_s` = test penceresinde UR eklemlerinin ilk hareketinden son hareketine kadar geçen süre (0,3 sn'den kısa duraklar birleştirilir) | Testte birden çok hareket olabiliyor; "robot gerçekte ne yaptı" sorusunun cevabı. Planlanan süre ayrıca `trajectory_planned_s` |
| V4 | `rejection_reason`: hedef sözleşme limitleri dışındaysa `joint_limit`; değilse MoveIt hata koduna göre (`TIMED_OUT` → `planning_timeout`, `GOAL_IN_COLLISION`, `START_STATE_*`, `INVALID_*`, diğerleri → `planning_failed`); robot hareket ettiyse `not_rejected` | move_group sebebi `/rosout`'a yazmıyor (ölçüldü) |
| V5 | `rtf_min` kaynağı Gazebo `/world/ifarlab/stats`; pencere test oturumu (pytest başından sonuna) | Tasarım belgesi kaynağı "Gazebo istatistikleri" olarak tanımlıyor; ROS `/clock` bazı twin'lerde gelmiyor |
| V6 | Test case FAIL ise ona bağlı **bütün** gereksinimler FAIL oluyor (Görev 7'de FR-010 de FAIL oldu) | Gereksinim kararı test case kararından türetiliyor (tasarım 5) |
| V7 | Aynı `test_case_id` sonraki bir gönderimde başka gereksinimlere bağlanırsa son manifest geçerli olur | "Son koşu" kuralının sonucu. ASRLab'ın bir test case'in gereksinim bağını değiştirmemesi önerilir |
| V8 | REJECTED gönderimler kapsamaya sayılmıyor | Koşulmadılar; ölçüm yok |
| V9 | REJECTED için `run_test.sh` exit code'u **65** | 0/1/2/5/124/130 test, 3/64 altyapı kodlarıyla çakışmıyor |
| V10 | Güncel gereksinim listesinin yeri `~/stlc_runs/requirements.json` (ASRLab testlerin yanına koyar); gelen her sürüm `~/stlc_runs/requirements/` altına değiştirilemez kopya olarak alınıyor | Belgede yol verilmemişti; yapılandırılabilir (`requirements_path`) |
| V11 | `delivery.json` arşivde üzerine yazılabilen tek dosya (teslim durumu); her değişiklik `delivery.jsonl`'a da ekleniyor; ikisi de SHA256SUMS'ta yok | Görev belgesi `delivery.json`'da durum değişimini istiyor; durum bir kanıt değil |
| V12 | Manifest'siz eski koşularda karar `null` (karar verilmez), robot kontrolleri yine kaydedilir | Gereksinim bağı yok |

---

## 4. Bir koşunun yaşam döngüsü ve koşu klasörü

```
ASRLab: scp <sid>__<tc>[+N]__<kısa>.py + .manifest.json (+ requirements.json) -> ~/stlc_runs/
        ssh ifarlab ".../twins/run_test.sh ~/stlc_runs/<sid>__<tc>__<kısa>.py"
run_test.sh
  1 prepare    admission.admit(): şema, hash, AST <-> manifest, dosya adı, gereksinimler, sözleşme,
               validator, güvenlik kontrolü
               REJECTED -> rejected/<sid>__<zaman>/admission.json, exit 65 (koşulmaz)
               aynı gönderim -> önceki koşunun karar satırları, aynı exit code
               ACCEPTED -> run_id (R-YYYYMMDD-NNNN), runs/<run_id>/{code.py, manifest.json,
                           requirements.json, admission.json}
  2 twin       boş + sağlıklı twin, /run/lock/stlc-twinN.lock (değişmedi); 30 dk'da yoksa exit 3 -> INCONCLUSIVE
  3 evidence   container dışında, domain 10+N / partition twinN:
               ros2 bag record -s mcap | collision_monitor.py | gz_stats_recorder.py   (hazır olana dek bekler)
  4 container  stlc-twinN-<run_id>: pytest (+ --junitxml, -p stlc_timing), en fazla 600 sn; reset_home.py
  5 finalize   kayıtları durdur -> env.json, robot.mcap, collisions.jsonl, gz_stats.jsonl, junit.xml,
               timing.json, harness.log -> metrics.json -> verdict.json -> result.json + .result.tar
               -> SHA256SUMS -> indeks -> delivery.json (pending) -> teslim işçisi (arka planda)
  6            reset sorunu varsa twin yeniden başlatılır (değişmedi); exit = container'ın exit code'u
```

`runs/<run_id>/` (hepsi salt-okunur ve bir kez yazılır; `delivery.json` / `delivery.jsonl` hariç):

| Dosya | İçerik |
|---|---|
| `manifest.json`, `code.py`, `requirements.json`, `admission.json` | gelen gönderim (özgün dosya adı `manifest.original_filename`) |
| `env.json` | twin, domain, partition, container, image digest'i, 11 dosyanın sha256'sı, zamanlar, exit code, kanıt durumu |
| `robot.mcap`, `robot_metadata.yaml` | 18 topic'in kaydı |
| `collisions.jsonl`, `gz_stats.jsonl` | MoveIt geçerlilik cevapları, Gazebo istatistikleri |
| `junit.xml`, `timing.json`, `harness.log` | testin kendi sonucu, test pencereleri, container çıktısı |
| `metrics.json`, `run_meta.json`, `verdict.json` | ölçümler, karar motoru girdisi, karar |
| `result.json`, `<sid>__<run_id>.result.tar` | ASRLab'a giden özet ve paket |
| `recorder.log`, `collision_monitor.log`, `gz_stats_recorder.log` | kayıt bileşenlerinin log'ları |
| `SHA256SUMS` | yukarıdakilerin sha256'sı (`python3 -m stlc_trace verify RUN_ID`) |
| `delivery.json`, `delivery.jsonl` | teslim durumu ve geçmişi |

Kök klasör, gelen kutusu, indeks, çıkış klasörü, gereksinim yolu, kural seti ve teslim hedefi
`~/stlc_runs/stlc_trace.json` ile (ya da `$STLC_TRACE_CONFIG`) değiştirilebilir. Varsayılan kök:
`~/stlc_runs/runs/`.

Komutlar (`cd ~/colcon_ws/src/docker_harness`):

```
python3 -m stlc_trace status            # gereksinimler (kapsama, doğrulama) + son koşular
python3 -m stlc_trace query --list      # adlandırılmış sorgular
python3 -m stlc_trace verify --all      # arşiv bütünlüğü
python3 -m stlc_trace reindex           # indeksi arşivden yeniden kur
python3 -m stlc_trace deliver RUN_ID    # paketi yeniden gönder (testi yeniden koşturmaz)
python3 -m stlc_trace recover           # run_test.sh'ı yarıda ölmüş koşuları kısmi kanıtla kapat
```

---

## 5. SQLite şeması ve örnek sorgular

Dosya: `~/stlc_runs/index.sqlite` (WAL). Tablolar:
- `submissions`: model, sağlayıcı, prompt hash'i, kod kalitesi;
- `runs`;
- `test_cases`;
- `tc_requirements`;
- `checks`;
- `metrics`;
- `evidence`;
- `requirement_sets`, `requirements`;
- `rejections`.

Görünüm `latest_test_cases`: her test case'in son kararlı koşusu.

Gereksinim kararları saklanmıyor. Her sorguda güncel `requirements.json`, güncel sözleşme hash'i ve
`latest_test_cases` üzerinden `verdict_engine.requirement_verdicts()` ile hesaplanıyor; bu yüzden STALE kendiliğinden
çıkıyor.

| Soru | Komut |
|---|---|
| FR-003'ü hangi testler doğruluyor? | `query tests-for-requirement FR-003` |
| TC_014'ü hangi model üretti? | `query model-of-test-case TC_014` |
| MOTION_004'ü hangi koşu çalıştırdı? | `query runs-of-test-case MOTION_004` |
| Hangi gereksinimlerin testi yok? / Hangileri FAIL? | `status` (NOT_COVERED / FAIL satırları) |
| Model X'in testlerinin yüzde kaçı geçti? | `query model-pass-rate` |
| Hangi koşular INCONCLUSIVE? | `query inconclusive-runs` |
| Bir kararın kanıt dosyaları? | `query evidence-of-run R-…` ve `query checks-of-run R-…` |
| Reddedilen gönderimler | `query rejected` |

Örnek (`model-pass-rate`):

```sql
SELECT s.provider, s.model, COUNT(*) AS results, SUM(t.verdict='PASS') AS pass,
       ROUND(100.0 * SUM(t.verdict='PASS') / COUNT(*), 1) AS pass_pct
FROM test_cases t JOIN submissions s ON s.submission_id = t.submission_id
WHERE t.verdict IS NOT NULL GROUP BY s.provider, s.model;
```

---

## 6. Test sonuçları

### 6.1 Otomatik testler (ROS'suz, twin'siz)

`cd ~/colcon_ws/src/docker_harness && python3 -m unittest discover -s tests` → **76 test, hepsi geçti**.
`python3 stlc_trace/verdict_engine.py vectors contracts/vectors` → **17/17**.

| Dosya | Kapsam |
|---|---|
| `test_contracts.py` (16) | şemalar geçerli; vektör ve örnek dosyalar geçiyor; eksik alan, yanlış tip, bilinmeyen operatör, kötü kimlik, kısa hash, `unavailable` + değer reddediliyor |
| `test_verdict_engine.py` (28) | görev belgesindeki 15 durumun hepsi: başarılı trajectory, süre eşiği, tolerans, çarpışma, limit, doğru red, yanlış red sebebi, çelişki, eksik kanıt, reset hatası (stack_down/timeout dahil), altyapı (exit 3), RTF eşiği (ve 0,6 kural seti), STALE (gereksinim ve sözleşme), PASS + INCONCLUSIVE, aynı girdi → aynı çıktı; tipli karşılaştırma |
| `test_admission.py` (24) | geçerli gönderim; yanlış hash; bilinmeyen gereksinim; eksik ve fazla fonksiyon; yinelenen kimlik/fonksiyon; yanlış sözleşme hash'i; set sürümü; dosya adı; isimlendirme kuralı; validator IFARLAB'da; güvenlik kontrolü; REJECTED'in arşivlenip **koşulmadığı** (`run_test.sh` exit 65, twin seçilmeden); tekrar gönderim; exit 3 sonrası yeniden koşu; aynı id farklı kod; eski dosya; `run_id` sırası; bütünlük doğrulaması |
| `test_delivery_index.py` (8) | paket içeriği ve şeması; hedef yokken `pending`; 3 deneme sonra `failed`, aynı dosya, test yeniden koşulmuyor; `sent` → `acknowledged`; indeks soruları; son koşuya göre gereksinim durumu; STALE; arşivden yeniden kurulum |

Bu testlerde sahte (mock) olan tek şey teslimdeki `scp` çağrısıdır. Hiçbiri gerçek robot doğrulaması değildir.

### 6.2 Gerçek twin testleri (ayrı başlık)

Gerçek twin testleri ayrı bir kabul arşivinde tutuldu: `~/stlc_runs/acceptance/` (`STLC_TRACE_CONFIG` ile).
IFARLAB'ın deneme gereksinimleri (`IFARLAB-ACCEPTANCE-2026-11-19`) bu sayede ASRLab'ın gerçek listesine karışmıyor.

| Koşu | Senaryo | Sonuç |
|---|---|---|
| R-20261119-0001 (kabul arşivi) | **Görev 7**: MOTION_004, hız ölçeği 0,03, NFR-001 ≤ 20 sn | **FAIL**. Gerekçe `NFR-001: trajectory_duration_s 57.216 > 20 s`; assertion PASS, robot FAIL, `contradiction: true`; çarpışma 0; son hata 0,0010 rad. `robot.mcap` (35 MB) ve `metrics.json` klasörde; paket üretildi; SHA256SUMS OK; panelde görünüyor |
| geliştirme arşivi | red testi TC_014 (dirsek −3,2 rad) | PASS: `rejection_reason = joint_limit`, robot hareket etmedi |
| geliştirme arşivi | MOTION_004, hız ölçeği 0,05 | FAIL: `trajectory_duration_s 22.822 > 20 s` (planlanan 22,74 s) |
| geliştirme arşivi | manifest'siz `exec-<uuid>.py` | eskisi gibi koştu, "no manifest" olarak kaydedildi |
| geliştirme arşivi | aynı gönderim tekrar | yeni koşu yok, önceki kararlar döndü |
| R-20261119-0002…0033 (kabul arşivi) | **16 paralel** MOTION_004 (2 tur) | 2. tur: 11 PASS, 4 FAIL (yük altında MoveIt plan bulamadı; testin assert'i de kaldı), 1 FAIL (reset `failed`; twin otomatik yeniden başlatıldı); INCONCLUSIVE yok |

Kabul testi 57 sn sürdü; test başına süre sınırı 60 sn. Bu senaryo için hız ölçeği 0,04 daha güvenli olur.

---

## 7. Ölçümler

### Görev 4 — 16 twin, 16 paralel kayıt (MCAP)

| Ölçüm | Değer |
|---|---|
| Süre | 118 sn (16 gönderim aynı anda) |
| Diske yazılan | 544 MB, ortalama ~4,6 MB/s |
| Koşu başına `robot.mcap` | 2,6–34 MB (yalnız red ya da plan hatası: 3–4 MB; ~30 sn hareket: 20–30 MB; 57 sn'lik kabul koşusu: 35 MB) |
| `rtf_min` (Gazebo) | 0,904 – 0,978 |
| Kanıt | 16/16 eksiksiz (`evidence_complete`) |
| Sistem | load en fazla 35 (32 thread), GPU en fazla %39, boş RAM en az ~17,6 GB |
| 1. tur (RTF `/clock`'tan) | 5/16 INCONCLUSIVE `rtf_min unavailable`; sebep ROS köprüsünün `/clock`'u yeni abonelere iletmemesi. Gazebo istatistiklerine geçilince 0 |

**RTF eşiği.** 16 paralel kayıt sürerken en düşük değer 0,90. Hem 0,7 hem 0,6 rahatça sağlanıyor. 0,7 ile devam
önerilir; gerçek zamanlılık bozulursa gene yakalar.

**Disk.** 1000 koşu ≈ 20 GB. 258 GB boş alanla saklama süresine ileride karar verilmeli.

### Görev 8 — kamera ve GUI

| Ölçüm | Değer |
|---|---|
| Web kamerası önizlemesi (1 twin, 960×540, ~9 fps, ~55 KB/kare) | izlenen twin'in cgroup CPU'su %62 → %218 (**+1,5 çekirdek**: kamera abone varken 1920×1080 / 30 Hz render ediyor), panel +%14 CPU, GPU +27 puan. Abone yokken kamera render etmiyor. **16 twin'e önizleme konmamalı**; tek twin seçmeli kalmalı |
| Gazebo GUI (görev çubuğunda küçültülmüş) | GUI başına ~1,6 GB RAM, ~1,3 çekirdek; 2 GUI'de GPU +26 puan, +1,1 GB GPU belleği. Küçültülmüşken de render ediyor |
| xdotool / X11 | Oturum X11 (doğrulandı). Pencere `Iconic` / `_NET_WM_STATE_HIDDEN`; ad `_NET_WM_NAME(UTF8_STRING) = "twin4 — Gazebo"` (xdotool başlığı UTF-8 yazmadığı için ad `xprop` ile yazılıyor). Wayland ya da başsız ortamda pencere olduğu gibi açılıyor ve panel bunu bildiriyor |
| GUI sınırı | varsayılan 4 (`STLC_GUI_MAX`), RAM kontrolü 1,5 GB + 4 GB pay (`STLC_GUI_RAM_RESERVE_GB`) |

GStreamer ile ekran yakalama kaldırıldı. Kamera görüntüsü hücrenin tamamını ve robotun hareketini gösteriyor; bu
ekran görüntüleriyle doğrulandı. Kaldırma kararını sizin de onaylamanız iyi olur. Eski kod, özgün dosyalar
klasöründe duruyor.

---

## 8. Kalan sınırlamalar ve açık konular

Görev belgesinde atıf yapılan "Bölüm 4" yok (3'ten 5'e geçiyor). Açık konular tasarım belgesinin 8. bölümünden
alındı.

| Konu | Durum |
|---|---|
| ASRLab'ın manifest ve `requirements.json` üretmesi | ASRLab tarafında. Şemalar, örnekler, `verdict_engine.py`, vektörler ve `make_submission.py` onlara verilebilir. `~/stlc_runs/requirements.json` gelene kadar manifest'li gönderimler "current requirements.json unavailable" ile REJECTED olur |
| ASRLab gelen kutusu (OpenSSH Server, kısıtlı hesap) | Kurulmadı. `delivery` ayarı boş; paketler `~/stlc_runs/outbox/`'ta `pending`. Adres belli olunca `stlc_trace.json`'a `delivery.host/user/identity_file/remote_dir` yazılıp `deliver RUN_ID` ile bekleyenler gönderilebilir |
| Gereksinim PASS için hepsi mi, oran mı? | **Hepsi** uygulandı (tasarımın önerisi) |
| Robotik eşikler nereden? | Genel kurallar kural setinden, özel eşikler gereksinimden, tolerans manifest'ten (tasarımın önerisi) |
| Sözleşme hash'i tutmayan gönderim | **Red** uygulandı. Tasarımdaki "geçiş döneminde uyarıyla koşulabilir" seçeneği uygulanmadı |
| Nihai kararı kim onaylar? | Açık. İndekste onay alanı yok |
| RTF eşiği 0,6 / 0,7 | Ölçüldü (en düşük 0,90); 0,7 önerilir |
| Test case önekleri | ASRLab verecek. Kod `<ÖNEK>_NNN` biçiminde her öneki kabul ediyor |
| ROS köprüsü `/clock` sorunu (4/16 twin) | Twin tarafında **açık**: `ros_gz_bridge` yeni abonelere `/clock` iletmiyor. Muhtemelen 16 twin aynı anda açılırken DDS keşfi. Daha önce görülen yanlış "NO SIM" ile aynı aile olabilir; bu ölçümde panel 16/16 READY gösterdi. RTF artık ondan bağımsız |
| Yük altında plan hataları | 16 paralel koşuda 4 MOTION_004 plan bulamadı (tek koşu kuralı gereği tekrar yok). Hareket testlerinde planlama süresinin artırılması ya da eşzamanlılığın düşürülmesi değerlendirilmeli |
| Validator'ın dinamik import açığı | IFARLAB kabulünde kapatıldı. ASRLab'daki ön filtrede hâlâ var; validator'a eklenirse sözleşme hash'leri güncellenmeli |
| Kawasaki / AGV / konveyör | Kaydediliyor, karar kurallarında yok; reset onları da home'a almıyor |
| Gazebo temas sensörü | Kullanılmıyor (Karar 11) |
| GitHub | Yeni dosyaların hiçbiri GitHub'da değil; `src` yeniden klonlanırsa silinir. Gönderilmeli |
| Kamera önizlemesinin tabloya eklenmesi | Ölçüme göre önerilmez (twin başına +1,5 çekirdek) |
