const historyEl = document.getElementById("chatHistory");
const formEl = document.getElementById("composerForm");
const inputEl = document.getElementById("messageInput");
const sendButtonEl = document.getElementById("sendButton");
const statusTextEl = document.getElementById("statusText");
const statusDotEl = document.getElementById("statusDot");
const fileInputEl = document.getElementById("fileInput");
const uploadButtonEl = document.getElementById("uploadButton");
const uploadStatusEl = document.getElementById("uploadStatus");
const inboxListEl = document.getElementById("inboxList");
const emailViewEl = document.getElementById("emailView");
const emailDrawerEl = document.getElementById("emailDrawer");
const refreshInboxButtonEl = document.getElementById("refreshInboxButton");
const useSenderButtonEl = document.getElementById("useSenderButton");
const closeDrawerButtonEl = document.getElementById("closeDrawerButton");

function openDrawer() { emailDrawerEl.classList.add("open"); }
function closeDrawer() { emailDrawerEl.classList.remove("open"); }

let selectedEmail = null;

function renderMarkdown(text) {
  // Escape HTML first
  const escaped = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  return escaped
    // Bold: **text**
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    // Inline code: `text`
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    // Horizontal rule: ───
    .replace(/^[─━]{3,}$/gm, "<hr>")
    // Preserve newlines
    .replace(/\n/g, "<br>");
}

function renderAgentMessage(text) {
  // Split out any [DOWNLOAD_BUTTON|filename|att_id] markers
  const parts = text.split(/(\[DOWNLOAD_BUTTON\|[^\]]+\])/g);
  const container = document.createDocumentFragment();

  parts.forEach((part) => {
    const match = part.match(/^\[DOWNLOAD_BUTTON\|([^|]+)\|([^\]]+)\]$/);
    if (match) {
      const filename = match[1];
      const btn = document.createElement("a");
      btn.href = "/api/download_attachment";
      btn.download = filename;
      btn.className = "download-btn";
      btn.innerHTML = `⬇ Download <strong>${escapeHtml(filename)}</strong>`;
      container.appendChild(btn);
    } else if (part.trim()) {
      const span = document.createElement("span");
      span.innerHTML = renderMarkdown(part);
      container.appendChild(span);
    }
  });

  return container;
}

function appendMessage(role, text) {
  const article = document.createElement("article");
  article.className = `message ${role}`;

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = role === "user" ? "You" : "G-Assistant";

  const body = document.createElement("div");
  body.className = "message-body";
  if (role === "agent") {
    body.appendChild(renderAgentMessage(text));
  } else {
    body.textContent = text;
  }

  article.append(meta, body);
  historyEl.appendChild(article);
  historyEl.scrollTop = historyEl.scrollHeight;
}

let thinkingBubble = null;

function showThinkingBubble() {
  const article = document.createElement("article");
  article.className = "message agent thinking-bubble";

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = "G-Assistant";

  const body = document.createElement("div");
  body.className = "message-body";
  body.innerHTML = `
    <span class="thinking-label">Thinking</span>
    <span class="thinking-dots">
      <span></span><span></span><span></span>
    </span>
  `;

  article.append(meta, body);
  historyEl.appendChild(article);
  historyEl.scrollTop = historyEl.scrollHeight;
  thinkingBubble = article;
}

function removeThinkingBubble() {
  if (thinkingBubble) {
    thinkingBubble.remove();
    thinkingBubble = null;
  }
}

function setBusy(isBusy) {
  sendButtonEl.disabled = isBusy;
  inputEl.disabled = isBusy;
  statusTextEl.textContent = isBusy ? "Thinking..." : "Ready";
  statusDotEl.classList.toggle("busy", isBusy);
  if (isBusy) {
    showThinkingBubble();
  } else {
    removeThinkingBubble();
  }
}

function setUploadBusy(isBusy) {
  uploadButtonEl.disabled = isBusy;
  if (isBusy) {
    uploadStatusEl.textContent = "Uploading...";
  }
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function renderEmailDetail(email) {
  selectedEmail = email;
  useSenderButtonEl.disabled = !email?.from;

  emailViewEl.innerHTML = `
    <div class="email-card">
      <div class="email-card-head">
        <div>
          <p class="email-subject">${escapeHtml(email.subject || "(No Subject)")}</p>
          <p class="email-from">${escapeHtml(email.from || "(Unknown Sender)")}</p>
        </div>
        <div class="email-actions-inline">
          <span class="email-date">${escapeHtml(email.date || "")}</span>
          <span class="email-id">ID: ${escapeHtml(email.id || "")}</span>
        </div>
      </div>
      <div class="email-meta-grid">
        <div><strong>To</strong><span>${escapeHtml(email.to || "")}</span></div>
        <div><strong>CC</strong><span>${escapeHtml(email.cc || "")}</span></div>
      </div>
      <div class="email-section">
        <div class="email-section-label">Snippet</div>
        <div class="email-section-body">${escapeHtml(email.snippet || "")}</div>
      </div>
      <div class="email-section">
        <div class="email-section-label">Body</div>
        <div class="email-body">${escapeHtml(email.body || "")}</div>
      </div>
    </div>
  `;
}

function renderInbox(emails) {
  if (!emails.length) {
    inboxListEl.innerHTML = '<div class="empty-state">No emails found.</div>';
    return;
  }

  inboxListEl.innerHTML = "";
  emails.forEach((email, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "inbox-item";
    if (index === 0) {
      button.classList.add("active");
    }
    button.innerHTML = `
      <div class="inbox-topline">
        <span class="inbox-from">${escapeHtml(email.from || "(Unknown Sender)")}</span>
        <span class="inbox-date">${escapeHtml(email.date || "")}</span>
      </div>
      <div class="inbox-subject">${escapeHtml(email.subject || "(No Subject)")}</div>
      <div class="inbox-snippet">${escapeHtml(email.snippet || "")}</div>
    `;
    button.addEventListener("click", async () => {
      document.querySelectorAll(".inbox-item").forEach((item) => item.classList.remove("active"));
      button.classList.add("active");
      await loadEmailDetail(email.id);
      openDrawer();
    });
    inboxListEl.appendChild(button);
  });
}

async function loadInbox() {
  inboxListEl.innerHTML = '<div class="empty-state">Loading inbox...</div>';
  try {
    const response = await fetch("/api/inbox");
    const payload = await response.json();
    if (!response.ok) {
      inboxListEl.innerHTML = `<div class="empty-state">${escapeHtml(payload.error || "Failed to load inbox.")}</div>`;
      return;
    }
    const emails = payload.emails || [];
    renderInbox(emails);
    if (!emails.length) {
      selectedEmail = null;
      useSenderButtonEl.disabled = true;
      emailViewEl.innerHTML = '<div class="email-placeholder">No recent emails are available.</div>';
    }
  } catch (error) {
    inboxListEl.innerHTML = `<div class="empty-state">Inbox error: ${escapeHtml(error.message)}</div>`;
  }
}

async function loadEmailDetail(messageId) {
  emailViewEl.innerHTML = '<div class="email-placeholder">Loading email...</div>';
  try {
    const response = await fetch(`/api/email?message_id=${encodeURIComponent(messageId)}`);
    const payload = await response.json();
    if (!response.ok) {
      emailViewEl.innerHTML = `<div class="email-placeholder">${escapeHtml(payload.error || "Failed to load email.")}</div>`;
      selectedEmail = null;
      useSenderButtonEl.disabled = true;
      return;
    }
    renderEmailDetail(payload.email || {});
  } catch (error) {
    emailViewEl.innerHTML = `<div class="email-placeholder">Email error: ${escapeHtml(error.message)}</div>`;
    selectedEmail = null;
    useSenderButtonEl.disabled = true;
  }
}

async function sendMessage(message) {
  appendMessage("user", message);
  setBusy(true);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ message }),
    });

    const payload = await response.json();
    setBusy(false);
    if (!response.ok) {
      appendMessage("agent", payload.error || "Request failed.");
      return;
    }

    appendMessage("agent", payload.reply || "No reply received.");
    await loadInbox();
  } catch (error) {
    setBusy(false);
    appendMessage("agent", `Network error: ${error.message}`);
  }
}

formEl.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = inputEl.value.trim();
  if (!message) {
    return;
  }

  inputEl.value = "";
  inputEl.style.height = "22px";
  await sendMessage(message);
});

inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    formEl.requestSubmit();
  }
});

// Auto-resize textarea as user types
inputEl.addEventListener("input", () => {
  inputEl.style.height = "22px";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + "px";
});

document.querySelectorAll(".prompt-chip").forEach((button) => {
  button.addEventListener("click", () => {
    inputEl.value = button.dataset.prompt || "";
    inputEl.focus();
  });
});

refreshInboxButtonEl.addEventListener("click", async () => {
  await loadInbox();
});

closeDrawerButtonEl.addEventListener("click", () => {
  closeDrawer();
});

useSenderButtonEl.addEventListener("click", () => {
  if (!selectedEmail?.from) {
    return;
  }
  inputEl.value = `send an email to ${selectedEmail.from} with subject as `;
  inputEl.focus();
});

uploadButtonEl.addEventListener("click", async () => {
  const file = fileInputEl.files?.[0];
  if (!file) {
    uploadStatusEl.textContent = "Choose a file first.";
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  setUploadBusy(true);
  try {
    const response = await fetch("/api/upload", {
      method: "POST",
      body: formData,
    });

    const payload = await response.json();
    if (!response.ok) {
      uploadStatusEl.textContent = payload.error || "Upload failed.";
      return;
    }

    uploadStatusEl.textContent = `Uploaded: ${payload.filename}`;
    appendMessage("agent", payload.message || `Uploaded ${payload.filename}.`);
    inputEl.value = "send this file to ";
    inputEl.focus();
  } catch (error) {
    uploadStatusEl.textContent = `Upload failed: ${error.message}`;
  } finally {
    uploadButtonEl.disabled = false;
  }
});

loadInbox();
