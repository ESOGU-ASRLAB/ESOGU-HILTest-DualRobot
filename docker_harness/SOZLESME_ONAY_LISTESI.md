# `robot_capabilities.json` — onay listesi (K7.4, 25 Kasım 2026)

> **Güncelleme (25 Kasım 2026).** Sözleşme 25 Kasım düzeltmeleriyle onaylandı (`approved_by: "[Cem Süha Yılmaz]"`). Yeni sha256 `9c0267b7…`. Ayrıntılar `SOZLESME_ONAY_25112026.md`'de. Aşağıdaki tablo onaydan önceki durumdur. 1, 2 ve 8 kapandı; Q1–Q5 (3–7) ve 9 açık.

Durum: `meta.status = "DRAFT - requires manual approval"`, `approval.approved = false`. Dosyanın sha256'sı `580d1637d385c8602fd3ff1f4f12e913030b156eb0f0c146cdaf311db98001d9`; manifest'teki `contract_sha256` budur. **Dosya IFARLAB tarafından onaylanmadı ve değiştirilmedi.** Onay insan kararıdır: `approval` bloğu (`approved`, `approved_by`, `approved_at`) onaylayan tarafından doldurulur. Dosya değişince sha256'sı değişir ve bütün kararlar STALE olur (sözleşme tetikleyicisi). Bu yüzden onay, bir gönderim dalgasından önce yapılmalıdır.

## Onaylanacak ya da kapatılacak maddeler

| # | Madde | Bugünkü durum | Kim karar verir / nasıl kapanır |
|---|---|---|---|
| 1 | Sözleşmenin tamamı (`meta.status`, `approval`) | DRAFT, onay yok | IFARLAB sorumlusu + ASRLab |
| 2 | `pinned_sources.sha256` | Workspace'teki 6 dosyanın hash'i 25 Kasım'da tuttu: joint_limits, SRDF, moveit_controllers, ompl_planning, whole_cell_sim_controllers, ifarlab_digital_twin.launch.py. İmage içindeki 4 dosya ve image kimliği (`ros2-exec-harness:0.3.2`) twin_config'teki digest'le izleniyor | Onaylayan doğrular |
| 3 | Q1: hız ölçeği > 1,0 ya da ≤ 0 iken MoveIt ne yapıyor (`limits.scaling.out_of_range_behaviour` = unverified) | Ölçülmedi | `probe_capabilities.py` ile canlı twin'de ölçülür |
| 4 | Q2: `move_home_safe()` pozları erişilebilir mi (`api … move_home_safe.caveat` = unverified poses) | Ölçülmedi | Probe |
| 5 | Q3: doğrulanmış Kartezyen hedef seti ve erişilebilirlik haritası (`workspace.approximate_reachable_box_world_m` = unverified) | Yalnız geometri; çarpışmalar hesaba katılmamış | Probe (`/sim/compute_ik`, çarpışma kontrolüyle) |
| 6 | Q4: planlama başarısız olunca `wait_until_executed()` süresi | Ölçülmedi | Probe |
| 7 | Q5: `pymoveit2_sim` `compute_fk`/`compute_ik` `sim/` önekli servislere bağlanacak mı; o zamana kadar yasak | Karar bekliyor | Karar (harness değişikliği = yeni image etiketi) |
| 8 | Referans hareketler (REF_001…REF_004, `intermediate_point` üzerinden) sözleşmeye "doğrulanmış hedefler" olarak girsin mi | İP2'de ölçüldü (`studies/ip2_motion`), sözleşmede yok | IFARLAB + ASRLab; girerse sözleşme sürümü artar |
| 9 | Test case önekleri (REF, MOTION, INSP, …) | ASRLab'ın listesi bekleniyor | ASRLab |
