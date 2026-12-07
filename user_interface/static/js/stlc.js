/**
 * STLC Manager Digital Twin tab.
 *
 * Shows the digital-twin pool STLC Manager (ASRLAB) runs its tests on: how many
 * twins exist, whether each simulation is running, whether its robots move,
 * which test runs where and how the last one ended. Starts/stops the pool
 * (twins.sh on the server), shows ONE twin's web camera at a time (MJPEG,
 * /stream/twin_camera) and opens Gazebo GUI windows of chosen twins on the
 * IFARLAB desktop taskbar.
 *
 * Backend: stlc_twins.py (GET /api/stlc/twins, POST /api/stlc/pool,
 * POST /api/stlc/view, POST /api/stlc/gui, POST /api/stlc/tests).
 * Polled only while this tab is visible.
 */

const STLC_POLL_MS = 1500;
const STLC_EXIT_TEXT = {
    0: "passed", 1: "tests failed", 2: "collection error", 5: "no tests", 65: "rejected", 124: "timed out",
};

let stlcTimer = null;
let stlcSnapshot = null;
let stlcViewTwin = null;      // twin whose stream the <img> currently shows
let stlcViewStatus = "idle";

function stlcEsc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
}

function stlcDuration(s) {
    if (s === null || s === undefined) return "—";
    s = Math.round(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    if (h) return `${h}h ${m}m`;
    if (m) return `${m}m ${sec}s`;
    return `${sec}s`;
}

function stlcAgo(epoch) {
    if (!epoch) return "";
    return stlcDuration(Date.now() / 1000 - epoch) + " ago";
}

// ---------------------------------------------------------------------------
// Tab lifecycle (called from switchTab in analytics.js)
// ---------------------------------------------------------------------------

function initStlcTab() {
    if (stlcTimer) return;
    stlcPoll();
    stlcTimer = setInterval(stlcPoll, STLC_POLL_MS);
}

function leaveStlcTab() {
    if (stlcTimer) {
        clearInterval(stlcTimer);
        stlcTimer = null;
    }
    // Leaving the tab drops the camera subscription on the server (the camera only
    // renders while subscribed); the server also drops it after 30 s without a viewer.
    // Gazebo GUI windows on the desktop stay open until closed.
    if (stlcViewTwin !== null || stlcViewStatus === "starting" || stlcViewStatus === "streaming") {
        stlcCloseView();
    }
}

async function stlcPoll() {
    try {
        const r = await fetch("/api/stlc/twins");
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        stlcSnapshot = await r.json();
        document.getElementById("stlc-conn").textContent = "● LIVE";
        document.getElementById("stlc-conn").className = "an-conn live";
        stlcRender(stlcSnapshot);
    } catch (err) {
        document.getElementById("stlc-conn").textContent = "● NO CONNECTION";
        document.getElementById("stlc-conn").className = "an-conn dead";
    }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function stlcRender(snap) {
    const s = snap.summary || {};
    const set = (id, v) => { document.getElementById(id).textContent = (v === null || v === undefined) ? "—" : v; };
    set("stlc-total", s.total);
    set("stlc-ready", s.ready);
    set("stlc-busy", s.busy);
    set("stlc-moving", s.moving);
    set("stlc-mem", s.mem_available_gb !== null && s.mem_available_gb !== undefined
        ? `${s.mem_available_gb}` : "—");

    // Warnings: twins started by hand are invisible to run_test.sh; gz bindings missing.
    const warns = [];
    if (s.by_hand) {
        warns.push(`${s.by_hand} twin(s) were started by hand (twin_start.sh / nohup). ` +
            "STLC's run_test.sh cannot use them — stop them and start the pool from here.");
    }
    if (s.problem) {
        warns.push(`${s.problem} twin(s) are running but their simulation is not answering.`);
    }
    if (snap.gz_error) warns.push(`Gazebo transport unavailable: ${snap.gz_error}`);
    const warnBox = document.getElementById("stlc-warn");
    warnBox.hidden = warns.length === 0;
    warnBox.innerHTML = warns.map(stlcEsc).join("<br>");

    stlcRenderPool(snap.pool || {});
    stlcRenderTests(snap.tests || {});
    stlcRenderTable(snap.twins || [], snap.viewer || {}, snap.guis || {});
    stlcRenderViewer(snap.twins || [], snap.viewer || {});
}

function stlcRenderPool(pool) {
    const startBtn = document.getElementById("stlc-start-btn");
    const stopBtn = document.getElementById("stlc-stop-btn");
    startBtn.disabled = stopBtn.disabled = !!pool.busy;
    const msg = document.getElementById("stlc-pool-msg");
    if (pool.busy) {
        msg.className = "stlc-pool-msg";
        msg.textContent = pool.action === "start" ? "Starting the pool…" : "Stopping the pool…";
    } else if (pool.at) {
        msg.className = "stlc-pool-msg" + (pool.rc === 0 ? "" : " error");
        msg.textContent = (pool.output || (pool.rc === 0 ? "done" : `failed (rc ${pool.rc})`));
    }
}

const STLC_TEST_STATE = {
    queued: '<span class="stlc-muted">queued</span>',
    running: '<span class="stlc-badge busy">RUNNING</span>',
    done: '<span class="stlc-muted">done</span>',
    skipped: '<span class="stlc-muted">skipped</span>',
};

function stlcRenderTests(t) {
    const busy = t.status === "preparing" || t.status === "running" || t.status === "stopping";
    document.getElementById("stlc-test-start-btn").disabled = busy;
    document.getElementById("stlc-test-stop-btn").disabled = !(t.status === "preparing" || t.status === "running");

    const prog = document.getElementById("stlc-test-progress");
    const wrap = document.getElementById("stlc-test-wrap");
    if (!t.status || t.status === "idle") {
        prog.hidden = true;
        wrap.hidden = true;
        return;
    }
    prog.hidden = false;
    const total = t.total || 0;
    const pct = total ? Math.round(100 * (t.done || 0) / total) : 0;
    document.getElementById("stlc-test-fill").style.width = pct + "%";
    let text = `${t.done || 0}/${total} done · ${t.running || 0} running · ${t.queued || 0} queued · ` +
               `${t.passed || 0} passed · ${t.failed || 0} failed` +
               (t.interrupted ? ` · ${t.interrupted} interrupted` : "");
    if (t.message) text += " — " + t.message;
    if (t.status === "error") text = t.message;
    document.getElementById("stlc-test-text").textContent = text;

    const items = t.items || [];
    wrap.hidden = items.length === 0;
    document.getElementById("stlc-test-body").innerHTML = items.map((it, k) => {
        let result = '<span class="stlc-muted">—</span>';
        if (it.state === "done") {
            result = it.rc === 0 ? '<span class="stlc-good">passed</span>'
                   : it.rc === 130 ? '<span class="stlc-muted">interrupted</span>'
                   : `<span class="stlc-bad">${stlcEsc(it.result)}</span>`;
        } else if (it.state === "skipped") {
            result = `<span class="stlc-muted">${stlcEsc(it.result)}</span>`;
        }
        const reset = it.reset
            ? (it.reset === "homed" || it.reset === "already_home"
                ? `<span class="stlc-muted">${stlcEsc(it.reset)}</span>`
                : `<span class="stlc-bad">${stlcEsc(it.reset)}</span>`)
            : '<span class="stlc-muted">—</span>';
        const time = it.state === "running" ? stlcDuration(it.elapsed_s) : stlcDuration(it.duration_s);
        const verdicts = (it.verdicts || []).map((v) => stlcVerdictBadge(v.verdict, v.test_case_id)).join(" ");
        const run = it.run_id ? `<span class="stlc-muted">${stlcEsc(it.run_id)}</span>` : "";
        return `<tr>
            <td>${k + 1}</td>
            <td><span class="stlc-file" title="${stlcEsc(it.file)}">${stlcEsc(it.file)}</span><br>${run}</td>
            <td>${it.twin ? "twin" + it.twin : '<span class="stlc-muted">—</span>'}</td>
            <td>${STLC_TEST_STATE[it.state] || stlcEsc(it.state)}</td>
            <td>${result}</td>
            <td>${verdicts || '<span class="stlc-muted">—</span>'}</td>
            <td>${reset}</td>
            <td>${it.state === "queued" || it.state === "skipped" ? "—" : time}</td>
        </tr>`;
    }).join("");
}

function stlcVerdictBadge(v, tc) {
    const cls = { PASS: "ready", FAIL: "failed", INCONCLUSIVE: "starting" }[v] || "stopping";
    const label = v === "not" || !v ? "no manifest" : v;
    return `<span class="stlc-badge ${cls}" title="${stlcEsc(tc || "")}">${stlcEsc(label)}</span>`;
}

function stlcStateBadge(t) {
    const label = { ready: "READY", starting: "STARTING", no_sim: "NO SIM", stopping: "STOPPING" }[t.state] || t.state;
    let html = `<span class="stlc-badge ${stlcEsc(t.state)}">${label}</span>`;
    if (t.paused) html += ` <span class="stlc-badge failed" title="Gazebo is paused">PAUSED</span>`;
    if (!t.managed) html += ` <span class="stlc-badge stopping" title="started by hand, not visible to run_test.sh">BY HAND</span>`;
    return html;
}

function stlcMoving(v) {
    if (v === null || v === undefined) return '<span class="stlc-muted">—</span>';
    return v ? '<span class="stlc-dot on" title="moving">● moving</span>'
             : '<span class="stlc-dot off" title="still">○ still</span>';
}

function stlcLastResult(lr) {
    if (!lr) return '<span class="stlc-muted">—</span>';
    let outcome;
    if (lr.timed_out || lr.exit_code === 124) outcome = '<span class="stlc-bad">timed out</span>';
    else if (lr.exit_code === 0) outcome = '<span class="stlc-good">passed</span>';
    else if (lr.exit_code === null) outcome = '<span class="stlc-muted">unknown</span>';
    else outcome = `<span class="stlc-bad">${stlcEsc(STLC_EXIT_TEXT[lr.exit_code] || "exit " + lr.exit_code)}</span>`;
    const reset = lr.reset
        ? (lr.reset === "homed" || lr.reset === "already_home"
            ? `<span class="stlc-muted">reset ${stlcEsc(lr.reset)}</span>`
            : `<span class="stlc-bad">reset ${stlcEsc(lr.reset)}</span>`)
        : "";
    const verdicts = (lr.verdicts || []).filter((v) => v).map((v) => stlcVerdictBadge(v)).join(" ");
    // With a verdict the exit code is only informative: show it plainly.
    if (verdicts) outcome = `<span class="stlc-muted">exit ${lr.exit_code === null ? "?" : lr.exit_code}</span>`;
    return `${outcome} ${verdicts} ${reset}<br><span class="stlc-muted stlc-file" title="${stlcEsc(lr.file)}">` +
           `${stlcEsc(lr.file)}</span> <span class="stlc-muted">· ${lr.run_id ? stlcEsc(lr.run_id) + " · " : ""}` +
           `${stlcAgo(lr.finished_at)}</span>`;
}

function stlcGuiButtons(n, guis) {
    const g = (guis.open || []).find((x) => x.twin === n);
    if (!g) {
        const full = (guis.open || []).length >= (guis.max || 4);
        return `<button class="stlc-btn" onclick="stlcGui(${n}, 'open')" ${full ? "disabled" : ""}
                 title="${full ? "GUI limit reached" : "Open this twin's Gazebo GUI on the IFARLAB taskbar"}">GUI</button>`;
    }
    const title = stlcEsc(g.message || g.status);
    return `<button class="stlc-btn" onclick="stlcGui(${n}, 'show')" title="${title}">Show</button>
            <button class="stlc-btn" onclick="stlcGui(${n}, 'close')" title="Close the GUI window">✕</button>`;
}

function stlcRenderTable(twins, viewer, guis) {
    const body = document.getElementById("stlc-body");
    if (!twins.length) {
        body.innerHTML = '<tr><td colspan="8" class="an-empty">No twins running. ' +
            'Start the pool with the button above.</td></tr>';
        return;
    }
    body.innerHTML = twins.map((t) => {
        const test = t.test
            ? `<span class="stlc-badge busy">RUNNING</span> <span class="stlc-file" title="${stlcEsc(t.test.file)}">` +
              `${stlcEsc(t.test.file)}</span><br><span class="stlc-muted">${stlcEsc(t.test.running_for)}</span>`
            : '<span class="stlc-muted">idle</span>';
        const rtf = t.rtf === null || t.rtf === undefined ? "—" : t.rtf.toFixed(2);
        const watching = viewer.twin === t.n;
        return `<tr class="${watching ? "selected" : ""}">
            <td><strong>twin${t.n}</strong> <span class="stlc-muted">domain ${t.domain}</span><br>
                <span class="stlc-actions"><button class="stlc-btn" onclick="stlcView(${t.n})" ${watching ? "disabled" : ""}
                 title="Web camera of this twin">${watching ? "Watching" : "Camera"}</button>
                ${stlcGuiButtons(t.n, guis || {})}</span></td>
            <td>${stlcStateBadge(t)}${t.sut ? `<br><span class="stlc-muted" title="SUT version this twin runs">SUT ${stlcEsc(t.sut.version)}${t.sut.coverage ? " · coverage" : ""}</span>` : ""}</td>
            <td>${stlcDuration(t.uptime_s)}<br><span class="stlc-muted">${t.mem_mb ? t.mem_mb + " MB" : ""}</span></td>
            <td>${rtf}<br><span class="stlc-muted">sim ${stlcDuration(t.sim_time_s)}</span></td>
            <td>${stlcMoving(t.ur_moving)}</td>
            <td>${stlcMoving(t.kawasaki_moving)}</td>
            <td>${test}</td>
            <td>${stlcLastResult(t.last_result)}</td>
        </tr>`;
    }).join("");
}

function stlcRenderViewer(twins, viewer) {
    // Twin picker: keep the operator's current choice if that twin still exists.
    const sel = document.getElementById("stlc-view-select");
    const keep = sel.value;
    const nums = twins.map((t) => String(t.n));
    if (sel.options.length !== nums.length || [...sel.options].some((o, i) => o.value !== nums[i])) {
        sel.innerHTML = nums.map((n) => `<option value="${n}">twin${n}</option>`).join("");
        if (nums.includes(keep)) sel.value = keep;
        else if (viewer.twin !== null && nums.includes(String(viewer.twin))) sel.value = String(viewer.twin);
    }
    document.getElementById("stlc-view-btn").disabled = nums.length === 0;
    document.getElementById("stlc-close-btn").disabled = viewer.twin === null || viewer.twin === undefined;

    const status = document.getElementById("stlc-view-status");
    status.className = "stlc-viewer-status" + (viewer.status === "error" ? " error" : "");
    status.textContent = viewer.message || (viewer.status === "idle" ? "No twin selected." : viewer.status);

    // (Re)attach the <img> to the MJPEG stream when the server starts a new view;
    // detach it when the view is gone so the browser drops the connection.
    const img = document.getElementById("stlc-view-img");
    const placeholder = document.getElementById("stlc-view-placeholder");
    const active = viewer.status === "starting" || viewer.status === "streaming";
    if (active && (stlcViewTwin !== viewer.twin || img.hidden)) {
        stlcViewTwin = viewer.twin;
        img.src = "/stream/twin_camera?t=" + Date.now();
        img.hidden = false;
        placeholder.hidden = true;
    } else if (!active && !img.hidden) {
        img.removeAttribute("src");
        img.hidden = true;
        placeholder.hidden = false;
        stlcViewTwin = null;
    }
    placeholder.textContent = viewer.status === "error"
        ? viewer.message
        : "Pick a twin and press Watch to see its web camera here.";
    stlcViewStatus = viewer.status;
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------

async function stlcPost(url, body) {
    const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.ok === false) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
}

async function stlcStartPool() {
    const count = parseInt(document.getElementById("stlc-count").value, 10);
    if (!(count >= 1 && count <= 50)) {
        alert("Twin count must be between 1 and 50.");
        return;
    }
    try {
        await stlcPost("/api/stlc/pool", { action: "start", count });
    } catch (err) {
        alert("Could not start the pool: " + err.message);
    }
    stlcPoll();
}

async function stlcStopPool() {
    const busy = (stlcSnapshot && stlcSnapshot.summary && stlcSnapshot.summary.busy) || 0;
    const batchOn = stlcSnapshot && stlcSnapshot.tests &&
        ["preparing", "running", "stopping"].includes(stlcSnapshot.tests.status);
    if (batchOn && !confirm("A test batch is running from this tab. Stopping the pool will make its remaining tests fail. Continue?")) return;
    const q = busy
        ? `${busy} STLC test(s) are running right now and will be cut off. Stop the whole pool anyway?`
        : "Stop all digital twins?";
    if (!confirm(q)) return;
    try {
        await stlcPost("/api/stlc/pool", { action: "stop" });
    } catch (err) {
        alert("Could not stop the pool: " + err.message);
    }
    stlcPoll();
}

async function stlcStartTests() {
    const count = parseInt(document.getElementById("stlc-test-count").value, 10);
    if (!(count >= 1 && count <= 500)) {
        alert("Test count must be between 1 and 500.");
        return;
    }
    const ready = (stlcSnapshot && stlcSnapshot.summary && stlcSnapshot.summary.ready) || 0;
    if (!ready) {
        alert("No twin is READY yet. Start the pool and wait until the twins show READY.");
        return;
    }
    try {
        await stlcPost("/api/stlc/tests", {
            action: "start",
            count,
            order: document.getElementById("stlc-test-order").value,
            validated_only: document.getElementById("stlc-test-validated").checked,
        });
    } catch (err) {
        alert("Could not start the test runs: " + err.message);
    }
    stlcPoll();
}

async function stlcStopTests() {
    if (!confirm("Stop the test runs? Queued tests are dropped; running tests are interrupted and their robots reset to home.")) return;
    try {
        await stlcPost("/api/stlc/tests", { action: "stop" });
    } catch (err) {
        alert("Could not stop the test runs: " + err.message);
    }
    stlcPoll();
}

async function stlcView(n) {
    if (n === undefined) n = parseInt(document.getElementById("stlc-view-select").value, 10);
    if (!Number.isInteger(n)) return;
    document.getElementById("stlc-view-select").value = String(n);
    try {
        await stlcPost("/api/stlc/view", { twin: n });
    } catch (err) {
        alert("Could not open the web camera: " + err.message);
    }
    stlcPoll();
}

async function stlcGui(n, action) {
    try {
        await stlcPost("/api/stlc/gui", { twin: n, action: action });
    } catch (err) {
        alert("Gazebo GUI: " + err.message);
    }
    stlcPoll();
}

async function stlcCloseView() {
    try {
        await stlcPost("/api/stlc/view", { twin: null });
    } catch (err) {
        console.error("[stlc] close view failed:", err);
    }
    stlcPoll();
}
