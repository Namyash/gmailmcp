"""AI, extraction, automation, and analytics tools for Gmail."""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.llm_client import call_model
from app.integrations.gmail.core import (
    archive_email,
    get_emails,
    get_starred_emails,
    get_unread_emails,
    log_email_action,
    search_emails,
)


# ─── LLM helper ───────────────────────────────────────────────────────────────

def llm_completion(prompt: str) -> str:
    """Call the local model for email-specific AI tasks.

    Returns a plain-text response, or an error message string on failure
    (never raises — callers should surface the error string to the user).
    """
    try:
        response = call_model([
            {
                "role": "system",
                "content": (
                    "You are a concise email analysis assistant. "
                    "Return plain text only — no markdown, no code fences."
                ),
            },
            {"role": "user", "content": prompt},
        ])
    except Exception as exc:  # noqa: BLE001
        return f"[Model error: {exc}]"

    choices = response.get("choices", [])
    if not choices:
        return "[No model response available.]"
    content = choices[0].get("message", {}).get("content", "")
    return str(content).strip() if content else "[Empty model response.]"


def email_to_text(email: Any) -> str:
    """Convert an email payload (dict, list, or string) to a readable text prompt."""
    if isinstance(email, str):
        return email
    if isinstance(email, dict):
        # Build a compact readable representation rather than raw JSON
        lines = []
        for key in ("from", "to", "subject", "date", "snippet", "body"):
            val = email.get(key, "")
            if val:
                lines.append(f"{key.capitalize()}: {val}")
        return "\n".join(lines) if lines else json.dumps(email, indent=2)
    if isinstance(email, list):
        return json.dumps(email, indent=2)
    return str(email)


# ─── Summarisation ────────────────────────────────────────────────────────────

def summarize_email(email: Any) -> str:
    """Summarise a single email in 3 concise bullet points."""
    return llm_completion(
        "Summarize this email in exactly 3 concise bullet points. "
        "Cover: sender's intent, any important dates or deadlines, and the action required (if any).\n\n"
        + email_to_text(email)
    )


def summarize_emails(emails: list[dict[str, Any]]) -> str:
    """Summarise a list of emails, grouped by topic with urgency flags."""
    if not emails:
        return "No emails to summarize."
    return llm_completion(
        "Summarize the following emails. Group related emails by topic. "
        "For each group, note any urgent items or required actions.\n\n"
        + json.dumps(emails, indent=2)
    )


# ─── Classification ───────────────────────────────────────────────────────────

def classify_email(email: Any) -> str:
    """Classify an email into one category: work, personal, finance, promotion,
    support, meeting, newsletter, spam, or other."""
    return llm_completion(
        "Classify this email into exactly ONE category from: "
        "work, personal, finance, promotion, support, meeting, newsletter, spam, other.\n"
        "Return only the category word.\n\n"
        + email_to_text(email)
    )


def detect_urgency(email: Any) -> str:
    """Detect the urgency of an email: low, medium, high, or critical."""
    return llm_completion(
        "Rate the urgency of this email as one of: low, medium, high, critical.\n"
        "Return the urgency level on the first line, then one sentence explaining why.\n\n"
        + email_to_text(email)
    )


def detect_action_required(email: Any) -> str:
    """Determine whether this email requires action from the recipient."""
    return llm_completion(
        "Does this email require action from the recipient?\n"
        "Reply 'yes' or 'no' on the first line.\n"
        "Then give a brief reason and the specific action needed (if yes).\n\n"
        + email_to_text(email)
    )


def sentiment_analysis(email: Any) -> str:
    """Analyse the sentiment of an email: positive, neutral, negative, or mixed."""
    return llm_completion(
        "Analyse the sentiment of this email.\n"
        "Return one of: positive, neutral, negative, mixed — on the first line.\n"
        "Follow with one short sentence explaining the tone.\n\n"
        + email_to_text(email)
    )


# ─── Extraction ───────────────────────────────────────────────────────────────

def extract_tasks(email: Any) -> str:
    """Extract all explicit and implied tasks / to-dos from an email."""
    return llm_completion(
        "Extract every explicit and implied task or to-do from this email.\n"
        "Return a numbered checklist. If there are none, say 'No tasks found.'\n\n"
        + email_to_text(email)
    )


def extract_dates(email: Any) -> str:
    """Extract all dates, times, and deadlines mentioned in an email."""
    return llm_completion(
        "Extract every date, time, and deadline mentioned in this email.\n"
        "List each on its own line with context (e.g. 'Meeting: June 5 at 3 PM').\n"
        "If none found, say 'No dates found.'\n\n"
        + email_to_text(email)
    )


def extract_contacts(email: Any) -> str:
    """Extract contact names, email addresses, phone numbers, and organisations."""
    return llm_completion(
        "Extract all contact information from this email: names, email addresses, "
        "phone numbers, company/organisation names.\n"
        "Return a structured list. If none found, say 'No contacts found.'\n\n"
        + email_to_text(email)
    )


def extract_links(email: Any) -> list[str]:
    """Extract all URLs from the email body."""
    text = email_to_text(email)
    links = re.findall(r"https?://[^\s)>\"'\]]+", text)
    return sorted(set(links)) if links else []


# ─── Drafting ─────────────────────────────────────────────────────────────────

def draft_reply(email: Any) -> str:
    """Generate a professional reply draft for an email."""
    return llm_completion(
        "Write a professional, concise reply to this email.\n"
        "Use a friendly but professional tone. Do not include a subject line.\n\n"
        + email_to_text(email)
    )


def generate_followup(email: Any) -> str:
    """Generate a polite follow-up email for a conversation."""
    return llm_completion(
        "Write a short, polite follow-up email for this conversation.\n"
        "Keep it under 5 sentences. Be proactive but not pushy.\n\n"
        + email_to_text(email)
    )


def auto_reply(email: Any) -> str:
    """Generate a short auto-acknowledgement reply for an email."""
    return llm_completion(
        "Write a brief, polite auto-reply acknowledging this email.\n"
        "Keep it to 2–3 sentences. Sound natural, not robotic.\n\n"
        + email_to_text(email)
    )


def rewrite_email(email: Any, tone: str = "professional") -> str:
    """Rewrite an email with a specified tone (e.g. formal, casual, friendly, assertive)."""
    if not isinstance(tone, str) or not tone.strip():
        tone = "professional"
    return llm_completion(
        f"Rewrite this email in a {tone.strip()} tone.\n"
        "Preserve the meaning and all key information. Improve clarity and flow.\n\n"
        + email_to_text(email)
    )


def translate_email(email: Any, language: str) -> str:
    """Translate an email into the specified language."""
    if not isinstance(language, str) or not language.strip():
        raise ValueError("language must be a non-empty string (e.g. 'Spanish', 'French').")
    return llm_completion(
        f"Translate this email into {language.strip()}.\n"
        "Preserve names, dates, and email addresses exactly as they appear.\n\n"
        + email_to_text(email)
    )


# ─── Automation ───────────────────────────────────────────────────────────────

def auto_label_emails() -> list[dict[str, str]]:
    """Classify each unread email and return suggested labels for all of them."""
    unread = get_unread_emails()
    if not unread:
        return [{"info": "No unread emails to label."}]
    suggestions = []
    for email in unread:
        category = classify_email(email).strip().splitlines()[0].lower()
        suggestions.append({
            "message_id": email.get("id", ""),
            "subject": email.get("subject", "(No Subject)"),
            "from": email.get("from", ""),
            "suggested_label": category,
        })
    log_email_action("auto_label_emails")
    return suggestions


def auto_archive_promotions() -> list[dict[str, str]]:
    """Find promotional emails in inbox and archive them automatically."""
    promotions = search_emails("category:promotions in:inbox")
    if not promotions:
        return [{"info": "No promotional emails found in inbox."}]
    archived = []
    for email in promotions:
        try:
            archive_email(email["id"])
            archived.append({
                "message_id": email["id"],
                "subject": email.get("subject", "(No Subject)"),
                "from": email.get("from", ""),
                "status": "archived",
            })
        except Exception as exc:  # noqa: BLE001
            archived.append({
                "message_id": email.get("id", ""),
                "subject": email.get("subject", ""),
                "status": f"failed: {exc}",
            })
    log_email_action(f"auto_archive_promotions:count={len(archived)}")
    return archived


def auto_reply_rules() -> list[dict[str, str]]:
    """Generate suggested auto-replies for unread emails that require action."""
    unread = get_unread_emails()
    if not unread:
        return [{"info": "No unread emails found."}]
    suggestions = []
    for email in unread:
        decision = detect_action_required(email).lower()
        if decision.startswith("yes"):
            suggestions.append({
                "message_id": email.get("id", ""),
                "subject": email.get("subject", "(No Subject)"),
                "from": email.get("from", ""),
                "suggested_reply": auto_reply(email),
            })
    log_email_action(f"auto_reply_rules:count={len(suggestions)}")
    if not suggestions:
        return [{"info": "No unread emails currently require action."}]
    return suggestions


# ─── Analytics ────────────────────────────────────────────────────────────────

def count_emails_by_sender() -> dict[str, int]:
    """Count the last 25 emails by sender address."""
    counts: dict[str, int] = {}
    for email in get_emails(limit=25):
        sender = email.get("from", "(Unknown Sender)")
        counts[sender] = counts.get(sender, 0) + 1
    log_email_action("count_emails_by_sender")
    return counts


def email_activity_summary() -> dict[str, Any]:
    """Return a quick summary: recent count, unread count, starred count, top senders."""
    recent = get_emails(limit=20)
    unread = get_unread_emails()
    starred = get_starred_emails()
    top_senders = count_emails_by_sender()
    summary: dict[str, Any] = {
        "recent_count": len(recent),
        "unread_count": len(unread),
        "starred_count": len(starred),
        "top_senders": top_senders,
    }
    log_email_action("email_activity_summary")
    return summary


def most_frequent_contacts() -> list[dict[str, Any]]:
    """Return the top 10 most frequent senders from recent emails."""
    ranked = sorted(count_emails_by_sender().items(), key=lambda x: x[1], reverse=True)
    result = [{"contact": contact, "count": count} for contact, count in ranked[:10]]
    log_email_action("most_frequent_contacts")
    if not result:
        return [{"info": "No contact data available from recent emails."}]
    return result
