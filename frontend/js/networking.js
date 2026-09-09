import { api, toast, escapeHtml } from "./api.js";
import { getCached as getProfile } from "./profile.js";

const STATUS_OPTIONS = ["not_contacted", "reached_out", "replied", "referred"];

export async function load() {
  try {
    const [profile, contacts] = await Promise.all([getProfile(), api("/contacts")]);
    renderProfileSummary(profile);
    renderContacts(contacts);
  } catch (e) {
    toast(e.message, true);
  }
}

function renderProfileSummary(profile) {
  const el = document.getElementById("net-profile-summary");
  if (!profile) {
    el.innerHTML = "Set up your Profile tab first -- your name/LinkedIn show up here for quick reference while networking.";
    return;
  }
  el.innerHTML = `
    <p><b>${escapeHtml(profile.full_name)}</b> &middot; ${escapeHtml(profile.location || "")}</p>
    ${profile.linkedin_url ? `<p><a href="${profile.linkedin_url}" target="_blank">${escapeHtml(profile.linkedin_url)}</a></p>` : ""}
    ${profile.email ? `<p>${escapeHtml(profile.email)}</p>` : ""}
  `;
}

function renderContacts(contacts) {
  const body = document.getElementById("contacts-table-body");
  if (!contacts.length) {
    body.innerHTML = `<tr><td colspan="7" style="color:var(--muted)">No contacts yet.</td></tr>`;
    return;
  }
  body.innerHTML = contacts
    .map(
      (c) => `<tr>
        <td>${escapeHtml(c.name)}</td>
        <td>${escapeHtml(c.company)}</td>
        <td>${escapeHtml(c.role_title)}</td>
        <td>${escapeHtml(c.relationship)}</td>
        <td>
          <select class="tag-select" onchange="window.__pja.networking.updateStatus(${c.id}, this.value)">
            ${STATUS_OPTIONS.map((s) => `<option value="${s}" ${s === c.status ? "selected" : ""}>${s.replace("_", " ")}</option>`).join("")}
          </select>
        </td>
        <td>${escapeHtml(c.notes)}</td>
        <td><button class="danger" onclick="window.__pja.networking.deleteContact(${c.id})">Delete</button></td>
      </tr>`
    )
    .join("");
}

export async function addContact() {
  try {
    await api("/contacts", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("c-name").value,
        company: document.getElementById("c-company").value,
        role_title: document.getElementById("c-role").value,
        relationship: document.getElementById("c-relationship").value,
        linkedin_url: document.getElementById("c-linkedin").value,
        email: document.getElementById("c-email").value,
        notes: document.getElementById("c-notes").value,
      }),
    });
    ["c-name", "c-company", "c-role", "c-relationship", "c-linkedin", "c-email", "c-notes"].forEach(
      (id) => (document.getElementById(id).value = "")
    );
    toast("Contact added");
    load();
  } catch (e) {
    toast(e.message, true);
  }
}

export async function updateStatus(contactId, status) {
  try {
    const contacts = await api("/contacts");
    const existing = contacts.find((c) => c.id === contactId);
    if (!existing) return;
    await api(`/contacts/${contactId}`, { method: "PUT", body: JSON.stringify({ ...existing, status }) });
    toast("Updated");
  } catch (e) {
    toast(e.message, true);
  }
}

export async function deleteContact(contactId) {
  if (!confirm("Delete this contact?")) return;
  try {
    await api(`/contacts/${contactId}`, { method: "DELETE" });
    load();
  } catch (e) {
    toast(e.message, true);
  }
}
