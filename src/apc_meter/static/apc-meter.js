(() => {
    const REFRESH_MS = 5000;
    const timeFormatter = new Intl.DateTimeFormat([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit"
    });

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
        const reason = data.input_transfer_reason || "--";
        const low = formatNumber(data.input_transfer_low);
        const high = formatNumber(data.input_transfer_high);
        const sensitivity = data.input_sensitivity || "--";
        return "Transfer: " + reason + " · window " + low + "–" + high + " V · sensitivity " + sensitivity;
    }

    const chart = new Chart(document.getElementById("chart"), {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "Battery (%)",
                    data: [],
                    borderColor: "#1b7f3a",
                    backgroundColor: "rgba(27, 127, 58, 0.12)",
                    borderWidth: 3,
                    tension: 0.15,
                    yAxisID: "y"
                },
                {
                    label: "Load (%)",
                    data: [],
                    borderColor: "#3fa7ff",
                    backgroundColor: "rgba(63, 167, 255, 0.12)",
                    borderWidth: 3,
                    tension: 0.15,
                    yAxisID: "y"
                }
            ]
        },
        options: {
            scales: {
                y: { min: 0, max: 100 }
            }
        }
    });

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

    function renderControls(controls) {
        const box = document.getElementById("command-buttons");
        const seen = new Set();
        controls.forEach((control) => {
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
                    return;
                }
                result.textContent = outcome.body.label + " accepted";
                if (outcome.body.controls) renderControls(outcome.body.controls);
            })
            .catch((error) => {
                pendingControlIds.delete(controlId);
                result.textContent = String(error);
            })
            .finally(() => {
                pendingControlIds.delete(controlId);
                commandInFlight = false;
                controlEpoch += 1;
                const latest = controlRows.get(controlId);
                if (latest) updateControl(latest, latest.control);
            });
    }

    function loadSourceText(data) {
        if (data.load_source === "estimated") return "estimated";
        if (data.load_source === "watts") return "from watts";
        return "";
    }

    function refresh() {
        const epochAtStart = controlEpoch;
        return fetch("/data")
            .then((response) => response.json())
            .then((data) => {
                document.getElementById("device").textContent = data.display_name || "No UPS detected";
                const status = document.getElementById("status");
                status.textContent = data.status;
                status.className = statusClass(data);
                const runtime = onBatteryRuntime(data);
                document.getElementById("battery").textContent = formatNumber(data.battery_percent);
                document.getElementById("on-battery-elapsed").textContent = runtime.active
                    ? formatRuntime(runtime.elapsed_seconds)
                    : "--";
                document.getElementById("calculated-remaining").textContent = formatRuntime(
                    runtime.estimated_remaining_seconds
                );
                document.getElementById("runtime").textContent = formatRuntime(data.runtime_seconds);
                document.getElementById("discharge-rate").textContent = dischargeRateText(runtime);
                document.getElementById("load").textContent = formatNumber(data.load_percent);
                document.getElementById("load-source").textContent = loadSourceText(data);
                document.getElementById("watts").textContent = formatNumber(data.load_watts);
                document.getElementById("input").textContent = formatNumber(data.input_voltage);
                document.getElementById("output").textContent = formatNumber(data.output_voltage);
                document.getElementById("transfer").textContent = transferText(data);
                const help = document.getElementById("mains-help");
                help.textContent = data.mains_transfer ? data.mains_transfer.summary : "";
                help.className = data.on_battery ? "" : "ok";
                document.getElementById("error").textContent = data.last_error || data.command_error || "";
                if (!commandInFlight && epochAtStart === controlEpoch) {
                    renderControls(data.controls || []);
                }
                chart.data.labels = data.timestamps.map((ts) => timeFormatter.format(new Date(ts * 1000)));
                chart.data.datasets[0].data = data.battery_percents;
                chart.data.datasets[1].data = data.load_percents;
                chart.update();
            });
    }

    function refreshAndReport() {
        refresh().catch((error) => console.error("UPS refresh failed", error));
    }

    refreshAndReport();
    setInterval(refreshAndReport, REFRESH_MS);
})();
