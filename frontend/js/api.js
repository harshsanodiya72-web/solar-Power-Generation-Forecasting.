// Backend se baat karne ka ek hi function. Error aaye to user ko toast dikhta hai.
// Agar page backend (port 8000) se khula hai to relative path; Live Server (5500) jaisa kuch ho to backend ka full URL.
const BACKEND = "http://127.0.0.1:8000";
const API = location.port === "8000" ? "/api" : BACKEND + "/api";
function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.h); toast.h = setTimeout(() => (t.hidden = true), 6000);
}
async function api(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
  let res;
  try { res = await fetch(`${API}${path}${qs ? "?" + qs : ""}`); }
  catch (e) { toast("Server not reachable. Is the backend running?"); throw e; }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) { const m = body.detail || res.statusText; toast(`${res.status}: ${m}`); throw new Error(m); }
  return body;
}
const fmt = (n, d = 0) => (n == null ? "–" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d }));
const kpi = (label, value, sub = "", cls = "") => `<div class="kpi ${cls}"><span>${label}</span><b>${value}</b><small>${sub}</small></div>`;
