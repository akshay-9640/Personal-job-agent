const API = "";

export function toast(msg, isError = false) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.style.display = "block";
  t.style.borderColor = isError ? "var(--bad)" : "var(--border)";
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.style.display = "none"), 4000);
}

export async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (res.status === 401) {
    // Hosted with a login and the session ended: send the user to sign in again.
    window.location.href = "/login?next=" + encodeURIComponent(window.location.pathname);
    throw new Error("Signed out");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

export function escapeHtml(s) {
  return (s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const IN_PROGRESS_STATUSES = new Set(["tailoring", "filling", "submitting"]);
export function isInProgress(status) {
  return IN_PROGRESS_STATUSES.has(status);
}
