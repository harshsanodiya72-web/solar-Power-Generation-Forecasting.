// Main frontend logic: routing (sidebar) + har page ka data load.
const $ = (id) => document.getElementById(id);
const loaded = {};
const titles = { dashboard: "Dashboard", forecast: "24-Hour Forecast", compare: "Actual vs Predicted",
  weather: "Weather", reports: "Reports", history: "Historical Data", model: "Model & Data" };
let plant = null, fcCache = null, fc5Cache = null;
async function getForecast5() { if (!fc5Cache) fc5Cache = await api("/forecast/days", { days: 5 }); return fc5Cache; }
const dayName = (d) => new Date(d + "T00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });

function table(el, head, rows) {
  $(el).innerHTML = `<thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("") + "</tbody>";
}
const hhmm = (iso) => iso.slice(11, 16);
const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

// ---------- navigation ----------
function go(page) {
  if (!titles[page]) page = "dashboard";
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
  $("pageTitle").textContent = titles[page];
  $("sidebar").classList.remove("open");
  if (!loaded[page]) { loaded[page] = true; loaders[page]().catch(() => (loaded[page] = false)); }
}
window.addEventListener("hashchange", () => go(location.hash.slice(1)));

// ---------- dashboard ----------
async function getForecast(force = false, save = false) {
  if (!fcCache || force) fcCache = await api("/forecast/next24", { save });
  return fcCache;
}
function fcChartCfg(fc, unit = "kW") {
  const wx = css("--accent2");
  return { type: "line", data: { labels: fc.hours.map((h) => hhmm(h.ts)), datasets: [
    lineDs("Predicted power (kW)", fc.hours.map((h) => h.predicted_kw), "--accent", { fill: true, backgroundColor: css("--accent") + "22", yAxisID: "y" }),
  ] }, options: { scales: { y: yTitle("kW") }, plugins: { legend: { display: false } } } };
}
async function loadDashboard() {
  const [ov, w, fc, f5] = await Promise.all([api("/stats/overview"), api("/weather/current"), getForecast(false, true), getForecast5()]);
  draw("dash5", { type: "bar", data: { labels: f5.daily.map((d) => dayName(d.date)), datasets: [{ label: "Energy (kWh)", data: f5.daily.map((d) => d.total_kwh), backgroundColor: css("--accent2"), borderRadius: 4 }] },
    options: { scales: { y: yTitle("kWh") }, plugins: { legend: { display: false } } } });
  $("kpis").innerHTML =
    kpi("Next 24h forecast", fmt(fc.total_kwh) + " kWh", `Peak ${fmt(fc.peak_kw)} kW at ${hhmm(fc.peak_time)}`, "o") +
    kpi("Lifetime energy", fmt(ov.total_energy_mwh, 1) + " MWh", `${fmt(ov.rows)} hourly records, till ${ov.data_end.slice(0, 10)}` + (ov.estimated_since ? ` (LSTM-estimated since ${ov.estimated_since.slice(0, 10)})` : "")) +
    kpi("Avg daily energy", fmt(ov.avg_daily_kwh) + " kWh", `Best ${fmt(ov.best_day.kwh)} kWh (${ov.best_day.date})`) +
    kpi("Capacity factor", fmt(ov.capacity_factor_pct, 1) + " %", `Plant ${fmt(plant.capacity_kwp)} kWp`, "g") +
    kpi("CO₂ avoided", fmt(ov.co2_avoided_tonnes) + " t", "0.82 kg CO₂ / kWh (India grid)", "g");
  draw("dashFc", fcChartCfg(fc));
  $("dashWx").innerHTML = `<div class="big">${fmt(w.temperature, 1)}°C <small>${w.condition}</small></div>
    <div><small>Humidity</small>${fmt(w.humidity)} %</div><div><small>Cloud cover</small>${fmt(w.cloud_cover)} %</div>
    <div><small>Solar radiation</small>${fmt(w.radiation)} W/m²</div><div><small>Wind</small>${fmt(w.wind_speed, 1)} km/h</div>
    <div><small>Sunrise</small>${w.sunrise.slice(11)}</div><div><small>Sunset</small>${w.sunset.slice(11)}</div>`;
  draw("dash30", { type: "bar", data: { labels: ov.last_30_days.map((d) => d.date.slice(5)),
    datasets: [{ label: "Energy (kWh)", data: ov.last_30_days.map((d) => d.kwh), backgroundColor: css("--accent"), borderRadius: 4 }] },
    options: { scales: { y: yTitle("kWh") }, plugins: { legend: { display: false } } } });
}

// ---------- forecast ----------
async function renderForecast(fc) {
  $("fcKpis").innerHTML = kpi("Total (24h)", fmt(fc.total_kwh) + " kWh", "Predicted energy", "o") +
    kpi("Peak power", fmt(fc.peak_kw) + " kW", "at " + hhmm(fc.peak_time)) +
    kpi("Generated", fc.generated_at.slice(11), "Run ID " + fc.run_id, "g");
  draw("fcChart", { type: "line", data: { labels: fc.hours.map((h) => hhmm(h.ts)), datasets: [
    lineDs("Predicted power (kW)", fc.hours.map((h) => h.predicted_kw), "--accent", { fill: true, backgroundColor: css("--accent") + "22" }),
    lineDs("Solar radiation (W/m²)", fc.hours.map((h) => h.radiation), "--accent2", { borderDash: [5, 4], yAxisID: "y2" }) ] },
    options: { scales: { y: yTitle("Power (kW)"), y2: { position: "right", beginAtZero: true, title: { display: true, text: "W/m²" }, grid: { drawOnChartArea: false } } } } });
  table("fcTable", ["Time", "Predicted kW", "Temp °C", "Cloud %", "Radiation W/m²"],
    fc.hours.map((h) => [hhmm(h.ts), fmt(h.predicted_kw, 1), fmt(h.temperature, 1), fmt(h.cloud_cover), fmt(h.radiation)]));
}
async function loadRuns() {
  const runs = await api("/predictions/runs", { limit: 10 });
  table("runsTable", ["Run ID", "Created (UTC)", "Hours", "Total kWh"],
    runs.map((r) => [r.run_id, r.created_at.replace("T", " ").slice(0, 19), r.hours, fmt(r.total_kwh, 1)]));
}
async function renderForecast5() {
  const f = await getForecast5();
  $("fc5Days").innerHTML = f.daily.map((d) => `<div class="day"><small>${dayName(d.date)}</small><b>${fmt(d.total_kwh)} kWh</b>
    <small>Peak ${fmt(d.peak_kw)} kW</small><small>${fmt(d.t_max)}° / ${fmt(d.t_min)}° · cloud ${fmt(d.avg_cloud)}%</small></div>`).join("");
  const nowIdx = f.hours.findIndex((h) => !h.is_past);
  draw("fc5Chart", { type: "line", data: { labels: f.hours.map((h) => dayName(h.ts.slice(0, 10)).slice(0, 6) + " " + hhmm(h.ts)),
    datasets: [lineDs("Predicted power (kW)", f.hours.map((h) => h.predicted_kw), "--accent", { fill: true, backgroundColor: css("--accent") + "22",
      segment: { borderDash: (c) => (c.p0DataIndex < nowIdx ? [5, 4] : undefined) } }),
      lineDs("Cloud cover %", f.hours.map((h) => h.cloud_cover), "--accent2", { yAxisID: "y2", borderWidth: 1, hidden: true })] },
    options: { scales: { y: yTitle("Power (kW)"), y2: { position: "right", min: 0, max: 100, grid: { drawOnChartArea: false }, title: { display: true, text: "Cloud %" } }, x: { ticks: { maxTicksLimit: 10 } } } } });
}
async function loadForecast() { await renderForecast5(); await renderForecast(await getForecast()); await loadRuns(); }

// ---------- compare ----------
async function runCompare() {
  const d = await api("/compare", { start: $("cmpStart").value, end: $("cmpEnd").value });
  const m = d.metrics;
  $("cmpKpis").innerHTML = kpi("MAE", fmt(m.mae_kw, 1) + " kW", "Mean absolute error") + kpi("RMSE", fmt(m.rmse_kw, 1) + " kW") +
    kpi("Actual energy", fmt(m.actual_kwh) + " kWh", "", "g") + kpi("Predicted energy", fmt(m.predicted_kwh) + " kWh", `Error ${m.energy_error_pct}%`, "o");
  const s = d.series;
  draw("cmpChart", { type: "line", data: { labels: s.map((r) => r.ts.replace("T", " ").slice(0, 16)), datasets: [
    lineDs("Actual", s.map((r) => r.actual_kw), "--accent"), lineDs("Predicted", s.map((r) => r.predicted_kw), "--accent2", { borderDash: [6, 3] })] },
    options: { scales: { y: yTitle("kW"), x: { ticks: { maxTicksLimit: 10 } } } } });
  draw("cmpScatter", { type: "scatter", data: { datasets: [{ label: "Hour", data: s.map((r) => ({ x: r.actual_kw, y: r.predicted_kw })),
    backgroundColor: css("--accent") + "88", pointRadius: 2 },
    { label: "Perfect", type: "line", data: [{ x: 0, y: 0 }, { x: plant.capacity_kwp, y: plant.capacity_kwp }], borderColor: css("--accent2"), pointRadius: 0, borderWidth: 1.5 }] },
    options: { interaction: { mode: "nearest" }, scales: { x: { title: { display: true, text: "Actual kW" } }, y: { title: { display: true, text: "Predicted kW" } } } } });
}
async function loadCompare() {
  $("cmpStart").value = "2023-06-01"; $("cmpEnd").value = "2023-06-14";
  await runCompare();
}

// ---------- weather ----------
async function loadWeather() {
  const [w, f] = await Promise.all([api("/weather/current"), api("/weather/forecast")]);
  const fc = await getForecast();
  $("wxKpis").innerHTML = kpi("Temperature", fmt(w.temperature, 1) + " °C", w.condition) + kpi("Humidity", fmt(w.humidity) + " %", "", "o") +
    kpi("Cloud cover", fmt(w.cloud_cover) + " %", "") + kpi("Solar radiation", fmt(w.radiation) + " W/m²", w.is_day ? "Daytime" : "Night", "g");
  draw("wxChart", { type: "line", data: { labels: fc.hours.map((h) => hhmm(h.ts)), datasets: [
    lineDs("Cloud cover %", fc.hours.map((h) => h.cloud_cover), "--accent"),
    lineDs("Radiation W/m²", fc.hours.map((h) => h.radiation), "--accent2", { yAxisID: "y2" }),
    lineDs("Temp °C", fc.hours.map((h) => h.temperature), "--good", { yAxisID: "y3", borderDash: [4, 4] })] },
    options: { scales: { y: { min: 0, max: 100, title: { display: true, text: "Cloud %" } }, y2: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false }, title: { display: true, text: "W/m²" } }, y3: { display: false } } } });
  $("wxDays").innerHTML = f.daily.map((d) => `<div class="day"><small>${d.date.slice(5)}</small><b>${fmt(d.t_max)}° / ${fmt(d.t_min)}°</b>
    <small>${d.condition}</small><small>☀ ${d.sunshine_hours} h</small><small>${fmt(d.rain_mm, 1)} mm rain</small></div>`).join("");
}

// ---------- reports ----------
let dailyRows = [];
async function runDaily() {
  const d = await api("/reports/daily", { start: $("repStart").value, end: $("repEnd").value });
  dailyRows = d.rows;
  $("dailyTitle").textContent = `Daily energy – total ${fmt(d.total_kwh)} kWh`;
  draw("dailyChart", { type: "bar", data: { labels: d.rows.map((r) => r.date.slice(5)), datasets: [{ label: "kWh", data: d.rows.map((r) => r.energy_kwh), backgroundColor: css("--accent"), borderRadius: 3 }] },
    options: { scales: { y: yTitle("kWh") }, plugins: { legend: { display: false } } } });
  table("dailyTable", ["Date", "Energy kWh", "Peak kW", "Avg temp °C", "Avg cloud %", "Irradiation kWh/m²"],
    d.rows.map((r) => [r.date, fmt(r.energy_kwh, 1), fmt(r.peak_kw, 1), fmt(r.avg_temp, 1), fmt(r.avg_cloud), fmt(r.rad_kwh_m2, 2)]));
}
async function runMonthly() {
  const d = await api("/reports/monthly", { year: $("repYear").value });
  $("monthlyTitle").textContent = `Monthly energy ${d.year} – ${fmt(d.total_mwh, 1)} MWh`;
  draw("monthlyChart", { type: "bar", data: { labels: d.rows.map((r) => MONTHS[r.month - 1]), datasets: [{ label: "MWh", data: d.rows.map((r) => r.energy_kwh / 1000), backgroundColor: css("--accent2"), borderRadius: 3 }] },
    options: { scales: { y: yTitle("MWh") }, plugins: { legend: { display: false } } } });
  table("monthlyTable", ["Month", "Energy MWh", "Peak kW", "Best day kWh", "Avg temp °C", "Avg cloud %"],
    d.rows.map((r) => [MONTHS[r.month - 1], fmt(r.energy_kwh / 1000, 2), fmt(r.peak_kw, 1), fmt(r.best_day_kwh), fmt(r.avg_temp, 1), fmt(r.avg_cloud)]));
}
async function loadReports() {
  const years = await api("/years");
  $("repYear").innerHTML = years.map((y) => `<option>${y}</option>`).join(""); $("repYear").value = years.at(-1);
  const end = new Date(plant.data_end.slice(0, 10)); const start = new Date(end - 29 * 864e5);
  $("repEnd").value = end.toISOString().slice(0, 10); $("repStart").value = start.toISOString().slice(0, 10);
  await Promise.all([runDaily(), runMonthly()]);
}

// ---------- history ----------
let hPage = 1;
async function loadHistory() {
  const d = await api("/history", { search: $("hSearch").value.trim(), start: $("hStart").value, end: $("hEnd").value,
    min_kw: $("hMin").value || 0, max_cloud: $("hCloud").value, sort: $("hSort").value, order: $("hOrder").value, page: hPage, page_size: 25 });
  table("hTable", ["Timestamp (IST)", "Power kW", "Temp °C", "Humidity %", "Cloud %", "Radiation W/m²", "Source"],
    d.items.map((r) => [r.ts, fmt(r.power_kw, 1), fmt(r.temperature, 1), fmt(r.humidity), fmt(r.cloud_cover), fmt(r.radiation), r.source === "estimated" ? "LSTM estimate" : "PVGIS"]));
  $("hInfo").textContent = `Page ${d.page} / ${d.pages} · ${fmt(d.total)} records`;
  $("hPrev").disabled = d.page <= 1; $("hNext").disabled = d.page >= d.pages;
}

// ---------- model ----------
async function loadModel() {
  const m = await api("/model/metrics");
  $("mKpis").innerHTML = kpi("R² (test 2023)", m.model.r2, "Higher is better", "g") + kpi("MAE", m.model.mae_kw + " kW", `Baseline ${m.baseline_persistence.mae_kw} kW`) +
    kpi("RMSE", m.model.rmse_kw + " kW", `nRMSE ${m.model.nrmse_pct}% of capacity`, "o") + kpi("Epochs run", m.epochs_run, `${fmt(m.train_windows)} training windows`);
  $("mArch").innerHTML = `<p>Input: <b>72 hours × 9 features</b> (past 48h weather + next 24h forecast weather + hour/day-of-year sin/cos). Layers: LSTM(64) → Dropout → LSTM(48) → last 24 steps → Dense(24) → Dense(1). Output: <b>24 hourly power values</b>.</p>
  <p>Trained on ${m.trained_on}; tested on ${m.tested_on} (time-based split, no leakage). Baseline = persistence (same hour yesterday).</p>`;
  draw("mChart", { type: "bar", data: { labels: ["MAE (kW)", "RMSE (kW)"], datasets: [
    { label: "LSTM", data: [m.model.mae_kw, m.model.rmse_kw], backgroundColor: css("--accent"), borderRadius: 4 },
    { label: "Persistence baseline", data: [m.baseline_persistence.mae_kw, m.baseline_persistence.rmse_kw], backgroundColor: css("--accent2"), borderRadius: 4 }] },
    options: { scales: { y: yTitle("kW (lower is better)") } } });
}
const loaders = { dashboard: loadDashboard, forecast: loadForecast, compare: loadCompare, weather: loadWeather, reports: loadReports, history: loadHistory, model: loadModel };

// ---------- init ----------
$("menuBtn").onclick = () => $("sidebar").classList.toggle("open");
$("themeBtn").onclick = () => { const d = document.documentElement; d.dataset.theme = d.dataset.theme === "dark" ? "" : "dark";
  localStorage.theme = d.dataset.theme; Object.keys(loaded).forEach((k) => (loaded[k] = false)); go(location.hash.slice(1)); };
$("fcRefresh").onclick = async () => { await renderForecast(await getForecast(true, true)); loadRuns(); };
$("cmpGo").onclick = () => runCompare().catch(() => {});
$("repGo").onclick = () => runDaily().catch(() => {}); $("repYear").onchange = () => runMonthly().catch(() => {});
$("csvDaily").onclick = () => { if (!dailyRows.length) return; const k = Object.keys(dailyRows[0]);
  const csv = [k.join(","), ...dailyRows.map((r) => k.map((c) => r[c]).join(","))].join("\n");
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" })); a.download = "daily_report.csv"; a.click(); };
$("hGo").onclick = () => { hPage = 1; loadHistory().catch(() => {}); };
$("hReset").onclick = () => { ["hSearch", "hStart", "hEnd", "hCloud"].forEach((i) => ($(i).value = "")); $("hMin").value = 0; hPage = 1; loadHistory().catch(() => {}); };
$("hPrev").onclick = () => { hPage--; loadHistory().catch(() => {}); }; $("hNext").onclick = () => { hPage++; loadHistory().catch(() => {}); };
$("hSearch").addEventListener("keydown", (e) => e.key === "Enter" && $("hGo").click());
setInterval(() => ($("clock").textContent = new Date().toLocaleString("en-IN")), 1000);

(async () => {
  if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme;
  try {
    const [h, p] = await Promise.all([api("/health"), api("/plant")]);
    plant = p; $("dbBadge").textContent = `DB: ${h.database.toUpperCase()} · model ${h.model_loaded ? "ready" : "missing"}`;
    $("plantInfo").textContent = `${p.name} · ${fmt(p.capacity_kwp)} kWp · ${p.lat}°N, ${p.lon}°E`;
  } catch { return; }
  go(location.hash.slice(1) || "dashboard");
})();
