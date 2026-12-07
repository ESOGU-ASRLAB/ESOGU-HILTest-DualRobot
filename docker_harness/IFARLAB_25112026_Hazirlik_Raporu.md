# IFARLAB — ortak test hazırlık raporu (25 Kasım 2026, L1–L8)

**Sınırlar korundu.**
- Gerçek robota ve domain 0'a dokunulmadı; domain 0'da hiçbir komut çalıştırılmadı.
- SUT değişmedi.
- Push yok; her iş ayrı yerel commit.

**Kapanış durumu.** Twin'ler, container'lar, dağıtıcılar ve panel kapalı. Yalnız günlük altın koşu zamanlayıcısı kurulu ve etkin; twin açmaz.

## 1. Özet

| | İş | Sonuç | Commit |
|---|---|---|---|
| L1 | Yedek | Yedek artık kimlik kayıt defterini (SQLite online backup) ve üretim kökünü (runs, submissions, rejected, outbox, records, requirements, twin_config, SUT arşivleri) içeriyor. Açma denemesinde sayaçlar canlıdakiyle aynı | D `1b217d3` |
| L2 | Panel ve domain 0 | `app.py`'nin domain 0'a ne yaptığı bulundu (Bölüm 2.2). Varsayılan kip artık `stlc`: domain 0'a hiçbir şey açılmıyor. Gerçek robot sekmeleri `--real-robot` ile açılıyor. Kamera ve GUI düğmesinin ekran görüntüleri alındı | U `a26dff8` |
| L3 | Altın koşu zamanlayıcısı | `stlc-golden.timer` her gün 08:30'da. Havuz kapalıysa atlıyor ve kaydediyor; havuzu kendisi açmıyor. İki durum da denendi | D `c807fd2` |
| L4 | SSH, IFARLAB tarafı | Teslim anahtar çifti üretildi; `stlc` hesabı betiği 192.168.3.90 ile hazır (ASRLab'ın anahtarı gelince açılacak); teslim yapılandırmasında yer tutucular var | D `c077efb` |
| L5 | SUT sürüm paketleri | `~/stlc_runs/sut_dist/IFARLAB-QC-{1.0.0,1.1.0,1.2.0}.sut.tar` (her biri 446 MB, deterministik). 1.1.0 enjekte hatalı diye işaretli. Üretim köküne kaydedildi ve derlendi. Sözleşme paketi 1.2.2 | D `7de0500` |
| L6 | `trace preflight` | 10 kalem tek tabloda; eksik kalem kırmızı ve sebebiyle; hazır değilse exit 1 | D `ac10523` |
| L7 | Ortak test kılavuzu | `docker_harness/ORTAK_TEST_KILAVUZU.md` | D `de057e5` |
| L8 | Rapor | Bu belge ve `.docx` | D (bu commit) |

D = `docker_harness`, U = `user_interface` (yerel depolar). Otomatik testler: **210 test, hepsi geçti** (mock/birim; Bölüm 9).

## 2. Her iş için yapılanlar

### L1 — Yedek

`tools/stlc_backup.sh` genişletildi.

- **Kimlik kayıt defteri.** `~/stlc_runs/.ids/ids.sqlite`, SQLite'ın çevrimiçi yedekleme yöntemiyle (`sqlite3.Connection.backup`) kopyalanıyor. Kullanımdayken bile tutarlı bir anlık görüntü alınır. Üretim kuyruğu ve indeksi de aynı yöntemle alınıyor.
- **Üretim kökü.** `runs` (`.work` hariç), `submissions`, `rejected`, `outbox`, `records`, `requirements`, `twin_config`, `requirements.json`, `stlc_trace.json`.
- **SUT deposu.** `sut_release.json`, kaynak arşivi ve `install.json` alınıyor. Derleme çıktıları (`src/`, `build/`, `install/`) yeniden üretilebildiği için alınmıyor.
- **Açma denemesi.** Her yedek açılıyor. İki deponun git geçmişi ve kayıt defterinin sayaçları canlıdakiyle karşılaştırılıyor; fark varsa betik hata verir.

Son deneme (`stlc_20261125_1308_L1_uretim.tgz`, 1,3 GB, sha256 `e4e655b6…`):

```
production root in backup: stlc_runs/runs stlc_runs/submissions stlc_runs/rejected stlc_runs/outbox stlc_runs/records stlc_runs/requirements stlc_runs/twin_config stlc_runs/requirements.json stlc_runs/stlc_trace.json; SUT store files: 9
id registry in backup: 7 counters, same as live
  run        20261119   max 0033 (33 ids)
  run        20261123   max 0115 (115 ids)
  run        20261124   max 0016 (16 ids)
  run        20261125   max 8037 (38 ids)
  submission 2026-11-23 max 0040 (16 ids)
  submission 2026-11-24 max 9002 (5 ids)
  submission 2026-11-25 max 0001 (1 ids)
```

Yedeğin büyük kısmı üç SUT kaynak arşividir (3 × 426 MB).

### L2 — Panel ve domain 0

#### 2.2 Bulgular: `app.py` domain 0'a neyi, ne zaman yapıyor

Değişiklikten önceki durum, kod ve süreç ortamı incelenerek. Süreç `ROS_DOMAIN_ID` tanımsız başlatıldığında ROS varsayılanı **domain 0**'dır.

| Ne | Konu / kaynak | Ne zaman | Yön |
|---|---|---|---|
| `UseCaseBroadcaster` (düğüm `dashboard_use_case_publisher`) | `/testbed/use_case`, `/testbed/run_id` (`std_msgs/String`, TRANSIENT_LOCAL, RELIABLE) | **Açılışta**, `main()` → `use_case_pub.start()`: ilk değer `IDLE` hemen yayınlanır. Sonra her senaryo başlangıcı ve bitişinde. Kafka köprüsü bunları dinleyip veriyi etiketler | **yayın** |
| `JointStateCollector` (`dashboard_joint_listener`) | `/joint_states`, `/sim/joint_states` | Açılışta | abone |
| `AnomalyCollector` (`dashboard_anomaly_listener`) | `…/detail`, `…/detected`, `…/warning`, `…/score` | Açılışta | abone |
| `CameraStreamer` | Gazebo `/web_camera/image` (gz-transport, **varsayılan bölüm**, HIL yığınının Gazebo'su); gerçek kamera (RTSP / RViz pencere yakalama) | Açılışta | okuma |
| `ScenarioManager` | Gerçek robot yığınını başlatan launch süreçleri, RTDE kaydedici, Kafka→ES | Kullanıcı senaryo başlatınca (Socket.IO `start_scenario`) | süreç başlatma |
| `free_move` (`dashboard_free_move_<kol>`) | `move_group` servisleri (planlama sahnesi, IK, geçerlilik), yürütme | Senaryo içinde, kullanıcı onayıyla | istemci / yürütme |
| `check_ros2_health` (`/api/health`) | `ros2` CLI alt süreci | Sayfa yoklayınca | grafik okuma |
| STLC sekmesi (`stlc_twins.py`) | Twin'ler gz-transport bölümü `twinN` + systemd/docker/dosyalar | Açılışta | **ROS katılımcısı yok** |
| İzlenebilirlik sekmesi (`stlc_trace_ui.py`) | Yalnız arşiv dosyaları ve SQLite | İstek üzerine | **ROS yok** |

#### 2.3 Değişiklik (U `a26dff8`)

- **Varsayılan kip `stlc`.** `python3 app.py` yalnız STLC ve İzlenebilirlik sekmelerini açar. Gerçek robot sekmeleri (Dashboard, Data Analytics, Anomaly Detection, Free Move) **`python3 app.py --real-robot`** (ya da `DASHBOARD_MODE=real`) ile açılır.
- **`stlc` kipinde kapatılanlar.**
  - `UseCaseBroadcaster`, `JointStateCollector`, `AnomalyCollector`, `CameraStreamer` ve senaryolar hiç başlamaz.
  - Gerçek robot HTTP uçları 404 döner (`/api/status`, `/api/health`, ES, Free Move, kameralar …).
  - Socket.IO bağlantısı sunucuda reddedilir: "Connection rejected by server".
- **Ek önlem.** `stlc` kipinde süreç, rclpy yüklenemeden önce `ROS_DOMAIN_ID=99` ve `ROS_LOCALHOST_ONLY=1`'e alınır. Yanlışlıkla bir katılımcı açılsa bile domain 0'a katılamaz.
- **Operatör için önemli.** Gerçek robotla çalışırken panel artık **`--real-robot` ile başlatılmalıdır**. README'ye yazıldı.

#### 2.4 Doğrulama (domain 0'da komut çalıştırılmadan)

Panel `stlc` kipinde açıldı (pid 72213) ve süreç incelendi:
- **Yüklenen kütüphaneler.** `/proc/<pid>/maps` içinde `librcl`, `librmw`, `_rclpy`, `fastrtps`, `cyclonedds` yok (0 eşleşme). Yalnız `libgz-transport13` yüklü. ROS katılımcısı açılması mümkün değil.
- **UDP soketleri.** Sürecin UDP soketlerinde DDS domain 0 portu (7400–7411) yok. 10317 ve 10318 gz-transport keşif portları.
- **Uç noktalar.** `/` 200, `/api/stlc/twins` 200, `/api/trace/overview` 200, `/api/status` 404, `/api/health` 404. Socket.IO isim alanı bağlantısı reddedildi.
- **Görünen sekmeler.** Tarayıcıda (headless Chrome, DevTools protokolü) yalnız `tab-btn-stlc` ve `tab-btn-trace` görünüyor. Sayfada "stlc mode: real-robot tabs off" notu var.
- **Süreç ortamı.** `/proc/<pid>/environ` sürecin başlatıldığı ortamı gösterir: `ROS_LOCALHOST_ONLY=0`, `ROS_DOMAIN_ID` tanımsız. Domain 99 ayarı süreç içinde (`os.environ`) yapılıyor; rclpy hiç yüklenmediği için bu değer zaten kullanılmadı.

**Ekran görüntüleri** (`~/stlc_runs/k_20261124/panel/`; panel `stlc` kipinde, 2 twin, SUT 1.2.0):
- `stlc_sekmesi.png`: STLC sekmesi, twin tablosu.
- `stlc_kamera_twin1.png`: "Watch" ile twin1'in `web_camera` görüntüsü (960×540 MJPEG).
- `stlc_gui_dugmesi_twin1.png`: GUI düğmesine basıldıktan sonra twin1 satırında "Show ✕".
- `stlc_gui_twin1_gazebo_penceresi.png`: açılan "twin1 — Gazebo" penceresi (`gz sim -g`, `GZ_PARTITION=twin1`), X penceresi yakalaması. GUI sonra panelden kapatıldı.

### L3 — Günlük altın koşu zamanlayıcısı (D `c807fd2`)

- **Dosyalar.**
  - `twins/golden_daily.sh`;
  - `twins/stlc-golden.service` (oneshot) ve `twins/stlc-golden.timer` (her gün 08:30, `Persistent=false`);
  - kurulum betiği `twins/install_golden_timer.sh` (kaldırmak için `--remove`).
- **Kurulu ve etkin.** Bir sonraki çalışma 2026-11-26 08:30.
- **Davranış.** Betik yalnız `twin@N` birimlerinin durumunu okur, **havuzu açmaz**.
  - Çalışan twin yoksa `~/stlc_runs/twin_health/daily.jsonl`'a `{"action": "skipped", "reason": "twin pool is off …"}` yazar.
  - Varsa yalnız çalışan twin'lerde altın koşu yapar ve sonucu aynı dosyaya yazar.
- **Deneme.**
  - Havuz açıkken (2 twin): `R-20261125-8036`, `R-20261125-8037`, ikisi OK. Kimlikler ortak sayaçtan geldi, 8035'ten devam etti.
  - Havuz kapalıyken: `skipped` kaydı yazıldı.
- **Ayar.** `~/.config/stlc/golden.env`. Altın koşu kodunun kaynağı şimdilik `k_20261124` arşivi, çünkü üretim kökünde henüz kabul edilmiş bir REF_001 koşusu yok (varsayım A4).

### L4 — SSH'ın IFARLAB tarafı (D `c077efb`)

- **Teslim anahtar çifti.** `~/.ssh/stlc_delivery_ed25519` (+ `.pub`, mod 600). Yalnız ASRLab'a sonuç teslimi için. Parola yok, çünkü teslim otomatik; kısıtlama ASRLab tarafındaki hesapta yapılmalı (`restrict,from="192.168.3.10"`). **Public key Bölüm 3'te.**
- **`stlc` hesabı.**
  - `inbox/stlc_account.env`: `ASRLAB_IP=192.168.3.90`, `ASRLAB_PUBKEY_FILE=~/stlc_keys/asrlab_submit.pub`.
  - `inbox/open_stlc_account.sh`: anahtar yoksa "WAITING" yazar, hiçbir şeyi değiştirmez (exit 3). Anahtar o yola konunca `inbox/open_stlc_account.sh --apply` hesabı açar. Onayın kayıtlı (25 Kasım).
  - Hesap **açılmadı**: anahtar yok.
- **Teslim yapılandırması.** Üretim kökünün yapılandırması `~/stlc_runs/stlc_trace.json`, `delivery` bölümü:
  - **Yer tutucular:** `host: "<ASRLAB_INBOX_HOST>"`, `user: "<ASRLAB_INBOX_USER>"`, `remote_dir: "<ASRLAB_INBOX_DIR>"`. Adres gelince yalnız bunlar değişir.
  - **Sabit değerler:** `port: 22`, `identity_file: "~/.ssh/stlc_delivery_ed25519"`, `sftp_mode: true`.
  - Yer tutucu `<…>` "yapılandırılmamış" sayılır: paketler `outbox`'ta bekler, `scp` denenmez (testli).

### L5 — SUT sürüm paketleri (D `7de0500`)

- **Paketleyici.** `tools/build_sut_dist.py`, her sürüm için deterministik bir tar üretir. İçerik:
  - kaynak arşivi (yalnız A grubu: 10 SUT paketi);
  - `sut_release.json` (`kind: release`, `previous_version`, `fixes`, `notes`);
  - `requirements.json` (QCR-2026-11-24);
  - `README.md`;
  - `SHA256SUMS`.
- **Upstream fork'lar arşivde yok.** Yalnız hash referansı olarak `sut_release.json` → `packages[role = pinned_dependency]` içindeler: `gz_ros2_control`, `ros_gz_sim`, `ros_gz_bridge`, `ros_gz_interfaces`.
- **Bayt uyumu.** Kaynak arşivlerinin baytları IFARLAB'da kayıtlı sürümlerle aynı (aynı `source_sha256`). İki kez üretildi, aynı bayt. Her pakette `sha256sum -c` geçti ve `sut_release.json` şemaya uygun.
- **1.1.0'ın işareti.** Enjekte hatalı olduğu hem `sut_release.json` → `notes` alanında ("INJECTED FAULT …") hem de README'de yazılı.
- **Şema değişikliği.** Not alanı için `sut_release` şemasına isteğe bağlı `notes` eklendi. Sözleşme paketi **1.2.2** oldu: sha256 `68210b61c9f119cc1239046f04128b0a21e14bddc15bcd8c1bc9a757b56d6fdf`, 53/53 vektör paketin içinde geçti. Motor, kural seti, vektörler ve robot sözleşmesi değişmedi.
- **Boyut.** Her paket 446,0 MB. Arşivin büyük kısmı `ur_description` (sıkıştırmasız 675 MB; bütün UR modellerinin mesh'leri) ve `mobile_manipulator_description` (287 MB). İnceltme yalnız öneri olarak yazıldı; SUT değişmedi.
- **Üretim kökü kuruldu.** Bu paketler QC ekibinin yayını olarak üretim SUT deposuna kaydedildi (`~/stlc_runs/sut`) ve derlendi (her biri ~17 s).
  - twin_config: TWIN-1.0.1 (`537e4ef8…`), TWIN-1.1.1 (`f510c3be…`), TWIN-1.2.1 (`537e4ef8…`). Deneme arşivindekilerle aynı hash; GOLD-1 doğrulaması burada da geçerli.
  - Geçerli QCR seti `~/stlc_runs/requirements.json`: QCR-2026-11-24.

### L6 — `trace preflight` (D `ac10523`)

`python3 -m stlc_trace preflight` argümansız çağrılınca sistem ön kontrolünü yapar. `RUN_ID TWIN` ile koşu başına ön kontrol eskisi gibi çalışır. Seçenekler: `--json`, `--no-color`.

- **Kalemler (10).** Twin havuzu ve sağlığı, altın koşuların geçerliliği, onaylı sözleşmenin sha256'sı, twin_config'lerin doğrulanması, kimlik kayıt defteri, üretim kökü, teslim yapılandırması, `stlc` hesabı, kayıtlı SUT sürümleri, geçerli QCR seti.
- **Çıktı.** FAIL kırmızı, WARN sarı, OK yeşil; her satırda sebep. Hazır değilse exit 1.
- **Yalnız okur.** Twin açmaz, derlemez, hiçbir şey göndermez.

Çıktı: Bölüm 5.

### L7 — Ortak test kılavuzu (D `de057e5`)

`docker_harness/ORTAK_TEST_KILAVUZU.md`. Her adım için dört şey yazılı: IFARLAB'da ne yapılacağı, hangi komut ve panel yeriyle izleneceği, beklenen sonuç, başarısızlıkta ne yapılacağı. Adımlar:
- ön kontrol;
- AT-01;
- AT-05 (eski `contract_sha256 580d1637…`);
- AT-02 (1.1.0 → regresyon, FAIL ve gerileme → 1.2.0 PASS);
- mutant isteği ve sonucu;
- aynı paketin iki kez gönderilmesi;
- sonuçların SSH ile ASRLab'a ulaşması;
- kapanış.

## 3. IFARLAB'ın teslim public key'i

ASRLab gelen kutusu buna göre kurulacak. Önerilen `authorized_keys` satırı: `restrict,from="192.168.3.10" <anahtar>`, yalnız SFTP.

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA5t1snif7jC7sg1mpciBwgrYuRYQvoa5uyuACj6yRVq ifarlab-stlc-delivery@192.168.3.10 (2026-11-25; STLC result delivery only)
```

Parmak izi: `SHA256:3VQihQIqSUaGDQYyZThz3VbzWqk8inlP/sSKEYInEjs` (ED25519).

## 4. SUT paketlerinin sha256 listesi (`~/stlc_runs/sut_dist/`)

Her paket deterministik bir tar arşividir. Kaynak arşivinin baytları IFARLAB'da kayıtlı sürümle aynıdır.

**SUT 1.1.0 enjekte hatalı bir sürümdür** (AT-02 gösterimi): UR10e eklem hız limitleri yarıya indirildi.

#### IFARLAB-QC-1.0.0.sut.tar

- **Paket sha256:** `8a612713dd65ea5cfd13f7aafca0701fee2257e9705709a491e34c7544373f0a`
- **Boyut:** 445,982,720 bayt (446.0 MB)
- **SUT:** IFARLAB-QC 1.0.0; `previous_version: None`; `fixes: []`

| Dosya | Boyut (bayt) | sha256 |
|---|---|---|
| `IFARLAB-QC-1.0.0.src.tar.gz` | 445,962,584 | `61f3a5adbf422d3c3d07e83bbcaa729c90c7ac217e18843530d5f5f5b273c439` |
| `README.md` | 1,221 | `2e410b118ae01719c326cd2a111b8cb13e08611e73bfd8a2c84c01c9105cfe84` |
| `SHA256SUMS` | 337 | `add7743b363211f09b89c18e281238741e0b39f36cd95f44fc971287c4eede9c` |
| `requirements.json` | 1,046 | `eba3604eae38b6da463e8c0100077cc986a18d10cd374e487354e786afa05270` |
| `sut_release.json` | 3,254 | `dbcc60665c8b4caad986e887ac996cd301b15d794cfca01cf52e86c28645b086` |

### IFARLAB-QC-1.1.0.sut.tar

- **Paket sha256:** `627025d7a675d8a1e5630399b7ef5bf519330d05ec677b7436c2b9bc8461126d`
- **Boyut:** 445,982,720 bayt (446.0 MB)
- **SUT:** IFARLAB-QC 1.1.0; `previous_version: 1.0.0`; `fixes: []`

| Dosya | Boyut (bayt) | sha256 |
|---|---|---|
| `IFARLAB-QC-1.1.0.src.tar.gz` | 445,962,384 | `50df31813ce67cefe5bce7a2d782f951a19841014a6f055c16dc3611bb52df5c` |
| `README.md` | 1,523 | `e181ce6fb3354e402fc29b9d1b674ff46615ea8aa3400199549fa3dc15d34ac4` |
| `SHA256SUMS` | 337 | `141537a86d3315cd5afdf2a6330347bb4984b567e4156841fbee7e508be5c994` |
| `requirements.json` | 1,046 | `eba3604eae38b6da463e8c0100077cc986a18d10cd374e487354e786afa05270` |
| `sut_release.json` | 3,444 | `b1a98c2375e8a7fcb84ecf5c711904d1065ea0849f19eba4c624b4ef9e93cfa8` |

### IFARLAB-QC-1.2.0.sut.tar

- **Paket sha256:** `0a3adf7df7b64623522af5f893c2e278c4e8d94f294427b5d737e5bf9f12a66e`
- **Boyut:** 445,982,720 bayt (446.0 MB)
- **SUT:** IFARLAB-QC 1.2.0; `previous_version: 1.1.0`; `fixes: ["D-2026-0001"]`

| Dosya | Boyut (bayt) | sha256 |
|---|---|---|
| `IFARLAB-QC-1.2.0.src.tar.gz` | 445,962,584 | `61f3a5adbf422d3c3d07e83bbcaa729c90c7ac217e18843530d5f5f5b273c439` |
| `README.md` | 1,464 | `cfa2e1eae454eaf1da658ae6f918d1ea4fa559a63539e9ae9b5d9c633d4e98af` |
| `SHA256SUMS` | 337 | `781ef24a511352d9a8a8d1ee362afcab18aa682c4dabf6506df1accb5c11dcce` |
| `requirements.json` | 1,046 | `eba3604eae38b6da463e8c0100077cc986a18d10cd374e487354e786afa05270` |
| `sut_release.json` | 3,452 | `9e9e8db729830ee90a2485f8bceed6b4995c9049d0fa54117de3bb443e68e361` |

## 5. `trace preflight` çıktısı (25 Kasım 13:08; üretim kökü, 16 twin açık, SUT 1.0.0)

```
#   item                      state detail
--------------------------------------------------------------------------------------------------------------
1   twin pool and health      OK    16 twin(s) running (1-16); SUT: 1.0.0 on 1-16
2   golden runs               OK    GOLD-1: every running twin (16) has a passing golden run today with its current twin_config
3   approved contract         OK    sha256 9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0, approved 2026-11-25 by [Cem Süha Yılmaz]; same as in ifarlab-stlc-contracts-1.2.2.tar
4   twin_config records       OK    verified: 1.0.0→TWIN-1.0.1 (537e4ef8baec…), 1.1.0→TWIN-1.1.1 (f510c3be1009…), 1.2.0→TWIN-1.2.1 (537e4ef8baec…)
5   id registry               OK    /home/ifarlab/stlc_runs/.ids/ids.sqlite: 224 ids, integrity ok, every id of the 26 known folders recorded
6   production root           OK    /home/ifarlab/stlc_runs/runs (0 run(s) so far), 252 GB free, config /home/ifarlab/stlc_runs/stlc_trace.json
7   delivery configuration    FAIL  ASRLab inbox address not given yet (host <ASRLAB_INBOX_HOST>, remote_dir <ASRLAB_INBOX_DIR>): packages wait in /home/ifarlab/stlc_runs/outbox
8   stlc account              FAIL  account stlc not open: waiting for ASRLab's public key at /home/ifarlab/stlc_keys/asrlab_submit.pub (IP 192.168.3.90 ready in inbox/stlc_account.env)
9   registered SUT versions   OK    1.0.0 (61f3a5adbf42…), 1.1.0 (50df31813ce6…), 1.2.0 (61f3a5adbf42…, fixes D-2026-0001); installed and unchanged
10  current QCR set           OK    QCR-2026-11-24: QCR-001 non_functional mandatory, QCR-002 functional mandatory
--------------------------------------------------------------------------------------------------------------
NOT READY: 2 item(s) FAIL
exit=1
```

İki FAIL yalnız dış girdiye bağlı: ASRLab gelen kutusunun adresi ve ASRLab'ın public key'i. Havuz kapalıyken 1 ve 2 numaralı kalemler de FAIL olur ve sebepleri yazılır.

## 6. Atlanan adımlar ve sebepleri

| # | Adım | Sebep | Ne gerekiyor |
|---|---|---|---|
| S1 | `stlc` hesabının açılması | Dış girdi: ASRLab'ın public key'i yok. Onay ve IP (192.168.3.90) hazır | Anahtar `~/stlc_keys/asrlab_submit.pub` yoluna konur, sonra `inbox/open_stlc_account.sh --apply` |
| S2 | Teslimin uçtan uca denenmesi | Dış girdi: ASRLab gelen kutusunun adresi | `stlc_trace.json` → `delivery.host/user/remote_dir`; ASRLab host key'i known_hosts'a; ASRLab'da IFARLAB anahtarı (Bölüm 3) |
| S3 | Domain 0'da `ros2 topic list` ile doğrulama | İstendiği gibi yapılmadı: o komut gerçek robot yığınına dokunmak olurdu | Yerine kod ve süreç incelemesi (Bölüm 2.4) |
| S4 | Panelin `--real-robot` kipinin denenmesi | Gerçek robot yığınına dokunur | Operatörün ilk gerçek robot oturumunda kontrol etmesi |

## 7. Kendi varsayımlarım ve kararlarım

| # | Konu | Karar | Gerekçe |
|---|---|---|---|
| A1 | Panelin varsayılan kipi | Varsayılan `stlc`, gerçek robot için `--real-robot` | "Gerçek robot sekmeleri ayrı bir başlatma seçeneğine bağlansın"; güvenli olan varsayılan olur. Operatör alışkanlığı değişir (README) |
| A2 | `stlc` kipinde ek önlem | Süreç `ROS_DOMAIN_ID=99`, `ROS_LOCALHOST_ONLY=1` | rclpy hiç yüklenmese de yanlışlıkla açılacak bir katılımcı domain 0'a düşmesin |
| A3 | Zamanlayıcı saati | Her gün 08:30, kaçırılan çalışma telafi edilmez | Twin'ler genelde mesai içinde açık; açılışta yığılma olmasın |
| A4 | Altın koşu kodunun kaynağı | `k_20261124` arşivindeki kabul edilmiş REF_001 kodu (`~/.config/stlc/golden.env`) | Üretim kökünde henüz REF_001 koşusu yok. Altın koşular ayrı arşivde ve teslim edilmez. Üretimde ilk REF_001 koşusundan sonra `golden.env` üretim köküne çevrilmeli |
| A5 | Teslim anahtarında parola | Yok | Teslim otomatik (systemd ve arka plan işçisi). Kısıtlama ASRLab tarafında (`restrict`, `from=`) |
| A6 | Yer tutucu biçimi | `<ASRLAB_INBOX_HOST>` gibi; `<…>` "yapılandırılmamış" sayılır | Adres gelince yalnız o alanlar değişsin; yanlışlıkla `scp` denenmesin |
| A7 | 1.1.0 notu için şema | `sut_release`'e isteğe bağlı `notes`; sözleşme paketi 1.2.2 | Şemada not alanı yoktu (`additionalProperties: false`) |
| A8 | 1.2.0'ın `fixes` alanı | `D-2026-0001` | İstenen "fixes dahil". Bu kimlik deneme arşivinde MOCK'tu. ASRLab ortak testte hatayı başka bir kimlikle açarsa sürüm değiştirilemez; eşleme raporda yapılır, gerekirse 1.2.1 (aynı kaynak, doğru `fixes`) |
| A9 | Üretim kökünün kurulması | L5 paketleri QC yayını olarak üretim SUT deposuna kaydedildi ve derlendi; twin_config'ler, QCR seti ve `stlc_trace.json` yazıldı | "Ortak test üretim kökünde": ön kontrolün "üretim kökü hazır" kalemi bunu gerektiriyor |
| A10 | Ön kontrolde altın koşu geçerliliği | Her çalışan twin'in **bugünkü** altın koşusu `ok` ve twin_config hash'i, twin'in çalıştırdığı SUT sürümünün güncel twin_config'iyle aynı | TWN-03 "günlük altın koşu" ve `env.json` bağı |
| A11 | SUT arşiv boyutu | Değiştirilmedi; inceltme önerisi (yalnız kullanılan UR modelinin mesh'leri) | SUT değiştirilmez |

## 8. Kalan açık konular

- ASRLab'ın public key'i (S1) ve gelen kutusu adresi (S2). Ön kontrolde 7 ve 8 bu yüzden FAIL.
- `mutant_request` / `mutant_result` şemaları TASLAK; ASRLab'la kesinleşecek.
- 1.2.0'ın `fixes` kimliğinin ASRLab'ın ortak testte açacağı hatayla eşleşmesi (A8).
- `golden.env`'in, üretimde ilk REF_001 koşusundan sonra üretim köküne çevrilmesi (A4).
- Danışman onayları (SUT sınırı, KPI hedefleri), gerçek hücre, muayene: önceki raporlardaki gibi açık.

## 9. Otomatik testler

210 test, hepsi geçti (`python3 -m unittest discover -s tests`). Bugün eklenenler:
- `test_ids` (`Placeholders`): yer tutucu "yapılandırılmamış" sayılır.
- `test_syscheck` (2): ön kontrolde on satır; eksik kalem FAIL, kırmızı ve sebepli; hazır değilse "NOT READY"; QCR seti geçerli / geçersiz.

Bunlar mock ve birim testleridir. Gerçek twin üzerinde alınan sonuçlar ayrı başlıklarda:
- altın koşu zamanlayıcısı (L3);
- panel ekran görüntüleri (L2);
- 16 twin açıkken ön kontrol (Bölüm 5).

## 10. Ek (25 Kasım, son düzeltmeler)

- **Sözleşme paketi 1.2.2.**
  - Tar arşivinin sha256'sı: `68210b61c9f119cc1239046f04128b0a21e14bddc15bcd8c1bc9a757b56d6fdf` (`sha256sum -c` OK; `build_package.py --check`: girdilerle aynı bayt).
  - **`robot_capabilities.json` değişmedi.** sha256 hâlâ `9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0`; dosyanın son commit'i onay commit'i `8540639`, commit edilmemiş değişiklik yok.
  - 1.2.1 ve 1.2.2 paketlerindeki kopya ile `package.json` → `robot_contract.sha256` aynı değer. Manifest'lerdeki `contract_sha256` bu değerdir.
- **SUT 1.2.0 ASRLab'a verilmeyecek.**
  - Paketi baytları değiştirilmeden `~/stlc_runs/sut_dist/teslim_edilmez/` altına taşındı; yanında `IFARLAB-QC-1.2.0.sut.tar.TESLIM_EDILMEZ.txt` uyarısı var. sha256 `0a3adf7d…` aynı.
  - `TESLIM.json` yalnız 1.0.0 ve 1.1.0'ı listeliyor. `SUT_DIST.md` ve `inbox/YALNIZ_SSH.md` buna göre güncellendi.
  - `trace preflight` satır 9 artık teslim listesini de denetliyor: 1.2.0 listede görünürse FAIL.
  - 1.2.0 IFARLAB'ın üretim deposunda kayıtlı ve derli kalıyor (değiştirilemez kayıt); yalnız iç kullanım içindir.
- **1.2.1 (ortak test).** `tools/build_sut_dist.py --release 1.2.1 --fix D-YYYY-NNNN --from ~/stlc_runs/sut` 1.2.1'i 1.0.0'ın kaynağından üretir: `previous_version 1.1.0`, `fixes` = ASRLab'ın hata kimliği, `TESLIM.json`'a eklenir. Geçici bir dizinde örnek kimlikle denendi: şemaya uygun, `sha256sum -c` OK; deneme çıktısı silindi. Kılavuzun AT-02 adımı buna göre yeniden yazıldı (twin_config adı TWIN-1.2.2).
- **Altın koşu.**
  - Kılavuzun AT-01 adımına eklendi: ortak testteki ilk REF_001 koşusundan sonra `~/.config/stlc/golden.env` üretim köküne (`~/stlc_runs/stlc_trace.json`) çevrilecek.
  - Altın koşunun SUT'u 1.2.0'dan 1.0.0'a alındı (`golden.env`, zamanlayıcının varsayılanı, kılavuz). twin_config hash'i aynı (`537e4ef8…`), ama twin'ler ortak testte teslim edilmeyen 1.2.0'a geçmiyor.
