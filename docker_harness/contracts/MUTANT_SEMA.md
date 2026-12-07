# Mutant şemaları — ortak test için kanonik, v1.0 (IFARLAB, 25 Kasım 2026)

- **Kanonik sürüm.** `schemas/mutant_request.schema.json` ve `schemas/mutant_result.schema.json` ortak test için **kanoniktir** (`schema_version` 1.0).
- **ASRLab ne yapar.** Kendi şemasını bunlarla karşılaştırır ve farkları IFARLAB'a **öneri** olarak gönderir. Kabul edilen bir fark yeni bir sözleşme paketi sürümüyle gelir.
- **Kural (Karar 25).**
  - IFARLAB mutantı ayrı bir SUT sürümü olarak kaydeder: `<base>-mut.NNNN`, `kind: mutant`.
  - Mutantı ayrı bir install dizinine derler ve **yalnız** istenen test case'leri koşar.
  - Mutant koşuları hiçbir gereksinim kararına, regresyona, orana ve sürüm adayına girmez.
  - Mutasyon skorunu ASRLab hesaplar.
- **Akış.**
  1. ASRLab `mutant_request.json`'u SSH ile gönderir.
  2. IFARLAB `trace mutant-request DOSYA --wait` ile koşar.
  3. `<mutant_id>__MUTANT.result.tar` (içinde `mutant_result.json`) sonuç paketleriyle aynı yoldan döner. Her koşunun kendi sonuç paketi de gider; içindeki `verdict.json` `mutant_id` taşır.

## `mutant_request.json` (ASRLab → IFARLAB)

| Alan | Zorunlu | Anlamı | Örnek |
|---|---|---|---|
| `schema_version` | evet | version of this schema; 1.0 | `"1.0"` |
| `mutant_id` | evet | ASRLab's id of the mutant, M-YYYY-NNNN; unique, never reused. IFARLAB names the SUT version after its number | `"M-2026-0007"` |
| `base_version` | evet | the released SUT version the mutant is made from (sut_id, version, source_sha256 exactly as registered at IFARLAB); never a mutant | `{"sut_id": "IFARLAB-QC", "version": "1.1.0", "source_sha256": "50df3181…(64 hex)"}` |
| `mutation_type` | evet | kind of change, snake_case; list agreed with ASRLab (e.g. config_parameter, operator_replacement, constant_change) | `"config_parameter"` |
| `description` | hayır | one line for people; not used by any decision | `"UR10e joint velocity limits halved"` |
| `diff` | evet | the change itself | `{"format": "unified", "text": "--- a/…", "sha256": "3f0c9b2e7d4a1c5b8e6f0a2d4c6b8e0f1a3c5e7b9d1f3a5c7e9b1d3f5a7c9e1b"}` |
| `diff.format` | evet | always unified (diff -u / git diff), paths a/<pkg>/... b/<pkg>/... | `"unified"` |
| `diff.text` | evet | the whole diff as text; must apply with patch -p1 to the base source archive, otherwise the request is refused | `"--- a/pkg/f.yaml\n+++ b/pkg/f.yaml\n..."` |
| `diff.sha256` | evet | sha256 of the UTF-8 bytes of text; checked before anything else | `"3f0c9b2e7d4a1c5b8e6f0a2d4c6b8e0f1a3c5e7b9d1f3a5c7e9b1d3f5a7c9e1b"` |
| `test_case_ids` | evet | the sampled test cases to run on the mutant (each once); a test case IFARLAB has no admitted run of is reported in mutant_result.not_run | `["REF_001", "REF_002"]` |
| `selection` | evet | selection record (decision 25: the selection and its seed are recorded) | `{"method": "random sample", "seed": 20261125, "population": 40}` |
| `selection.method` | evet | how ASRLab chose this mutant / these test cases | `"random sample of config_parameter mutants"` |
| `selection.seed` | evet | seed of that choice (reproducibility) | `20261125` |
| `selection.population` | hayır | how many candidates the choice was made from | `40` |
| `requested_at` | hayır | when ASRLab made the request (ISO-8601 with offset) | `"2026-11-26T10:00:00+03:00"` |
| `requested_by` | hayır | who/what made it | `"STLC Manager"` |

## `mutant_result.json` (IFARLAB → ASRLab)

| Alan | Zorunlu | Anlamı | Örnek |
|---|---|---|---|
| `schema_version` | evet | version of this schema; 1.0 | `"1.0"` |
| `mutant_id` | evet | the mutant_id of the request | `"M-2026-0007"` |
| `sut` | evet | the mutant SUT version IFARLAB registered (version <base>-mut.NNNN, kind mutant) | `{"sut_id": "IFARLAB-QC", "version": "1.1.0-mut.0007", "source_sha256": "9a1e…(64 hex)"}` |
| `base_version` | evet | the base version of the request | `"1.1.0"` |
| `request_sha256` | hayır | sha256 of the exact bytes of the mutant_request.json IFARLAB received | `"3f0c9b2e7d4a1c5b8e6f0a2d4c6b8e0f1a3c5e7b9d1f3a5c7e9b1d3f5a7c9e1b"` |
| `outcome` | evet | killed | survived | inconclusive (rule above) | `"killed"` |
| `killed_by` | hayır | run_ids with a FAIL of fail_cause sut (empty unless killed) | `["R-20261126-0041"]` |
| `run_ids` | evet | every run made for this mutant | `["R-20261126-0041", "R-20261126-0042"]` |
| `runs` | evet | one entry per run: its test case verdict (the run's own result package carries verdict.json with mutant_id) | `[{"run_id": "R-20261126-0041", "test_case_id": "REF_001", "verdict": "FAIL", "fail_cause": "sut", "reason": "QCR-001: trajectory_duration_s 20.51 > 20 s"}]` |
| `not_run` | hayır | requested test cases that were not run, with the reason | `[{"test_case_id": "MOTION_009", "reason": "no admitted run of MOTION_009 to re-use"}]` |
| `decided_at` | hayır | when IFARLAB wrote the result | `"2026-11-26T10:30:00+03:00"` |
| `engine_version` | hayır | verdict engine version of the runs | `"2.6.0"` |

## Tam örnekler

`examples/mutant_request.example.json`:

```json
{
  "base_version": {
    "source_sha256": "96f70d2c9ca95ee7078babb9f585af7642b8d9130cd829f7b53af7ab8cf57612",
    "sut_id": "IFARLAB-QC",
    "version": "1.2.0"
  },
  "description": "default acceleration scaling halved",
  "diff": {
    "format": "unified",
    "sha256": "832f954923fa36f18f21e1d97ec6325de353dd917b1a1728840d76650e5dca7e",
    "text": "--- a/sim_ifarlab_moveit_config/config/joint_limits.yaml\n+++ b/sim_ifarlab_moveit_config/config/joint_limits.yaml\n@@ -1,3 +1,3 @@\n default_velocity_scaling_factor: 0.1\n-default_acceleration_scaling_factor: 0.1\n+default_acceleration_scaling_factor: 0.05\n joint_limits:\n"
  },
  "mutant_id": "M-2026-0007",
  "mutation_type": "config_parameter",
  "requested_at": "2026-11-24T10:00:00+03:00",
  "requested_by": "STLC Manager (example)",
  "schema_version": "1.0",
  "selection": {
    "method": "random sample of config_parameter mutants",
    "population": 40,
    "seed": 20261124
  },
  "test_case_ids": [
    "REF_001",
    "REF_002"
  ]
}
```

`examples/mutant_result.example.json`:

```json
{
  "base_version": "1.2.0",
  "decided_at": "2026-11-24T10:30:00+03:00",
  "engine_version": "2.6.0",
  "killed_by": [
    "R-20261124-0101"
  ],
  "mutant_id": "M-2026-0007",
  "not_run": [],
  "outcome": "killed",
  "request_sha256": "1f58b9145b24d108d7ac38887338b3ea3229833b9c1e418250343f907bfd1047",
  "run_ids": [
    "R-20261124-0101",
    "R-20261124-0102"
  ],
  "runs": [
    {
      "fail_cause": "sut",
      "reason": "QCR-001: trajectory_duration_s 27.3 > 20 s",
      "run_id": "R-20261124-0101",
      "test_case_id": "REF_001",
      "verdict": "FAIL"
    },
    {
      "fail_cause": null,
      "reason": "all checks passed",
      "run_id": "R-20261124-0102",
      "test_case_id": "REF_002",
      "verdict": "PASS"
    }
  ],
  "schema_version": "1.0",
  "sut": {
    "source_sha256": "8a483fdf14ab7338af3fca4bff71832400dcaa3d78adaf6f1a0f38629f175db0",
    "sut_id": "IFARLAB-QC",
    "version": "1.2.0-mut.0007"
  }
}
```
