# IFARLAB — İP2 raporu (muayene hariç), 23 Kasım 2026

Kapsam: mutlu yol için referans hareketler, kapsama (`coverage.xml`), tekrarlanabilirlik (NFR-03), 16 twin ölçümü. Gerçek twin denemeleri `~/stlc_runs/ip1_acceptance` kökünde yapıldı (SUT IFARLAB-QC 1.0.0, TWIN-1.0.0); üretim arşivine dokunulmadı. Hiçbir SUT dosyası değiştirilmedi; SUT için gereken değişiklikler yalnız öneri olarak yazıldı.

## 1. Commit'ler (`docker_harness`, yerel git)

| Commit | İçerik | Doğrulama |
|---|---|---|
| `e51b4eb` | Test case bazında kapsama: twin kapsama modu, bağlam değişimi, `coverage.xml` | mock: `test_coverage.py` (2); gerçek twin: Bölüm 3 |
| `36e0e59` | Hareket çalışması betikleri, 5 referans hareket, `trace repeat-stats` (NFR-03) | mock: `test_index.py::test_repeat_stats`; gerçek twin: Bölüm 2, 4 |
| `9692816` | Düzeltme: çalışırken düzenlemeye dayanıklı betikler, koşu öncesi kontrolde önbellekli hash, kayıt başlama süresi 30 s | mock: `HashCache` (2); gerçek twin: Bölüm 5 |
| `76739e3` | Düzeltme: Gazebo stats kaydedicisi ilk mesaj gelene kadar yeniden abone oluyor | gerçek twin: Bölüm 5 (16/16) |

Otomatik testler: 146 test, hepsi geçiyor (mock/birim; ROS ve twin yok).

## 2. Referans hareketler (gerçek twin)

### 2.1 Hız ölçeği denemeleri ne gösterdi

| Deneme | Hız / ivme ölçeği | Sonuç |
|---|---|---|
| MOTION_004 | 0,03 / 0,5 | 53,5 s (sim); plan geçerliydi |
| MOTION_005 | Test API'sinin varsayılanı: **0,05** / 0,5 (`sim_robot_joint_goal.CollisionAwareRobotController`) | **37,5 s burada ölçüldü** |
| MOTION_006 | 0,3 / 0,3 | Plan reddedildi (`INVALID_MOTION_PLAN`) |
| MOTION_007 | 0,1 / 0,5 | Plan reddedildi |

MoveIt'te ölçek, eklem hız limitinin kesridir: düşük ölçek yavaş hareket demektir. Ölçek yalnız zaman parametrelemesini değiştirir, yolu değiştirmez.

**Reddin sebebi (MoveIt logları):** "Computed path is not valid. Invalid states at index locations …" ardından robot gövdesinin kendi parçalarıyla temas kayıtları geliyor:
- `sim_ur10e_sick_camera` ↔ `chassis_part4` / `chassis_part14`;
- `tool0` ↔ `chassis_part4`;
- twin loglarının tamamında ayrıca `forearm`/`upper_arm` ↔ `table` ve `wrist_3` ↔ `stackable_bin`.

Twin loglarında toplam 127 böyle red var. OMPL yolu kendi çözünürlüğünde (`longest_valid_segment_fraction: 0.005`) geçerli buluyor, MoveIt'in sonraki sıkı denetimi yolun bir parçasını çarpışmalı buluyor. Bu, **rastgele bir planlayıcı sonucu**; hızla ilgisi yok.

**`FixStartStateBounds` / `FixStartStateCollision` etkisi:** loglarda başlangıç durumu yüzünden reddedilen tek bir plan yok (`START_STATE_*`, "out of bounds" 0). Gözlenen arızaya bu adaptörlerin etkisi olmaz; yalnız başlangıç durumunu düzeltirler. Gerçek hücre de aynı `longest_valid_segment_fraction` değerini kullanıyor (0,005).

### 2.2 Planlama süresi ve deneme sayısı (yalnız planlama, home'dan, 8 doğrulanmış hedef, ayar başına 10 deneme)

| Hedef | 0,5 s / 5 | 3 s / 10 | 10 s / 10 | Planlanan süre @0,05 (geçerli planlar) |
|---|---|---|---|---|
| `intermediate_point` | 10/10 | 10/10 | 10/10 | 13,6 s, her seferinde aynı |
| `pose2_joints_left` | 9/10 | 6/10 | 7/10 | 18,0–51,3 s |
| `pose3_joints_left` | 7/10 | 6/10 | 6/10 | 20,7–90,2 s |
| `pose5_joints_left` | 5/10 | 5/10 | 6/10 | 27,5–80,6 s |
| `pose6_joints_left` | 4/10 | 5/10 | 4/10 | 19,0–59,0 s |
| `vr_middle` | 9/10 | 10/10 | 9/10 | 15,4–49,1 s |
| `vl_middle` | 9/10 | 6/10 | 8/10 | 17,7–53,8 s |
| `below_intermediate_point` | 8/10 | 5/10 | 8/10 | 28,6–75,5 s |

- **Planlama süresini ve deneme sayısını artırmak geçerliliği iyileştirmedi.** RRTConnect ilk bulduğu yolu döndürür; ek süre o yolun geçerliliğini değiştirmiyor.
- **Hız ölçeği 0,3'te geçerlilik oranı 0,05 ile aynı düzeyde.**
- **Pilz PTP** (SUT'ta yüklü, test tarafında `pipeline_id`/`planner_id` ile seçilir, belirlenimci):
  - home'dan yalnız `intermediate_point` geçerli: 10/10, 0,1 ölçekte 17,30 s;
  - diğer 7 hedefte düz eklem yolu son bölümde şasiye değiyor: 0/10.
- **Robot önce `intermediate_point`'e gittikten sonra** OMPL planları: pose2_left, pose3_left, pose2_downwards, vl_middle, vr_middle 5/5; pose5_left ve pose6_left 3/5; below_intermediate 4/5.

### 2.3 Önerilen referans hareketler (boru hattından, manifest'li, her biri 3 kez)

Hepsi home'dan başlıyor; `ref_motions.py`.

| Kod | Hareket | Sonuç | `trajectory_duration_s` sim (3 koşu) | Koşular arası sapma |
|---|---|---|---|---|
| REF_001 | home → `intermediate_point`, PTP, 0,1 | 3/3 PASS | 17,24 / 17,24 / 17,24 | sd 0; yol 5,928 rad, sd 0,0014 |
| REF_002 | home → `intermediate_point` (PTP 0,3) → pose3_left (OMPL 0,1) | 3/3 PASS | 13,24 / 13,25 / 14,53 | cv %5,4 |
| REF_003 | aynı yol, hedef vl_middle | 2/3 PASS (biri 22,6 s > 20) | 19,12 / 16,12 / 22,60 | cv %16,8 |
| REF_004 | aynı yol, hedef vr_middle | 3/3 PASS | 17,35 / 18,42 / 18,86 | cv %4,3 |
| REF_005 | aynı yol, hedef pose2_left | 0/3: bir çarpışma, bir plan reddi, bir reset hatası | — | **güvenilir değil, öneriden çıkarıldı** |

Bu ölçümlere göre güvenilir planlanan referans hareketler **REF_001, REF_002 ve REF_004**. REF_003 güvenilir planlanıyor, ama süresi yayvan. Ayrıca 16 paralel ölçümde REF_001 16 twin'de 16/16 PASS oldu (17,24–17,26 s).

### 2.4 QCR eşikleri için öneri (karar sizin)

- **Belirlenimci hareket (PTP, REF_001):** süre eşiği ölçülenin %10 üstü olabilir: **≤ 19 s** (ölçülen 17,24 s).
- **OMPL içeren hareketler:** süre her koşuda değişiyor (cv %4–17). Önerim, eşiği gözlenen en büyük değerin %20 üstüne koymak: REF_002 ≤ 18 s, REF_004 ≤ 23 s. Ya da süre gereksinimlerini yalnız PTP hareketlere bağlamak.
- **QCR-001 (≤ 20 s):** REF_001, REF_002 ve REF_004 ile karşılanıyor; REF_003 ile yaklaşık %33 olasılıkla kalıyor.
- **QCR-002 (0,01 rad):** bütün başarılı koşularda son hata ≤ 0,0011 rad; eşik rahat.

### 2.5 SUT için öneriler (yapılmadı)

1. `sim_ifarlab_moveit_config` (ve gerçek karşılığı) `ompl_planning.yaml`'da `longest_valid_segment_fraction` değerini düşürmek (ör. 0,005 → 0,001). Böylece OMPL yolu MoveIt'in sonraki denetimiyle aynı sıkılıkta kontrol eder ve rastgele `INVALID_MOTION_PLAN` reddi azalır. Etkisi ayrı bir SUT sürümünde ölçülmeli.
2. Doğrulanmış pozlar şasiye çok yakın; özellikle pose2_left'in yolları masa ve şasiye değiyor. Referans setinde ara noktalı yollar kullanılması ya da pozların gözden geçirilmesi.
3. Twin launch'ına `gz_seed` argümanı (Bölüm 4).

## 3. Kapsama (`coverage.xml`)

**Mekanizma:**
- `twins.sh start --coverage` ile twin'deki her Python süreci coverage.py ile çalışıyor. Ölçülen paketler A grubundaki IFARLAB Python paketleri: `my_robot_cell_control`, `my_robot_cell_description`, `my_robot_cell_gz`, `mobile_manipulator_description`, `rs005l_description`, `sim_ifarlab_moveit_config`. Upstream fork'lar ve C++ hariç.
- `run_case.sh` testten önce kapsama bağlamını `run_id`'ye çeviriyor, testten sonra geri çeviriyor. Sinyal yalnız kayıtlı Python süreçlerine gidiyor.
- `coverage.xml` (Cobertura, satır kapsaması) yalnız o koşunun bağlamından üretiliyor ve sonuç paketine giriyor. Kapsama zorunlu kanıt değil: üretilemezse koşu geçerli kalıyor.

**Gerçek twin (REF_001, `R-20261123-0112`):**
- **Koşunun bağlamı:** 1176 satırın 0'ı çalıştı.
- **Twin açılışının bağlamı:** 63/1176. `ifarlab_digital_twin.launch.py` %96, `move_group.launch.py` %100.
- **Sebep:** bugünkü SUT'ta IFARLAB Python kodu yalnız launch dosyaları; twin çalışırken test sırasında hiçbir SUT Python düğümü yok. Bu yüzden test case bazında kapsama yapısal olarak 0. Mekanizma, SUT'a ileride bir Python düğümü eklendiğinde (örneğin muayene düğümü) gerçek değer verecek.
- **Mutasyon ve optimizasyon (GEN-05/06, ASRLab):** bu SUT ile kapsama tabanlı bir test seçimi şu an anlamlı değil.

## 4. Tekrarlanabilirlik (NFR-03)

**Gazebo seed'i:**
- `gz sim --seed N` çalışıyor; denendi ("Setting seed value: 7").
- SUT'un twin launch dosyası bu bayrağı dışarı açmıyor; twin'e geçirmek için SUT değişikliği gerekiyor (öneri: `gz_seed` argümanı).
- Twin'de rastgelelik kullanan tek şey SICK derinlik kameralarının Gauss gürültüsü (σ 0,8 mm). Robot hareketi, planlama ve fizik bu üreteci kullanmıyor. Yani seed verilse bile hareket metriklerini etkilemez.

**OMPL seed'i:** MoveIt 2.5.9 dışarı açmıyor; ayarlanamıyor.

**Seed'siz ölçüm** (aynı test case 3 kez; `python3 -m stlc_trace repeat-stats REF_00N`):
- **PTP hareketi (REF_001):**
  - `trajectory_duration_s` (sim) 3 koşuda aynı (sd 0); 16 paralel koşuda 17,24–17,26 s.
  - Yol uzunluğu sd 0,0014 rad; hedef hatası ≤ 0,00002 rad.
  - Duvar saatiyle süre sd 0,006 s.
- **OMPL içeren hareketler:** süre ve yol uzunluğunda cv %4–17, çünkü planlayıcı her koşuda başka bir yol buluyor. Hedef hatası ≤ 0,0011 rad, çarpışma 0, hız oranı sabit (0,1196).
- **Sonuç:** "aynı koşul → tolerans içinde aynı metrik" PTP hareketlerde sağlanıyor. OMPL hareketlerde süre için ancak geniş bir tolerans (yaklaşık ±%35) ile sağlanıyor.

## 5. 16 twin ve 16 paralel kayıt ölçümü (gerçek twin)

Yük: 16 test case'li bir gönderim (REF_101…REF_116, hepsi REF_001 hareketi), 16 twin'de aynı anda.

| | Değer |
|---|---|
| Koşular | 16/16 PASS, 16 ayrı twin, aynı saniyede başladı (14:49:47), son karar 32–42 s sonra |
| Kanıt | 16/16 eksiksiz |
| `rtf_min` | min 0,926, medyan 0,951, max 0,980 (19 Kasım: 0,904–0,978) |
| `trajectory_duration_s` | sim 17,24–17,26 s; duvar 17,30–17,36 s |
| Kayıt boyutu | `robot.mcap` koşu başına 13,4–17,7 MB (medyan 14,4); koşu klasörü ortalama 14,7 MB |
| Disk yazma (bütün bölüm) | ortalama 10,7 MB/s, p95 52,5 MB/s, tepe 104,6 MB/s (önbellek boşaltma); 46 s'de toplam 493 MB |
| Sistem | yük en fazla 26,7 (32 iş parçacığı); boş bellek en az 14,4 GB |

Ölçüm sırasında bulunup düzeltilen sorunlar (ilk iki deneme geçersiz sayıldı):

1. **Twin 5 ve 7 kilitli kaldı.** Kapsama adımında `run_case.sh`'i iki çalışma koşusu sürerken değiştirmiştim. Bash betiği çalışırken okuduğu için ikisi sonda takıldı; gözcü alt kabukları kilidi tuttu. Koşu kayıtları sağlamdı. Yalnız bu iki süreç PID ile sonlandırıldı. Betik gövdeleri artık fonksiyon içinde, düzenleme çalışan bir örneği bozamaz.
2. **Başlangıçlar 39 saniyeye yayıldı (yük 46).** Her koşu öncesi kontrol 865 MB'lık install'u yeniden hash'liyordu. Salt okunur dosyalar için önbellek eklendi; yazılabilir dosyalar hep yeniden hash'leniyor.
3. **16 koşudan birinde Gazebo stats kaydedicisi** yayıncıyı keşfedemedi (15 s ve 30 s beklemede de). Twin normal yayın yapıyordu. Kaydedici artık ilk mesaja kadar 8 saniyede bir yeniden abone oluyor; son ölçüm 16/16 eksiksiz.

**RTF eşiği (Karar 9):**
- Tam yükte gözlenen en düşük değer 0,926; önceki ölçümle birlikte 0,904. 0,7 eşiğinin altına hiç inilmedi, arada geniş bir pay var.
- Önerim: `rule_set` 1.0'da **0,7 kalsın**. Bu eşik ciddi bir bozulmayı yakalıyor; normal tam yükte hiçbir koşuyu INCONCLUSIVE yapmıyor.
- 0,85'e çıkarmak da bugünkü ölçümlerle mümkün, ama yük arttığında gereksiz INCONCLUSIVE riski doğar.
- Karar sizin; değişirse yeni bir `rule_set` sürümü gerekir.

## 6. Açık konular

- SUT önerileri (Bölüm 2.5) QC ekibinin kararı.
- QCR eşikleri (Bölüm 2.4) ve RTF eşiği (Bölüm 5) onayınızı bekliyor.
- Kısıtlı `stlc` hesabı ve ASRLab gelen kutusu: konuştuğumuz gibi sonraya kaldı.
- Muayene (QCR-012, senaryolar, muayene metrikleri) kapsam dışı.

## 7. Kararlarınızdan sonra (23 Kasım, ikinci tur)

**QCR seti `QCR-2026-11-23`.** Dosya `~/stlc_runs/ip3_acceptance/inbox/requirements.json`; kopyası `contracts/examples/requirements.QCR-2026-11-23.json`.

| QCR | Tür | Bağlı test case'ler | Kabul |
|---|---|---|---|
| QCR-001 | non_functional | REF_001 (PTP) | `trajectory_duration_s` ≤ 20 s (sim) |
| QCR-002 | functional, `reach` | REF_001, REF_002, REF_004 | oracle `joint_tolerance_rad` 0,01 |

Süre gereksinimi yalnız PTP hareketine bağlı. OMPL hareketlerinin süre eşiği yok. Ayrı bir çarpışma gereksinimi yok; çarpışma her koşuda genel kural olarak kontrol ediliyor.

**AT-01 (gerçek twin, `~/stlc_runs/ip3_acceptance`, SUT 1.0.0):**
- REF_001, REF_002 ve REF_004 PASS.
- QCR-001 ve QCR-002 PASS.
- Kapsama %100 (2/2), doğrulama %100 (2/2), kabul kriteri kapsaması 1/1.

AT-01 temiz bir kökte gösterildi. Sebebi şu: `ip1_acceptance`'taki eski keşif koşuları (MOTION_004…007) aynı kimlik ve sürümle (QCR-001/002 v1.0) önceki sete bağlıydı ve hâlâ sayılıyordu. **Karar sizden bekleniyor:**
- Gereksinim kararı yalnız geçerli `requirements_set_version` altındaki koşulara mı baksın?
- Bir QCR'nin anlamı değişirse QC ekibi sürümünü mü artırsın?

**RTF:** 0,7 kalıyor (`rule_set` 1.0).

**OMPL çarpışma arızası:** bir şey yapılmadı. SUT önerisi (Bölüm 2.5) duruyor.

**NFR-03 tolerans önerisi.** Aynı SUT, twin_config ve test case'le, seed'siz yapılan koşularda sapma (sd / ortalama) şu sınırları geçmemeli:

| Hareket türü | Süre ve yol uzunluğu (`trajectory_duration_s`, `trajectory_planned_s`, `test_duration_s`, `path_length`) | Hedef hatası | Çarpışma |
|---|---|---|---|
| PTP | ≤ %1 (ölçülen: 0 %, yol 0,02 %) | her koşuda oracle toleransı içinde | her koşuda 0 |
| OMPL | ≤ %20 (ölçülen: REF_002 %5,4; REF_004 %4,3; REF_003 %16,8) | her koşuda oracle toleransı içinde | her koşuda 0 |

Ölçüm `python3 -m stlc_trace repeat-stats TC --sut V` ile yapılıyor.

**Kapsama — açıkça:**
- Mekanizma duruyor ve çalışıyor.
- Ancak **bugünkü SUT'ta test case bazında kapsama anlamlı değil.** A grubundaki IFARLAB Python kodu yalnız launch dosyalarından oluşuyor ve bunlar twin açılırken bir kez çalışıyor. Test sırasında çalışan hiçbir SUT Python kodu yok; her koşunun `coverage.xml`'i 0/1176 satır gösterecek.
- Kapsamaya dayalı test seçimi ya da çıkış kriteri bu SUT ile kullanılmamalı. Mekanizma, SUT'a ilk Python düğümü eklendiğinde (örneğin muayene düğümü) anlam kazanacak.
