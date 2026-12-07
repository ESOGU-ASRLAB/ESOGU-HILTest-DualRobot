# Aktarım yalnız SSH ile yapılır (K5; tasarım Karar 13, Bölüm 6.1)

## Doğrulama (24 Kasım 2026)

| Yol | Ne kullanılıyor | HTTP var mı |
|---|---|---|
| ASRLab → IFARLAB gönderim | `scp` ile `~/stlc_runs/` + `ssh … run_test.sh` (bugün); `stlc` hesabıyla `stlc_submit` (hesap açılınca) | Yok |
| IFARLAB → ASRLab sonuç paketi | `stlc_trace/delivery.py`: yalnız `scp -q -s` (SFTP kipi), `BatchMode=yes` | Yok |
| REJECTED paketi, `mutant_result` paketi | Aynı `delivery.py` yolu | Yok |

- **Harness taraması.** `docker_harness` altında (çalışma dosyaları `studies/` hariç) HTTP istemcisi ya da sunucusu yok: `urllib`, `requests`, `http.server`, `http.client`, `curl`, `wget` ve `flask` kullanılmıyor. Bu durum `tests/test_delivery.py::OnlySsh` testiyle sabitlendi.
- **Panel** (`user_interface`, Flask, port 8080) yalnız iç gösterim içindir. Aktarımda kullanılmaz.
  - Test dosyası ya da manifest kabul eden bir HTTP ucu yok: `request.files` yok, kod alan bir gövde yok.
  - `POST /api/stlc/tests` yalnız `~/stlc_runs/`'a zaten `scp` ile gelmiş dosyaları operatör için `run_test.sh` üzerinden yeniden koşturur.
  - `GET /api/trace/file/<run_id>/<ad>` koşu klasöründeki dosyaları panelde göstermek içindir. ASRLab sonuçları buradan almaz; sonuç paketi `scp` ile gider.
- **Öneri (panel, SUT değil).** Panel `0.0.0.0:8080`'e bağlanıyor ve kimlik doğrulaması yok. Ağdaki bir makine `POST /api/stlc/tests` ile koşu tetikleyebilir. Panel yalnız PC2'den kullanılacaksa `127.0.0.1`'e bağlanması ya da 8080'in güvenlik duvarında kapatılması önerilir. Değiştirilmedi; operatörün panele hangi makineden baktığı bilinmiyor.

## `stlc` hesabı (açılmadı)

Betik hazır: `inbox/setup_stlc_account.sh ASRLAB_IP PUBKEY_FILE [--apply]`. Hesap ASRLab'ın girdileri gelince, insan onayıyla açılır.

| Gerekli girdi | Kimden | Ne için |
|---|---|---|
| ASRLab gönderen makinesinin IP'si (PC1) | ASRLab | `authorized_keys` içinde `from="…"` |
| ASRLab'ın gönderim için public key'i (ed25519) | ASRLab | `command="stlc_submit",restrict` anahtarı |
| ASRLab gelen kutusu: host, port, kullanıcı, uzak dizin | ASRLab | `stlc_trace.json` → `delivery.host/user/port/remote_dir` |
| ASRLab SSH sunucusunun host key parmak izi | ASRLab | `known_hosts`; ilk bağlantıda doğrulama |
| IFARLAB'ın teslim anahtarı (public) | IFARLAB → ASRLab | ASRLab'daki kısıtlı hesapta `restrict,from="192.168.3.10"` |

Hesap açılmadan önce yapılacaklar:
1. `setup_stlc_account.sh IP KEY` (deneme kipi) çıktısını gözden geçir.
2. `--apply` ile hesabı aç.
3. ASRLab'dan bir deneme gönderimi yap ve sonuç paketinin `deliver --pending` ile gittiğini doğrula.

24 Kasım'da hesap yok (`id stlc`: no such user); `/etc/ssh/sshd_config.d/` boş.

## Yalnız üretim kökü teslim eder (25 Kasım 2026)

- **Teslim edilen tek kök.** ASRLab'a yalnız üretim kökünün (`~/stlc_runs/runs`) paketleri gider. Ortak test ve sonraki gerçek işler burada yapılır.
- **Deneme ve gösterim kökleri reddedilir.** `ip1_acceptance`, `ip3_acceptance`, `demo_*`, `k_20261124`, `hazirlik_*` ve altın koşu arşivi için:
  - `python3 -m stlc_trace deliver …` `REFUSED` ile çıkar (exit 1);
  - `delivery.deliver()` `scp` çağırmaz, `refused` döner;
  - arka plan teslim işçisi başlamaz.

  Denetim yola göre yapılır: `realpath(runs_root) == ~/stlc_runs/runs`.

## Kimlikler bütün köklerde tek (25 Kasım 2026)

- **Ortak kayıt defteri.** `stlc_trace/ids.py`; dosya `~/stlc_runs/.ids/ids.sqlite`. Bir kökün `stlc_trace.json`'u bu yolu değiştiremez.
- **`run_id`.** Bir gün için tek sayaç, bütün kökler ve bütün koşu türleri için ortak: doğrulama, regresyon, mutant, altın koşu. Sayaç o gün herhangi bir kökte kullanılmış en büyük numaradan devam eder.
- **Altın koşular.** 8xxx aralığı kalktı; altın koşular da aynı sayacı kullanır. Eski 8xxx kimlikleri kayıtta duruyor; bu yüzden 2026-11-25'te sayaç `R-20261125-8036`'dan devam eder.
- **`submission_id`.** ASRLab'ın gönderdiği her kimlik kayda alınır. IFARLAB'ın kendi ürettiği yerel kimlikler (`trace regress`) günün 9001–9999 aralığındadır (belgelenmiş aralık).
- **Doldurma.** İlk kullanımda bütün bilinen kökler taranır. `python3 -m stlc_trace ids seed` ile tarama tekrarlanır, `ids show` ile durum görülür.
- **Önceden oluşmuş çakışmalar silinmedi.** Kayıtlar değiştirilemez; çakışanlar hep deneme köklerinde ve hiçbiri teslim edilmeyecek:
  - `R-20261125-0001` hem `k_20261124`'te hem `hazirlik_20261125`'te var;
  - 23 Kasım deneme ve gösterim kökleri (`ip3_acceptance`, `demo_*`) aynı `R-20261123-000N` kimliklerini taşıyor.

## SUT sürüm paketlerinin teslimi (25 Kasım 2026)

- **Teslim edilenler.** ASRLab'a yalnız `~/stlc_runs/sut_dist/TESLIM.json` → `deliver` listesindeki paketler verilir: 1.0.0 ve 1.1.0; ortak testte yayınlanınca 1.2.1.
- **Teslim edilmeyen.** **SUT 1.2.0 hiçbir zaman teslim edilmez.** Paketi `sut_dist/teslim_edilmez/` altında, yanında `TESLIM_EDILMEZ.txt` uyarısıyla duruyor. IFARLAB'da kayıtlı ve derli; yalnız iç kullanım içindir.
- **Ön kontrol.** `trace preflight` satır 9, `TESLIM.json` 1.2.0'ı listelerse FAIL verir.
- **1.2.1 nasıl yayınlanır.** Ortak testte, ASRLab'ın açtığı hata kimliğiyle aynı kaynaktan: `tools/build_sut_dist.py --release 1.2.1 --fix D-YYYY-NNNN --from ~/stlc_runs/sut`.
