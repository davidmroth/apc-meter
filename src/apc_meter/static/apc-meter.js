(() => {
    const REFRESH_MS = 5000;

    function formatRuntime(seconds) {
        if (seconds === null || seconds === undefined) return "--";
        const total = Math.max(0, Math.round(seconds));
        if (total < 60) return total + "s";
        const minutes = Math.floor(total / 60);
        const rest = total % 60;
        if (minutes < 60) return rest ? minutes + "m " + rest + "s" : minutes + " min";
        const hours = Math.floor(minutes / 60);
        const leftover = minutes % 60;
        return leftover ? hours + "h " + leftover + "m" : hours + "h";
    }

    function onBatteryRuntime(data) {
        return data.on_battery_runtime || {};
    }

    function dischargeRateText(runtime) {
        if (!runtime.active || runtime.discharge_percent_per_hour == null) return "";
        const rate = Number(runtime.discharge_percent_per_hour).toFixed(1);
        const start = formatNumber(runtime.charge_at_start);
        return "Observed discharge: " + rate + " %/h since " + start + "%";
    }

    function formatNumber(value) {
        return value === null || value === undefined ? "--" : value;
    }

    function statusClass(data) {
        if (data.low_battery || data.status === "Forced shutdown") return "status-alarm";
        if (data.on_battery) return "status-battery";
        if (data.on_mains || data.charging) return "status-online";
        return "";
    }

    function transferText(data) {
        const reason = data.input_transfer_reason;
        const low = data.input_transfer_low;
        const high = data.input_transfer_high;
        const sensitivity = data.input_sensitivity;
        const hasDetail = reason || low != null || high != null || sensitivity;
        if (!hasDetail) return "";
        return (
            "Transfer: " +
            (reason || "--") +
            " · window " +
            formatNumber(low) +
            "–" +
            formatNumber(high) +
            " V · sensitivity " +
            (sensitivity || "--")
        );
    }

    function loadSourceText(data) {
        if (data.load_source === "estimated") return "estimated";
        return "";
    }

    function mainsHelpText(data) {
        if (!data.on_battery || !data.mains_transfer || !data.mains_transfer.summary) return "";
        return data.mains_transfer.summary;
    }

    function isActionableControl(control) {
        return Boolean(control && ((control.available && control.command) || pendingControlIds.has(control.id)));
    }

    function updateOpsVisibility() {
        const ops = document.getElementById("ops");
        const controls = document.getElementById("controls");
        const hasTransfer = Boolean(document.getElementById("transfer").textContent.trim());
        const hasHelp = Boolean(document.getElementById("mains-help").textContent.trim());
        const hasError = Boolean(document.getElementById("error").textContent.trim());
        const hasResult = Boolean(document.getElementById("command-result").textContent.trim());
        ops.hidden = !(hasTransfer || hasHelp || !controls.hidden || hasError || hasResult);
    }

    function setOnBatteryPanel(active, runtime) {
        const panel = document.getElementById("on-battery-panel");
        const discharge = document.getElementById("discharge-rate");
        document.getElementById("on-battery-elapsed").textContent = active
            ? formatRuntime(runtime.elapsed_seconds)
            : "--";
        document.getElementById("calculated-remaining").textContent = formatRuntime(
            runtime.estimated_remaining_seconds
        );
        discharge.textContent = dischargeRateText(runtime);
        panel.hidden = !active;
        panel.classList.toggle("is-quiet", !active);
    }

    const controlRows = new Map();
    const pendingControlIds = new Set();
    let controlEpoch = 0;
    let commandInFlight = false;

    function setToggleVisual(toggle, on) {
        toggle.classList.toggle("on", Boolean(on));
        toggle.setAttribute("aria-checked", on ? "true" : "false");
    }

    function bindSecondary(row, control) {
        if (!control.secondary) {
            if (row.secondary) {
                row.secondary.remove();
                row.secondary = null;
            }
            return;
        }
        if (!row.secondary) {
            const extra = document.createElement("button");
            extra.type = "button";
            extra.className = "secondary";
            extra.addEventListener("click", () => {
                const current = row.control.secondary;
                if (!current) return;
                runCommand(current.name, current.label, row.control.id);
            });
            row.el.appendChild(extra);
            row.secondary = extra;
        }
        row.secondary.textContent = control.secondary.label;
        row.secondary.disabled = pendingControlIds.has(control.id);
    }

    function mountControl(control) {
        const row = {
            el: document.createElement("div"),
            toggle: document.createElement("button"),
            state: document.createElement("span"),
            secondary: null,
            control: control
        };
        row.el.className = "control-row";
        const name = document.createElement("span");
        name.className = "control-name";
        name.textContent = control.label;
        row.toggle.type = "button";
        row.toggle.className = "toggle";
        row.toggle.setAttribute("role", "switch");
        row.toggle.setAttribute("aria-label", control.label);
        row.toggle.addEventListener("click", () => {
            if (!row.control.command) return;
            runCommand(row.control.command, row.control.label, row.control.id);
        });
        row.state.className = "control-state";
        row.el.append(name, row.toggle, row.state);
        updateControl(row, control);
        return row;
    }

    function updateControl(row, control) {
        row.control = control;
        setToggleVisual(row.toggle, control.on);
        row.toggle.disabled = !control.available || !control.command || pendingControlIds.has(control.id);
        row.state.textContent = control.state_label;
        row.el.classList.toggle("pending", pendingControlIds.has(control.id));
        bindSecondary(row, control);
    }

    function applyOptimistic(row) {
        const nextOn = !row.control.on;
        setToggleVisual(row.toggle, nextOn);
        if (row.control.id === "beeper") {
            row.state.textContent = nextOn ? "On" : "Off";
            if (!nextOn && row.secondary) {
                row.secondary.remove();
                row.secondary = null;
            }
            return;
        }
        row.state.textContent = nextOn ? "Running" : "Off";
    }

    const CONTROLS_NOTE_TEXT =
        "Beeper and self-test only. Returning to mains is automatic when the inlet sees valid voltage.";

    function renderControls(controls) {
        const container = document.getElementById("controls");
        const note = document.getElementById("controls-note");
        const box = document.getElementById("command-buttons");
        const actionable = controls.filter(isActionableControl);
        const seen = new Set();
        actionable.forEach((control) => {
            seen.add(control.id);
            let row = controlRows.get(control.id);
            if (!row) {
                row = mountControl(control);
                controlRows.set(control.id, row);
                box.appendChild(row.el);
                return;
            }
            if (pendingControlIds.has(control.id)) return;
            updateControl(row, control);
        });
        Array.from(controlRows.keys()).forEach((id) => {
            if (seen.has(id) || pendingControlIds.has(id)) return;
            controlRows.get(id).el.remove();
            controlRows.delete(id);
        });
        const hasControls = controlRows.size > 0;
        container.hidden = !hasControls;
        note.textContent = hasControls ? CONTROLS_NOTE_TEXT : "";
        updateOpsVisibility();
    }

    function runCommand(name, label, controlId) {
        if (commandInFlight || pendingControlIds.has(controlId)) return;
        commandInFlight = true;
        controlEpoch += 1;
        const result = document.getElementById("command-result");
        pendingControlIds.add(controlId);
        const row = controlRows.get(controlId);
        if (row) {
            applyOptimistic(row);
            row.el.classList.add("pending");
            row.toggle.disabled = true;
        }
        result.textContent = "Sending " + label + "…";
        fetch("/command", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: name })
        })
            .then((response) => response.json().then((body) => ({ ok: response.ok, body: body })))
            .then((outcome) => {
                pendingControlIds.delete(controlId);
                if (!outcome.ok) {
                    result.textContent = outcome.body.error || "Command failed";
                    updateOpsVisibility();
                    return;
                }
                result.textContent = outcome.body.label + " accepted";
                if (outcome.body.controls) renderControls(outcome.body.controls);
                updateOpsVisibility();
            })
            .catch((error) => {
                pendingControlIds.delete(controlId);
                result.textContent = String(error);
                updateOpsVisibility();
            })
            .finally(() => {
                pendingControlIds.delete(controlId);
                commandInFlight = false;
                controlEpoch += 1;
                const latest = controlRows.get(controlId);
                if (latest) updateControl(latest, latest.control);
            });
    }

    function refresh() {
        const epochAtStart = controlEpoch;
        return fetch("/data")
            .then((response) => response.json())
            .then((data) => {
                document.getElementById("device").textContent = data.display_name || "No UPS detected";
                const status = document.getElementById("status");
                status.textContent = data.status || "Unavailable";
                status.className = "status-badge " + statusClass(data);
                const runtime = onBatteryRuntime(data);
                document.getElementById("battery").textContent = formatNumber(data.battery_percent);
                document.getElementById("runtime").textContent = formatRuntime(data.runtime_seconds);
                document.getElementById("load").textContent = formatNumber(data.load_percent);
                document.getElementById("load-source").textContent = loadSourceText(data);
                document.getElementById("watts").textContent = formatNumber(data.load_watts);
                document.getElementById("input").textContent = formatNumber(data.input_voltage);
                document.getElementById("output").textContent = formatNumber(data.output_voltage);
                setOnBatteryPanel(Boolean(data.on_battery || runtime.active), runtime);
                document.getElementById("transfer").textContent = transferText(data);
                const help = document.getElementById("mains-help");
                help.textContent = mainsHelpText(data);
                help.className = data.on_battery ? "" : "ok";
                document.getElementById("error").textContent = data.last_error || data.command_error || "";
                if (!commandInFlight && epochAtStart === controlEpoch) {
                    renderControls(data.controls || []);
                }
                updateOpsVisibility();
            });
    }

    function refreshAndReport() {
        refresh().catch((error) => console.error("UPS refresh failed", error));
    }

    refreshAndReport();
    setInterval(refreshAndReport, REFRESH_MS);
})();
