import { api, toast, escapeHtml } from "./api.js";

const history = [];

export async function load() {
  render();
}

function render() {
  document.getElementById("chat-log").innerHTML = history
    .map((m) => `<div class="chat-msg ${m.role}">${escapeHtml(m.text)}</div>`)
    .join("");
  const log = document.getElementById("chat-log");
  log.scrollTop = log.scrollHeight;
}

export async function send() {
  const input = document.getElementById("chat-input");
  const message = input.value.trim();
  if (!message) return;
  history.push({ role: "user", text: message });
  input.value = "";
  render();
  try {
    const { reply } = await api("/assistant/chat", { method: "POST", body: JSON.stringify({ message }) });
    history.push({ role: "assistant", text: reply });
    render();
  } catch (e) {
    toast(e.message, true);
  }
}
