import { api, toast, escapeHtml, isInProgress } from "./api.js";

// ---- "Your jobs" list state ----
let pollTimer = null;
let currentQuery = "";
let unscoredPollsLeft = 0; // brief retry burst while a new job's auto-score is still in flight

// ---- Discover feed state ----
let feed = null; // null = not loaded yet this session
let feedMeta = {};
let feedQuery = "";
let relevantOnly = true;
let selectedCountries = new Set();
let prefsCountries = [];

const RELEVANT_MIN_FIT = 50;

export async function load() {
  bindControls();
  try {
    const p = await api("/profile");
    prefsCountries = p ? JSON.parse(p.preferred_countries || "[]") : [];
  } catch {
    prefsCountries = [];
  }
  await loadJobs();
  if (feed === null) loadBoard(false);
  else renderFeed();
}

export function stop() {
  clearTimeout(pollTimer);
}

function bindControls() {
  const search = document.getElementById("bj-search");
  if (!search.dataset.bound) {
    search.dataset.bound = "1";
    let debounce;
    search.addEventListener("input", () => {
      clearTimeout(debounce);
      debounce = setTimeout(() => {
        currentQuery = search.value.trim();
        loadJobs();
      }, 300);
    });
  }
  const feedSearch = document.getElementById("bj-feed-search");
  if (!feedSearch.dataset.bound) {
    feedSearch.dataset.bound = "1";
    feedSearch.addEventListener("input", () => {
      feedQuery = feedSearch.value.trim();
      renderFeed();
    });
    document.getElementById("bj-relevant-only").addEventListener("change", (e) => {
      relevantOnly = e.target.checked;
      renderFeed();
    });
  }
}

// =====================================================================
// Discover feed (Greenhouse board, ranked against the resume)
// =====================================================================

export async function loadBoard(force = false) {
  const el = document.getElementById("bj-board-list");
  if (feed && !force) {
    renderFeed();
    return;
  }
  el.innerHTML = `<div class="hint">Loading the board and ranking every role against your resume…</div>`;
  document.getElementById("bj-rank-caption").textContent = "";
  try {
    const data = await api("/jobs/greenhouse/board-jobs");
    feed = data.jobs;
    feedMeta = data;
    const present = new Set(feed.map((j) => j.country).filter(Boolean));
    // Start from the user's stated preferences; if none of them appear on this board, show everything.
    selectedCountries = new Set(prefsCountries.filter((c) => present.has(c)));
    renderFeed();
  } catch (e) {
    feed = null;
    document.getElementById("bj-country-chips").innerHTML = "";
    if (/board token/i.test(e.message)) {
      el.innerHTML = `<div class="hint">No job board connected yet. <a href="#" onclick="window.__pja.goTo('settings');return false">Add a Greenhouse board token in Settings</a> (for example <code>stripe</code>) and this turns into a ranked feed of every open role there.</div>`;
    } else {
      el.innerHTML = "";
      toast(e.message, true);
    }
  }
}

function visibleFeed() {
  const q = feedQuery.toLowerCase();
  return feed
    .filter((j) => {
      if (q && !j.title.toLowerCase().includes(q) && !(j.location || "").toLowerCase().includes(q)) return false;
      if (selectedCountries.size && !selectedCountries.has(j.country)) return false;
      if (relevantOnly && feedMeta.ranked && (j.fit ?? 0) < RELEVANT_MIN_FIT) return false;
      return true;
    })
    .sort((a, b) => (b.fit ?? -1) - (a.fit ?? -1));
}

function renderFeed() {
  if (!feed) return;
  const caption = document.getElementById("bj-rank-caption");
  const toggle = document.getElementById("bj-relevant-only");
  toggle.disabled = !feedMeta.ranked;
  if (feedMeta.ranked) {
    caption.textContent = `Ranked against ${feedMeta.profile_name}'s resume · ${feed.length} open roles at "${feedMeta.board}"`;
  } else if (feedMeta.profile_name) {
    caption.textContent = `Couldn't rank this board: ${feedMeta.rank_error || "unknown error"}`;
  } else {
    caption.innerHTML = `${feed.length} open roles · <a href="#" onclick="window.__pja.goTo('profile');return false">upload your resume</a> to rank them by fit`;
  }

  // Country chips: everything present on this board, biggest first.
  const counts = {};
  feed.forEach((j) => {
    if (j.country) counts[j.country] = (counts[j.country] || 0) + 1;
  });
  const countries = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
  const chips = document.getElementById("bj-country-chips");
  chips.innerHTML = countries.length
    ? `<button type="button" class="chip ${selectedCountries.size ? "" : "on"}" data-c="">All countries</button>` +
      countries
        .map(
          (c) => `<button type="button" class="chip ${selectedCountries.has(c) ? "on" : ""}" data-c="${escapeHtml(c)}">${escapeHtml(c)}<span class="count">${counts[c]}</span></button>`
        )
        .join("")
    : "";
  chips.querySelectorAll(".chip").forEach((b) => {
    b.onclick = () => {
      const c = b.dataset.c;
      if (!c) selectedCountries.clear();
      else selectedCountries.has(c) ? selectedCountries.delete(c) : selectedCountries.add(c);
      renderFeed();
    };
  });

  const rows = visibleFeed();
  const el = document.getElementById("bj-board-list");
  if (!rows.length) {
    el.innerHTML = `<div class="hint">No roles match these filters${relevantOnly && feedMeta.ranked ? '. Try unticking "Relevant to my resume only"' : ""}.</div>`;
    return;
  }
  el.innerHTML = rows
    .map((j) => {
      const fit = j.fit != null ? `<span class="match-pill ${tierFor(j.fit)}">${j.fit}% fit</span>` : "";
      const action = j.already_imported
        ? `<span class="badge submitted">Imported</span>`
        : `<button onclick="window.__pja.browseJobs.importJob(${j.greenhouse_job_id})">Import</button>`;
      return `<div class="feed-row ${j.already_imported ? "dim" : ""}">
        <div>
          <div class="title">${escapeHtml(j.title)} ${fit}</div>
          <div class="sub">${escapeHtml(j.location || "Location not listed")}${j.country ? " · " + escapeHtml(j.country) : ""}</div>
        </div>
        <div>${action}</div>
      </div>`;
    })
    .join("");
}

function tierFor(score) {
  return score >= 75 ? "good" : score >= 50 ? "warn" : "bad";
}

export async function importShown() {
  if (!feed) return;
  const ids = visibleFeed()
    .filter((j) => !j.already_imported)
    .map((j) => j.greenhouse_job_id);
  if (!ids.length) {
    toast("Nothing new to import in the current view", true);
    return;
  }
  toast(`Importing ${ids.length} role${ids.length > 1 ? "s" : ""} and scoring each against your resume…`);
  try {
    const result = await api("/jobs/greenhouse/import-bulk", {
      method: "POST",
      body: JSON.stringify({ greenhouse_job_ids: ids }),
    });
    feed.forEach((j) => {
      if (ids.includes(j.greenhouse_job_id)) j.already_imported = true;
    });
    renderFeed();
    loadJobs();
    toast(`Imported ${result.imported}${result.skipped_already_imported ? `, ${result.skipped_already_imported} already there` : ""}${result.failed ? `, ${result.failed} failed` : ""}`);
  } catch (e) {
    toast(e.message, true);
  }
}

export async function importJob(greenhouseJobId) {
  try {
    await api("/jobs/greenhouse/import", {
      method: "POST",
      body: JSON.stringify({ greenhouse_job_id: greenhouseJobId }),
    });
    const item = feed?.find((j) => j.greenhouse_job_id === greenhouseJobId);
    if (item) item.already_imported = true;
    renderFeed();
    toast("Imported, scoring it against your resume now");
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

// =====================================================================
// Your jobs (imported/added), auto-sorted by match
// =====================================================================

async function loadJobs() {
  const qs = currentQuery ? `?q=${encodeURIComponent(currentQuery)}` : "";
  const jobs = await api(`/jobs${qs}`);
  const list = document.getElementById("bj-list");
  if (!jobs.length) {
    list.innerHTML = `<p class="hint">${currentQuery ? "No jobs match that search." : "Nothing here yet. Import roles from the feed above, or add one manually below."}</p>`;
    return;
  }

  let anyInProgress = false;
  let anyUnscored = false;
  const pairs = await Promise.all(
    jobs.map(async (job) => {
      let app = null;
      try {
        app = await api(`/applications/${job.id}`);
      } catch {}
      if (app && isInProgress(app.status)) anyInProgress = true;
      if (app && app.status === "draft" && app.match_score == null && !app.match_notes) anyUnscored = true;
      return { job, app };
    })
  );

  // Best matches float to the top automatically -- no manual sorting needed.
  pairs.sort((a, b) => (b.app?.match_score ?? -1) - (a.app?.match_score ?? -1));
  list.innerHTML = pairs.map(({ job, app }) => renderJobCard(job, app)).join("");

  if (anyUnscored) unscoredPollsLeft = 8; // ~16s of retrying for a fresh auto-score to land
  else if (unscoredPollsLeft > 0) unscoredPollsLeft -= 1;

  clearTimeout(pollTimer);
  if ((anyInProgress || unscoredPollsLeft > 0) && !document.getElementById("tab-browse-jobs").hidden) {
    pollTimer = setTimeout(loadJobs, 2000);
  }
}

function renderJobCard(job, app) {
  const status = app?.status || "draft";
  const score = renderMatchPill(app);
  const answers = app?.tailored_answers_json ? JSON.parse(app.tailored_answers_json) : {};
  const answersHtml = Object.entries(answers).map(([q, a]) => `<p><b>${escapeHtml(q)}</b><br>${escapeHtml(a)}</p>`).join("");
  const unanswered = app?.unanswered_required_json ? JSON.parse(app.unanswered_required_json) : [];
  const missing = unanswered.length
    ? `<p class="missing">Needs your manual attention before you submit:<br>${unanswered.map(escapeHtml).join("<br>")}</p>`
    : "";
  const screenshot = app?.screenshot_path ? `<img class="screenshot" src="/screenshots/${app.screenshot_path.split("/").pop()}" />` : "";
  const errorText = app?.error_message ? `<p class="error-text">${escapeHtml(app.error_message)}</p>` : "";

  const { label: applyLabel, action: applyAction, disabled: applyDisabled } = applyButtonFor(status);
  const passDisabled = ["submitted", "rejected"].includes(status);

  return `
  <div class="job-card">
    <div class="row between">
      <div>
        <h3>${escapeHtml(job.title)} <span class="at">at ${escapeHtml(job.company)}</span> <span class="badge ats">${job.ats}</span></h3>
        <div class="meta"><a href="${job.url}" target="_blank" style="color:var(--muted)">${job.url}</a></div>
      </div>
      <span class="badge ${status}">${status}</span>
    </div>
    ${score}
    ${errorText}
    <div class="row" style="margin-top:10px">
      <button class="primary" ${applyDisabled ? "disabled" : ""} onclick="window.__pja.browseJobs.${applyAction}(${job.id})">${applyLabel}</button>
      <button class="danger" ${passDisabled ? "disabled" : ""} onclick="window.__pja.browseJobs.rejectJob(${job.id})">Pass</button>
      ${status === "filled" ? `<button onclick="window.__pja.browseJobs.submitJob(${job.id})">Submit</button>` : ""}
      <button class="danger" onclick="window.__pja.browseJobs.deleteJob(${job.id})">Delete</button>
    </div>
    ${app?.tailored_resume_text ? `
      <details><summary>Tailored resume</summary><pre>${escapeHtml(app.tailored_resume_text)}</pre></details>
      <details><summary>Cover letter</summary><pre>${escapeHtml(app.tailored_cover_letter)}</pre></details>
      <details><summary>Answers to application questions</summary>${answersHtml || "<p>None detected.</p>"}</details>
    ` : ""}
    ${missing}
    ${screenshot}
    ${app?.fill_log ? `<details><summary>Fill log</summary><pre>${escapeHtml(app.fill_log)}</pre></details>` : ""}
  </div>`;
}

function renderMatchPill(app) {
  if (app?.match_score != null) {
    return `<div class="match-row"><span class="match-pill ${tierFor(app.match_score)}">${app.match_score}% match</span><span class="match-notes">${escapeHtml(app.match_notes || "")}</span></div>`;
  }
  if (app?.match_notes) {
    // scoring ran but couldn't produce a score -- match_notes says why
    return `<div class="match-row"><span class="match-pill unscored">not scored</span><span class="match-notes">${escapeHtml(app.match_notes)}</span></div>`;
  }
  return `<div class="match-row"><span class="match-pill unscored">scoring…</span></div>`;
}

function applyButtonFor(status) {
  switch (status) {
    case "draft":
      return { label: "Apply", action: "tailorJob", disabled: false };
    case "failed":
      return { label: "Retry", action: "tailorJob", disabled: false };
    case "tailoring":
      return { label: "AI scoring/drafting…", action: "noop", disabled: true };
    case "tailored":
      return { label: "Apply (fill form)", action: "fillJob", disabled: false };
    case "filling":
      return { label: "AI filling form…", action: "noop", disabled: true };
    case "filled":
      return { label: "Re-fill", action: "fillJob", disabled: false };
    case "submitting":
      return { label: "Submitting…", action: "noop", disabled: true };
    case "submitted":
      return { label: "Submitted", action: "noop", disabled: true };
    case "rejected":
      return { label: "Apply", action: "tailorJob", disabled: true };
    default:
      return { label: "Apply", action: "tailorJob", disabled: false };
  }
}

export async function addJob() {
  try {
    await api("/jobs", {
      method: "POST",
      body: JSON.stringify({
        company: document.getElementById("j-company").value,
        title: document.getElementById("j-title").value,
        url: document.getElementById("j-url").value,
        ats: document.getElementById("j-ats").value,
        job_description: document.getElementById("j-desc").value,
      }),
    });
    ["j-company", "j-title", "j-url", "j-desc"].forEach((id) => (document.getElementById(id).value = ""));
    toast("Job added, scoring it against your resume now");
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

export function noop() {}

export async function tailorJob(jobId) {
  toast("Tailoring with Claude…");
  try {
    await api(`/applications/${jobId}/tailor`, { method: "POST" });
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function fillJob(jobId) {
  toast("Filling form via Playwright (dry run, won't submit)…");
  try {
    await api(`/applications/${jobId}/fill`, { method: "POST" });
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function submitJob(jobId) {
  try {
    await api(`/applications/${jobId}/submit`, { method: "POST", body: JSON.stringify({ confirm: true }) });
    toast("Submit started");
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function rejectJob(jobId) {
  try {
    await api(`/applications/${jobId}/reject`, { method: "POST" });
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function deleteJob(jobId) {
  if (!confirm("Delete this job?")) return;
  try {
    const url = (await api("/jobs")).find((j) => j.id === jobId)?.url;
    await api(`/jobs/${jobId}`, { method: "DELETE" });
    // It's importable again now -- reflect that in the feed without a refetch.
    const item = feed?.find((j) => j.absolute_url === url);
    if (item) {
      item.already_imported = false;
      renderFeed();
    }
    loadJobs();
  } catch (e) {
    toast(e.message, true);
  }
}
