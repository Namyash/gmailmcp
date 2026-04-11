"""Core Gmail API helpers and operational tools."""

from __future__ import annotations

import base64
import html
import json
import re
import threading
import time
from datetime import datetime
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.config import (
    ATTACHMENT_CACHE_FILE,
    AUDIT_LOG_FILE,
    CREDENTIALS_FILE,
    DATA_DIR,
    DOWNLOADS_DIR,
    DRAFTS_STORE,
    GMAIL_SCOPES as SCOPES,
    PROJECT_ROOT,
    REMINDER_STORE,
    SCHEDULE_STORE,
    TOKEN_FILE,
)

BASE_DIR = PROJECT_ROOT  # base for resolving relative file paths


# ─── Utility ──────────────────────────────────────────────────────────────────

def ensure_runtime_dirs() -> None:
    """Create local directories used by the Gmail tools."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    """Return the current local timestamp as an ISO string."""
    return datetime.now().isoformat(timespec="seconds")


def load_json_file(path: Path, default: Any) -> Any:
    """Read JSON from disk, returning *default* on missing or corrupt file."""
    ensure_runtime_dirs()
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def save_json_file(path: Path, payload: Any) -> None:
    """Write payload as indented JSON to disk."""
    ensure_runtime_dirs()
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")


def append_audit_log(entry: dict[str, Any]) -> None:
    """Append one JSONL record to the audit log."""
    ensure_runtime_dirs()
    with AUDIT_LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=True) + "\n")


# ─── Audit / Safety ───────────────────────────────────────────────────────────

def log_email_action(action: str) -> dict[str, str]:
    """Log a user-facing email action locally and return a confirmation dict."""
    if not isinstance(action, str) or not action.strip():
        raise ValueError("Action must be a non-empty string.")
    entry = {"timestamp": now_iso(), "action": action.strip()}
    append_audit_log(entry)
    return {"status": "logged", "action": entry["action"], "timestamp": entry["timestamp"]}


def audit_email_history() -> list[dict[str, Any]]:
    """Return all records from the local audit trail."""
    ensure_runtime_dirs()
    if not AUDIT_LOG_FILE.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in AUDIT_LOG_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def sanitize_email_content(content: str) -> str:
    """Strip risky control characters and normalise whitespace."""
    if not isinstance(content, str):
        raise ValueError("Content must be a string.")
    return content.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()


def validate_email_address(email: str) -> bool:
    """Return True if *email* looks like a valid address."""
    if not isinstance(email, str):
        return False
    pattern = r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"
    return re.match(pattern, email.strip()) is not None


def confirm_action(action: str) -> dict[str, Any]:
    """Flag destructive/sensitive actions for UI confirmation."""
    sensitive_terms = {"delete", "trash", "archive", "send", "restore", "remove"}
    lowered = action.lower() if isinstance(action, str) else ""
    requires_confirmation = any(term in lowered for term in sensitive_terms)
    result: dict[str, Any] = {
        "action": action,
        "requires_confirmation": requires_confirmation,
        "confirmed": not requires_confirmation,
    }
    log_email_action(f"confirm_action:{json.dumps(result, ensure_ascii=True)}")
    return result


# ─── Auth / API ───────────────────────────────────────────────────────────────

def authenticate_gmail():
    """Authenticate with Gmail OAuth2 and return a resource service object."""
    creds: Credentials | None = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        except Exception as exc:
            raise RuntimeError(f"Failed to refresh Gmail token: {exc}") from exc
    elif not creds or not creds.valid:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError(
                f"Missing Gmail OAuth credentials file: {CREDENTIALS_FILE}. "
                "Download it from Google Cloud Console and place it in the project root."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds)


def gmail_call(api_callable, retries: int = 3, backoff: float = 1.5):
    """Execute a Gmail API callable with retry on transient errors.

    HttpError is raised immediately (no retry) since it indicates a bad request.
    Network/OS errors are retried *retries* times with exponential back-off.
    """
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            return api_callable()
        except HttpError as exc:
            status = exc.resp.status if hasattr(exc, "resp") else 0
            if status in (429, 500, 502, 503, 504):
                last_error = exc
                if attempt < retries - 1:
                    time.sleep(backoff * (attempt + 1))
                continue
            raise RuntimeError(f"Gmail API error ({status}): {exc}") from exc
        except (OSError, ConnectionError) as exc:
            last_error = exc
            if attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
    # Friendly network error — raw WinError codes are not useful to the user
    raise RuntimeError(
        "Cannot reach Google's servers. "
        "Please check: (1) your internet connection is active, "
        "(2) no VPN/firewall is blocking googleapis.com, "
        "(3) your system clock is correct (OAuth requires accurate time). "
        f"Technical detail: {last_error}"
    ) from last_error


# ─── Parsing helpers ──────────────────────────────────────────────────────────

def safe_b64decode(data: str) -> str:
    """Decode URL-safe base64 data returned by the Gmail API."""
    if not data:
        return ""
    padding = "=" * (-len(data) % 4)
    try:
        decoded = base64.urlsafe_b64decode((data + padding).encode("utf-8"))
        return decoded.decode("utf-8", errors="replace")
    except Exception:
        return ""


def clean_html_content(content: str) -> str:
    """Convert HTML email body to readable plain text."""
    text = html.unescape(content or "")
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<!DOCTYPE[^>]*>", " ", text)
    text = re.sub(r"(?is)<!--.*?-->", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|table)>", "\n", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def message_headers(payload: dict[str, Any]) -> dict[str, str]:
    """Return a lower-cased dict of all message headers."""
    return {
        h.get("name", "").lower(): h.get("value", "")
        for h in payload.get("headers", [])
        if h.get("name")
    }


def extract_body_from_payload(payload: dict[str, Any]) -> str:
    """Recursively extract the best readable body from a Gmail message payload."""
    mime_type = payload.get("mimeType", "")
    data = payload.get("body", {}).get("data", "")

    # Direct text parts
    if mime_type == "text/plain" and data:
        return safe_b64decode(data)
    if mime_type == "text/html" and data:
        return clean_html_content(safe_b64decode(data))

    # Multipart — recurse into children
    parts = payload.get("parts") or []
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for part in parts:
        part_mime = part.get("mimeType", "")
        text = extract_body_from_payload(part)
        if not text.strip():
            continue
        if part_mime == "text/plain" or (part_mime.startswith("multipart/") and plain_parts):
            plain_parts.append(text)
        elif part_mime == "text/html":
            html_parts.append(text)
        elif part_mime.startswith("multipart/"):
            # Nested multipart — already resolved inside recurse
            plain_parts.append(text)

    if plain_parts:
        return plain_parts[0]
    if html_parts:
        return html_parts[0]

    # Last resort: decode body data directly
    return safe_b64decode(data) if data else ""


def collect_attachments(parts: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Recursively collect attachment metadata from message parts."""
    attachments: list[dict[str, str]] = []
    for part in parts or []:
        filename = part.get("filename", "")
        attachment_id = part.get("body", {}).get("attachmentId", "")
        if filename and attachment_id:
            attachments.append({
                "filename": filename,
                "mimeType": part.get("mimeType", "application/octet-stream"),
                "attachment_id": attachment_id,
                "size": str(part.get("body", {}).get("size", 0)),
            })
        attachments.extend(collect_attachments(part.get("parts")))
    return attachments


def normalize_email(message: dict[str, Any]) -> dict[str, Any]:
    """Flatten a raw Gmail API message into a clean dict."""
    payload = message.get("payload", {})
    headers = message_headers(payload)
    body = extract_body_from_payload(payload).strip()
    return {
        "id": message.get("id", ""),
        "thread_id": message.get("threadId", ""),
        "label_ids": message.get("labelIds", []),
        "from": headers.get("from", "(Unknown Sender)"),
        "to": headers.get("to", ""),
        "cc": headers.get("cc", ""),
        "bcc": headers.get("bcc", ""),
        "reply_to": headers.get("reply-to", ""),
        "subject": headers.get("subject", "(No Subject)"),
        "date": headers.get("date", ""),
        "snippet": message.get("snippet", "").strip(),
        "body": body[:6000],  # cap at 6 000 chars to avoid context blowout
        "attachments": collect_attachments(payload.get("parts")),
    }


def fetch_message(service, message_id: str, fmt: str = "full") -> dict[str, Any]:
    """Fetch a single Gmail message by ID."""
    return gmail_call(
        lambda: service.users().messages().get(userId="me", id=message_id, format=fmt).execute()
    )


def fetch_message_batch(
    service,
    query: str | None = None,
    label_ids: list[str] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Fetch and normalise a list of Gmail messages."""
    limit = max(1, min(int(limit), 50))
    response = gmail_call(
        lambda: service.users().messages().list(
            userId="me",
            q=query or None,
            labelIds=label_ids or None,
            maxResults=limit,
        ).execute()
    )
    messages = response.get("messages", [])
    results = []
    for ref in messages:
        try:
            results.append(normalize_email(fetch_message(service, ref["id"])))
        except Exception as exc:
            results.append({"id": ref.get("id", ""), "error": str(exc)})
    return results


def find_label_id(service, label_name: str) -> str:
    """Resolve a label name or ID to its canonical Gmail label ID."""
    labels = gmail_call(
        lambda: service.users().labels().list(userId="me").execute()
    ).get("labels", [])
    lower = label_name.strip().lower()
    for label in labels:
        if lower in {label.get("name", "").lower(), label.get("id", "").lower()}:
            return label["id"]
    raise ValueError(
        f"Label '{label_name}' not found. "
        f"Available labels: {', '.join(l.get('name', '') for l in labels)}"
    )


def extract_primary_email_address(text: str) -> str:
    """Pull the first email address from a header value like 'Name <addr>'."""
    matches = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text or "")
    return matches[0] if matches else text.strip()


def build_raw_message(
    to: str,
    subject: str,
    body: str,
    cc: str | None = None,
    bcc: str | None = None,
    reply_to_thread_id: str | None = None,
    attachment_path: str | None = None,
) -> str:
    """Build a URL-safe base64-encoded RFC 2822 message ready for the Gmail API."""
    sanitized_body = sanitize_email_content(body)
    sanitized_subject = sanitize_email_content(subject)

    if attachment_path:
        message: MIMEMultipart | MIMEText = MIMEMultipart()
        assert isinstance(message, MIMEMultipart)
        message.attach(MIMEText(sanitized_body, "plain", "utf-8"))
    else:
        message = MIMEText(sanitized_body, "plain", "utf-8")

    message["to"] = to
    message["subject"] = sanitized_subject
    if cc:
        message["cc"] = cc
    if bcc:
        message["bcc"] = bcc

    if attachment_path:
        file_path = Path(attachment_path).expanduser()
        if not file_path.is_absolute():
            file_path = (BASE_DIR / file_path).resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Attachment not found: {file_path}")
        if not file_path.is_file():
            raise ValueError(f"Attachment path is not a file: {file_path}")
        part = MIMEBase("application", "octet-stream")
        part.set_payload(file_path.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{file_path.name}"')
        assert isinstance(message, MIMEMultipart)
        message.attach(part)

    return base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")


# ─── Read tools ───────────────────────────────────────────────────────────────

def get_emails(limit: int = 5) -> list[dict[str, Any]]:
    """Fetch the *limit* most recent emails from the inbox."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, limit=int(limit))
    log_email_action(f"get_emails:{limit}")
    return result


def get_unread_emails() -> list[dict[str, Any]]:
    """Fetch up to 15 unread emails."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, query="is:unread", limit=15)
    log_email_action("get_unread_emails")
    return result


def get_starred_emails() -> list[dict[str, Any]]:
    """Fetch up to 15 starred emails."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, query="is:starred", limit=15)
    log_email_action("get_starred_emails")
    return result


def search_emails(query: str) -> list[dict[str, Any]]:
    """Search Gmail using a Gmail query string and return up to 15 results."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query must be a non-empty string.")
    service = authenticate_gmail()
    result = fetch_message_batch(service, query=query.strip(), limit=15)
    log_email_action(f"search_emails:{query}")
    return result


def get_emails_by_sender(sender: str) -> list[dict[str, Any]]:
    """Fetch emails from a specific sender email or domain."""
    if not isinstance(sender, str) or not sender.strip():
        raise ValueError("Sender must be a non-empty string.")
    return search_emails(f"from:{sender.strip()}")


def get_emails_by_label(label: str) -> list[dict[str, Any]]:
    """Fetch emails that have a specific Gmail label."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = fetch_message_batch(service, label_ids=[label_id], limit=15)
    log_email_action(f"get_emails_by_label:{label}")
    return result


def get_emails_by_date_range(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Fetch emails within a date range (format: YYYY/MM/DD)."""
    return search_emails(f"after:{start_date} before:{end_date}")


def get_email_by_id(message_id: str) -> dict[str, Any]:
    """Fetch a single email by its Gmail message ID."""
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("message_id must be a non-empty string.")
    service = authenticate_gmail()
    result = normalize_email(fetch_message(service, message_id.strip()))
    log_email_action(f"get_email_by_id:{message_id}")
    return result


def get_email_thread(thread_id: str) -> list[dict[str, Any]]:
    """Fetch all messages in a Gmail thread."""
    if not isinstance(thread_id, str) or not thread_id.strip():
        raise ValueError("thread_id must be a non-empty string.")
    service = authenticate_gmail()
    thread = gmail_call(
        lambda: service.users().threads().get(
            userId="me", id=thread_id.strip(), format="full"
        ).execute()
    )
    result = [normalize_email(msg) for msg in thread.get("messages", [])]
    log_email_action(f"get_email_thread:{thread_id}")
    return result


# ─── Send / Compose tools ─────────────────────────────────────────────────────

def send_email(to: str, subject: str, body: str) -> dict[str, str]:
    """Send a plain-text email."""
    if not validate_email_address(to):
        raise ValueError(f"Invalid recipient email address: '{to}'")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users().messages().send(userId="me", body={"raw": raw}).execute()
    )
    log_email_action(f"send_email:{to}:{subject}")
    return {"status": "sent", "id": sent.get("id", ""), "to": to, "subject": subject}


def send_email_with_attachment(to: str, subject: str, body: str, file_path: str) -> dict[str, str]:
    """Send an email with a file attachment."""
    if not validate_email_address(to):
        raise ValueError(f"Invalid recipient email address: '{to}'")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body, attachment_path=file_path)
    sent = gmail_call(
        lambda: service.users().messages().send(userId="me", body={"raw": raw}).execute()
    )
    log_email_action(f"send_email_with_attachment:{to}:{file_path}")
    return {"status": "sent", "id": sent.get("id", ""), "to": to, "subject": subject}


def draft_email(to: str, subject: str, body: str) -> dict[str, str]:
    """Create a Gmail draft."""
    if not validate_email_address(to):
        raise ValueError(f"Invalid recipient email address: '{to}'")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body)
    draft = gmail_call(
        lambda: service.users().drafts().create(
            userId="me", body={"message": {"raw": raw}}
        ).execute()
    )
    draft_id = draft.get("id", "")
    cache = load_json_file(DRAFTS_STORE, {})
    cache[draft_id] = {"to": to, "subject": subject, "body": body, "created_at": now_iso()}
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"draft_email:{to}:{subject}")
    return {"status": "drafted", "draft_id": draft_id, "to": to, "subject": subject}


def update_draft(draft_id: str, body: str) -> dict[str, str]:
    """Update the body of an existing draft (identified by draft_id)."""
    if not isinstance(draft_id, str) or not draft_id.strip():
        raise ValueError("draft_id must be a non-empty string.")
    service = authenticate_gmail()
    existing = gmail_call(
        lambda: service.users().drafts().get(userId="me", id=draft_id.strip()).execute()
    )
    meta = normalize_email(existing.get("message", {}))
    to = meta.get("to", "") or ""
    if to and not validate_email_address(to):
        to = ""  # invalid address — clear so it doesn't cause a send failure
    raw = build_raw_message(
        to=to,
        subject=meta.get("subject", ""),
        body=body,
        cc=meta.get("cc") or None,
        bcc=meta.get("bcc") or None,
    )
    gmail_call(
        lambda: service.users().drafts().update(
            userId="me",
            id=draft_id,
            body={"id": draft_id, "message": {"raw": raw}},
        ).execute()
    )
    cache = load_json_file(DRAFTS_STORE, {})
    cached = cache.get(draft_id, {})
    cached["body"] = body
    cached["updated_at"] = now_iso()
    cache[draft_id] = cached
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"update_draft:{draft_id}")
    return {"status": "updated", "draft_id": draft_id}


def delete_draft(draft_id: str) -> dict[str, str]:
    """Permanently delete a Gmail draft."""
    if not isinstance(draft_id, str) or not draft_id.strip():
        raise ValueError("draft_id must be a non-empty string.")
    service = authenticate_gmail()
    gmail_call(
        lambda: service.users().drafts().delete(userId="me", id=draft_id.strip()).execute()
    )
    cache = load_json_file(DRAFTS_STORE, {})
    cache.pop(draft_id, None)
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"delete_draft:{draft_id}")
    return {"status": "deleted", "draft_id": draft_id}


def reply_email(message_id: str, body: str) -> dict[str, str]:
    """Reply to the sender of an email (stays in same thread)."""
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("message_id must be a non-empty string.")
    service = authenticate_gmail()
    original = get_email_by_id(message_id)
    # Prefer reply-to header, then from
    reply_addr_raw = original.get("reply_to") or original.get("from", "")
    recipient = extract_primary_email_address(reply_addr_raw)
    if not validate_email_address(recipient):
        raise ValueError(f"Cannot extract a valid reply-to address from: '{reply_addr_raw}'")
    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    raw = build_raw_message(to=recipient, subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users().messages().send(
            userId="me",
            body={"raw": raw, "threadId": original.get("thread_id", "")},
        ).execute()
    )
    log_email_action(f"reply_email:{message_id}:{recipient}")
    return {"status": "sent", "id": sent.get("id", ""), "reply_to": recipient, "subject": subject}


def reply_all(message_id: str, body: str) -> dict[str, str]:
    """Reply to all recipients of an email."""
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("message_id must be a non-empty string.")
    service = authenticate_gmail()
    original = get_email_by_id(message_id)

    raw_to = original.get("to", "") or ""
    raw_cc = original.get("cc", "") or ""
    raw_from = original.get("from", "") or ""
    raw_reply_to = original.get("reply_to", "") or ""

    all_raw = f"{raw_from},{raw_reply_to},{raw_to},{raw_cc}"
    recipients = sorted({
        addr.strip()
        for addr in re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", all_raw)
        if validate_email_address(addr.strip())
    })
    if not recipients:
        raise ValueError("No valid recipients found for reply-all.")

    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    raw = build_raw_message(to=", ".join(recipients), subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users().messages().send(
            userId="me",
            body={"raw": raw, "threadId": original.get("thread_id", "")},
        ).execute()
    )
    log_email_action(f"reply_all:{message_id}")
    return {"status": "sent", "id": sent.get("id", ""), "recipients": ", ".join(recipients)}


def forward_email(message_id: str, to: str) -> dict[str, str]:
    """Forward an email to another address."""
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("message_id must be a non-empty string.")
    if not validate_email_address(to):
        raise ValueError(f"Invalid recipient email address: '{to}'")
    original = get_email_by_id(message_id)
    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("fwd:"):
        subject = f"Fwd: {subject}"
    forward_body = (
        "---------- Forwarded message ----------\n"
        f"From: {original.get('from', '')}\n"
        f"Date: {original.get('date', '')}\n"
        f"Subject: {original.get('subject', '')}\n"
        f"To: {original.get('to', '')}\n\n"
        f"{original.get('body') or original.get('snippet', '')}"
    )
    result = send_email(to=to, subject=subject, body=forward_body)
    log_email_action(f"forward_email:{message_id}:{to}")
    return result


# ─── Label tools ──────────────────────────────────────────────────────────────

def list_labels() -> list[dict[str, str]]:
    """List all Gmail labels (system + custom)."""
    service = authenticate_gmail()
    labels = gmail_call(
        lambda: service.users().labels().list(userId="me").execute()
    ).get("labels", [])
    result = [{"id": l.get("id", ""), "name": l.get("name", "")} for l in labels]
    log_email_action("list_labels")
    return result


def add_label(message_id: str, label: str) -> dict[str, Any]:
    """Add a label to an email."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = gmail_call(
        lambda: service.users().messages().modify(
            userId="me", id=message_id, body={"addLabelIds": [label_id]}
        ).execute()
    )
    log_email_action(f"add_label:{message_id}:{label}")
    return {"status": "updated", "message_id": message_id, "label_ids": result.get("labelIds", [])}


def remove_label(message_id: str, label: str) -> dict[str, Any]:
    """Remove a label from an email."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = gmail_call(
        lambda: service.users().messages().modify(
            userId="me", id=message_id, body={"removeLabelIds": [label_id]}
        ).execute()
    )
    log_email_action(f"remove_label:{message_id}:{label}")
    return {"status": "updated", "message_id": message_id, "label_ids": result.get("labelIds", [])}


def create_label(label_name: str) -> dict[str, str]:
    """Create a new custom Gmail label."""
    if not isinstance(label_name, str) or not label_name.strip():
        raise ValueError("label_name must be a non-empty string.")
    service = authenticate_gmail()
    payload = {
        "name": label_name.strip(),
        "labelListVisibility": "labelShow",
        "messageListVisibility": "show",
    }
    label = gmail_call(
        lambda: service.users().labels().create(userId="me", body=payload).execute()
    )
    log_email_action(f"create_label:{label_name}")
    return {"status": "created", "id": label.get("id", ""), "name": label.get("name", label_name)}


# ─── Status / Flag tools ──────────────────────────────────────────────────────

def _modify_labels(message_id: str, add: list[str], remove: list[str]) -> dict[str, Any]:
    service = authenticate_gmail()
    body: dict[str, Any] = {}
    if add:
        body["addLabelIds"] = add
    if remove:
        body["removeLabelIds"] = remove
    result = gmail_call(
        lambda: service.users().messages().modify(userId="me", id=message_id, body=body).execute()
    )
    return result.get("labelIds", [])


def mark_as_read(message_id: str) -> dict[str, Any]:
    """Mark an email as read."""
    labels = _modify_labels(message_id, add=[], remove=["UNREAD"])
    log_email_action(f"mark_as_read:{message_id}")
    return {"status": "marked_read", "message_id": message_id, "label_ids": labels}


def mark_as_unread(message_id: str) -> dict[str, Any]:
    """Mark an email as unread."""
    labels = _modify_labels(message_id, add=["UNREAD"], remove=[])
    log_email_action(f"mark_as_unread:{message_id}")
    return {"status": "marked_unread", "message_id": message_id, "label_ids": labels}


def star_email(message_id: str) -> dict[str, Any]:
    """Star an email."""
    labels = _modify_labels(message_id, add=["STARRED"], remove=[])
    log_email_action(f"star_email:{message_id}")
    return {"status": "starred", "message_id": message_id, "label_ids": labels}


def unstar_email(message_id: str) -> dict[str, Any]:
    """Remove the star from an email."""
    labels = _modify_labels(message_id, add=[], remove=["STARRED"])
    log_email_action(f"unstar_email:{message_id}")
    return {"status": "unstarred", "message_id": message_id, "label_ids": labels}


def archive_email(message_id: str) -> dict[str, Any]:
    """Archive an email (remove from inbox)."""
    labels = _modify_labels(message_id, add=[], remove=["INBOX"])
    log_email_action(f"archive_email:{message_id}")
    return {"status": "archived", "message_id": message_id, "label_ids": labels}


def unarchive_email(message_id: str) -> dict[str, Any]:
    """Move an archived email back to the inbox."""
    labels = _modify_labels(message_id, add=["INBOX"], remove=[])
    log_email_action(f"unarchive_email:{message_id}")
    return {"status": "unarchived", "message_id": message_id, "label_ids": labels}


def move_to_folder(message_id: str, folder: str) -> dict[str, Any]:
    """Move an email to a folder (archives it and adds the target label)."""
    archive_email(message_id)
    result = add_label(message_id, folder)
    log_email_action(f"move_to_folder:{message_id}:{folder}")
    return {"status": "moved", "message_id": message_id, "folder": folder, "label_ids": result.get("label_ids", [])}


def delete_email(message_id: str) -> dict[str, str]:
    """Delete an email by moving it to Trash.

    Permanent deletion requires the https://mail.google.com/ scope which is
    beyond gmail.modify. Trashing is the safe equivalent within the current scope.
    """
    result = trash_email(message_id)
    log_email_action(f"delete_email(trashed):{message_id}")
    return {"status": "deleted", "message_id": message_id, "note": "moved to Trash"}


def trash_email(message_id: str) -> dict[str, Any]:
    """Move an email to the Trash folder."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users().messages().trash(userId="me", id=message_id).execute()
    )
    log_email_action(f"trash_email:{message_id}")
    return {"status": "trashed", "message_id": message_id, "label_ids": result.get("labelIds", [])}


def restore_email(message_id: str) -> dict[str, Any]:
    """Restore an email from the Trash folder."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users().messages().untrash(userId="me", id=message_id).execute()
    )
    log_email_action(f"restore_email:{message_id}")
    return {"status": "restored", "message_id": message_id, "label_ids": result.get("labelIds", [])}


# ─── Attachment tools ─────────────────────────────────────────────────────────

def get_attachments(message_id: str) -> list[dict[str, str]]:
    """List all attachments for a given message."""
    email = get_email_by_id(message_id)
    log_email_action(f"get_attachments:{message_id}")
    attachments = email.get("attachments", [])
    if not attachments:
        return [{"info": "No attachments found for this message."}]
    return attachments


def download_attachment(message_id: str, attachment_id: str, filename: str = "") -> dict[str, str]:
    """Download an attachment into a local cache (use save_attachment_to_disk to persist)."""
    service = authenticate_gmail()
    attachment = gmail_call(
        lambda: service.users().messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id
        ).execute()
    )
    raw_data = attachment.get("data", "")
    if not raw_data:
        raise ValueError("Attachment data is empty.")
    decoded = base64.urlsafe_b64decode(raw_data.encode("utf-8"))
    if not filename:
        email_data = get_email_by_id(message_id)
        filename = next(
            (item["filename"] for item in email_data.get("attachments", []) if item.get("attachment_id") == attachment_id),
            f"attachment_{attachment_id[:8]}.bin",
        )
    save_json_file(ATTACHMENT_CACHE_FILE, {
        "message_id": message_id,
        "attachment_id": attachment_id,
        "filename": filename,
        "content_b64": base64.b64encode(decoded).decode("utf-8"),
        "downloaded_at": now_iso(),
    })
    log_email_action(f"download_attachment:{message_id}:{attachment_id}")
    return {"status": "downloaded_to_cache", "filename": filename, "attachment_id": attachment_id}


def save_attachment_to_disk(path: str) -> dict[str, str]:
    """Save the last downloaded attachment cache to a file on disk."""
    cache = load_json_file(ATTACHMENT_CACHE_FILE, {})
    if not cache or "content_b64" not in cache:
        raise ValueError("No downloaded attachment in cache. Run download_attachment first.")
    target = Path(path).expanduser()
    if not target.is_absolute():
        target = (BASE_DIR / target).resolve()
    if target.exists() and target.is_dir():
        target = target / cache.get("filename", "attachment.bin")
    elif not target.suffix:
        target.mkdir(parents=True, exist_ok=True)
        target = target / cache.get("filename", "attachment.bin")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(base64.b64decode(cache["content_b64"].encode("utf-8")))
    log_email_action(f"save_attachment_to_disk:{target}")
    return {"status": "saved", "path": str(target), "filename": cache.get("filename", "")}


# ─── Scheduling / Reminder tools ─────────────────────────────────────────────

# ── Persistent scheduler ──────────────────────────────────────────────────────
# Gmail API v1 does NOT expose native scheduled sending to the public.
# We implement a persistent scheduler: jobs are saved to SCHEDULE_STORE and a
# background watcher thread fires them at the right time even after restarts.

_SCHEDULER_STARTED = False
_SCHEDULER_LOCK = threading.Lock()


def _parse_schedule_time(time_str: str) -> datetime | None:
    """Try multiple formats and return a datetime or None."""
    # Normalise AM/PM variants: "11:27 am" → "11:27 AM"
    time_str = re.sub(r'\s*(am|pm)\s*$', lambda m: ' ' + m.group(1).upper(), time_str.strip(), flags=re.IGNORECASE)
    formats = [
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %I:%M %p",
        "%Y/%m/%d %I:%M %p",
        "%Y-%m-%d %I:%M%p",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(time_str, fmt)
        except ValueError:
            continue
    return None


def _scheduler_worker() -> None:
    """Background daemon thread: polls SCHEDULE_STORE every 30 s and fires due jobs."""
    while True:
        try:
            store = load_json_file(SCHEDULE_STORE, [])
            changed = False
            for item in store:
                if item.get("status") != "pending":
                    continue
                target_dt = _parse_schedule_time(item.get("scheduled_time", ""))
                if target_dt is None:
                    item["status"] = "error"
                    item["error"] = "unparseable time"
                    changed = True
                    continue
                if datetime.now() >= target_dt:
                    try:
                        send_email(
                            to=item["to"],
                            subject=item["subject"],
                            body=item["body"],
                        )
                        item["status"] = "sent"
                        item["sent_at"] = now_iso()
                        log_email_action(f"schedule_email:sent:{item['to']}:{item['scheduled_time']}")
                    except Exception as exc:
                        item["status"] = "error"
                        item["error"] = str(exc)
                        log_email_action(f"schedule_email:error:{item['to']}:{exc}")
                    changed = True
            if changed:
                save_json_file(SCHEDULE_STORE, store)
        except Exception:
            pass  # never crash the watcher
        time.sleep(30)


def _ensure_scheduler_running() -> None:
    """Start the background watcher thread once per process."""
    global _SCHEDULER_STARTED
    with _SCHEDULER_LOCK:
        if not _SCHEDULER_STARTED:
            t = threading.Thread(target=_scheduler_worker, daemon=True, name="email-scheduler")
            t.start()
            _SCHEDULER_STARTED = True


def schedule_email(to: str, subject: str, body: str, time: str) -> dict[str, str]:
    """Schedule an email to be sent at a specified future time.

    The job is persisted to SCHEDULE_STORE so it survives server restarts.
    A background watcher thread checks every 30 seconds and sends via Gmail API
    when the scheduled time arrives.

    Note: Gmail API v1 does not expose native 'Scheduled' folder scheduling to
    third-party apps — the email will appear in Sent (not Scheduled) once delivered.
    """
    if not validate_email_address(to):
        raise ValueError(f"Invalid recipient email address: '{to}'")
    if not isinstance(time, str) or not time.strip():
        raise ValueError("time must be a non-empty string (e.g. '2026-12-01 09:00').")

    target_dt = _parse_schedule_time(time)
    if target_dt is None:
        raise ValueError(
            f"Could not parse time '{time}'. "
            "Use format: YYYY-MM-DD HH:MM  or  YYYY-MM-DD HH:MM AM/PM"
        )

    now = datetime.now()
    delay_secs = (target_dt - now).total_seconds()

    # If time is already past (or within 60 s) send immediately
    if delay_secs <= 60:
        result = send_email(to=to, subject=subject, body=body)
        log_email_action(f"schedule_email:immediate:{to}")
        return {
            "status": "sent",
            "scheduled_time": time,
            "note": "Scheduled time was in the past or too soon — email sent immediately.",
        }

    # Persist the job
    store = load_json_file(SCHEDULE_STORE, [])
    item_id = f"schedule-{len(store) + 1}"
    store.append({
        "id": item_id,
        "to": to,
        "subject": subject,
        "body": body,
        "scheduled_time": time.strip(),
        "created_at": now_iso(),
        "status": "pending",
    })
    save_json_file(SCHEDULE_STORE, store)
    log_email_action(f"schedule_email:queued:{to}:{time}")

    # Make sure the watcher is running
    _ensure_scheduler_running()

    hrs, mins = divmod(int(delay_secs // 60), 60)
    when_str = f"{hrs}h {mins}m" if hrs else f"{mins}m"

    return {
        "status": "scheduled",
        "schedule_id": item_id,
        "scheduled_time": time,
        "note": (
            f"Email queued — will be sent automatically in {when_str} (at {time}). "
            "It will appear in your Sent folder once delivered."
        ),
    }


def set_email_reminder(message_id: str, time: str) -> dict[str, str]:
    """Store a local reminder for an email.

    Note: This saves the reminder locally only. Integrate with a scheduler to trigger alerts.
    """
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("message_id must be a non-empty string.")
    if not isinstance(time, str) or not time.strip():
        raise ValueError("time must be a non-empty string.")
    reminders = load_json_file(REMINDER_STORE, [])
    item = {
        "id": f"reminder-{len(reminders) + 1}",
        "message_id": message_id.strip(),
        "reminder_time": time.strip(),
        "created_at": now_iso(),
    }
    reminders.append(item)
    save_json_file(REMINDER_STORE, reminders)
    log_email_action(f"set_email_reminder:{message_id}:{time}")
    return {
        "status": "reminder_set",
        "reminder_id": item["id"],
        "reminder_time": time,
        "note": "Stored locally. Integrate a scheduler to trigger the reminder.",
    }
