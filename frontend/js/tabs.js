import * as dashboard from "./dashboard.js";
import * as browseJobs from "./browse-jobs.js";
import * as tracker from "./tracker.js";
import * as networking from "./networking.js";
import * as research from "./research.js";
import * as assistant from "./assistant.js";
import * as profile from "./profile.js";
import * as settings from "./settings.js";

const modules = { dashboard, "browse-jobs": browseJobs, tracker, networking, research, assistant, profile, settings };

// Exposed globally because index.html's markup uses inline onclick="" handlers
// (this project has no build step / bundler, so this is the plain way to
// wire up per-row/per-card buttons rendered from template strings).
window.__pja = {
  browseJobs,
  tracker,
  networking,
  research,
  assistant,
  profile,
  settings,
};

function switchTab(tabId) {
  document.querySelectorAll(".tab-panel").forEach((el) => (el.hidden = el.id !== `tab-${tabId}`));
  document.querySelectorAll("nav.tabs button").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tabId));
  if (browseJobs.stop && tabId !== "browse-jobs") browseJobs.stop();
  modules[tabId]?.load?.();
}

// Lets any tab hand the user to another one (e.g. "upload your resume →").
window.__pja.goTo = switchTab;

document.getElementById("tabs").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-tab]");
  if (btn) switchTab(btn.dataset.tab);
});

switchTab("dashboard");

// Hosted with a login: show the sign-out button and say so in the footer.
fetch("/session").then((r) => r.json()).then((s) => {
  if (!s.auth) return;
  document.getElementById("signout").hidden = false;
  document.getElementById("mode-note").textContent = "Private. Nothing auto-submits.";
}).catch(() => {});
