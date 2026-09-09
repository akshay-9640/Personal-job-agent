import { api, toast, escapeHtml } from "./api.js";

export async function load() {
  try {
    const [settings, creds] = await Promise.all([api("/settings"), api("/workday-credentials")]);
    populate(settings);
    renderCreds(creds);
  } catch (e) {
    toast(e.message, true);
  }
}

function populate(s) {
  document.querySelector(`input[name="opt-mode"][value="${s.resume_optimization_mode}"]`).checked = true;
  document.getElementById("s-gh-token").value = s.greenhouse_board_token || "";
  document.getElementById("s-email-enabled").checked = !!s.email_notifications_enabled;
  document.getElementById("s-smtp-host").value = s.smtp_host || "";
  document.getElementById("s-smtp-port").value = s.smtp_port || 587;
  document.getElementById("s-smtp-user").value = s.smtp_username || "";
  document.getElementById("s-smtp-pass").placeholder = s.smtp_password_set ? "•••••• (set — leave blank to keep)" : "leave blank to keep current";
  document.getElementById("s-notify-email").value = s.notify_email || "";
  document.getElementById("s-portfolio-public").checked = !!s.portfolio_public;
  document.getElementById("s-portfolio-slug").value = s.portfolio_slug || "";
  renderPortfolioLink(s);
}

function renderPortfolioLink(s) {
  const el = document.getElementById("portfolio-link");
  el.innerHTML = s.portfolio_public && s.portfolio_slug ? `Public at: <a href="/portfolio/${encodeURIComponent(s.portfolio_slug)}" target="_blank">/portfolio/${escapeHtml(s.portfolio_slug)}</a>` : "";
}

export async function save() {
  try {
    const result = await api("/settings", {
      method: "PUT",
      body: JSON.stringify({
        resume_optimization_mode: document.querySelector('input[name="opt-mode"]:checked').value,
        greenhouse_board_token: document.getElementById("s-gh-token").value,
        email_notifications_enabled: document.getElementById("s-email-enabled").checked,
        smtp_host: document.getElementById("s-smtp-host").value,
        smtp_port: parseInt(document.getElementById("s-smtp-port").value, 10) || 587,
        smtp_username: document.getElementById("s-smtp-user").value,
        smtp_password: document.getElementById("s-smtp-pass").value,
        notify_email: document.getElementById("s-notify-email").value,
        portfolio_public: document.getElementById("s-portfolio-public").checked,
        portfolio_slug: document.getElementById("s-portfolio-slug").value,
      }),
    });
    document.getElementById("s-smtp-pass").value = "";
    populate(result);
    document.getElementById("settings-status").textContent = "Saved.";
    toast("Settings saved");
  } catch (e) {
    toast(e.message, true);
  }
}

export async function sendTestEmail() {
  const to = document.getElementById("s-notify-email").value.trim();
  if (!to) {
    toast("Set a notify email first", true);
    return;
  }
  document.getElementById("smtp-status").textContent = "Sending...";
  try {
    await api("/settings/test-email", { method: "POST", body: JSON.stringify({ to }) });
    document.getElementById("smtp-status").textContent = "Sent.";
    toast("Test email sent");
  } catch (e) {
    document.getElementById("smtp-status").textContent = "";
    toast(e.message, true);
  }
}

function renderCreds(creds) {
  const body = document.getElementById("workday-creds-body");
  if (!creds.length) {
    body.innerHTML = `<tr><td colspan="3" style="color:var(--muted)">None added.</td></tr>`;
    return;
  }
  body.innerHTML = creds
    .map(
      (c) => `<tr>
        <td>${escapeHtml(c.company_name)}</td>
        <td>${escapeHtml(c.username)}</td>
        <td><button class="danger" onclick="window.__pja.settings.deleteWorkdayCredential(${c.id})">Delete</button></td>
      </tr>`
    )
    .join("");
}

export async function addWorkdayCredential() {
  const company_name = document.getElementById("w-company").value.trim();
  const username = document.getElementById("w-username").value.trim();
  const password = document.getElementById("w-password").value;
  if (!company_name || !username || !password) {
    toast("Company, username, and password are all required", true);
    return;
  }
  try {
    await api("/workday-credentials", { method: "POST", body: JSON.stringify({ company_name, username, password }) });
    ["w-company", "w-username", "w-password"].forEach((id) => (document.getElementById(id).value = ""));
    toast("Credential saved (encrypted)");
    load();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function deleteWorkdayCredential(id) {
  if (!confirm("Delete this credential?")) return;
  try {
    await api(`/workday-credentials/${id}`, { method: "DELETE" });
    load();
  } catch (e) {
    toast(e.message, true);
  }
}
