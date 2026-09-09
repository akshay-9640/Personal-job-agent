import { api, toast, escapeHtml } from "./api.js";

export async function load() {
  try {
    const jobs = await api("/jobs");
    const select = document.getElementById("research-job-select");
    const previous = select.value;
    select.innerHTML = jobs.map((j) => `<option value="${j.id}">${escapeHtml(j.title)} — ${escapeHtml(j.company)}</option>`).join("");
    if (previous) select.value = previous;
    if (select.value && !select.dataset.bound) {
      select.dataset.bound = "1";
      select.addEventListener("change", showCached);
      showCached();
    }
  } catch (e) {
    toast(e.message, true);
  }
}

async function showCached() {
  const jobId = document.getElementById("research-job-select").value;
  if (!jobId) return;
  try {
    const app = await api(`/applications/${jobId}`);
    document.getElementById("research-output").textContent = app.research_notes || "No research brief generated yet for this job.";
  } catch {
    document.getElementById("research-output").textContent = "Pick a job and generate a brief.";
  }
}

export async function generate() {
  const jobId = document.getElementById("research-job-select").value;
  if (!jobId) {
    toast("Add a job first", true);
    return;
  }
  const out = document.getElementById("research-output");
  out.textContent = "Generating with Claude...";
  try {
    const result = await api(`/applications/${jobId}/research`, { method: "POST" });
    out.textContent = result.research_notes;
  } catch (e) {
    out.textContent = "Failed to generate.";
    toast(e.message, true);
  }
}
