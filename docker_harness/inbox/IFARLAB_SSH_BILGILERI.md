# IFARLAB SSH bilgileri (25 Kasım 2026)

Bilgiler sudo gerekmeden çıkarıldı:
- dinleyen port: `ss -ltn`;
- `sshd_config` ve `sshd_config.d` içinde `Port` satırı yok, yani varsayılan 22;
- host key parmak izleri: `ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub`; bu dosyalar herkesçe okunabilir.

## ASRLab → IFARLAB (gönderim)

| | |
|---|---|
| Host | `192.168.3.10` (IFARLAB PC2, arayüz enp0s31f6) |
| Port | `22` |
| Kullanıcı | `stlc`. Hesap ASRLab'ın public key'i gelince açılacak; anahtar yalnız `from="192.168.3.90"` ile geçerli |
| Komut | `tar -cf - NAME.py NAME.manifest.json \| ssh -p 22 stlc@192.168.3.10 submit NAME.py`. Hesap yalnız bu komutu çalıştırır (ForceCommand `stlc_submit`): kabuk yok, scp/sftp yok, yönlendirme yok |
| Mutant isteği | `ssh -p 22 stlc@192.168.3.10 mutant <MUTANT_ID>.mutant_request.json < <MUTANT_ID>.mutant_request.json`. Ad `M-YYYY-NNNN.mutant_request.json`, gövde ≤ 64 KB tek JSON, şemaya göre doğrulanır |
| Gelen kutusu | `/var/lib/stlc/inbox/incoming` (tam yol). `stlc_submit` dosyaları yalnız buraya yazar; tam gönderim için `NAME.ready` işareti koyar. IFARLAB'da `stlc-inbox.path` birimi işareti görünce dağıtıcıyı başlatır |
| Host key (ED25519) | `SHA256:oQ22UEvSDhvMQCe7dZI0kJAxteikMlcHP8alP5r7QQY` |
| Host key (ECDSA) | `SHA256:2A3Kkw5nNr1maN5tSIaXHS6h99Z0sIaMLdi7o2fvWbM` |
| Host key (RSA 3072) | `SHA256:nruziG1/w1PLlp1cKbvXisJ8z7eJqN0VxgzRSFsLxjM` |
| known_hosts satırı (ED25519) | `192.168.3.10 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPCN6jlAwdbUAiVSc0HZEK6Tcc4b9mLeFdx3YBgMh4rb` |

ASRLab ilk bağlantıda sunucunun ED25519 parmak izinin yukarıdakiyle aynı olduğunu doğrulamalıdır.

## IFARLAB → ASRLab (sonuç teslimi)

| | |
|---|---|
| Kaynak IP | `192.168.3.10` |
| Yöntem | `scp -s` (SFTP kipi), `BatchMode=yes`; yalnız dosya yazma |
| Teslim anahtarı (public) | `inbox/ifarlab_stlc_delivery_ed25519.pub`, parmak izi `SHA256:3VQihQIqSUaGDQYyZThz3VbzWqk8inlP/sSKEYInEjs` |
| ASRLab'da önerilen `authorized_keys` satırı | `restrict,from="192.168.3.10" <anahtar>`; hesap yalnız gelen kutusuna yazabilen bir internal-sftp hesabı olmalı |
| ASRLab'dan beklenen | gelen kutusunun host, port, kullanıcı ve dizini; ASRLab SSH sunucusunun host-key parmak izi (SHA256) |
