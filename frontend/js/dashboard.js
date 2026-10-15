import { api, toast, escapeHtml } from "./api.js";

const LABELS = {
  in_progress: "AI working now",
  submitted: "Submitted",
  failed: "Failed",
  rejected: "Skipped",
};

export async function load() {
  try {
    const [stats, completeness] = await Promise.all([api("/dashboard/stats"), api("/profile/completeness")]);
    renderHero(stats, completeness);
    render(stats);
  } catch (e) {
    toast(e.message, true);
  }
}

// One clear next step, instead of a wall of zeros on first run.
function renderHero(stats, completeness) {
  const el = document.getElementById("dash-hero");
  if (!completeness.has_profile) {
    el.innerHTML = hero(
      "Step 1 · Upload your resume",
      "We'll build your profile from it and only ask for the details applications actually need.",
      "Upload resume",
      "profile"
    );
  } else if (completeness.missing.length) {
    const n = completeness.missing.length;
    el.innerHTML = hero(
      `${n} detail${n > 1 ? "s" : ""} needed before applications can be filled`,
      completeness.missing.map((m) => m.label).join(" · "),
      "Complete profile",
      "profile"
    );
  } else if (stats.total_jobs === 0) {
    el.innerHTML = hero(
      "Step 2 · Find jobs",
      "Connect a Greenhouse board and every open role gets ranked against your resume automatically.",
      "Browse jobs",
      "browse-jobs"
    );
  } else {
    el.innerHTML = "";
  }
}

function hero(title, body, buttonLabel, tab) {
  return `<div class="hero">
    <div><p class="eyebrow">Next step</p><h2>${escapeHtml(title)}</h2><p>${escapeHtml(body)}</p></div>
    <button onclick="window.__pja.goTo('${tab}')">${escapeHtml(buttonLabel)} →</button>
  </div>`;
}

function render(stats) {
  const cards = [
    { label: "Total jobs tracked", value: stats.total_jobs, tone: "" },
    { label: LABELS.in_progress, value: stats.in_progress, tone: "warn" },
    { label: LABELS.submitted, value: stats.by_status.submitted ?? 0, tone: "good" },
    { label: LABELS.failed, value: stats.by_status.failed ?? 0, tone: "bad" },
    { label: LABELS.rejected, value: stats.by_status.rejected ?? 0, tone: "muted" },
    { label: "Avg match score", value: stats.avg_match_score != null ? `${stats.avg_match_score}%` : "--", tone: "" },
    { label: "Submitted this week", value: stats.submitted_this_week, tone: "good" },
  ];
  document.getElementById("dash-kpis").innerHTML = cards
    .map(
      (c) => `<div class="kpi-card${c.tone ? " tone-" + c.tone : ""}"><div class="value"${c.value === 0 ? " data-zero" : ""}>${c.value}</div><div class="label">${c.label}</div></div>`
    )
    .join("");
}
