/**
 * Traceability tab (task doc Gorev 8, MON-01): per SUT version, why each requirement is
 * PASS / FAIL / NOT_VERIFIED / NOT_COVERED / STALE (with ratios and regressions), the
 * requirement x test case x SUT version matrix, contradictory verdicts, the TRC-05
 * reverse queries, the run queue, the SUT history, runs and their checks (measured value,
 * threshold, unit, PASS/FAIL, fail_cause), evidence files and model / submission / run ids.
 * Read-only; backend stlc_trace_ui.py (/api/trace/*). Refreshed every 10 s while visible.
 */

const TRACE_POLL_MS = 10000;
let traceTimer = null;
let traceData = null;
let traceRun = null;
let traceSut = null;

function trEsc(s) {
    return String(s === null || s === undefined ? "" : s)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function trBadge(status, title) {
    const cls = { PASS: "ready", FAIL: "failed", INCONCLUSIVE: "starting", NOT_VERIFIED: "starting",
                  NOT_COVERED: "stopping", STALE: "busy", VALID: "ready", running: "busy", pending: "stopping",
                  sent: "ready", acknowledged: "ready", failed: "failed" }[status] || "stopping";
    return `<span class="stlc-badge ${cls}"${title ? ` title="${trEsc(title)}"` : ""}>${trEsc(status || "—")}</span>`;
}

function trCause(c) {
    return c ? ` <span class="stlc-muted" title="fail_cause">[${trEsc(c)}]</span>` : "";
}

function trNz(x) {
    return (x === null || x === undefined) ? "—" : x;
}

function trFmt(v) {
    if (v === null || v === undefined) return '<span class="stlc-muted">n/a</span>';
    if (typeof v === "number") return trEsc(Math.abs(v) >= 1000 || v === Math.round(v) ? v : Number(v.toPrecision(4)));
    return trEsc(v);
}

function trRunLink(id) {
    return `<a href="#" onclick="traceOpenRun('${trEsc(id)}'); return false;">${trEsc(id)}</a>`;
}

function initTraceTab() {
    traceLoad();
    if (traceTimer) clearInterval(traceTimer);
    traceTimer = setInterval(() => { if (!document.getElementById("view-trace").hidden) traceLoad(); },
                             TRACE_POLL_MS);
}

function leaveTraceTab() {
    if (traceTimer) clearInterval(traceTimer);
    traceTimer = null;
}

function traceSelectSut(v) {
    traceSut = v;
    traceLoad();
}

async function traceLoad() {
    try {
        const url = "/api/trace/overview" + (traceSut ? "?sut=" + encodeURIComponent(traceSut) : "");
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        traceData = await res.json();
        traceRender();
        if (traceRun) traceOpenRun(traceRun, true);
    } catch (err) {
        document.getElementById("trace-summary").innerHTML =
            `<span class="stlc-bad">Cannot load the traceability index: ${trEsc(err.message)}</span>`;
    }
}

function traceRender() {
    const d = traceData;
    const sum = document.getElementById("trace-summary");
    const pct = (x) => (x === null || x === undefined) ? "—" : Math.round(100 * x) + "%";
    const opts = (d.sut_versions || []).map((v) =>
        `<option value="${trEsc(v)}" ${v === d.sut ? "selected" : ""}>${trEsc(v)}</option>`).join("");
    const r = d.ratios || {};
    const am = d.all_requirements_met;
    const rce = d.release_candidate_exit;
    const frac = (a, b) => `${pct(b ? a / b : null)} <small>${trNz(a)}/${trNz(b)}</small>`;
    const ratioRow = (name, b, t) => !b ? "" : `<tr><td><strong>${name}</strong></td>
        <td>${frac(b.covered, b.requirements_total)}</td><td>${frac(b.passed, b.requirements_total)}</td>
        <td>${frac(b.acceptance_checked, b.acceptance_total)}</td>
        <td>${t === undefined ? "" : !t ? '<span class="stlc-muted">n/a</span>'
              : `≥ ${pct(t.target)} ${t.met === null ? '<span class="stlc-muted">n/a</span>' : t.met ? '<span class="stlc-good">met</span>' : '<span class="stlc-bad">not met</span>'}`}</td></tr>`;
    const bt = r.by_type || {};
    const ratioRows = ratioRow("total", r) +
        ratioRow("functional", bt.functional, am ? am.by_type.functional : null) +
        ratioRow("non-functional", bt.non_functional, am ? am.by_type.non_functional : null);
    if (!d.requirements_set_version) {
        sum.innerHTML = `<span class="stlc-bad">No current requirements.json</span>
            <span class="stlc-muted">(${trEsc(d.requirements_path)}) — the IFARLAB QC team owns the QCR list.</span>`;
    } else {
        sum.innerHTML = `
            <div class="stlc-summary">
              <div class="stlc-stat"><div class="stlc-stat-label">SUT version</div>
                <div class="stlc-stat-value"><select onchange="traceSelectSut(this.value)">${opts || "<option>—</option>"}</select>
                <small>${d.previous_sut_version ? "after " + trEsc(d.previous_sut_version) : ""}</small></div></div>
              <div class="stlc-stat"><div class="stlc-stat-label">QCR set</div>
                <div class="stlc-stat-value"><small>${trEsc(d.requirements_set_version)}</small></div></div>
              <div class="stlc-stat"><div class="stlc-stat-label">All requirements met (targets)</div>
                <div class="stlc-stat-value">${!am ? "—" : am.met ? '<span class="stlc-good">yes (in the twin)</span>'
                                                     : '<span class="stlc-bad">no</span>'}
                <small>${am ? Object.entries(am.targets).map(([t, v]) => `${t === "functional" ? "FR" : "NFR"} ≥ ${pct(v)}`).join(", ") : ""}</small></div></div>
              <div class="stlc-stat"><div class="stlc-stat-label">Release candidate exit (REL-01)</div>
                <div class="stlc-stat-value">${!rce ? "—" : rce.met ? '<span class="stlc-good">met</span>' : '<span class="stlc-bad">not met</span>'}
                <small>coverage 100 % + every mandatory QCR PASS</small></div></div>
            </div>
            <table class="an-table stlc-table trace-ratios"><thead><tr><th>twin</th><th>coverage</th><th>verification</th>
                <th>acceptance criteria checked</th><th>target (report configuration)</th></tr></thead><tbody>${ratioRows}</tbody></table>
            ${rce && !rce.met ? `<p class="stlc-muted">Release candidate blocked by: ${(rce.blocking || []).map(trEsc).join("; ")}</p>` : ""}
            ${Object.keys(d.previous_sets || {}).length ? `<p class="stlc-muted">Earlier QCR sets (history, not counted; a new set
                needs the whole suite run again): ${Object.entries(d.previous_sets).map(([k, h]) => `${trEsc(k)}: ${h.runs} run(s)`).join(", ")}</p>` : ""}
            ${(d.set_problems || []).length ? `<p class="stlc-bad"><strong>Invalid QCR set</strong>: ${d.set_problems.map(trEsc).join("; ")}</p>` : ""}
            ${(d.mandatory_without_test_case || []).length ? `<p class="stlc-bad"><strong>Mandatory QCR without a test case</strong>
                (GEN-01): ${d.mandatory_without_test_case.map(trEsc).join(", ")}</p>` : ""}
            ${(d.regressions || []).length ? `<p class="stlc-bad"><strong>Regressions</strong> (PASS in ${trEsc(d.previous_sut_version)},
                FAIL in ${trEsc(d.sut)}): ${d.regressions.map((g) => trEsc(g.requirement_id)).join(", ")}</p>` : ""}`;
    }

    // Requirements of the selected SUT version
    document.getElementById("trace-req-body").innerHTML = (d.requirements || []).map((q) => {
        const tcs = (q.test_cases || []).map((t) =>
            `${trRunLink(t.run_id)} ${trEsc(t.test_case_id)} ${trBadge(t.outcome, "test case: " + t.verdict)}${trCause(t.outcome_fail_cause)}` +
            (t.stale ? ' <span class="stlc-badge busy">STALE</span>' : "")).join("<br>");
        const reg = (d.regressions || []).some((g) => g.requirement_id === q.requirement_id);
        return `<tr>
            <td><strong>${trEsc(q.requirement_id)}</strong> <span class="stlc-muted">v${trEsc(q.version)}</span>
                ${q.priority === "mandatory" ? '<span class="stlc-badge ready" title="mandatory (Z): blocks the release candidate unless PASS">mandatory</span>'
                  : q.priority === "desired" ? '<span class="stlc-badge stopping" title="desired (İ): reported, never blocks the release candidate">desired</span>'
                  : '<span class="stlc-badge failed" title="no priority: the QCR set is invalid">no priority</span>'}<br>
                <span class="stlc-muted trace-text" title="${trEsc(q.text)}">${trEsc(q.text)}</span></td>
            <td>${trBadge(q.status)}${reg ? ' <span class="stlc-badge failed">REGRESSION</span>' : ""}</td>
            <td>${tcs || '<span class="stlc-muted">—</span>'}</td>
            <td class="trace-reason">${trEsc(q.reason)}</td></tr>`;
    }).join("") || `<tr><td colspan="4" class="an-empty">No requirement decisions yet.</td></tr>`;

    // Requirement x test case x SUT version (one index query)
    const m = d.matrix || [];
    const tcs = [...new Set(m.map((x) => x.test_case_id))].sort();
    const reqs = [...new Set(m.map((x) => x.requirement_id))].sort();
    const vers = d.sut_versions || [];
    document.getElementById("trace-matrix-head").innerHTML =
        `<tr><th>requirement</th>${tcs.map((t) => `<th>${trEsc(t)}</th>`).join("")}</tr>`;
    document.getElementById("trace-matrix-body").innerHTML = reqs.map((q) => `<tr><td><strong>${trEsc(q)}</strong></td>${
        tcs.map((t) => {
            const cells = vers.map((v) => m.find((x) => x.requirement_id === q && x.test_case_id === t && x.sut_version === v))
                              .filter((x) => x);
            return `<td>${cells.map((x) => `<a href="#" onclick="traceOpenRun('${trEsc(x.run_id)}'); return false;"
                title="${trEsc(x.run_id)} · test case ${trEsc(x.test_case_verdict)}">
                <span class="stlc-muted">${trEsc(x.sut_version)}</span> ${trBadge(x.outcome)}</a>`).join("<br>")}</td>`;
        }).join("")}</tr>`).join("") || `<tr><td class="an-empty">No runs with a requirement link yet.</td></tr>`;

    // Promotion (IP4, simulation part): RC exit criteria and the gate's recorded decisions
    const rc = d.rc_check;
    const cls = { met: "ready", not_met: "failed", not_measured: "busy", out_of_scope: "stopping" };
    document.getElementById("trace-promo").innerHTML = !rc ? '<p class="stlc-muted">No SUT version selected.</p>'
        : rc.error ? `<p class="stlc-bad">${trEsc(rc.error)}</p>` : `
        <p class="trace-kv">Release candidate exit criteria (REL-01) for SUT <strong>${trEsc(d.sut)}</strong> —
           simulation criteria C1–C4 ${rc.simulation_criteria_met ? '<span class="stlc-good">met</span>' : '<span class="stlc-bad">not met</span>'};
           eligible for the real cell: <span class="stlc-bad">no</span> (C5/C6 are never counted as PASS here)</p>
        <table class="an-table stlc-table"><tbody>${rc.criteria.map((c) => `<tr><td>${trEsc(c.id)}</td><td>${trEsc(c.criterion)}</td>
            <td><span class="stlc-badge ${cls[c.status] || "stopping"}">${trEsc(c.status)}</span></td>
            <td class="trace-reason">${trEsc(c.detail)}</td></tr>`).join("")}</tbody></table>
        ${(rc.desired_not_pass || []).length ? `<p class="trace-kv">Desired QCRs not PASS (reported, do not block):
            ${rc.desired_not_pass.map((x) => trEsc(x.requirement_id) + " " + trEsc(x.status)).join(", ")}</p>` : ""}
        <p class="trace-kv"><strong>Promotion gate decisions</strong> (recorded; nothing is installed):</p>
        ${(d.gates || []).length ? `<table class="an-table stlc-table"><tbody>${d.gates.slice().reverse().map((g) => `<tr>
            <td>${trEsc(g.decided_at)}</td><td>${trBadge(g.decision === "CLOSED" ? "FAIL" : "PASS", g.decision)} ${trEsc(g.decision)}</td>
            <td>${trEsc(g.promotion_id || "—")} / ${trEsc(g.rc_id || "—")}</td>
            <td class="trace-reason">${(g.reasons || []).map(trEsc).join("<br>") || "—"}</td></tr>`).join("")}</tbody></table>`
          : '<p class="stlc-muted">No gate decision yet (python3 -m stlc_trace promotion-gate VERSION).</p>'}
        <p class="trace-kv">Promotions: ${(d.promotions || []).map((p) => `<a href="#" onclick="document.getElementById('trace-q-prm').value='${trEsc(p.promotion_id)}'; traceQuery('promotion-evidence', 'trace-q-prm'); return false;">${trEsc(p.promotion_id)}</a> (${trEsc(p.rc_id)}, SUT ${trEsc(p.sut_version)})`).join(", ") || "none"}
           · Deployments: ${(d.deployments || []).map((x) => `<a href="#" onclick="document.getElementById('trace-q-dep').value='${trEsc(x.deployment_id)}'; traceQuery('deployment-evidence', 'trace-q-dep'); return false;">${trEsc(x.deployment_id)}</a> (SUT ${trEsc(x.sut_version)}, ${trEsc(x.status)})`).join(", ") || "none"}</p>`;

    document.getElementById("trace-contra-body").innerHTML = (d.contradictions || []).map((c) => `<tr>
        <td>${trRunLink(c.run_id)}</td><td>${trEsc(c.test_case_id)}</td><td>${trEsc(c.sut_version || "—")}</td>
        <td>assert ${trBadge(c.assertion)} · robot ${trBadge(c.robot_evaluation)}</td>
        <td>${trBadge(c.verdict)}${trCause(c.fail_cause)}</td><td class="trace-reason">${trEsc(c.reason)}</td></tr>`).join("")
        || `<tr><td colspan="6" class="an-empty">No contradictory verdict.</td></tr>`;

    document.getElementById("trace-queue-body").innerHTML = (d.queue || []).map((j) => `<tr>
        <td>${trEsc(j.run_id)}</td><td>${trBadge(j.state)}</td><td>${j.twin ? "twin" + j.twin : "—"}</td>
        <td>${trEsc(j.submission_id || "(legacy)")}</td><td>${trEsc(j.test_case_id || "—")}</td>
        <td>${trEsc(j.sut_version || "—")}</td><td><span class="stlc-muted">${trEsc(j.started_at || j.enqueued_at)}</span></td></tr>`).join("")
        || `<tr><td colspan="7" class="an-empty">Queue empty.</td></tr>`;

    document.getElementById("trace-sut-body").innerHTML = (d.sut_history || []).map((s) => {
        const reg = s.version === d.sut ? (d.regressions || []).map((g) => trEsc(g.requirement_id)).join(", ") : "";
        return `<tr><td><strong>${trEsc(s.version)}</strong></td><td>${trEsc(s.previous_version || "—")}</td>
            <td>${trEsc(s.fixes || "—")}</td><td><span class="stlc-muted">${trEsc((s.source_sha256 || "").slice(0, 12))}</span></td>
            <td>${reg ? `<span class="stlc-bad">${reg}</span>` : '<span class="stlc-muted">—</span>'}</td></tr>`;
    }).join("") || `<tr><td colspan="5" class="an-empty">No SUT version registered.</td></tr>`;

    document.getElementById("trace-runs-body").innerHTML = (d.runs || []).map((r) => `<tr class="${traceRun === r.run_id ? "selected" : ""}">
            <td>${trRunLink(r.run_id)}</td>
            <td>${trEsc(r.submission_id || "—")} ${trEsc(r.test_case_id || "")}<br>
                <span class="stlc-muted stlc-file" title="${trEsc(r.original_filename)}">${trEsc(r.original_filename)}</span></td>
            <td>${trEsc(r.sut_version || "—")}</td>
            <td>${trEsc(r.model || "—")}<br><span class="stlc-muted">${trEsc(r.provider || "")}</span></td>
            <td>${r.twin ? "twin" + r.twin : "—"}</td>
            <td>${trBadge(r.verdict || (r.submission_id ? null : "no manifest"))}${trCause(r.fail_cause)}
                ${r.contradiction ? ' <span class="stlc-bad" title="assertion and robot evaluation disagree">⚠</span>' : ""}</td>
            <td><span class="stlc-muted">${trEsc(r.delivery_status || "—")}</span></td></tr>`).join("")
        || `<tr><td colspan="7" class="an-empty">No runs recorded yet.</td></tr>`;

    document.getElementById("trace-rejected-body").innerHTML = (d.rejected || []).map((r) => `<tr>
            <td>${trEsc(r.submission_id || "—")}<br><span class="stlc-muted">${trEsc(r.original_filename)}</span></td>
            <td><span class="stlc-muted">${trEsc(r.checked_at)}</span><br>${trBadge(r.delivery_status)}</td>
            <td class="trace-reason">${(r.reasons || []).map(trEsc).join("<br>")}</td></tr>`).join("")
        || `<tr><td colspan="3" class="an-empty">No rejected submission.</td></tr>`;

    document.getElementById("trace-models-body").innerHTML = (d.models || []).map((x) => `<tr>
            <td>${trEsc(x.model)} <span class="stlc-muted">${trEsc(x.provider)}</span></td>
            <td>${x.runs}</td><td>${x.passed}</td><td><strong>${x.pass_pct}%</strong></td></tr>`).join("")
        || `<tr><td colspan="4" class="an-empty">No manifest-based run yet.</td></tr>`;
}

async function traceQuery(name, inputId) {
    const out = document.getElementById("trace-query-out");
    const arg = inputId ? document.getElementById(inputId).value.trim() : "";
    out.innerHTML = '<p class="stlc-muted">…</p>';
    try {
        const res = await fetch(`/api/trace/query/${encodeURIComponent(name)}?arg=${encodeURIComponent(arg)}`, { cache: "no-store" });
        const q = await res.json();
        if (!res.ok) throw new Error(q.error || ("HTTP " + res.status));
        out.innerHTML = `<p class="trace-kv">${trEsc(q.description)} — ${q.rows.length} row(s)</p>
            <div class="an-table-wrap"><table class="an-table stlc-table"><thead><tr>${q.columns.map((c) => `<th>${trEsc(c)}</th>`).join("")}</tr></thead>
            <tbody>${q.rows.map((row) => `<tr>${row.map((v, i) => `<td>${/run_id|^run$|found_in_run|run_in_fixed_version/.test(q.columns[i]) && v
                ? trRunLink(v) : (["verdict", "outcome", "status"].includes(q.columns[i]) && v ? trBadge(v) : trFmt(v))}</td>`).join("")}</tr>`).join("")
                || `<tr><td colspan="${q.columns.length}" class="an-empty">No rows.</td></tr>`}</tbody></table></div>`;
    } catch (err) {
        out.innerHTML = `<p class="stlc-bad">${trEsc(err.message)}</p>`;
    }
}

async function traceOpenRun(runId, quiet) {
    traceRun = runId;
    const box = document.getElementById("trace-run");
    if (!quiet) box.innerHTML = `<p class="stlc-muted">Loading ${trEsc(runId)}…</p>`;
    let r;
    try {
        const res = await fetch("/api/trace/run/" + encodeURIComponent(runId), { cache: "no-store" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        r = await res.json();
    } catch (err) {
        box.innerHTML = `<p class="stlc-bad">Cannot load ${trEsc(runId)}: ${trEsc(err.message)}</p>`;
        return;
    }
    const v = r.verdict || { checks: [], requirements: [] };
    const g = r.generation || {};
    const env = r.env || {};
    const files = (r.files || []).map((f) =>
        `<a href="/api/trace/file/${encodeURIComponent(runId)}/${encodeURIComponent(f.name)}" target="_blank"
            title="sha256 ${trEsc(f.sha256 || "not sealed")}">${trEsc(f.name)}</a>
         <span class="stlc-muted">${(f.size_bytes / 1024).toFixed(f.size_bytes > 1048576 ? 0 : 1)} KB</span>`).join(" · ");
    const checks = (v.checks || []).map((c) => `<tr>
            <td>${trEsc(c.requirement_id || c.source)}</td><td>${trEsc(c.metric)}</td>
            <td>${trFmt(c.actual)}</td><td>${trEsc(c.operator)}</td><td>${trFmt(c.threshold)}</td>
            <td>${trEsc(c.unit)}${c.clock ? ` <span class="stlc-muted">(${trEsc(c.clock)})</span>` : ""}</td>
            <td>${c.passed === true ? '<span class="stlc-good">PASS</span>'
                 : c.passed === false ? `<span class="stlc-bad">FAIL</span>${trCause(c.fail_cause)}`
                 : `<span class="stlc-muted" title="${trEsc(c.error)}">not evaluated</span>`}</td></tr>`).join("");
    const reqs = (v.requirements || []).map((q) => `${trEsc(q.requirement_id)} ${trBadge(q.status)}`).join(" ");
    const integrity = (r.integrity || []).length
        ? `<span class="stlc-bad">${(r.integrity || []).map(trEsc).join("; ")}</span>`
        : '<span class="stlc-good">SHA256SUMS OK</span>';
    const sut = env.sut || {};
    const tc = env.twin_config || {};
    box.innerHTML = `
        <h3>${trEsc(runId)} <small>— ${trEsc(r.original_filename || "")}</small></h3>
        <p class="trace-kv">submission <strong>${trEsc(r.submission_id || "— (no manifest)")}</strong> ·
           test case <strong>${trEsc(v.test_case_id || "—")}</strong> ${trEsc(v.function || "")} v${trEsc(v.test_case_version || "—")} ·
           model <strong>${trEsc(g.model || "—")}</strong> ${trEsc(g.provider || "")}
           ${g.model_version ? "v" + trEsc(g.model_version) : ""} · prompt ${trEsc((g.prompt_sha256 || "—").slice(0, 12))}</p>
        <p class="trace-kv">SUT <strong>${trEsc(sut.sut_id || "workspace")} ${trEsc(sut.version || "")}</strong> ·
           ${trEsc(tc.version || "no twin_config")} ${trEsc((tc.sha256 || "").slice(0, 12))} ·
           twin <strong>${trEsc(env.twin || "—")}</strong> · exit ${trEsc(env.exit_code)} ·
           ${trEsc(env.started_at || "")} → ${trEsc(env.finished_at || "")} · sim clock ${trEsc(env.sim_clock_source || "—")} ·
           seeds ${trEsc(JSON.stringify(env.seeds || {}))} · ${trEsc(v.verification_level || "twin")}</p>
        <p class="trace-kv">verdict ${trBadge(v.verdict)}${trCause(v.fail_cause)}
           ${v.contradiction ? '<span class="stlc-badge failed">CONTRADICTION</span>' : ""} ·
           validity ${trBadge(v.validity)} · code quality <strong>${trEsc(v.code_quality || "—")}</strong> ·
           assertion ${trBadge(v.assertion)} · robot ${trBadge(v.robot_evaluation)} · reset ${trEsc(v.reset_status || "—")} ·
           rule set ${trEsc(v.rule_set_version || "—")} · engine ${trEsc(v.engine_version || "—")}</p>
        <p class="trace-kv">reason: <strong>${trEsc(v.reason)}</strong></p>
        <p class="trace-kv">requirements in this run: ${reqs || "—"}</p>
        <div class="an-table-wrap"><table class="an-table stlc-table">
          <thead><tr><th>rule</th><th>metric</th><th>measured</th><th>op</th><th>threshold</th><th>unit</th><th>result</th></tr></thead>
          <tbody>${checks}</tbody></table></div>
        <p class="trace-kv">delivery <strong>${trEsc((r.delivery || {}).status || "—")}</strong>
           ${trEsc((r.delivery || {}).note || (r.delivery || {}).error || "")} · ${integrity}</p>
        <p class="trace-kv"><strong>Evidence:</strong> ${files}</p>`;
    if (!quiet) traceRender();
}

window.initTraceTab = initTraceTab;
window.leaveTraceTab = leaveTraceTab;
window.traceOpenRun = traceOpenRun;
window.traceSelectSut = traceSelectSut;
window.traceQuery = traceQuery;
