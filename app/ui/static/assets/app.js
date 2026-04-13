/* ═══════════════════════════════════════════════════════════════
   G-Assistant — Production Frontend JS
   ═══════════════════════════════════════════════════════════════ */

"use strict";

/* ── DOM refs ──────────────────────────────────────────────────── */
const historyEl        = document.getElementById("chatHistory");
const composerFormEl   = document.getElementById("composerForm");
const inputEl          = document.getElementById("messageInput");
const sendButtonEl     = document.getElementById("sendButton");
const statusTextEl     = document.getElementById("statusText");
const statusDotEl      = document.getElementById("statusDot");
const inboxListEl      = document.getElementById("inboxList");
const emailViewEl      = document.getElementById("emailView");
const emailDrawerEl    = document.getElementById("emailDrawer");
const inboxSearchEl    = document.getElementById("inboxSearch");
const themeToggleEl    = document.getElementById("themeToggle");
const unreadBadgeEl    = document.getElementById("unreadBadge");
const clearChatBtnEl   = document.getElementById("clearChatBtn");
const uploadIndicatorEl= document.getElementById("uploadIndicator");
const uploadIndNameEl  = document.getElementById("uploadIndicatorName");
const clearUploadBtnEl = document.getElementById("clearUploadBtn");
const toastContainerEl = document.getElementById("toastContainer");
const fileInputEl      = document.getElementById("fileInput");
const uploadButtonEl   = document.getElementById("uploadButton");
const uploadStatusEl   = document.getElementById("uploadStatus");
const dropZoneEl       = document.getElementById("dropZone");
const dropZoneTextEl   = document.getElementById("dropZoneText");
const refreshBtnEl     = document.getElementById("refreshInboxButton");
const replyBtnEl       = document.getElementById("replyBtn");
const forwardBtnEl     = document.getElementById("forwardBtn");
const starBtnEl        = document.getElementById("starBtn");
const archiveBtnEl     = document.getElementById("archiveBtn");
const trashBtnEl       = document.getElementById("trashBtn");
const closeDrawerBtnEl = document.getElementById("closeDrawerButton");

/* ── State ─────────────────────────────────────────────────────── */
let selectedEmail   = null;
let allInboxEmails  = [];
let currentFilter   = "all";
let uploadedFile    = null;
let thinkingBubble  = null;

/* ── Theme ─────────────────────────────────────────────────────── */
function getTheme() {
  return localStorage.getItem("g-theme") || "light";
}
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("g-theme", theme);
}
applyTheme(getTheme());

themeToggleEl.addEventListener("click", () => {
  applyTheme(getTheme() === "light" ? "dark" : "light");
});

/* ── Toast notifications ───────────────────────────────────────── */
function showToast(message, type = "info", duration = 3500) {
  const icons = {
    success: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>`,
    error:   `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
    info:    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  };
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.innerHTML = (icons[type] || icons.info) + `<span>${escHtml(message)}</span>`;
  toastContainerEl.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("exiting");
    toast.addEventListener("animationend", () => toast.remove(), { once: true });
  }, duration);
}

/* ── Drawer ─────────────────────────────────────────────────────── */
function openDrawer()  { emailDrawerEl.classList.add("open"); }
function closeDrawer() {
  emailDrawerEl.classList.remove("open");
  document.querySelectorAll(".inbox-item.active").forEach(el => el.classList.remove("active"));
  selectedEmail = null;
  updateDrawerButtons();
}
closeDrawerBtnEl.addEventListener("click", closeDrawer);

/* ── Escape key ─────────────────────────────────────────────────── */
document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeDrawer();
  if ((e.metaKey || e.ctrlKey) && e.key === "k") {
    e.preventDefault();
    inboxSearchEl.focus();
  }
});

/* ── Helpers ────────────────────────────────────────────────────── */
function escHtml(text) {
  const d = document.createElement("div");
  d.textContent = text ?? "";
  return d.innerHTML;
}

function formatTime(date) {
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function timeAgo(dateStr) {
  if (!dateStr) return "";
  const now  = new Date();
  const then = new Date(dateStr);
  if (isNaN(then)) return dateStr;
  const diff = Math.floor((now - then) / 1000);
  if (diff < 60)   return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400)return `${Math.floor(diff / 3600)}h ago`;
  const days = Math.floor(diff / 86400);
  if (days < 7)    return `${days}d ago`;
  return then.toLocaleDateString([], { month: "short", day: "numeric" });
}

/* ── Markdown renderer ──────────────────────────────────────────── */
function renderMarkdown(text) {
  // Escape HTML first
  let s = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  // Code blocks (``` ... ```)
  s = s.replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) =>
    `<pre><code>${code.trim()}</code></pre>`
  );

  // Inline code
  s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>");

  // Headers
  s = s.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  s = s.replace(/^## (.+)$/gm,  "<h2>$1</h2>");
  s = s.replace(/^# (.+)$/gm,   "<h1>$1</h1>");

  // Bold & italic
  s = s.replace(/\*\*\*(.+?)\*\*\*/g, "<strong><em>$1</em></strong>");
  s = s.replace(/\*\*(.+?)\*\*/g,     "<strong>$1</strong>");
  s = s.replace(/\*(.+?)\*/g,         "<em>$1</em>");

  // HR
  s = s.replace(/^[─━\-]{3,}$/gm, "<hr>");

  // Unordered lists (• or - or *)
  s = s.replace(/^[•\-\*] (.+)$/gm, "<li>$1</li>");
  s = s.replace(/(<li>.*<\/li>\n?)+/g, m => `<ul>${m}</ul>`);

  // Ordered lists
  s = s.replace(/^\d+\. (.+)$/gm, "<li>$1</li>");

  // Links [text](url)
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');

  // Bare URLs
  s = s.replace(/(^|[\s])(https?:\/\/[^\s<]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');

  // Line breaks (not inside code blocks/pre)
  s = s.replace(/\n/g, "<br>");

  return s;
}

/* ── Download button marker ─────────────────────────────────────── */
function renderAgentMessage(text) {
  const parts = text.split(/(\[DOWNLOAD_BUTTON\|[^\]]+\])/g);
  const frag  = document.createDocumentFragment();

  parts.forEach(part => {
    const m = part.match(/^\[DOWNLOAD_BUTTON\|([^|]+)\|([^\]]+)\]$/);
    if (m) {
      const filename = m[1];
      const btn = document.createElement("a");
      btn.href = "/api/download_attachment";
      btn.download = filename;
      btn.className = "download-btn";
      btn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg> Download <strong>${escHtml(filename)}</strong>`;
      frag.appendChild(btn);
    } else if (part.trim()) {
      const span = document.createElement("span");
      span.innerHTML = renderMarkdown(part);
      frag.appendChild(span);
    }
  });

  return frag;
}

/* ── Append message ─────────────────────────────────────────────── */
function appendMessage(role, text, opts = {}) {
  const article = document.createElement("article");
  article.className = `message ${role}`;

  const avatarEl = document.createElement("div");
  avatarEl.className = "message-avatar";
  avatarEl.setAttribute("aria-hidden", "true");
  avatarEl.textContent = role === "user" ? "U" : "G";

  const contentEl = document.createElement("div");
  contentEl.className = "message-content";

  const metaRow = document.createElement("div");
  metaRow.className = "message-meta-row";

  const senderEl = document.createElement("span");
  senderEl.className = "message-sender";
  senderEl.textContent = role === "user" ? "You" : "G-Assistant";

  const timeEl = document.createElement("span");
  timeEl.className = "message-time";
  timeEl.textContent = formatTime(new Date());

  metaRow.append(senderEl, timeEl);

  const bodyEl = document.createElement("div");
  bodyEl.className = "message-body";

  // Copy button
  const copyBtn = document.createElement("button");
  copyBtn.className = "copy-btn";
  copyBtn.title = "Copy message";
  copyBtn.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
  copyBtn.addEventListener("click", () => {
    navigator.clipboard.writeText(text).then(() => {
      copyBtn.classList.add("copied");
      copyBtn.title = "Copied!";
      setTimeout(() => {
        copyBtn.classList.remove("copied");
        copyBtn.title = "Copy message";
      }, 2000);
    });
  });
  bodyEl.appendChild(copyBtn);

  if (role === "agent") {
    bodyEl.appendChild(renderAgentMessage(text));
  } else {
    const span = document.createElement("span");
    span.textContent = text;
    bodyEl.appendChild(span);
  }

  contentEl.append(metaRow, bodyEl);
  article.append(avatarEl, contentEl);
  historyEl.appendChild(article);
  historyEl.scrollTop = historyEl.scrollHeight;
  return article;
}

/* ── Thinking bubble ────────────────────────────────────────────── */
function showThinkingBubble() {
  const article = document.createElement("article");
  article.className = "message agent thinking-bubble";

  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = "G";

  const content = document.createElement("div");
  content.className = "message-content";

  const meta = document.createElement("div");
  meta.className = "message-meta-row";
  const sender = document.createElement("span");
  sender.className = "message-sender";
  sender.textContent = "G-Assistant";
  meta.appendChild(sender);

  const body = document.createElement("div");
  body.className = "message-body";
  body.innerHTML = `<span class="thinking-label">Thinking</span><span class="thinking-dots"><span></span><span></span><span></span></span>`;

  content.append(meta, body);
  article.append(avatar, content);
  historyEl.appendChild(article);
  historyEl.scrollTop = historyEl.scrollHeight;
  thinkingBubble = article;
}
function removeThinkingBubble() {
  thinkingBubble?.remove();
  thinkingBubble = null;
}

/* ── Status ─────────────────────────────────────────────────────── */
function setBusy(isBusy) {
  sendButtonEl.disabled = isBusy;
  inputEl.disabled = isBusy;
  statusTextEl.textContent = isBusy ? "Thinking…" : "Ready";
  statusDotEl.className = "status-dot" + (isBusy ? " busy" : "");
  isBusy ? showThinkingBubble() : removeThinkingBubble();
}

/* ── Send message ───────────────────────────────────────────────── */
async function sendMessage(message) {
  appendMessage("user", message);
  setBusy(true);

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const data = await res.json();
    setBusy(false);

    if (!res.ok) {
      const raw = data.error || "Request failed.";
      const friendly = raw.includes("400") || raw.includes("Bad Request") || raw.includes("1234")
        ? "LM Studio isn't responding. Make sure it's open and a model is loaded, then try again."
        : raw.includes("token") || raw.includes("expired") || raw.includes("401")
        ? "Gmail authentication expired. Delete credentials/token.json and restart the server."
        : raw;
      appendMessage("agent", `⚠️ ${friendly}`);
      return;
    }
    appendMessage("agent", data.reply || "No reply received.");

    // Show which workspace service handled this query
    const _serviceLabels = {
      calendar: "Calendar Agent · Powered by local LLM",
      drive:    "Drive Agent · Powered by local LLM",
      docs:     "Docs Agent · Powered by local LLM",
      sheets:   "Sheets Agent · Powered by local LLM",
    };
    if (data.service && _serviceLabels[data.service]) {
      const subtitleEl = document.getElementById("panelSubtitle");
      if (subtitleEl) {
        subtitleEl.textContent = _serviceLabels[data.service];
        setTimeout(() => {
          subtitleEl.textContent = "Gmail AI Agent · Powered by local LLM";
        }, 4000);
      }
    }

    // Refresh inbox in background after write operations
    const writeTriggers = ["send", "draft", "reply", "forward", "archive", "trash", "star", "label", "schedule"];
    if (writeTriggers.some(t => message.toLowerCase().includes(t))) {
      await loadInbox(false);
    }
  } catch (err) {
    setBusy(false);
    appendMessage("agent", `🔌 Network error: ${err.message}`);
  }
}

/* ── Form submit ────────────────────────────────────────────────── */
composerFormEl.addEventListener("submit", async e => {
  e.preventDefault();
  const msg = inputEl.value.trim();
  if (!msg) return;
  inputEl.value = "";
  inputEl.style.height = "22px";
  await sendMessage(msg);
});

inputEl.addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    composerFormEl.requestSubmit();
  }
});

inputEl.addEventListener("input", () => {
  inputEl.style.height = "22px";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 140) + "px";
});

/* ── Clear chat ─────────────────────────────────────────────────── */
clearChatBtnEl.addEventListener("click", () => {
  if (!confirm("Clear the conversation history?")) return;
  historyEl.innerHTML = "";
  appendMessage("agent", "Conversation cleared. How can I help you?");
  showToast("Conversation cleared", "info");
});

/* ── Prompt chips ───────────────────────────────────────────────── */
document.querySelectorAll(".prompt-chip").forEach(btn => {
  btn.addEventListener("click", () => {
    inputEl.value = btn.dataset.prompt || "";
    inputEl.focus();
    inputEl.style.height = "22px";
    inputEl.style.height = Math.min(inputEl.scrollHeight, 140) + "px";
  });
});

/* ── Filter tabs ────────────────────────────────────────────────── */
document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    tab.classList.add("active");
    currentFilter = tab.dataset.filter;
    applyInboxFilter();
  });
});

function applyInboxFilter() {
  let filtered = [...allInboxEmails];
  const q = inboxSearchEl.value.trim().toLowerCase();

  if (currentFilter === "unread")   filtered = filtered.filter(e => e.unread);
  if (currentFilter === "starred")  filtered = filtered.filter(e => e.starred);
  if (q) {
    filtered = filtered.filter(e =>
      (e.from    || "").toLowerCase().includes(q) ||
      (e.subject || "").toLowerCase().includes(q) ||
      (e.snippet || "").toLowerCase().includes(q)
    );
  }
  renderInbox(filtered);
}

/* ── Search ─────────────────────────────────────────────────────── */
let searchDebounce;
inboxSearchEl.addEventListener("input", () => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(applyInboxFilter, 220);
});

/* ── Refresh ────────────────────────────────────────────────────── */
refreshBtnEl.addEventListener("click", () => loadInbox(true));

/* ── Load inbox ─────────────────────────────────────────────────── */
async function loadInbox(showToastMsg = false) {
  if (showToastMsg) {
    inboxListEl.innerHTML = `<div class="empty-state"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 6c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2l0 12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6z"/><polyline points="2,6 12,13 22,6"/></svg>Refreshing…</div>`;
  }
  try {
    const [inboxRes, unreadRes] = await Promise.all([
      fetch("/api/inbox"),
      fetch("/api/unread_count"),
    ]);
    const inboxData  = await inboxRes.json();
    const unreadData = unreadRes.ok ? await unreadRes.json() : {};

    if (!inboxRes.ok) {
      inboxListEl.innerHTML = `<div class="empty-state">⚠️ ${escHtml(inboxData.error || "Failed to load inbox.")}</div>`;
      return;
    }

    allInboxEmails = inboxData.emails || [];
    applyInboxFilter();

    const count = unreadData.count || 0;
    if (count > 0) {
      unreadBadgeEl.textContent = `${count} unread`;
      unreadBadgeEl.style.display = "";
    } else {
      unreadBadgeEl.style.display = "none";
    }

    if (showToastMsg) showToast("Inbox refreshed", "success");
  } catch (err) {
    inboxListEl.innerHTML = `<div class="empty-state">🔌 Error: ${escHtml(err.message)}</div>`;
  }
}

/* ── Render inbox ───────────────────────────────────────────────── */
function renderInbox(emails) {
  if (!emails.length) {
    const label = currentFilter === "unread" ? "No unread emails."
                : currentFilter === "starred" ? "No starred emails."
                : inboxSearchEl.value ? "No results found."
                : "Inbox is empty.";
    inboxListEl.innerHTML = `<div class="empty-state"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 6c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2l0 12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6z"/><polyline points="2,6 12,13 22,6"/></svg>${escHtml(label)}</div>`;
    return;
  }

  inboxListEl.innerHTML = "";
  emails.forEach(email => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "inbox-item" + (email.unread ? " unread" : "");
    btn.dataset.id = email.id;

    const displayFrom = email.from?.replace(/<.*>/, "").trim() || "(Unknown)";
    const dateStr = timeAgo(email.date) || email.date || "";

    btn.innerHTML = `
      <div class="inbox-topline">
        <span class="inbox-from">${escHtml(displayFrom)}</span>
        <span class="inbox-date">${escHtml(dateStr)}</span>
      </div>
      <div class="inbox-subject">${escHtml(email.subject || "(No Subject)")}</div>
      <div class="inbox-snippet">${escHtml(email.snippet || "")}</div>
      <div class="inbox-item-actions">
        <button class="inbox-action-btn" data-action="star" title="Star">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
        </button>
        <button class="inbox-action-btn" data-action="archive" title="Archive">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="21 8 21 21 3 21 3 8"/><rect x="1" y="3" width="22" height="5"/><line x1="10" y1="12" x2="14" y2="12"/></svg>
        </button>
      </div>
    `;

    // Quick action buttons
    btn.querySelectorAll(".inbox-action-btn").forEach(ab => {
      ab.addEventListener("click", async e => {
        e.stopPropagation();
        const action = ab.dataset.action;
        await quickAction(action, email.id, email);
      });
    });

    btn.addEventListener("click", async () => {
      document.querySelectorAll(".inbox-item.active").forEach(el => el.classList.remove("active"));
      btn.classList.add("active");
      await loadEmailDetail(email.id);
      openDrawer();
    });

    inboxListEl.appendChild(btn);
  });
}

/* ── Quick action (star/archive/trash/mark read) ────────────────── */
async function quickAction(action, messageId, emailData = {}) {
  const actionMap = {
    star:     "star_email",
    unstar:   "unstar_email",
    archive:  "archive_email",
    trash:    "trash_email",
    read:     "mark_as_read",
    unread:   "mark_as_unread",
  };
  const toolName = actionMap[action];
  if (!toolName) return;

  try {
    const res = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: toolName, message_id: messageId }),
    });
    const data = await res.json();

    if (res.ok && data.success) {
      const labels = { star: "Starred", unstar: "Unstarred", archive: "Archived", trash: "Moved to trash", read: "Marked as read", unread: "Marked as unread" };
      showToast(labels[action] || "Done", "success");
      await loadInbox(false);
      if (action === "trash" || action === "archive") closeDrawer();
    } else {
      showToast(data.error || "Action failed", "error");
    }
  } catch (err) {
    showToast(`Error: ${err.message}`, "error");
  }
}

/* ── Load email detail ──────────────────────────────────────────── */
async function loadEmailDetail(messageId) {
  emailViewEl.innerHTML = `<div class="email-placeholder"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1"><path d="M22 6c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2l0 12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6z"/><polyline points="2,6 12,13 22,6"/></svg>Loading…</div>`;
  try {
    const res  = await fetch(`/api/email?message_id=${encodeURIComponent(messageId)}`);
    const data = await res.json();
    if (!res.ok) {
      emailViewEl.innerHTML = `<div class="email-placeholder">⚠️ ${escHtml(data.error || "Failed to load email.")}</div>`;
      selectedEmail = null;
      updateDrawerButtons();
      return;
    }
    selectedEmail = data.email || {};
    renderEmailDetail(selectedEmail);
    updateDrawerButtons();
  } catch (err) {
    emailViewEl.innerHTML = `<div class="email-placeholder">🔌 ${escHtml(err.message)}</div>`;
    selectedEmail = null;
    updateDrawerButtons();
  }
}

function updateDrawerButtons() {
  const has = !!selectedEmail;
  [replyBtnEl, forwardBtnEl, starBtnEl, archiveBtnEl, trashBtnEl].forEach(b => b.disabled = !has);
}
updateDrawerButtons();

/* ── Render email detail ────────────────────────────────────────── */
function renderEmailDetail(email) {
  const subject = email.subject || "(No Subject)";
  const from    = email.from    || "(Unknown Sender)";
  const to      = email.to      || "";
  const cc      = email.cc      || "";
  const date    = email.date    || "";
  const snippet = email.snippet || "";
  const body    = email.body    || "";
  const id      = email.id      || "";

  emailViewEl.innerHTML = `
    <div class="email-card">
      <div class="email-card-head">
        <p class="email-subject">${escHtml(subject)}</p>
        <div class="email-tags">
          ${date ? `<span class="email-tag">${escHtml(date)}</span>` : ""}
          ${email.labels?.includes("UNREAD") ? `<span class="email-tag" style="background:var(--brand-soft);color:var(--brand)">Unread</span>` : ""}
        </div>
      </div>

      <div class="email-meta-grid">
        <div class="email-meta-item"><strong>From</strong><span>${escHtml(from)}</span></div>
        <div class="email-meta-item"><strong>To</strong><span>${escHtml(to)}</span></div>
        ${cc ? `<div class="email-meta-item"><strong>CC</strong><span>${escHtml(cc)}</span></div>` : ""}
        <div class="email-meta-item"><strong>ID</strong><span style="font-size:0.65rem;word-break:break-all">${escHtml(id)}</span></div>
      </div>

      ${snippet ? `
      <div class="email-section">
        <div class="email-section-label">Snippet</div>
        <div class="email-section-body">${escHtml(snippet)}</div>
      </div>` : ""}

      <div class="email-section">
        <div class="email-section-label">Body</div>
        <div class="email-body">${escHtml(body)}</div>
      </div>
    </div>
  `;
}

/* ── Drawer action buttons ──────────────────────────────────────── */
replyBtnEl.addEventListener("click", () => {
  if (!selectedEmail) return;
  const from = selectedEmail.from || "";
  inputEl.value = `reply to the email from ${from} saying "`;
  inputEl.focus();
  closeDrawer();
});

forwardBtnEl.addEventListener("click", () => {
  if (!selectedEmail) return;
  inputEl.value = `forward the email "${selectedEmail.subject || ""}" to `;
  inputEl.focus();
  closeDrawer();
});

starBtnEl.addEventListener("click", async () => {
  if (!selectedEmail?.id) return;
  await quickAction("star", selectedEmail.id, selectedEmail);
});

archiveBtnEl.addEventListener("click", async () => {
  if (!selectedEmail?.id) return;
  await quickAction("archive", selectedEmail.id, selectedEmail);
});

trashBtnEl.addEventListener("click", async () => {
  if (!selectedEmail?.id) return;
  if (!confirm("Move this email to trash?")) return;
  await quickAction("trash", selectedEmail.id, selectedEmail);
});

/* ── File upload ────────────────────────────────────────────────── */
function setUploadedFile(filename) {
  uploadedFile = filename;
  uploadIndNameEl.textContent = filename;
  uploadIndicatorEl.style.display = "flex";
  uploadStatusEl.textContent = `Ready: ${filename}`;
  uploadStatusEl.className = "upload-status";
  dropZoneTextEl.textContent = `✓ ${filename}`;
}

function clearUpload() {
  uploadedFile = null;
  uploadIndicatorEl.style.display = "none";
  uploadStatusEl.textContent = "";
  dropZoneTextEl.textContent = "Click or drag a file here";
  fileInputEl.value = "";
}

clearUploadBtnEl.addEventListener("click", clearUpload);

async function doUpload(file) {
  if (!file) { showToast("Choose a file first", "error"); return; }
  const formData = new FormData();
  formData.append("file", file);
  uploadButtonEl.disabled = true;
  uploadStatusEl.textContent = "Uploading…";
  uploadStatusEl.className = "upload-status";

  try {
    const res  = await fetch("/api/upload", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) {
      uploadStatusEl.textContent = data.error || "Upload failed.";
      uploadStatusEl.className = "upload-status error";
      showToast(data.error || "Upload failed", "error");
      return;
    }
    setUploadedFile(data.filename);
    showToast(`Uploaded: ${data.filename}`, "success");
    // Pre-fill composer
    inputEl.value = `send this file to `;
    inputEl.focus();
  } catch (err) {
    uploadStatusEl.textContent = `Upload failed: ${err.message}`;
    uploadStatusEl.className = "upload-status error";
    showToast(`Upload error: ${err.message}`, "error");
  } finally {
    uploadButtonEl.disabled = false;
  }
}

uploadButtonEl.addEventListener("click", () => doUpload(fileInputEl.files?.[0]));
dropZoneEl.addEventListener("click", () => fileInputEl.click());
fileInputEl.addEventListener("change", () => {
  if (fileInputEl.files?.[0]) {
    dropZoneTextEl.textContent = fileInputEl.files[0].name;
  }
});

/* Drag and drop */
dropZoneEl.addEventListener("dragover",  e => { e.preventDefault(); dropZoneEl.classList.add("drag-over"); });
dropZoneEl.addEventListener("dragleave", () => dropZoneEl.classList.remove("drag-over"));
dropZoneEl.addEventListener("drop",      e => {
  e.preventDefault();
  dropZoneEl.classList.remove("drag-over");
  const file = e.dataTransfer.files?.[0];
  if (file) doUpload(file);
});

/* ── Collapsible sections ───────────────────────────────────────── */
["promptsToggle", "uploadToggle"].forEach(id => {
  const toggle = document.getElementById(id);
  toggle?.addEventListener("click", () => {
    toggle.closest(".collapsible")?.classList.toggle("collapsed");
  });
  toggle?.addEventListener("keydown", e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle.click(); }
  });
});

/* ── Set timestamps on initial messages ─────────────────────────── */
document.querySelectorAll("[data-time='now']").forEach(el => {
  el.textContent = formatTime(new Date());
});

/* ── Boot ───────────────────────────────────────────────────────── */
loadInbox(false);
