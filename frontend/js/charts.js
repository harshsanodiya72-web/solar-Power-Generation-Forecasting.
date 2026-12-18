// Chart.js helpers: colours CSS variables se aate hain (light/dark dono me sahi).
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const charts = {};
function draw(id, config) {
  if (charts[id]) charts[id].destroy();
  const grid = css("--line"), txt = css("--muted");
  Chart.defaults.color = txt; Chart.defaults.font.family = "Segoe UI, system-ui, sans-serif";
  config.options = Object.assign({ responsive: true, maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false }, animation: { duration: 500 } }, config.options || {});
  const sc = config.options.scales || {};
  for (const k in sc) sc[k].grid = Object.assign({ color: grid, drawTicks: false }, sc[k].grid || {});
  config.options.scales = sc;
  charts[id] = new Chart(document.getElementById(id), config);
  return charts[id];
}
const lineDs = (label, data, color, extra = {}) => ({ label, data, borderColor: css(color), backgroundColor: css(color),
  borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: .3, ...extra });
const yTitle = (t) => ({ beginAtZero: true, title: { display: true, text: t } });
