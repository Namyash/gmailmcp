"""Core Gmail API helpers and operational tools."""

from __future__ import annotations

import base64
import html
import json
import re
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


SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"
DATA_DIR = BASE_DIR / "data"
DOWNLOADS_DIR = BASE_DIR / "downloads"
DRAFTS_STORE = DATA_DIR / "draft_cache.json"
SCHEDULE_STORE = DATA_DIR / "scheduled_emails.json"
REMINDER_STORE = DATA_DIR / "email_reminders.json"
AUDIT_LOG_FILE = DATA_DIR / "email_audit_log.jsonl"
ATTACHMENT_CACHE_FILE = DATA_DIR / "attachment_cache.json"


def ensure_runtime_dirs() -> None:
    """Create local directories used by the Gmail tools."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    """Return the current local timestamp."""
    return datetime.now().isoformat(timespec="seconds")


def load_json_file(path: Path, default: Any) -> Any:
    """Read JSON from disk or return a default value."""
    ensure_runtime_dirs()
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def save_json_file(path: Path, payload: Any) -> None:
    """Write JSON to disk."""
    ensure_runtime_dirs()
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def append_audit_log(entry: dict[str, Any]) -> None:
    """Append an audit record."""
    ensure_runtime_dirs()
    with AUDIT_LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=True) + "\n")


def log_email_action(action: str) -> dict[str, str]:
    """Log a user-facing email action locally."""
    if not action or not action.strip():
        raise ValueError("Action must be a non-empty string.")
    entry = {"timestamp": now_iso(), "action": action.strip()}
    append_audit_log(entry)
    return {"status": "logged", "action": entry["action"], "timestamp": entry["timestamp"]}


def audit_email_history() -> list[dict[str, Any]]:
    """Return the local audit trail."""
    ensure_runtime_dirs()
    if not AUDIT_LOG_FILE.exists():
        return []

    records = []
    for line in AUDIT_LOG_FILE.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def sanitize_email_content(content: str) -> str:
    """Remove risky control characters and trim whitespace."""
    if not isinstance(content, str):
        raise ValueError("Content must be a string.")
    return content.replace("\r", "").replace("\x00", "").strip()


def validate_email_address(email: str) -> bool:
    """Validate a basic email address."""
    if not isinstance(email, str):
        return False
    pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
    return re.match(pattern, email.strip()) is not None


def confirm_action(action: str) -> dict[str, Any]:
    """Flag destructive or sensitive actions for confirmation."""
    sensitive_terms = {"delete", "trash", "archive", "send", "restore", "remove"}
    lowered = action.lower() if isinstance(action, str) else ""
    requires_confirmation = any(term in lowered for term in sensitive_terms)
    result = {
        "action": action,
        "requires_confirmation": requires_confirmation,
        "confirmed": not requires_confirmation,
    }
    log_email_action(f"confirm_action:{json.dumps(result, ensure_ascii=True)}")
    return result


def authenticate_gmail():
    """Authenticate with Gmail and return a service object."""
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif not creds or not creds.valid:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError(
                f"Missing Gmail OAuth credentials file: {CREDENTIALS_FILE}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds)


def gmail_call(api_callable):
    """Run a Gmail API callable with consistent error handling."""
    last_error = None
    for attempt in range(3):
        try:
            return api_callable()
        except HttpError as exc:
            raise RuntimeError(f"Gmail API error: {exc}") from exc
        except OSError as exc:
            last_error = exc
            if attempt == 2:
                break
            time.sleep(1.5 * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt == 2:
                break
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Gmail connection error: {last_error}") from last_error


def safe_b64decode(data: str) -> str:
    """Decode URL-safe base64 strings from Gmail."""
    padding = "=" * (-len(data) % 4)
    decoded = base64.urlsafe_b64decode((data + padding).encode("utf-8"))
    return decoded.decode("utf-8", errors="replace")


def clean_html_content(content: str) -> str:
    """Convert HTML email content into readable plain text."""
    text = html.unescape(content or "")
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<!DOCTYPE.*?>", " ", text)
    text = re.sub(r"(?is)<!--.*?-->", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|table|li|h1|h2|h3|h4|h5|h6)>", "\n", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def message_headers(payload: dict[str, Any]) -> dict[str, str]:
    """Return lower-case message headers."""
    headers = payload.get("headers", [])
    return {
        header.get("name", "").lower(): header.get("value", "")
        for header in headers
        if header.get("name")
    }


def extract_body_from_payload(payload: dict[str, Any]) -> str:
    """Extract the most useful message body."""
    mime_type = payload.get("mimeType", "")
    data = payload.get("body", {}).get("data")
    if mime_type == "text/plain" and data:
        return safe_b64decode(data)
    if mime_type == "text/html" and data:
        return clean_html_content(safe_b64decode(data))

    parts = payload.get("parts", []) or []
    plain_candidates = []
    html_candidates = []

    for part in parts:
        part_mime_type = part.get("mimeType", "")
        if part_mime_type == "text/plain":
            text = extract_body_from_payload(part)
            if text.strip():
                plain_candidates.append(text)
        elif part_mime_type == "text/html":
            text = extract_body_from_payload(part)
            if text.strip():
                html_candidates.append(text)

    if plain_candidates:
        return plain_candidates[0]
    if html_candidates:
        return html_candidates[0]

    for part in parts:
        text = extract_body_from_payload(part)
        if text.strip():
            return text

    return clean_html_content(safe_b64decode(data)) if data else ""


def collect_attachments(parts: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Collect attachment metadata recursively."""
    attachments: list[dict[str, str]] = []
    for part in parts or []:
        filename = part.get("filename", "")
        attachment_id = part.get("body", {}).get("attachmentId")
        if filename and attachment_id:
            attachments.append(
                {
                    "filename": filename,
                    "mimeType": part.get("mimeType", "application/octet-stream"),
                    "attachment_id": attachment_id,
                    "size": str(part.get("body", {}).get("size", 0)),
                }
            )
        attachments.extend(collect_attachments(part.get("parts")))
    return attachments


def normalize_email(message: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Gmail message into a readable dict."""
    payload = message.get("payload", {})
    headers = message_headers(payload)
    return {
        "id": message.get("id", ""),
        "thread_id": message.get("threadId", ""),
        "label_ids": message.get("labelIds", []),
        "from": headers.get("from", "(Unknown Sender)"),
        "to": headers.get("to", ""),
        "cc": headers.get("cc", ""),
        "bcc": headers.get("bcc", ""),
        "subject": headers.get("subject", "(No Subject)"),
        "date": headers.get("date", ""),
        "snippet": message.get("snippet", "").strip(),
        "body": extract_body_from_payload(payload).strip()[:5000],
        "attachments": collect_attachments(payload.get("parts")),
    }


def fetch_message(service, message_id: str, fmt: str = "full") -> dict[str, Any]:
    """Fetch a single Gmail message."""
    return gmail_call(
        lambda: service.users().messages().get(userId="me", id=message_id, format=fmt).execute()
    )


def fetch_message_batch(
    service, query: str | None = None, label_ids: list[str] | None = None, limit: int = 5
) -> list[dict[str, Any]]:
    """Fetch and normalize a message list."""
    response = gmail_call(
        lambda: service.users()
        .messages()
        .list(
            userId="me",
            q=query,
            labelIds=label_ids or None,
            maxResults=max(1, min(limit, 50)),
        )
        .execute()
    )
    return [normalize_email(fetch_message(service, ref["id"])) for ref in response.get("messages", [])]


def find_label_id(service, label_name: str) -> str:
    """Resolve a label name to its Gmail ID."""
    labels = gmail_call(lambda: service.users().labels().list(userId="me").execute()).get(
        "labels", []
    )
    for label in labels:
        if label_name.lower() in {
            label.get("name", "").lower(),
            label.get("id", "").lower(),
        }:
            return label["id"]
    raise ValueError(f"Label not found: {label_name}")


def extract_primary_email_address(text: str) -> str:
    """Extract the first email address from a header value."""
    matches = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text or "")
    return matches[0] if matches else text.strip()


def build_raw_message(
    to: str,
    subject: str,
    body: str,
    cc: str | None = None,
    bcc: str | None = None,
    attachment_path: str | None = None,
) -> str:
    """Create a raw RFC822 message."""
    sanitized_body = sanitize_email_content(body)
    if attachment_path:
        message = MIMEMultipart()
        message.attach(MIMEText(sanitized_body, "plain", "utf-8"))
    else:
        message = MIMEText(sanitized_body, "plain", "utf-8")

    message["to"] = to
    message["subject"] = sanitize_email_content(subject)
    if cc:
        message["cc"] = cc
    if bcc:
        message["bcc"] = bcc

    if attachment_path:
        file_path = Path(attachment_path).expanduser()
        if not file_path.is_absolute():
            file_path = (BASE_DIR / file_path).resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Attachment file not found: {file_path}")
        if not file_path.is_file():
            raise ValueError(f"Attachment path is not a file: {file_path}")

        part = MIMEBase("application", "octet-stream")
        part.set_payload(file_path.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{file_path.name}"')
        message.attach(part)

    return base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")


def get_emails(limit: int = 5) -> list[dict[str, Any]]:
    """Fetch latest emails."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, limit=limit)
    log_email_action(f"get_emails:{limit}")
    return result


def get_unread_emails() -> list[dict[str, Any]]:
    """Fetch unread emails."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, query="is:unread", limit=10)
    log_email_action("get_unread_emails")
    return result


def get_starred_emails() -> list[dict[str, Any]]:
    """Fetch starred emails."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, query="is:starred", limit=10)
    log_email_action("get_starred_emails")
    return result


def search_emails(query: str) -> list[dict[str, Any]]:
    """Search Gmail by query."""
    service = authenticate_gmail()
    result = fetch_message_batch(service, query=query, limit=10)
    log_email_action(f"search_emails:{query}")
    return result


def get_emails_by_sender(sender: str) -> list[dict[str, Any]]:
    """Fetch emails from a sender."""
    return search_emails(f"from:{sender}")


def get_emails_by_label(label: str) -> list[dict[str, Any]]:
    """Fetch emails with a Gmail label."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = fetch_message_batch(service, label_ids=[label_id], limit=10)
    log_email_action(f"get_emails_by_label:{label}")
    return result


def get_emails_by_date_range(start_date: str, end_date: str) -> list[dict[str, Any]]:
    """Fetch emails in a date range using Gmail search syntax."""
    return search_emails(f"after:{start_date} before:{end_date}")


def get_email_by_id(message_id: str) -> dict[str, Any]:
    """Fetch a single email by ID."""
    service = authenticate_gmail()
    result = normalize_email(fetch_message(service, message_id))
    log_email_action(f"get_email_by_id:{message_id}")
    return result


def get_email_thread(thread_id: str) -> list[dict[str, Any]]:
    """Fetch an entire thread."""
    service = authenticate_gmail()
    thread = gmail_call(
        lambda: service.users().threads().get(userId="me", id=thread_id, format="full").execute()
    )
    result = [normalize_email(message) for message in thread.get("messages", [])]
    log_email_action(f"get_email_thread:{thread_id}")
    return result


def send_email(to: str, subject: str, body: str) -> dict[str, str]:
    """Send a plain text email."""
    if not validate_email_address(to):
        raise ValueError("Invalid recipient email address.")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users().messages().send(userId="me", body={"raw": raw}).execute()
    )
    log_email_action(f"send_email:{to}:{subject}")
    return {"status": "sent", "id": sent.get("id", ""), "to": to, "subject": subject}


def send_email_with_attachment(
    to: str, subject: str, body: str, file_path: str
) -> dict[str, str]:
    """Send an email with an attachment."""
    if not validate_email_address(to):
        raise ValueError("Invalid recipient email address.")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body, attachment_path=file_path)
    sent = gmail_call(
        lambda: service.users().messages().send(userId="me", body={"raw": raw}).execute()
    )
    log_email_action(f"send_email_with_attachment:{to}:{file_path}")
    return {"status": "sent", "id": sent.get("id", ""), "to": to, "subject": subject}


def draft_email(to: str, subject: str, body: str) -> dict[str, str]:
    """Create a draft email."""
    if not validate_email_address(to):
        raise ValueError("Invalid recipient email address.")
    service = authenticate_gmail()
    raw = build_raw_message(to=to, subject=subject, body=body)
    draft = gmail_call(
        lambda: service.users().drafts().create(
            userId="me", body={"message": {"raw": raw}}
        ).execute()
    )
    cache = load_json_file(DRAFTS_STORE, {})
    cache[draft["id"]] = {"to": to, "subject": subject, "body": body}
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"draft_email:{to}:{subject}")
    return {"status": "drafted", "draft_id": draft.get("id", "")}


def update_draft(draft_id: str, content: str) -> dict[str, str]:
    """Update an existing draft."""
    service = authenticate_gmail()
    existing = gmail_call(lambda: service.users().drafts().get(userId="me", id=draft_id).execute())
    message_meta = normalize_email(existing.get("message", {}))
    raw = build_raw_message(
        to=message_meta.get("to", ""),
        subject=message_meta.get("subject", ""),
        body=content,
        cc=message_meta.get("cc", ""),
        bcc=message_meta.get("bcc", ""),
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
    cached["body"] = content
    cache[draft_id] = cached
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"update_draft:{draft_id}")
    return {"status": "updated", "draft_id": draft_id}


def delete_draft(draft_id: str) -> dict[str, str]:
    """Delete a draft."""
    service = authenticate_gmail()
    gmail_call(lambda: service.users().drafts().delete(userId="me", id=draft_id).execute())
    cache = load_json_file(DRAFTS_STORE, {})
    cache.pop(draft_id, None)
    save_json_file(DRAFTS_STORE, cache)
    log_email_action(f"delete_draft:{draft_id}")
    return {"status": "deleted", "draft_id": draft_id}


def reply_email(message_id: str, body: str) -> dict[str, str]:
    """Reply to the sender of an email."""
    service = authenticate_gmail()
    original = get_email_by_id(message_id)
    recipient = extract_primary_email_address(original.get("from", ""))
    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    raw = build_raw_message(to=recipient, subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users()
        .messages()
        .send(
            userId="me",
            body={"raw": raw, "threadId": original.get("thread_id", "")},
        )
        .execute()
    )
    log_email_action(f"reply_email:{message_id}")
    return {"status": "sent", "id": sent.get("id", ""), "reply_to": recipient}


def reply_all(message_id: str, body: str) -> dict[str, str]:
    """Reply to all visible recipients."""
    service = authenticate_gmail()
    original = get_email_by_id(message_id)
    recipients = [
        extract_primary_email_address(original.get("from", "")),
        *[
            item.strip()
            for item in (original.get("to", "") + "," + original.get("cc", "")).split(",")
            if item.strip()
        ],
    ]
    recipients = sorted({item for item in recipients if validate_email_address(item)})
    if not recipients:
        raise ValueError("No valid recipients found for reply all.")

    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    raw = build_raw_message(to=", ".join(recipients), subject=subject, body=body)
    sent = gmail_call(
        lambda: service.users()
        .messages()
        .send(
            userId="me",
            body={"raw": raw, "threadId": original.get("thread_id", "")},
        )
        .execute()
    )
    log_email_action(f"reply_all:{message_id}")
    return {"status": "sent", "id": sent.get("id", ""), "recipients": ", ".join(recipients)}


def forward_email(message_id: str, to: str) -> dict[str, str]:
    """Forward an email to another recipient."""
    if not validate_email_address(to):
        raise ValueError("Invalid recipient email address.")
    original = get_email_by_id(message_id)
    subject = original.get("subject", "(No Subject)")
    if not subject.lower().startswith("fwd:"):
        subject = f"Fwd: {subject}"
    forward_body = (
        "Forwarded message\n\n"
        f"From: {original.get('from', '')}\n"
        f"Subject: {original.get('subject', '')}\n"
        f"Date: {original.get('date', '')}\n\n"
        f"{original.get('body', original.get('snippet', ''))}"
    )
    result = send_email(to=to, subject=subject, body=forward_body)
    log_email_action(f"forward_email:{message_id}:{to}")
    return result


def list_labels() -> list[dict[str, str]]:
    """List all Gmail labels."""
    service = authenticate_gmail()
    labels = gmail_call(lambda: service.users().labels().list(userId="me").execute()).get(
        "labels", []
    )
    result = [{"id": label.get("id", ""), "name": label.get("name", "")} for label in labels]
    log_email_action("list_labels")
    return result


def add_label(message_id: str, label: str) -> dict[str, Any]:
    """Add a label to an email."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"addLabelIds": [label_id]})
        .execute()
    )
    log_email_action(f"add_label:{message_id}:{label}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def remove_label(message_id: str, label: str) -> dict[str, Any]:
    """Remove a label from an email."""
    service = authenticate_gmail()
    label_id = find_label_id(service, label)
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"removeLabelIds": [label_id]})
        .execute()
    )
    log_email_action(f"remove_label:{message_id}:{label}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def create_label(label_name: str) -> dict[str, str]:
    """Create a custom Gmail label."""
    service = authenticate_gmail()
    payload = {
        "name": label_name,
        "labelListVisibility": "labelShow",
        "messageListVisibility": "show",
    }
    label = gmail_call(lambda: service.users().labels().create(userId="me", body=payload).execute())
    log_email_action(f"create_label:{label_name}")
    return {"status": "created", "id": label.get("id", ""), "name": label.get("name", label_name)}


def mark_as_read(message_id: str) -> dict[str, Any]:
    """Mark an email as read."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]})
        .execute()
    )
    log_email_action(f"mark_as_read:{message_id}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def mark_as_unread(message_id: str) -> dict[str, Any]:
    """Mark an email as unread."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"addLabelIds": ["UNREAD"]})
        .execute()
    )
    log_email_action(f"mark_as_unread:{message_id}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def star_email(message_id: str) -> dict[str, Any]:
    """Star an email."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"addLabelIds": ["STARRED"]})
        .execute()
    )
    log_email_action(f"star_email:{message_id}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def unstar_email(message_id: str) -> dict[str, Any]:
    """Remove star from an email."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"removeLabelIds": ["STARRED"]})
        .execute()
    )
    log_email_action(f"unstar_email:{message_id}")
    return {"status": "updated", "label_ids": result.get("labelIds", [])}


def archive_email(message_id: str) -> dict[str, Any]:
    """Archive an email."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"removeLabelIds": ["INBOX"]})
        .execute()
    )
    log_email_action(f"archive_email:{message_id}")
    return {"status": "archived", "label_ids": result.get("labelIds", [])}


def unarchive_email(message_id: str) -> dict[str, Any]:
    """Return an email to inbox."""
    service = authenticate_gmail()
    result = gmail_call(
        lambda: service.users()
        .messages()
        .modify(userId="me", id=message_id, body={"addLabelIds": ["INBOX"]})
        .execute()
    )
    log_email_action(f"unarchive_email:{message_id}")
    return {"status": "unarchived", "label_ids": result.get("labelIds", [])}


def move_to_folder(message_id: str, folder: str) -> dict[str, Any]:
    """Move an email to a folder-like label."""
    archive_email(message_id)
    result = add_label(message_id, folder)
    log_email_action(f"move_to_folder:{message_id}:{folder}")
    return {"status": "moved", "label_ids": result.get("label_ids", [])}


def delete_email(message_id: str) -> dict[str, str]:
    """Permanently delete an email."""
    service = authenticate_gmail()
    gmail_call(lambda: service.users().messages().delete(userId="me", id=message_id).execute())
    log_email_action(f"delete_email:{message_id}")
    return {"status": "deleted", "message_id": message_id}


def trash_email(message_id: str) -> dict[str, Any]:
    """Move an email to trash."""
    service = authenticate_gmail()
    result = gmail_call(lambda: service.users().messages().trash(userId="me", id=message_id).execute())
    log_email_action(f"trash_email:{message_id}")
    return {"status": "trashed", "label_ids": result.get("labelIds", [])}


def restore_email(message_id: str) -> dict[str, Any]:
    """Restore an email from trash."""
    service = authenticate_gmail()
    result = gmail_call(lambda: service.users().messages().untrash(userId="me", id=message_id).execute())
    log_email_action(f"restore_email:{message_id}")
    return {"status": "restored", "label_ids": result.get("labelIds", [])}


def get_attachments(message_id: str) -> list[dict[str, str]]:
    """List attachments for a message."""
    email = get_email_by_id(message_id)
    log_email_action(f"get_attachments:{message_id}")
    return email.get("attachments", [])


def download_attachment(message_id: str, attachment_id: str) -> dict[str, str]:
    """Download an attachment into a local cache."""
    service = authenticate_gmail()
    attachment = gmail_call(
        lambda: service.users()
        .messages()
        .attachments()
        .get(userId="me", messageId=message_id, id=attachment_id)
        .execute()
    )
    decoded = base64.urlsafe_b64decode(attachment.get("data", "").encode("utf-8"))
    email = get_email_by_id(message_id)
    filename = next(
        (
            item["filename"]
            for item in email.get("attachments", [])
            if item.get("attachment_id") == attachment_id
        ),
        f"{attachment_id}.bin",
    )
    save_json_file(
        ATTACHMENT_CACHE_FILE,
        {
            "message_id": message_id,
            "attachment_id": attachment_id,
            "filename": filename,
            "content_b64": base64.b64encode(decoded).decode("utf-8"),
            "downloaded_at": now_iso(),
        },
    )
    log_email_action(f"download_attachment:{message_id}:{attachment_id}")
    return {"status": "downloaded_to_cache", "filename": filename, "attachment_id": attachment_id}


def save_attachment_to_disk(path: str) -> dict[str, str]:
    """Persist the last cached attachment to disk."""
    cache = load_json_file(ATTACHMENT_CACHE_FILE, {})
    if not cache:
        raise ValueError("No downloaded attachment found in cache. Run download_attachment first.")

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
    return {"status": "saved", "path": str(target)}


def schedule_email(to: str, subject: str, body: str, time: str) -> dict[str, str]:
    """Store a scheduled email locally."""
    if not validate_email_address(to):
        raise ValueError("Invalid recipient email address.")
    scheduled = load_json_file(SCHEDULE_STORE, [])
    item = {
        "id": f"schedule-{len(scheduled) + 1}",
        "to": to,
        "subject": subject,
        "body": body,
        "time": time,
        "created_at": now_iso(),
        "status": "scheduled",
    }
    scheduled.append(item)
    save_json_file(SCHEDULE_STORE, scheduled)
    log_email_action(f"schedule_email:{to}:{time}")
    return {"status": "scheduled", "schedule_id": item["id"], "time": time}


def set_email_reminder(message_id: str, time: str) -> dict[str, str]:
    """Store a reminder for an email locally."""
    reminders = load_json_file(REMINDER_STORE, [])
    item = {
        "id": f"reminder-{len(reminders) + 1}",
        "message_id": message_id,
        "time": time,
        "created_at": now_iso(),
    }
    reminders.append(item)
    save_json_file(REMINDER_STORE, reminders)
    log_email_action(f"set_email_reminder:{message_id}:{time}")
    return {"status": "reminder_set", "reminder_id": item["id"], "time": time}
