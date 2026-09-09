import { api, toast, escapeHtml } from "./api.js";

const COUNTRIES = [
  "United States", "Canada", "United Kingdom", "Ireland", "Germany", "France", "Netherlands", "Spain",
  "Poland", "India", "Singapore", "Japan", "Australia", "Brazil", "Mexico", "Remote",
];

// Which input each "still needed" item points at, so clicking it takes you there.
const FIELD_INPUT = {
  email: "p-email",
  phone: "p-phone",
  location: "p-location",
  standard_answers: "p-answers",
  preferred_countries: "p-countries",
};

let selectedCountries = new Set();

export async function load() {
  bindUpload();
  renderCountryChips();
  try {
    const [p, completeness] = await Promise.all([api("/profile"), api("/profile/completeness")]);
    fill(p);
    renderChecklist(completeness);
  } catch (e) {
    toast(e.message, true);
  }
}

function fill(p) {
  if (!p) return;
  document.getElementById("p-name").value = p.full_name || "";
  document.getElementById("p-email").value = p.email || "";
  document.getElementById("p-phone").value = p.phone || "";
  document.getElementById("p-linkedin").value = p.linkedin_url || "";
  document.getElementById("p-location").value = p.location || "";
  document.getElementById("p-resume-path").value = p.resume_file_path || "";
  document.getElementById("p-resume").value = p.base_resume_text || "";
  document.getElementById("p-answers").value = p.standard_answers || "";
  document.getElementById("p-titles").value = p.target_titles || "";
  document.getElementById("p-remote").checked = p.remote_ok !== false;
  try {
    selectedCountries = new Set(JSON.parse(p.preferred_countries || "[]"));
  } catch {
    selectedCountries = new Set();
  }
  renderCountryChips();
}

function renderCountryChips() {
  const el = document.getElementById("p-countries");
  el.innerHTML = COUNTRIES.map(
    (c) => `<button type="button" class="chip ${selectedCountries.has(c) ? "on" : ""}" data-c="${c}">${c}</button>`
  ).join("");
  el.querySelectorAll(".chip").forEach((b) => {
    b.onclick = () => {
      const c = b.dataset.c;
      selectedCountries.has(c) ? selectedCountries.delete(c) : selectedCountries.add(c);
      renderCountryChips();
    };
  });
}

function bindUpload() {
  const input = document.getElementById("resume-file");
  if (input.dataset.bound) return;
  input.dataset.bound = "1";
  const drop = document.getElementById("resume-drop");
  input.addEventListener("change", () => input.files[0] && upload(input.files[0]));
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("over");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    const f = e.dataTransfer.files[0];
    if (f) upload(f);
  });
}

async function upload(file) {
  const title = document.querySelector("#resume-drop .dz-title");
  const original = title.textContent;
  title.textContent = `Reading ${file.name} and pulling out your details…`;
  try {
    const fd = new FormData();
    fd.append("file", file);
    // Raw fetch: the shared api() helper forces a JSON content-type, which breaks multipart.
    const res = await fetch("/profile/resume", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || res.statusText);
    fill(data.profile);
    renderChecklist({ has_profile: true, missing: data.missing });
    const n = data.missing.length;
    toast(n ? `Profile built from your resume — ${n} detail${n > 1 ? "s" : ""} still needed (see below)` : "Profile built from your resume — nothing missing");
    document.getElementById("profile-checklist").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (e) {
    toast(e.message, true);
  } finally {
    title.textContent = original;
    document.getElementById("resume-file").value = "";
  }
}

function renderChecklist({ has_profile, missing }) {
  const el = document.getElementById("profile-checklist");
  document.querySelectorAll(".needs-attention").forEach((x) => x.classList.remove("needs-attention"));
  if (!has_profile) {
    el.innerHTML = `<div class="hint">No profile yet. Upload a resume above and we'll build it for you.</div>`;
    return;
  }
  if (!missing.length) {
    el.innerHTML = `<div class="check-item done"><span>✓</span><div><b>Your profile is complete.</b><span class="why">Jobs are being scored against it, and applications can be filled.</span></div></div>`;
    return;
  }
  el.innerHTML =
    `<div class="hint" style="margin-bottom:2px">Got your basics. A few more things applications will ask for — click one to jump to it:</div>` +
    missing
      .map(
        (m) => `<div class="check-item" data-field="${m.field}"><span>•</span><div><b>${escapeHtml(m.label)}</b><span class="why">${escapeHtml(m.why)}</span></div></div>`
      )
      .join("");
  missing.forEach((m) => document.getElementById(FIELD_INPUT[m.field])?.classList.add("needs-attention"));
  el.querySelectorAll(".check-item[data-field]").forEach((item) => {
    item.onclick = () => {
      const target = document.getElementById(FIELD_INPUT[item.dataset.field]);
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
      target?.focus?.();
    };
  });
}

export async function save() {
  try {
    const saved = await api("/profile", {
      method: "PUT",
      body: JSON.stringify({
        full_name: document.getElementById("p-name").value,
        email: document.getElementById("p-email").value,
        phone: document.getElementById("p-phone").value,
        linkedin_url: document.getElementById("p-linkedin").value,
        location: document.getElementById("p-location").value,
        resume_file_path: document.getElementById("p-resume-path").value,
        base_resume_text: document.getElementById("p-resume").value,
        standard_answers: document.getElementById("p-answers").value,
        preferred_countries: [...selectedCountries],
        remote_ok: document.getElementById("p-remote").checked,
        target_titles: document.getElementById("p-titles").value,
      }),
    });
    fill(saved);
    renderChecklist(await api("/profile/completeness"));
    document.getElementById("profile-status").textContent = "Saved. Re-scoring your jobs against the new profile…";
    toast("Profile saved — re-scoring your jobs");
  } catch (e) {
    toast(e.message, true);
  }
}

export async function getCached() {
  return api("/profile");
}
