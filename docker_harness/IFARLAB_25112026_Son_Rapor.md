# IFARLAB — ortak test öncesi son rapor (25 Kasım 2026)

ASRLab'a götürülmek üzere hazırlandı.

**Sınırlar korundu.**
- Gerçek robota ve domain 0'a dokunulmadı.
- SUT değişmedi.
- Push yok; her iş ayrı yerel commit.

**Kapanış durumu.** Twin'ler ve container'lar kapalı. Kurulu olan tek kalıcı şey günlük altın koşu zamanlayıcısı (`stlc-golden.timer`, 08:30); havuzu açmaz.

## 1. Teslim klasörü

- **Yol:** `~/stlc_runs/asrlab_teslim_20261125/` (853 MB; kopyalar, bağlantı yok).
- **`SHA256SUMS` dosyasının sha256'sı:** **`08e63b5be43152282800d2f508b85a9e646d590642d436b7c88b801473d5d29a`**.
- **Doğrulama:** `sha256sum -c SHA256SUMS` her dosyada OK.

| Dosya | Ne |
|---|---|
| `ifarlab-stlc-contracts-1.2.3.tar` | Sözleşme paketi 1.2.3, sha256 `4f8678d74764d7b325308b078bbcb1b2aae62ede6014c284f35f1eae94e26539`. Paketin içinde 53/53 vektör geçti |
| `robot_capabilities.json` | Onaylı robot sözleşmesi, sha256 `9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0` |
| `IFARLAB-QC-1.0.0.sut.tar` | sha256 `8a612713dd65ea5cfd13f7aafca0701fee2257e9705709a491e34c7544373f0a` |
| `IFARLAB-QC-1.1.0.sut.tar` | sha256 `627025d7a675d8a1e5630399b7ef5bf519330d05ec677b7436c2b9bc8461126d` (enjekte hatalı sürüm) |
| `requirements.json` | `QCR-2026-11-24`, sha256 `eba3604e…` |
| `mutant_request.schema.json`, `mutant_result.schema.json`, `MUTANT_SEMA.md` | Kanonik mutant şemaları v1.0, her alanın anlamı ve örneği |
| `ifarlab_stlc_delivery_ed25519.pub` | IFARLAB'ın teslim public key'i |
| `IFARLAB_SSH_BILGILERI.md` | SSH bilgileri (Bölüm 2) |
| `ORTAK_TEST_KILAVUZU.md` | Ortak test kılavuzu |
| `ASRLAB_ICIN_OKU.md` | ASRLab için kısa okuma notu |
| `SHA256SUMS` | Bütün dosyaların sha256 listesi |

SUT 1.2.0 klasörde **yok**. Yeniden üretim: `tools/build_asrlab_teslim.sh`. Betik var olan bir klasörün üzerine yazmaz ve listede 1.2.0 görürse durur.

## 2. SSH bilgileri

Bilgiler sudo gerekmeden çıkarıldı (`ss -ltn`, `ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub`).

| | |
|---|---|
| IFARLAB host | `192.168.3.10` (PC2, enp0s31f6) |
| Port | `22`: sshd yapılandırmasında `Port` satırı yok, varsayılan 22 dinliyor |
| Gönderim hesabı | `stlc`; yalnız `from="192.168.3.90"` (ASRLab) |
| Gönderim komutu | `tar -cf - NAME.py NAME.manifest.json \| ssh -p 22 stlc@192.168.3.10 submit NAME.py` |
| Gelen kutusu (tam yol) | `/var/lib/stlc/inbox/incoming` |
| Host key ED25519 | `SHA256:oQ22UEvSDhvMQCe7dZI0kJAxteikMlcHP8alP5r7QQY` |
| Host key ECDSA | `SHA256:2A3Kkw5nNr1maN5tSIaXHS6h99Z0sIaMLdi7o2fvWbM` |
| Host key RSA 3072 | `SHA256:nruziG1/w1PLlp1cKbvXisJ8z7eJqN0VxgzRSFsLxjM` |
| IFARLAB teslim public key | `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA5t1snif7jC7sg1mpciBwgrYuRYQvoa5uyuACj6yRVq ifarlab-stlc-delivery@192.168.3.10 (2026-11-25; STLC result delivery only)`; parmak izi `SHA256:3VQihQIqSUaGDQYyZThz3VbzWqk8inlP/sSKEYInEjs`; dosya `inbox/ifarlab_stlc_delivery_ed25519.pub` |

## 3. IFARLAB kararları (25 Kasım)

`SOZLESME_ONAY_25112026.md`'ye ve sözleşme paketinin README'sine yazıldı.

| Konu | Karar | Uygulama |
|---|---|---|
| Onaylı LLM (Karar 24, NFR-04) | ASRLab'daki yerel LM Studio modeli; adı ve sürümü ASRLab yazılı bildirecek; SUT kaynağı yalnız ona gider, bulut sağlayıcılarına gitmez | ASRLab tarafı; manifest → `generation` bu modeli gösterir |
| Test case önekleri | `REF`, `MOTION` | IFARLAB kabul kontrolü başka öneki REJECTED yapar (`allowed_test_case_prefixes`; test eklendi) |
| Altın koşu PTP toleransı | ±%1 | GOLD-1 (REF_001 17,25 s ±%1) |
| RTF eşiği | 0,7 | Kural seti 1.0, değişmedi |
| Altın koşu | Her gün 08:30, 16 twin | `stlc-golden.timer`. Havuzu açmaz: 16 twin için havuz 08:30'da açık olmalı |

**Sözleşme paketi neden 1.2.3 oldu.** Kararlar README'ye yazılınca paketin baytları değişti. M1'de mutant şemaları da değiştiği için ikisi tek sürümde toplandı. Motor, kural seti, vektörler ve robot sözleşmesi değişmedi.

## 4. Yapılan işler

| İş | Yapılan | Commit (D = docker_harness) |
|---|---|---|
| Kararlar | Belgeler; kabul kontrolünde önek denetimi | D `fa00a9c` |
| M1 | `mutant_request` / `mutant_result` "ortak test için kanonik, v1.0": her alanın `description` ve `examples` alanı dolu; `MUTANT_SEMA.md`; paket 1.2.3 (`4f8678d7…`), 53/53 vektör paketin içinde | D `f41933d` |
| M2 | SSH bilgileri (`inbox/IFARLAB_SSH_BILGILERI.md`), teslim public key'i dosya olarak. Ayrıca bulunan ve kapatılan bir boşluk (aşağıda) | D `87c6655` |
| M3 | `inbox/asrlab_baglanti_kur.sh`: yalnız deneme kipinde, örnek girdilerle sınandı | D `77d472e` |
| M4 | Teslim klasörü ve `ASRLAB_ICIN_OKU.md`; `tools/build_asrlab_teslim.sh` | D `392c575` |
| M5 | 16 twin'le `trace preflight`; yedek; bu rapor | D (bu commit) |

**M2'de bulunan boşluk.** `stlc` hesabıyla gelen gönderimleri işleyecek dağıtıcıyı hiçbir şey başlatmıyordu; üretim yapılandırmasında `submit_inbox` de tanımlı değildi. Düzeltmeler:
- `~/stlc_runs/stlc_trace.json` → `"submit_inbox": "/var/lib/stlc/inbox"`.
- Gelen kutusunu izleyen systemd user birimleri `twins/stlc-inbox.path` ve `.service` yazıldı. `.ready` görülünce üretim dağıtıcısını başlatırlar. Kurulum `twins/install_inbox_watch.sh` ile, bağlantı betiğinin 1. adımında yapılır; şimdi kurulu değil.
- Hesap betiğine gelen kutusu için ACL eklendi. Böylece IFARLAB kullanıcısı yeni grup üyeliği için yeniden oturum açmadan gönderimleri okuyabilir.
- `trace preflight` satır 8 artık bunları da denetliyor: hesap var ama izleyici ya da erişim yoksa FAIL.

## 5. Bağlantı betiği: `inbox/asrlab_baglanti_kur.sh`

**Kullanım** (ASRLab'ın bilgileri gelince):

```
cd ~/colcon_ws/src/docker_harness
inbox/asrlab_baglanti_kur.sh --asrlab-key ASRLAB_KEY.pub \
    --inbox-host HOST --inbox-port PORT --inbox-user USER --inbox-dir /TAM/DIZIN \
    --host-fingerprint SHA256:... [--dry-run]
```

**Adımlar.**
1. `stlc` hesabını açar. Anahtar `~/stlc_keys/asrlab_submit.pub`'a kopyalanır, sonra `open_stlc_account.sh --apply` (IP 192.168.3.90) ve `install_inbox_watch.sh` çalışır. **Yalnız bu adım sudo ister.**
2. `stlc_trace.json` teslim alanlarını doldurur; önce tarihli bir yedek kopya alır.
3. ASRLab host key'ini **yalnız parmak izi verilenle eşleşirse** known_hosts'a sabitler; eşleşmezse durur (exit 4). `StrictHostKeyChecking=no` hiç kullanılmaz.
4. Gelen kutusuna yazma denemesini yapar (başarmalı). Gelen kutusu dışına (`../` ve `/`) yazma denemelerini yapar (reddedilmeli). Dışarı yazabilirse durur (exit 5).
5. `trace preflight` çalıştırır.

**Deneme kipi** (`--dry-run`) girdileri doğrular ve her komutu yazar. Hiçbir şeyi değiştirmez, ağa çıkmaz.

**Sınama (25 Kasım).** Deneme kipinde, örnek girdilerle yapıldı: örnek ed25519 anahtarı, `192.168.3.90:22`, `ifarlab_teslim`, `/srv/stlc/inbox/ifarlab`, sahte parmak izi.
- Önce/sonra `stlc_trace.json`, `known_hosts`, `~/stlc_keys` ve `stlc` hesabı **değişmedi**.
- Hatalı girdi (göreli dizin, bozuk parmak izi) exit 2 ile durdu.
- 3. adımdaki parmak izi eşleştirmesi, IFARLAB'ın kendi SSH sunucusuna karşı salt okuma olarak ayrıca sınandı: doğru parmak izi eşleşti, yanlışı "durur" sonucunu verdi.

Deneme kipi çıktısı (`~/stlc_runs/asrlab_baglanti_kur_dryrun_20261125.txt`):

```
== ASRLab link setup (DRY RUN: nothing is changed, nobody is contacted)
   ASRLab submit key : <örnek>/ornek_asrlab_key.pub  (256 SHA256:r1EaHHD644eXHSFDg5X2TTfBRN1lcJfmXoQFnMagi4E ORNEK asrlab (dry-run sinamasi) (ED25519))
   ASRLab IP (stlc)  : 192.168.3.90
   result inbox      : ifarlab_teslim@192.168.3.90:22  /srv/stlc/inbox/ifarlab
   expected host key : SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
== steps that need sudo (step 1 only): groupadd stlcin; useradd stlc; usermod -aG stlcin ifarlab;
   install -d /var/lib/stlc/inbox{,/incoming}; setfacl (inbox ACLs for ifarlab); install stlc_submit to
   /usr/local/lib/stlc; write /var/lib/stlc/.ssh/authorized_keys; write /etc/ssh/sshd_config.d/stlc.conf;
   sshd -t; systemctl reload ssh. Steps 2-5 run as ifarlab without sudo.

-- step 1: open the stlc account for ASRLab (192.168.3.90) [sudo]
   would run: mkdir -p /home/ifarlab/stlc_keys
   would run: install -m 644 <örnek>/ornek_asrlab_key.pub /home/ifarlab/stlc_keys/asrlab_submit.pub
   would run: /home/ifarlab/colcon_ws/src/docker_harness/inbox/open_stlc_account.sh --apply   (setup_stlc_account.sh 192.168.3.90 /home/ifarlab/stlc_keys/asrlab_submit.pub --apply)
   it would (sudo): create group stlcin and system user stlc (home /var/lib/stlc, key only), add ifarlab
   to stlcin, create /var/lib/stlc/inbox/incoming (2770 stlc:stlcin) + ACLs for ifarlab, install
   /usr/local/lib/stlc/stlc_submit, write /var/lib/stlc/.ssh/authorized_keys:
     command="/usr/local/lib/stlc/stlc_submit",restrict,from="192.168.3.90" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBDn… asrlab-submit
   and /etc/ssh/sshd_config.d/stlc.conf (Match User stlc: ForceCommand stlc_submit, no password,
   no forwarding, no TTY), then sshd -t and systemctl reload ssh
   would run: /home/ifarlab/colcon_ws/src/docker_harness/twins/install_inbox_watch.sh

-- step 2: delivery fields in /home/ifarlab/stlc_runs/stlc_trace.json
   would copy /home/ifarlab/stlc_runs/stlc_trace.json to /home/ifarlab/stlc_runs/stlc_trace.json.bak-<time> and set delivery.host=192.168.3.90 port=22 user=ifarlab_teslim remote_dir=/srv/stlc/inbox/ifarlab
   (identity_file stays ~/.ssh/stlc_delivery_ed25519; sftp_mode stays true)

-- step 3: pin ASRLab's host key (only if its fingerprint is SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA)
   would run: ssh-keyscan -T 10 -p 22 -t ed25519,ecdsa,rsa 192.168.3.90  (into a temporary file)
   would compare every scanned key's SHA256 fingerprint with SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA; no match -> STOP (exit 4)
   would append ONLY the matching key to ~/.ssh/known_hosts as '192.168.3.90 <type> <key>' (unless already there)

-- step 4: write test with IFARLAB's delivery key
   would write a small file IFARLAB_baglanti_testi_20261125_134232.txt and run (sftp, BatchMode, StrictHostKeyChecking=yes):
     put IFARLAB_baglanti_testi_20261125_134232.txt /srv/stlc/inbox/ifarlab/IFARLAB_baglanti_testi_20261125_134232.txt            -> must SUCCEED
     put IFARLAB_baglanti_testi_20261125_134232.txt /srv/stlc/inbox/ifarlab/../IFARLAB_baglanti_testi_20261125_134232.txt         -> must FAIL (outside the inbox)
     put IFARLAB_baglanti_testi_20261125_134232.txt /IFARLAB_baglanti_testi_20261125_134232.txt                 -> must FAIL (outside the inbox)
     rm  /srv/stlc/inbox/ifarlab/IFARLAB_baglanti_testi_20261125_134232.txt                  -> clean up (a refusal is only noted)

-- step 5: trace preflight
   would run: (cd /home/ifarlab/colcon_ws/src/docker_harness && python3 -m stlc_trace preflight)
   expected afterwards: rows 7 (delivery) and 8 (stlc account) OK

== done (dry run: nothing was changed)
```

## 6. `trace preflight` (25 Kasım, üretim kökü, 16 twin açık, SUT 1.0.0)

```
#   item                      state detail
--------------------------------------------------------------------------------------------------------------
1   twin pool and health      OK    16 twin(s) running (1-16); SUT: 1.0.0 on 1-16
2   golden runs               OK    GOLD-1: every running twin (16) has a passing golden run today with its current twin_config
3   approved contract         OK    sha256 9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0, approved 2026-11-25 by [Cem Süha Yılmaz]; same as in ifarlab-stlc-contracts-1.2.3.tar
4   twin_config records       OK    verified: 1.0.0→TWIN-1.0.1 (537e4ef8baec…), 1.1.0→TWIN-1.1.1 (f510c3be1009…), 1.2.0→TWIN-1.2.1 (537e4ef8baec…)
5   id registry               OK    /home/ifarlab/stlc_runs/.ids/ids.sqlite: 224 ids, integrity ok, every id of the 26 known folders recorded
6   production root           OK    /home/ifarlab/stlc_runs/runs (0 run(s) so far), 247 GB free, config /home/ifarlab/stlc_runs/stlc_trace.json
7   delivery configuration    FAIL  ASRLab inbox address not given yet (host <ASRLAB_INBOX_HOST>, remote_dir <ASRLAB_INBOX_DIR>): packages wait in /home/ifarlab/stlc_runs/outbox
8   stlc account              FAIL  account stlc not open: waiting for ASRLab's public key at /home/ifarlab/stlc_keys/asrlab_submit.pub (IP 192.168.3.90 ready in inbox/stlc_account.env)
9   registered SUT versions   OK    to ASRLab: IFARLAB-QC-1.0.0.sut.tar, IFARLAB-QC-1.1.0.sut.tar; not delivered: 1.2.0; 1.0.0 (61f3a5adbf42…), 1.1.0 (50df31813ce6…), 1.2.0 (61f3a5adbf42…, fixes D-2026-0001); installed and unchanged
10  current QCR set           OK    QCR-2026-11-24: QCR-001 non_functional mandatory, QCR-002 functional mandatory
--------------------------------------------------------------------------------------------------------------
NOT READY: 2 item(s) FAIL
exit=1
```

Kırmızı kalan iki kalem yalnız ASRLab'dan gelecek girdilere bağlı: gelen kutusu adresi (7) ve public key (8). Başka kırmızı yok.

## 7. ASRLab bilgileri gelince elle yapılacaklar

1. ASRLab'ın public key dosyasını bu makineye koy (ör. `~/ASRLAB_KEY.pub`).
2. Önce deneme kipini çalıştır ve çıktıyı oku:

   ```
   inbox/asrlab_baglanti_kur.sh --asrlab-key ~/ASRLAB_KEY.pub --inbox-host <host> --inbox-port <port> \
       --inbox-user <kullanıcı> --inbox-dir <tam dizin> --host-fingerprint <SHA256:...> --dry-run
   ```
3. Aynı komutu `--dry-run` olmadan çalıştır. 1. adımda sudo parolası istenir.
4. Betiğin sonunda basılan `trace preflight` tablosunu oku. Hepsi OK ve "READY for the joint test" olmalı. Kırmızı satır varsa sebebi o satırda yazar.

## 8. Kendi varsayımlarım

| # | Konu | Karar |
|---|---|---|
| A1 | Kararların metni | Mesajdaki "[ÖNERİ: …]" metinleri olduğu gibi karar olarak yazıldı |
| A2 | Önek kararının uygulanması | Kabul kontrolünde IFARLAB yapılandırması (`allowed_test_case_prefixes`). Sözleşme şemasına girmedi; bu yüzden vektörler değişmedi |
| A3 | Paket sürümü | Kararlar README'ye ve M1 değişiklikleri tek sürümde: 1.2.3 |
| A4 | Mutant şemaları | Alanlar ve kurallar 1.2.2 ile aynı; yalnız "kanonik v1.0" işareti, her alana anlam ve örnek eklendi |
| A5 | Gelen kutusu izleyicisi | Path birimi şimdi kurulmadı, bağlantı betiğine bağlandı. Hesap yokken izlenecek dizin de yok. Kurma komutu ve hesap betiğinin ACL satırları izin sınıflandırıcısı tarafından bir kez engellendi; sonra dosya olarak yazıldı, kurulmadı |
| A6 | ACL | Hesap betiği IFARLAB kullanıcısına gelen kutusunda `setfacl` ile izin verir. Grup üyeliği yeni bir oturum ister; çalışan systemd user yöneticisi bunu görmez |
| A7 | Bağlantı betiğinin deneme kipi | Hesap betiğini çağırmaz, ne yapacağını yazar. Hiçbir komut çalıştırmaz, ağa çıkmaz |
| A8 | Yazma testi | Test dosyası gelen kutusuna yazılır ve ardından silinmeye çalışılır. Silinemezse not edilir, dosya kalır (adı `IFARLAB_baglanti_testi_*`) |
| A9 | Teslim klasörü | SUT paketleri kopya (her biri 446 MB). Kılavuz ve SSH bilgileri de eklendi (`ASRLAB_ICIN_OKU.md` bunlara atıf yapıyor) |
| A10 | Ön kontrol öncesi altın koşu | Bugünkü altın koşular (`R-20261125-8020…8037`) aynı twin_config hash'iyle (`537e4ef8…`) yapıldığı için geçerli sayıldı; yeniden koşulmadı |

## 9. Testler ve yedek

- **Testler.** 211 otomatik test geçiyor (mock/birim). Bugün eklenen: önek denetimi.
- **Gerçek twin.** 16 twin'le ön kontrol (Bölüm 6).
- **Yedek.** Bu rapordan sonra alındı: kimlik kayıt defteri ve üretim kökü dahil. Yol bu raporun commit'inden sonraki son satırdadır: `~/stlc_backups/stlc_20261125_*_sonrapor.tgz`.
