# ASRLab için oku — IFARLAB teslimi (25 Kasım 2026)

Önce doğrulayın: `sha256sum -c SHA256SUMS` (bu klasörde; her satır OK olmalı).

## Sürümler ve sha256'lar

- **Sözleşme paketi:** `ifarlab-stlc-contracts-1.2.3.tar`, sha256 `4f8678d74764d7b325308b078bbcb1b2aae62ede6014c284f35f1eae94e26539`.
  - Güncel paket **1.2.3**'tür; 1.2.0, 1.2.1 ve 1.2.2 kullanılmaz.
  - İçinde 53 vektör var: `python3 verdict_engine.py vectors vectors` → `53 passed, 0 failed` olmalı.
- **Robot sözleşmesi:** `robot_capabilities.json`, onaylı. sha256 **`9c0267b79f6ba630778f15b0b98ddbf0396cbfa15e5d91fa7236c059dd905da0`**.
  - Manifest'teki `contract_sha256` bu değer olmalı.
  - Eski `580d1637…` değeri artık geçersiz: o değerle gelen gönderim REJECTED olur.
- **SUT paketleri:**

  | Paket | sha256 | `source_sha256` |
  |---|---|---|
  | `IFARLAB-QC-1.0.0.sut.tar` | `8a612713dd65ea5cfd13f7aafca0701fee2257e9705709a491e34c7544373f0a` | `61f3a5adbf422d3c3d07e83bbcaa729c90c7ac217e18843530d5f5f5b273c439` |
  | `IFARLAB-QC-1.1.0.sut.tar` | `627025d7a675d8a1e5630399b7ef5bf519330d05ec677b7436c2b9bc8461126d` | `50df31813ce67cefe5bce7a2d782f951a19841014a6f055c16dc3611bb52df5c` |

  SUT 1.2.0 bu teslimde yok ve verilmeyecek.
- **QCR seti:** `requirements.json` (`QCR-2026-11-24`), sha256 `eba3604eae38b6da463e8c0100077cc986a18d10cd374e487354e786afa05270`. QCR-001 ve QCR-002, ikisi de `mandatory`.

## IFARLAB kararları (25 Kasım)

- **Onaylı LLM (Karar 24, NFR-04).** ASRLab'daki yerel LM Studio modeli.
  - Adı ve sürümü ASRLab tarafından yazılı bildirilecek.
  - SUT kaynak kodu yalnız bu modele gider; bulut sağlayıcılarına SUT kaynağı gitmez.
  - Manifest → `generation.provider/model/model_version` bu modeli göstermeli.
- **Test case önekleri:** yalnız `REF` ve `MOTION`. Başka önekli test case IFARLAB kabul kontrolünde REJECTED olur.
- **Eşikler.** Altın koşu PTP toleransı ±%1; RTF eşiği 0,7.
- **Altın koşu.** Her gün 08:30, 16 twin'de.

## SSH bilgileri (ASRLab → IFARLAB gönderimi)

- **Host ve port:** `192.168.3.10`, `22`.
- **Kullanıcı:** `stlc`. Anahtarınız gelince açılacak; yalnız `from="192.168.3.90"` ile geçerli.
- **Gönderim komutu (test):** `tar -cf - NAME.py NAME.manifest.json | ssh -p 22 stlc@192.168.3.10 submit NAME.py`.
- **Gönderim komutu (mutant isteği):** `ssh -p 22 stlc@192.168.3.10 mutant <MUTANT_ID>.mutant_request.json < <MUTANT_ID>.mutant_request.json`.
  - Ad `M-YYYY-NNNN.mutant_request.json` olmalı; gövde tek bir JSON dosyası, en fazla 64 KB.
  - Gövde `mutant_request.schema.json`'a uymalı; içindeki `mutant_id` adla aynı, `diff.sha256` = sha256(`diff.text`) olmalı.
  - Geçersiz istek reddedilir (çıkış kodu sıfır değil, sebep stderr'de).
- **Hesabın yetkisi:** hesap yalnız bu iki komutu çalıştırır: scp/sftp ve kabuk yok.
- **Gelen kutusu:** `/var/lib/stlc/inbox/incoming`.
- **Host key parmak izleri:**
  - ED25519 `SHA256:oQ22UEvSDhvMQCe7dZI0kJAxteikMlcHP8alP5r7QQY`;
  - ECDSA `SHA256:2A3Kkw5nNr1maN5tSIaXHS6h99Z0sIaMLdi7o2fvWbM`;
  - RSA `SHA256:nruziG1/w1PLlp1cKbvXisJ8z7eJqN0VxgzRSFsLxjM`.

  İlk bağlantıda ED25519 değerini doğrulayın. Ayrıntılar `IFARLAB_SSH_BILGILERI.md`'de.
- **IFARLAB → ASRLab teslimi:** IFARLAB'ın anahtarı `ifarlab_stlc_delivery_ed25519.pub`. Gelen kutunuzda `restrict,from="192.168.3.10"` ile, yalnız SFTP yazma yetkisiyle tanımlayın.

## Gönderim kuralları

- **`submission_id`:** `S-YYYY-MM-DD-NNNN`. Günlük sıra **0001–9000** ASRLab'ındır; 9001–9999 IFARLAB'ın yerel denemelerine ayrılmıştır.
- **Dosya adı:** `<submission_id>__<ilk test_case_id>[+N]__<kısa_ad>.py`, yanında aynı gövdeyle `.manifest.json`.
  - `kısa_ad`, test fonksiyonunun `test_<test_case_id küçük harf>_` sonrasıdır (snake_case, en fazla 40 karakter).
  - Birden çok test case varsa ilkinin kimliği ve kalan sayısı yazılır (`REF_001+2`).
  - Koddaki her test manifest'te, manifest'teki her test kodda olmalı.
- **Manifest:**
  - `contract_sha256` = `9c0267b7…` (yukarıda);
  - `sut` = `{"sut_id": "IFARLAB-QC", "version": "1.0.0", "source_sha256": "<sut_release.json'daki değer>"}`, birebir;
  - `requirements_set_version` = `QCR-2026-11-24`;
  - `expected_outcome`, `expected_reason` ve `oracle` QCR'den birebir kopyalanır.
- **QCR önceliği:** her QCR `priority` taşır (`mandatory` | `desired`, varsayılan yok). Her `mandatory` QCR için en az bir test case (GEN-01). Önceliği olmayan QCR'ye bağlı gönderim REJECTED olur.
- **Tekrar:** aynı `submission_id` + aynı kod ikinci kez gelirse yeni koşu açılmaz. Aynı `submission_id` farklı kodla gelirse REJECTED olur. Elle istenen tekrar, **yeni** bir `submission_id` ile yapılır.

## SUT 1.1.0 ve 1.2.x

- **1.1.0'daki notu test üreticisine vermeyin.** 1.1.0 paketinin `sut_release.json` → `notes` alanı ve `README.md`'si bu sürümün **enjekte hatalı** olduğunu yazar (AT-02 gösterimi). Bu not test üretimine (LLM'e, prompt'a) **verilmeyecek**; testler hatayı bilmeden üretilmeli.
- **1.2.x'in yayını.** Ortak testte ASRLab 1.1.0'daki hata için kayıt açınca (`D-YYYY-NNNN`), IFARLAB QC ekibi düzeltmeyi aynı kaynaktan (1.0.0 ile bayt bayt aynı), **o hata kimliğiyle** 1.2.1 olarak yayınlar (`fixes: [D-YYYY-NNNN]`). 1.2.0 hiçbir zaman verilmez.

## ASRLab'dan beklenenler

1. Gönderim için **public key** (ed25519) ve gönderen makinenin IP'sinin 192.168.3.90 olduğu teyidi.
2. Sonuç **gelen kutusunun adresi**: host, port, kullanıcı, tam dizin; ve o SSH sunucusunun **host-key parmak izi** (SHA256).
3. **53 vektörün sonucu**, kendi motorunuzla. Reset vektörlerinde (test case 13, 14, 15, 25, 26; gereksinim 05) farklılık bekleniyor: tasarım 10.3, README.
4. **Mutant şema farkları:** `mutant_request` / `mutant_result` v1.0 kanoniktir (`MUTANT_SEMA.md`). Farklarınızı öneri olarak gönderin. İstek şöyle gönderilir: `ssh -p 22 stlc@192.168.3.10 mutant <MUTANT_ID>.mutant_request.json < <MUTANT_ID>.mutant_request.json`.
5. **Onaylı LLM modelinin adı ve sürümü**, yazılı.

## Ortak test adımları (ayrıntı: `ORTAK_TEST_KILAVUZU.md`)

0. **Ön kontrol.** IFARLAB `trace preflight`'ı çalıştırır; 10 kalem OK olmalı.
1. **AT-01.** ASRLab REF_001, REF_002, REF_004'ü SUT 1.0.0 için gönderir. Beklenen: QCR-001 ve QCR-002 PASS, kapsama %100.
2. **AT-05.** Bir gönderim kasıtlı olarak eski `contract_sha256 580d1637…` ile gelir. Beklenen: REJECTED ve `<submission_id>__REJECTED.result.tar`.
3. **AT-02.** SUT 1.1.0 içe alınır, ASRLab regresyonu başlatır. Beklenen: QCR-001 FAIL ve gerileme. ASRLab hata kaydını açar; IFARLAB 1.2.1'i o kimlikle yayınlar; ASRLab regresyonu yeniden başlatır. Beklenen: hepsi PASS.
4. **Mutant.** ASRLab isteği gönderir: `ssh -p 22 stlc@192.168.3.10 mutant <MUTANT_ID>.mutant_request.json < <MUTANT_ID>.mutant_request.json`. IFARLAB isteği kendiliğinden mutant hattına verir: kayıt, derleme ve yalnız listelenen test case'ler. Beklenen: `<mutant_id>__MUTANT.result.tar` yalnız üretim kökünden, sonuç paketleriyle aynı SSH yolundan döner; kararlar değişmez.
5. **Tekrar.** Aynı paket iki kez gönderilir. Beklenen: yeni koşu ya da kayıt oluşmaz.
6. **Teslim.** Sonuç paketleri SSH ile ASRLab gelen kutusuna gelir. ASRLab sha256'ları doğrular; aynı `run_id` ikinci kez içe alınmaz.
