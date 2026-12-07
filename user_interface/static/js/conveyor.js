/* Conveyor card (Free Move tab). Switch = DOUT2, slider = AO0 (0-10 V).
   Shows what io_states reports, never the last click. */
(function () {
    const el = (id) => document.getElementById("conveyor-" + id);
    const slider = el("volts"), toggle = el("toggle");
    const HOLD_MS = 2500;      // after a user action, let the command finish before mirroring
    let lastStatus = 0, sliderAt = 0, toggleAt = 0, dragging = false;

    const showTarget = () => { el("target").textContent = Number(slider.value).toFixed(1) + " V"; };
    const setSlider = (v) => { slider.value = v; showTarget(); };

    slider.addEventListener("pointerdown", () => { dragging = true; });
    ["pointerup", "pointercancel"].forEach((e) =>
        window.addEventListener(e, () => { dragging = false; }));
    slider.addEventListener("input", () => { sliderAt = Date.now(); showTarget(); });
    // "change" (on release), not "input": one command per adjustment.
    slider.addEventListener("change", () => {
        sliderAt = Date.now();
        socket.emit("conveyor_speed", { volts: Number(slider.value) });
    });

    toggle.addEventListener("change", () => {
        toggleAt = Date.now();
        setSlider(0);
        if (toggle.checked) socket.emit("conveyor_start", { volts: 0 });
        else socket.emit("conveyor_stop");
    });
    el("stop").addEventListener("click", () => {
        sliderAt = 0;
        socket.emit("conveyor_stop");
    });

    function unknown(text) {
        dragging = false;
        el("state").className = "fm-status bad";
        el("state").textContent = text;
        toggle.disabled = slider.disabled = true;
        toggle.checked = false;
        toggle.indeterminate = true;
        setSlider(0);
    }

    socket.on("conveyor_status", (d) => {
        lastStatus = Date.now();
        slider.max = d.max_v;
        el("error").textContent = d.error || "";
        if (!d.available) {
            unknown(d.reason + (d.may_run ? " (belt may still be running!)" : ""));
            return;
        }
        el("state").className = "fm-status" + (d.busy ? " busy" : d.enabled ? " ok" : "");
        el("state").textContent = (d.busy ? d.busy + "… " : "") +
            (d.enabled ? "Enabled" : "Off") + ", " +
            (d.volts === null ? "AO0 in CURRENT mode" : d.volts.toFixed(2) + " V");
        toggle.indeterminate = false;
        toggle.disabled = !!d.busy && !d.enabled;
        slider.disabled = !d.enabled;
        const now = Date.now();
        if (d.error || now - toggleAt > HOLD_MS) toggle.checked = d.enabled;
        if (!d.enabled) { dragging = false; setSlider(0); }
        else if (d.volts !== null && !dragging && now - sliderAt > HOLD_MS) setSlider(d.volts);
    });

    setInterval(() => {
        if (Date.now() - lastStatus > 2000) unknown("State unknown (no connection)");
    }, 1000);
})();
