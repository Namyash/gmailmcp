"""AI, extraction, automation, and analytics tools for Gmail."""

from __future__ import annotations

import json
import re
from typing import Any

from model import call_model
from tools.gmail_core import (
    get_emails,
    get_starred_emails,
    get_unread_emails,
    log_email_action,
    search_emails,
    archive_email,
)


def llm_completion(prompt: str) -> str:
    """Call the local model for email-specific AI tasks."""
    response = call_model(
        [
            {
                "role": "system",
                "content": (
                    "You are an email analysis assistant. Be concise, accurate, and return plain text."
                ),
            },
            {"role": "user", "content": prompt},
        ]
    )
    choices = response.get("choices", [])
    if not choices:
        return "No model response available."
    content = choices[0].get("message", {}).get("content", "")
    return str(content).strip()


def email_to_text(email: Any) -> str:
    """Convert an email payload into text for prompting."""
    if isinstance(email, str):
        return email
    if isinstance(email, dict):
        return json.dumps(email, indent=2)
    return str(email)


def summarize_email(email: Any) -> str:
    """Summarize a single email."""
    return llm_completion(
        "Summarize this email in 3 concise bullet-like sentences. Include sender intent, "
        "important dates, and any requested action.\n\n"
        f"{email_to_text(email)}"
    )


def summarize_emails(emails: list[dict[str, Any]]) -> str:
    """Summarize a list of emails."""
    if not emails:
        return "No emails available to summarize."
    return llm_completion(
        "Summarize these emails. Group by topic and highlight urgency or action items.\n\n"
        f"{json.dumps(emails, indent=2)}"
    )


def classify_email(email: Any) -> str:
    """Classify an email into a single category."""
    return llm_completion(
        "Classify this email into one category only from: work, personal, finance, promotion, "
        "support, meeting, newsletter, spam, other. Return only the category.\n\n"
        f"{email_to_text(email)}"
    )


def detect_urgency(email: Any) -> str:
    """Detect email urgency."""
    return llm_completion(
        "Determine urgency for this email. Return one of: low, medium, high, critical. "
        "Then give a one-line reason.\n\n"
        f"{email_to_text(email)}"
    )


def detect_action_required(email: Any) -> str:
    """Determine whether the email needs action."""
    return llm_completion(
        "Does this email require action from the recipient? Return 'yes' or 'no', then a short "
        "reason and the action if present.\n\n"
        f"{email_to_text(email)}"
    )


def sentiment_analysis(email: Any) -> str:
    """Analyze email sentiment."""
    return llm_completion(
        "Analyze the sentiment of this email. Return: positive, neutral, negative, mixed. "
        "Then add one short reason.\n\n"
        f"{email_to_text(email)}"
    )


def extract_tasks(email: Any) -> str:
    """Extract explicit and implied tasks."""
    return llm_completion(
        "Extract explicit and implied tasks from this email. Return a short checklist.\n\n"
        f"{email_to_text(email)}"
    )


def extract_dates(email: Any) -> str:
    """Extract dates and times."""
    return llm_completion(
        "Extract all dates, times, and deadlines from this email. If none, say 'None found'.\n\n"
        f"{email_to_text(email)}"
    )


def extract_contacts(email: Any) -> str:
    """Extract contacts from an email."""
    return llm_completion(
        "Extract contact names, email addresses, phone numbers, and organizations from this email. "
        "Return a concise structured list.\n\n"
        f"{email_to_text(email)}"
    )


def extract_links(email: Any) -> list[str]:
    """Extract URLs from an email."""
    return re.findall(r"https?://[^\s)>\"']+", email_to_text(email))


def draft_reply(email: Any) -> str:
    """Draft a reply."""
    return llm_completion(
        "Write a professional reply draft for this email. Keep it concise and helpful.\n\n"
        f"{email_to_text(email)}"
    )


def generate_followup(email: Any) -> str:
    """Generate a follow-up email."""
    return llm_completion(
        "Write a concise follow-up email for this conversation. Make it polite and proactive.\n\n"
        f"{email_to_text(email)}"
    )


def auto_reply(email: Any) -> str:
    """Generate an acknowledgement reply."""
    return llm_completion(
        "Write a short automatic acknowledgement reply for this email. Sound polite and natural.\n\n"
        f"{email_to_text(email)}"
    )


def rewrite_email(email: Any, tone: str) -> str:
    """Rewrite an email with a specified tone."""
    return llm_completion(
        f"Rewrite this email in a {tone} tone. Keep the meaning intact and improve clarity.\n\n"
        f"{email_to_text(email)}"
    )


def translate_email(email: Any, language: str) -> str:
    """Translate an email."""
    return llm_completion(
        f"Translate this email into {language}. Preserve names, dates, and formatting where possible.\n\n"
        f"{email_to_text(email)}"
    )


def auto_label_emails() -> list[dict[str, str]]:
    """Suggest labels for unread emails."""
    suggestions = []
    for email in get_unread_emails():
        category = classify_email(email).strip().splitlines()[0]
        suggestions.append(
            {
                "message_id": email.get("id", ""),
                "subject": email.get("subject", ""),
                "suggested_label": category,
            }
        )
    log_email_action("auto_label_emails")
    return suggestions


def auto_archive_promotions() -> list[dict[str, str]]:
    """Archive recent promotions automatically."""
    promotions = search_emails("category:promotions in:inbox")
    archived = []
    for email in promotions:
        archive_email(email["id"])
        archived.append({"message_id": email["id"], "subject": email.get("subject", "")})
    log_email_action("auto_archive_promotions")
    return archived


def auto_reply_rules() -> list[dict[str, str]]:
    """Return auto-reply suggestions for actionable unread emails."""
    suggestions = []
    for email in get_unread_emails():
        decision = detect_action_required(email).lower()
        if "yes" in decision:
            suggestions.append(
                {
                    "message_id": email.get("id", ""),
                    "subject": email.get("subject", ""),
                    "suggested_reply": auto_reply(email),
                }
            )
    log_email_action("auto_reply_rules")
    return suggestions


def count_emails_by_sender() -> dict[str, int]:
    """Count recent emails by sender."""
    counts: dict[str, int] = {}
    for email in get_emails(limit=25):
        sender = email.get("from", "(Unknown Sender)")
        counts[sender] = counts.get(sender, 0) + 1
    log_email_action("count_emails_by_sender")
    return counts


def email_activity_summary() -> dict[str, Any]:
    """Return a quick email activity summary."""
    summary = {
        "recent_count": len(get_emails(limit=20)),
        "unread_count": len(get_unread_emails()),
        "starred_count": len(get_starred_emails()),
        "top_senders": count_emails_by_sender(),
    }
    log_email_action("email_activity_summary")
    return summary


def most_frequent_contacts() -> list[dict[str, Any]]:
    """Return the most frequent recent contacts."""
    ranked = sorted(count_emails_by_sender().items(), key=lambda item: item[1], reverse=True)
    result = [{"contact": contact, "count": count} for contact, count in ranked[:10]]
    log_email_action("most_frequent_contacts")
    return result
