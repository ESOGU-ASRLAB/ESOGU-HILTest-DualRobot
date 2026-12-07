#!/bin/bash
# uctan_uca_gosterim.sh -- the IFARLAB end-to-end demonstration on real twins (IP5).
#
#   demo/uctan_uca_gosterim.sh                 # whole flow, no stops (about 15 min)
#   PAUSE=1 demo/uctan_uca_gosterim.sh         # stop after every step (show the panel)
#   DEMO_ROOT=~/stlc_runs/demo_x demo/...      # where the run archive of this demo goes
#
# SUT 1.0.0 -> AT-01 -> injected fault 1.1.0 -> FAIL + regression -> MOCK D/P -> 1.2.0 ->
# regression PASS -> MOCK RC/PRM -> promotion gate -> MOCK DEP -> AT-08 chain report ->
# AT-06 analogue (new twin_config closes the gate) -> twins stopped.
# Every step prints what to look at in the panel (http://localhost:8080, run the dashboard
# with STLC_TRACE_CONFIG=$DEMO_ROOT/stlc_trace.json) and, for MOCK steps, what replaces them
# once ASRLab's real part exists. Simulation only: domain 10+N twins, never the real robot.
# The SUT store (immutable, version-keyed) is shared: SUT_ROOT (default ip1_acceptance's).
main() {
set -e
H="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
D="$H/demo"
DEMO_ROOT="${DEMO_ROOT:-$HOME/stlc_runs/demo_$(date +%Y%m%d_%H%M%S)}"
SUT_ROOT="${SUT_ROOT:-$HOME/stlc_runs/ip1_acceptance/sut}"
PAUSE="${PAUSE:-0}"
DAY="$(date +%Y-%m-%d)"
mkdir -p "$DEMO_ROOT/inbox" "$DEMO_ROOT/mock_records"
export STLC_TRACE_CONFIG="$DEMO_ROOT/stlc_trace.json"
python3 - "$DEMO_ROOT" "$SUT_ROOT" <<'PY'
import json, os, sys
R, S = sys.argv[1], sys.argv[2]
c = {k: os.path.join(R, v) for k, v in {"inbox": "inbox", "runs_root": "runs", "rejected_root": "rejected",
     "index_path": "index.sqlite", "outbox": "outbox", "requirements_archive": "requirements",
     "submissions_root": "submissions", "queue_path": "queue.sqlite", "scenario_catalog_path": "scenario_catalog.json",
     "records_root": "records", "twin_config_root": "twin_config"}.items()}
c["requirements_path"] = os.path.join(R, "inbox", "requirements.json"); c["sut_root"] = S
json.dump(c, open(os.path.join(R, "stlc_trace.json"), "w"), indent=1)
PY
cp "$H/contracts/examples/requirements.QCR-2026-11-24.json" "$DEMO_ROOT/inbox/requirements.json"
trace() { (cd "$H" && python3 -m stlc_trace "$@"); }
step() {
    echo; echo "=================================================================================="
    echo "ADIM $1: $2"; echo "Panelde: $3"; [[ -n "${4:-}" ]] && echo "MOCK -> ASRLab'ın gerçeği gelince: $4"
    echo "=================================================================================="
}
pause() { if [[ "$PAUSE" == 1 ]]; then read -r -p "devam için Enter... " _; fi; }
release() {  # VERSION PREVIOUS FIXES SRC_ROOT
    local v=$1 prev=$2 fix=$3 src=$4 out="$DEMO_ROOT/release_$1"
    trace sut-release "$v" --out "$out" ${prev:+--previous "$prev"} ${fix:+--fix "$fix"} ${src:+--src-root "$src"} >/dev/null
    trace sut-register "$out/sut_release.json" "$out/IFARLAB-QC-$v.src.tar.gz"
    trace sut-install "$v" --jobs 16
    [[ -f "$DEMO_ROOT/twin_config/TWIN-$v.json" ]] || trace twin-config new "TWIN-$v" --sut "$v"
}
mock() {  # FILE JSON
    echo "$2" > "$DEMO_ROOT/mock_records/$1"; trace record-add "$DEMO_ROOT/mock_records/$1"
}

step 0 "Hazırlık: QCR seti QCR-2026-11-24, SUT 1.0.0 (workspace'ten), twin_config" \
       "İzlenebilirlik sekmesi boş; SUT geçmişinde 1.0.0 görünür."
echo "demo root: $DEMO_ROOT"
release 1.0.0 "" "" ""
pause

step 1 "Twin'ler SUT 1.0.0 ile açılır (3 twin, domain 11-13, yalnız simülasyon)" \
       "STLC sekmesi -> twin tablosu: durum ready, 'SUT 1.0.0'; Camera ile web_camera görüntüsü."
"$H/twins/twins.sh" start 3 1 --sut IFARLAB-QC:1.0.0
pause

step 2 "AT-01: referans takım (REF_001 PTP, REF_002, REF_004) -> 3 test case = 3 koşu, 3 twin'de paralel" \
       "Kuyruk kartı (running), sonra İzlenebilirlik: SUT 1.0.0, QCR-001/002 PASS, kapsama %100; matris." \
       "test dosyası ve manifest ASRLab'ın STLC Manager'ından gelir (stlc hesabıyla submit ya da scp + run_test.sh)."
S1="S-$DAY-0001"
(cd "$H" && python3 stlc_trace/make_submission.py "$D/ref_suite.py" --submission-id "$S1" --out "$DEMO_ROOT/inbox" --sut 1.0.0 \
    --provider ifarlab-demo --model hand-written \
    --test test_ref_001_home_to_intermediate_ptp:REF_001:QCR-001,QCR-002:reach \
    --test test_ref_002_pose3_left_via_intermediate:REF_002:QCR-002:reach \
    --test test_ref_004_vr_middle_via_intermediate:REF_004:QCR-002:reach >/dev/null)
"$H/twins/run_test.sh" "$DEMO_ROOT/inbox/${S1}__REF_001+2__home_to_intermediate_ptp.py" || true
trace status --sut 1.0.0 | grep -v "^  R-"
pause

step 3 "Enjekte hata: SUT 1.1.0 = UR eklem hız limitleri yarıya indirilmiş kopya (hareket parametresi)" \
       "SUT geçmişi: 1.1.0 (önceki 1.0.0)." \
       "yeni SUT sürümünü IFARLAB QC ekibi yayınlar (sut_release.json + kaynak arşivi)."
release 1.1.0 1.0.0 "" "$(cd "$H" && python3 "$D/inject_fault.py" "$DEMO_ROOT/sut_src/1.1.0")"
pause

step 4 "Regresyon: tam takım SUT 1.1.0'da (twin'ler 1.1.0'a geçer) -> REF_001 FAIL, gerileme QCR-001" \
       "Twin tablosu 'SUT 1.1.0'; İzlenebilirlik: SUT 1.1.0 seç -> QCR-001 FAIL + REGRESSION; çelişki listesinde REF_001."
trace regress 1.1.0 --wait || true
trace regressions 1.1.0
pause

step 5 "MOCK hata ve yama kayıtları: D-2026-0001 (QCR-001, REF_001), P-2026-0001 (1.2.0'da uygulandı)" \
       "Ters sorgu 'Closed by which patch' (D-2026-0001)." \
       "ASRLab'ın defect.json / patch.json kayıtları gelir; 'trace record-add DOSYA' ile alınır (MOCK yazımı kalkar)."
R11="$(cd "$H" && python3 -c 'from stlc_trace import config, index; db=index.connect(config.load()); print(db.execute("SELECT run_id FROM runs WHERE sut_version=? AND test_case_id=? ORDER BY run_id DESC", ("1.1.0","REF_001")).fetchone()[0])')"
mock D-2026-0001.json "{\"schema_version\": \"1.0\", \"defect_id\": \"D-2026-0001\", \"sut_version\": \"1.1.0\", \"requirement_id\": \"QCR-001\", \"test_case_id\": \"REF_001\", \"run_id\": \"$R11\", \"fail_cause\": \"sut\", \"severity\": \"high\", \"status\": \"fixed\", \"symptom\": \"MOCK (demo): REF_001 longer than 20 s on SUT 1.1.0\", \"proposed_patch\": \"P-2026-0001\"}"
mock P-2026-0001.json '{"schema_version": "1.0", "patch_id": "P-2026-0001", "defect_id": "D-2026-0001", "status": "applied", "approved_by": "MOCK engineer (demo)", "applied_in_version": "1.2.0", "note": "MOCK (demo)"}'
pause

step 6 "Düzeltme: SUT 1.2.0 (fixes D-2026-0001) + regresyon -> hepsi PASS, gerileme yok" \
       "SUT geçmişi: 1.2.0 fixes D-2026-0001; SUT 1.2.0 seç -> hepsi PASS; 'Closed by which patch' -> fixed_in 1.2.0, PASS." \
       "1.2.0'ı QC ekibi onaylı yamayla yayınlar."
release 1.2.0 1.1.0 D-2026-0001 ""
trace regress 1.2.0 --wait || true
trace regressions 1.2.0
trace query defect-closure D-2026-0001
pause

step 7 "Terfi: çıkış kriterleri (REL-01), kapı PRM yokken KAPALI; MOCK RC + PRM ile OPEN_SIMULATION_SCOPE" \
       "Terfi kartı: C1-C4 met, C5 not_measured, C6 out_of_scope; kapı kararları listesi." \
       "rc_report.json (STLC Manager) ve promotion.json (doğrulama mühendisi) ASRLab'dan gelir."
trace rc-check 1.2.0
trace promotion-gate 1.2.0 --note "demo: before promotion"
RUNS="$(cd "$H" && python3 -c 'import json; from stlc_trace import config, index; db=index.connect(config.load()); print(json.dumps([r[0] for r in db.execute("SELECT run_id FROM latest_runs WHERE sut_version=? ORDER BY test_case_id", ("1.2.0",))]))')"
mock RC-1.2.0-1.json "{\"schema_version\": \"1.0\", \"rc_id\": \"RC-1.2.0-1\", \"sut_version\": \"1.2.0\", \"run_ids\": $RUNS, \"closed_defects\": [\"D-2026-0001\"], \"twin_fidelity_sha256\": null, \"note\": \"MOCK (demo)\"}"
RCSHA="$(sha256sum "$DEMO_ROOT/mock_records/RC-1.2.0-1.json" | cut -d' ' -f1)"
mock PRM-2026-0001.json "{\"schema_version\": \"1.0\", \"promotion_id\": \"PRM-2026-0001\", \"rc_id\": \"RC-1.2.0-1\", \"rc_report_sha256\": \"$RCSHA\", \"approved_by\": \"MOCK engineer (demo)\", \"date\": \"$(date +%Y-%m-%dT%H:%M:%S%:z)\", \"note\": \"MOCK (demo)\"}"
trace promotion-gate 1.2.0 --note "demo: MOCK RC + PRM"
pause

step 8 "AT-08 (simülasyon karşılığı): MOCK DEP -> zincir raporu" \
       "Terfi kartında DEP-2026-0001 bağlantısı ve 'Evidence behind this deployment?'." \
       "deployment.json gerçek hücre aşamasında IFARLAB'da üretilir; şimdi MOCK, kurulum yapılmaz (status planned)."
mock DEP-2026-0001.json "{\"schema_version\": \"1.0\", \"deployment_id\": \"DEP-2026-0001\", \"cell\": \"MOCK cell (real cell out of scope)\", \"sut\": $(python3 -c "import json; d=json.load(open('$DEMO_ROOT/release_1.2.0/sut_release.json')); print(json.dumps({k: d[k] for k in ('sut_id','version','source_sha256')}))"), \"promotion_id\": \"PRM-2026-0001\", \"date\": \"$(date +%Y-%m-%dT%H:%M:%S%:z)\", \"action\": \"install\", \"status\": \"planned\"}"
trace chain-report DEP-2026-0001 --out "$DEMO_ROOT/AT08_zincir_DEP-2026-0001.md"
pause

step 9 "AT-06 (simülasyon karşılığı): twin_config değişir (TWIN-1.2.1: harness image 0.3.2 -> 0.3.1) -> kararlar STALE -> kapı KAPALI" \
       "SUT 1.2.0: QCR'ler STALE; Terfi kartında son karar CLOSED ve sebebi." \
       "gerçek hücrede bu adımda yeni twin_fidelity kaydı da istenir (kapsam dışı)."
# a real configuration change: the harness image digest is part of twin_config (an existing local tag)
trace twin-config new TWIN-1.2.1 --sut 1.2.0 --image "${DEMO_OTHER_IMAGE:-ros2-exec-harness:0.3.1}" --note "demo: AT-06 analogue, harness image changed"
trace promotion-gate 1.2.0 --note "demo: twin_config changed"
pause

step 10 "Kapanış: twin'ler durdurulur; arşiv bütünlüğü" "—"
"$H/twins/twins.sh" stop
trace verify --all | grep -c ": OK" | sed 's/^/koşu klasörü OK: /'
echo "demo root: $DEMO_ROOT"
}

main "$@"
exit $?
