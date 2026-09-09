import { api, toast, escapeHtml } from "./api.js";

const STATUSES = ["draft", "tailoring", "tailored", "filling", "filled", "submitting", "submitted", "rejected", "failed"];

let rows = [];
let sortKey = "updated_at";
let sortDir = -1;
let view = "board";

export async function load() {
  try {
    rows = await fetchRows();
  } catch (e) {
    toast(e.message, true);
    return;
  }
  renderBoard();
  renderSheet();
}

async function fetchRows() {
  const jobs = await api("/jobs");
  const combined = await Promise.all(
    jobs.map(async (job) => {
      let app = null;
      try {
        app = await api(`/applications/${job.id}`);
      } catch {}
      return {
        job_id: job.id,
        company: job.company,
        title: job.title,
        ats: job.ats,
        url: job.url,
        status: app?.status || "draft",
        match_score: app?.match_score ?? null,
        created_at: job.created_at,
        updated_at: app?.updated_at || job.created_at,
      };
    })
  );
  return combined;
}

export function showBoard() {
  view = "board";
  document.getElementById("tracker-board-view").hidden = false;
  document.getElementById("tracker-sheet-view").hidden = true;
  document.getElementById("tracker-board-btn").classList.add("primary");
  document.getElementById("tracker-sheet-btn").classList.remove("primary");
}

export function showSheet() {
  view = "sheet";
  document.getElementById("tracker-board-view").hidden = true;
  document.getElementById("tracker-sheet-view").hidden = false;
  document.getElementById("tracker-sheet-btn").classList.add("primary");
  document.getElementById("tracker-board-btn").classList.remove("primary");
}

function renderBoard() {
  const board = document.getElementById("tracker-board");
  board.innerHTML = STATUSES.map((status) => {
    const items = rows.filter((r) => r.status === status);
    const cards = items
      .map((r) => `<div class="kanban-card">${escapeHtml(r.title)}<br><span style="color:var(--muted)">${escapeHtml(r.company)}</span></div>`)
      .join("");
    return `<div class="kanban-col"><h4><span>${status}</span><span>${items.length}</span></h4>${cards}</div>`;
  }).join("");
}

function renderSheet() {
  const sorted = [...rows].sort((a, b) => {
    const av = a[sortKey] ?? "";
    const bv = b[sortKey] ?? "";
    if (av < bv) return -1 * sortDir;
    if (av > bv) return 1 * sortDir;
    return 0;
  });
  document.getElementById("tracker-table-body").innerHTML = sorted
    .map(
      (r) => `<tr>
        <td>${escapeHtml(r.company)}</td>
        <td>${escapeHtml(r.title)}</td>
        <td>${escapeHtml(r.ats)}</td>
        <td><span class="badge ${r.status}">${r.status}</span></td>
        <td>${r.match_score != null ? r.match_score + "%" : "--"}</td>
        <td>${formatDate(r.created_at)}</td>
        <td>${formatDate(r.updated_at)}</td>
      </tr>`
    )
    .join("");

  const table = document.getElementById("tracker-table");
  if (!table.dataset.bound) {
    table.dataset.bound = "1";
    table.querySelectorAll("th[data-key]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.key;
        sortDir = sortKey === key ? -sortDir : 1;
        sortKey = key;
        renderSheet();
      });
    });
  }
}

function formatDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString();
}

export function exportCsv() {
  const header = ["company", "title", "ats", "status", "match_score", "created_at", "updated_at"];
  const csvRows = [header.join(",")];
  for (const r of rows) {
    csvRows.push(header.map((k) => csvEscape(r[k])).join(","));
  }
  const blob = new Blob([csvRows.join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "applications.csv";
  a.click();
  URL.revokeObjectURL(url);
}

function csvEscape(v) {
  const s = v == null ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
