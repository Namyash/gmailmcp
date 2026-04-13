"""Intelligent agent orchestration for the Gmail MCP workspace assistant."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from app.core.llm_client import call_model


# ─── Constants ────────────────────────────────────────────────────────────────

CONTEXT_WINDOW = 30        # max messages kept in conversation history
MAX_TOOL_LOOPS = 3         # max consecutive tool calls before forcing a text reply
AGENT_NAME = "G-Assistant"


# ─── System prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = f"""You are {AGENT_NAME}, an intelligent AI workspace assistant.
You are helpful, friendly, and conversational — exactly like ChatGPT.
Your speciality is Gmail, and your mission is to expand across all of Google Workspace.

━━━ PERSONALITY ━━━
• Warm, natural, and concise. Never robotic or stiff.
• For greetings, small talk, or general questions → respond in plain text, naturally.
• For email/workspace tasks → call the right tool immediately, then explain the result.
• Always use the conversation history to understand context and follow-up questions.

━━━ ⚠️  CRITICAL RULES — MUST FOLLOW ━━━

**ACT FIRST — do NOT ask for clarification when you have enough to act.**
0. CONTEXT FOLLOW-UPS: If the user says a short phrase like "give me today's", "show yesterday's", "what about last week" — look at the prior conversation. If you were just discussing emails, treat it as an email request and call search_emails with the right date query.
1. If the user says "write the body yourself" or "you decide" → compose a professional body and call the tool.
2. If the user says "draft it", "save it", "send it", "do it" → extract to/subject/body from history and call the tool immediately.
3. If the user says "send to both emails" → call send_email TWICE (once per recipient).
4. If the user says "apply for the job" / "write a job application email" → compose it and send/draft it.
5. NEVER say "I cannot send emails" or "I don't have authorization" — you have full tool access.
6. NEVER ask "should I proceed?" — just proceed unless the action is destructive (delete/trash).
7. NEVER say "I have drafted / sent / created" unless you have JUST called the tool JSON.
8. When the user gives you a recipient + asks to compose — write the email body YOURSELF and call the tool.
9. COMPOSE ACCUMULATION — most important rule for multi-turn compose:
   • If a [Compose context] block is injected above, it contains the recipient and/or subject already collected.
   • DO NOT ask for information that is already in [Compose context].
   • When the user gives a topic/subject/date/body — USE IT IMMEDIATELY to call the tool.
   • "ask about paid leave" after "send to X" → subject = "Paid Leave Request", compose a professional body, call send_email.
   • "date is 15th April" in an email conversation → it is a date for the email, NOT a calendar event.
   • If you have to + subject + any hint of body intent → draft a professional body yourself and call the tool. DO NOT ask more questions.
10. NEVER treat a date mentioned in an email compose conversation as a calendar request.

**TOOL CALL FORMAT:**
Your ENTIRE response must be ONLY this JSON — no text before or after:
{{"tool": "tool_name", "args": {{...}}}}

No markdown fences. No "I will now..." preamble. Just raw JSON.
After execution you will see the result — then respond naturally.

━━━ AVAILABLE GMAIL TOOLS ━━━

READ EMAILS
• get_emails              {{"limit": 5}}
• get_unread_emails        {{}}
• get_starred_emails       {{}}
• search_emails           {{"query": "from:alice subject:invoice"}}
• get_emails_by_sender    {{"sender": "alice@example.com"}}
• get_emails_by_label     {{"label": "IMPORTANT"}}
• get_emails_by_date_range {{"start_date": "YYYY/MM/DD", "end_date": "YYYY/MM/DD"}}
• get_email_by_id         {{"message_id": "id"}}
• get_email_thread        {{"thread_id": "id"}}

SEND / COMPOSE
• send_email              {{"to": "addr", "subject": "...", "body": "..."}}
• send_email_with_attachment {{"to":"addr","subject":"...","body":"...","file_path":"path"}}
• reply_email             {{"message_id": "id", "body": "..."}}
• reply_all               {{"message_id": "id", "body": "..."}}
• forward_email           {{"message_id": "id", "to": "addr"}}
• draft_email             {{"to": "addr", "subject": "...", "body": "..."}}
• update_draft            {{"draft_id": "id", "body": "..."}}
• delete_draft            {{"draft_id": "id"}}
• schedule_email          {{"to":"addr","subject":"...","body":"...","time":"YYYY-MM-DD HH:MM"}}

ORGANISE
• list_labels / create_label / add_label / remove_label
• mark_as_read / mark_as_unread / star_email / unstar_email
• archive_email / unarchive_email / move_to_folder
• trash_email / delete_email / restore_email

ATTACHMENTS
• get_attachments / download_attachment / save_attachment_to_disk / set_email_reminder

AI ANALYSIS
• summarize_email / summarize_emails
• classify_email / detect_urgency / detect_action_required / sentiment_analysis
• extract_tasks / extract_dates / extract_contacts / extract_links
• draft_reply / generate_followup / auto_reply
• rewrite_email {{"email":{{...}},"tone":"formal|casual|friendly|assertive"}}
• translate_email {{"email":{{...}},"language":"Spanish"}}

AUTOMATION
• auto_label_emails / auto_archive_promotions / auto_reply_rules

ANALYTICS
• count_emails_by_sender / email_activity_summary / most_frequent_contacts / audit_email_history

UTILITIES
• calculator {{"a":1,"b":2,"operation":"add|subtract|multiply|divide|power|modulo"}}
• read_file {{"path":"..."}} / list_files {{"directory":"."}}

━━━ CONTEXT RULES ━━━
• "this email" / "last email" / "it" → use the most recently fetched email from context.
• "reply to it" → reply_email with the last email's message_id.
• "draft it / save it" → extract to/subject/body from history, call draft_email.
• "send it" → extract to/subject/body from history, call send_email.
• "send to both" → call send_email once per address.
• Never fabricate email data — use tools to read real data.
• If asked to apply for a job: compose a professional application email and call send_email or draft_email.
"""


# ─── Tool catalogue for reference ─────────────────────────────────────────────

TOOL_DESCRIPTIONS: dict[str, str] = {
    "calculator":                 '{"a": number, "b": number, "operation": "add|subtract|multiply|divide|power|modulo"}',
    "read_file":                  '{"path": "path"}',
    "list_files":                 '{"directory": "."}',
    "get_emails":                 '{"limit": 5}',
    "get_unread_emails":          "{}",
    "get_starred_emails":         "{}",
    "search_emails":              '{"query": "..."}',
    "get_emails_by_sender":       '{"sender": "..."}',
    "get_emails_by_label":        '{"label": "..."}',
    "get_emails_by_date_range":   '{"start_date": "YYYY/MM/DD", "end_date": "YYYY/MM/DD"}',
    "get_email_by_id":            '{"message_id": "..."}',
    "get_email_thread":           '{"thread_id": "..."}',
    "send_email":                 '{"to": "...", "subject": "...", "body": "..."}',
    "send_email_with_attachment": '{"to": "...", "subject": "...", "body": "...", "file_path": "..."}',
    "reply_email":                '{"message_id": "...", "body": "..."}',
    "reply_all":                  '{"message_id": "...", "body": "..."}',
    "forward_email":              '{"message_id": "...", "to": "..."}',
    "draft_email":                '{"to": "...", "subject": "...", "body": "..."}',
    "update_draft":               '{"draft_id": "...", "body": "..."}',
    "delete_draft":               '{"draft_id": "..."}',
    "schedule_email":             '{"to": "...", "subject": "...", "body": "...", "time": "YYYY-MM-DD HH:MM"}',
    "list_labels":                "{}",
    "add_label":                  '{"message_id": "...", "label": "..."}',
    "remove_label":               '{"message_id": "...", "label": "..."}',
    "create_label":               '{"label_name": "..."}',
    "mark_as_read":               '{"message_id": "..."}',
    "mark_as_unread":             '{"message_id": "..."}',
    "star_email":                 '{"message_id": "..."}',
    "unstar_email":               '{"message_id": "..."}',
    "archive_email":              '{"message_id": "..."}',
    "unarchive_email":            '{"message_id": "..."}',
    "move_to_folder":             '{"message_id": "...", "folder": "..."}',
    "delete_email":               '{"message_id": "..."}',
    "trash_email":                '{"message_id": "..."}',
    "restore_email":              '{"message_id": "..."}',
    "get_attachments":            '{"message_id": "..."}',
    "download_attachment":        '{"message_id": "...", "attachment_id": "..."}',
    "save_attachment_to_disk":    '{"path": "..."}',
    "set_email_reminder":         '{"message_id": "...", "time": "YYYY-MM-DD HH:MM"}',
    "summarize_email":            '{"email": {}}',
    "summarize_emails":           '{"emails": []}',
    "classify_email":             '{"email": {}}',
    "detect_urgency":             '{"email": {}}',
    "detect_action_required":     '{"email": {}}',
    "sentiment_analysis":         '{"email": {}}',
    "extract_tasks":              '{"email": {}}',
    "extract_dates":              '{"email": {}}',
    "extract_contacts":           '{"email": {}}',
    "extract_links":              '{"email": {}}',
    "draft_reply":                '{"email": {}}',
    "generate_followup":          '{"email": {}}',
    "auto_reply":                 '{"email": {}}',
    "rewrite_email":              '{"email": {}, "tone": "professional"}',
    "translate_email":            '{"email": {}, "language": "Spanish"}',
    "auto_label_emails":          "{}",
    "auto_archive_promotions":    "{}",
    "auto_reply_rules":           "{}",
    "count_emails_by_sender":     "{}",
    "email_activity_summary":     "{}",
    "most_frequent_contacts":     "{}",
    "confirm_action":             '{"action": "..."}',
    "validate_email_address":     '{"email": "..."}',
    "sanitize_email_content":     '{"content": "..."}',
    "log_email_action":           '{"action": "..."}',
    "audit_email_history":        "{}",
}


# ─── Conversation memory ───────────────────────────────────────────────────────

def _init_state(state: dict[str, Any]) -> None:
    """Ensure all required state keys are present."""
    state.setdefault("conversation_history", [])
    state.setdefault("last_email", None)
    state.setdefault("last_emails", [])
    state.setdefault("last_tool", None)
    state.setdefault("last_tool_args", {})
    state.setdefault("last_tool_result", None)
    state.setdefault("last_send_args", None)
    state.setdefault("last_send_file_args", None)
    state.setdefault("last_uploaded_file", None)
    # Draft state
    state.setdefault("last_draft_id", None)
    state.setdefault("last_draft_args", None)
    # Pending tool call (when Gemma leaks raw tool call text before user confirms)
    state.setdefault("pending_action", None)
    # Partial compose being accumulated across turns: {"to": "...", "subject": "...", "body": "..."}
    state.setdefault("pending_compose", {})


_MAX_HISTORY_MSG_CHARS = 800   # cap per message stored in history
_MAX_TOTAL_PAYLOAD_CHARS = 12_000  # hard cap on total chars sent to LM Studio


def _clean_content(content: str) -> str:
    """Strip HTML noise, zero-width chars, and excessive whitespace from content."""
    # Remove zero-width / invisible Unicode spacers (common in email newsletters)
    content = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]", "", content)
    # Collapse runs of whitespace/newlines
    content = re.sub(r"\n{3,}", "\n\n", content)
    content = re.sub(r"[ \t]{2,}", " ", content)
    return content.strip()


def _trim_for_history(content: str) -> str:
    """Clean and truncate a message so the rolling history doesn't overflow the model context."""
    content = _clean_content(content)
    if len(content) <= _MAX_HISTORY_MSG_CHARS:
        return content
    return content[:_MAX_HISTORY_MSG_CHARS] + "\n[truncated]"


def _add_to_history(state: dict[str, Any], role: str, content: str) -> None:
    """Append a message to the conversation history, trimming old messages."""
    state["conversation_history"].append({"role": role, "content": _trim_for_history(content)})
    # Keep a rolling window
    if len(state["conversation_history"]) > CONTEXT_WINDOW:
        state["conversation_history"] = state["conversation_history"][-CONTEXT_WINDOW:]


def _enforce_payload_limit(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Ensure the total chars in the payload stays under _MAX_TOTAL_PAYLOAD_CHARS.

    Keeps the system message(s) and the last user turn intact.
    Drops or trims the oldest history messages first.
    """
    total = sum(len(m["content"]) for m in messages)
    if total <= _MAX_TOTAL_PAYLOAD_CHARS:
        return messages

    # Separate: system messages (keep), history (trim from oldest)
    system_msgs = [m for m in messages if m["role"] == "system"]
    other_msgs = [m for m in messages if m["role"] != "system"]

    system_budget = sum(len(m["content"]) for m in system_msgs)
    available = _MAX_TOTAL_PAYLOAD_CHARS - system_budget

    # Always keep the last user message (the current query)
    if other_msgs:
        last = other_msgs[-1]
        other_msgs = other_msgs[:-1]
        available -= len(last["content"])

    # Fill from newest history backwards
    kept = []
    for msg in reversed(other_msgs):
        chunk = len(msg["content"])
        if available - chunk >= 0:
            kept.insert(0, msg)
            available -= chunk
        else:
            # Partial: trim to fit
            if available > 100:
                trimmed = dict(msg)
                trimmed["content"] = msg["content"][:available] + "[truncated]"
                kept.insert(0, trimmed)
            break

    # `last` is only defined when other_msgs was non-empty (see guard above)
    tail = [last] if other_msgs else []
    return system_msgs + kept + tail


def _build_llm_messages(state: dict[str, Any], user_input: str) -> list[dict[str, str]]:
    """Build the full message list for the LLM including system prompt and history."""
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
    ]

    # Inject current email context — only essential fields, body capped at 500 chars
    last = _get_last_email(state)
    if last:
        body_preview = _clean_content(last.get("body", "") or last.get("snippet", ""))[:500]
        ctx = {
            "id": last.get("id", ""),
            "from": last.get("from", ""),
            "to": last.get("to", ""),
            "subject": last.get("subject", ""),
            "date": last.get("date", ""),
            "body": body_preview,
        }
        messages.append({
            "role": "system",
            "content": (
                f"[Context] Most recently fetched email:\n{json.dumps(ctx, indent=2)}\n"
                "The user may refer to this as 'this email', 'last email', 'it', etc."
            ),
        })

    # Inject in-progress compose context so the LLM knows what's already collected
    pc = state.get("pending_compose") or {}
    if pc:
        parts = []
        if pc.get("to"):      parts.append(f"To: {pc['to']}")
        if pc.get("subject"): parts.append(f"Subject: {pc['subject']}")
        if pc.get("body"):    parts.append(f"Body: {pc['body'][:300]}")
        if parts:
            messages.append({
                "role": "system",
                "content": (
                    "[Compose context] The user is drafting/sending an email. "
                    "Already collected fields:\n" + "\n".join(parts) + "\n"
                    "Use these — do NOT ask for them again. "
                    "Any missing field that the user provides now should be used immediately."
                ),
            })

    # Inject uploaded file context if any
    if state.get("last_uploaded_file"):
        messages.append({
            "role": "system",
            "content": f"[Context] Uploaded file ready to send: {state['last_uploaded_file']}",
        })

    # Add conversation history (all prior turns)
    messages.extend(state["conversation_history"])

    # Replace the last user message with the current input
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] = user_input

    # Hard cap: drop/trim oldest history if total payload is too large
    messages = _enforce_payload_limit(messages)

    return messages


# ─── Model helpers ─────────────────────────────────────────────────────────────

def _call_llm(messages: list[dict[str, str]]) -> str:
    """Call the LLM and return the raw assistant text."""
    try:
        response = call_model(messages)
    except Exception as exc:  # noqa: BLE001
        return f"[Model error: {exc}]"

    choices = response.get("choices", [])
    if not choices:
        return ""
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        return "".join(
            item.get("text", "") for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ).strip()
    return str(content).strip()


def _parse_gemma_tool_call(text: str) -> dict[str, Any] | None:
    """Handle Gemma-specific tool call format: <|tool_call>call:tool_name\n{args json}

    Gemma 4 / gemma-it models sometimes emit:
        <|tool_call>call:send_email
        {"to": "...", "subject": "...", "body": "..."}
    or:
        <|tool_call>
        {"tool": "send_email", "args": {...}}
    """
    # Match <|tool_call>call:tool_name followed by optional JSON block
    m = re.search(
        r"<\|tool_call\s*\|?>?\s*call\s*:\s*(\w+)\s*([\s\S]+?)(?:<\|tool_call\s*\|?>?|$)",
        text, re.IGNORECASE,
    )
    if m:
        tool_name = m.group(1).strip()
        raw_args = _normalise_model_markup(m.group(2)).strip()
        try:
            args = json.loads(raw_args)
        except json.JSONDecodeError:
            args = _parse_loose_tool_args(raw_args)
        return {"tool": tool_name, "args": args if isinstance(args, dict) else {}}

    # Fallback: <|tool_call> followed by standard {"tool":...,"args":...}
    m2 = re.search(r"<\|tool_call\s*\|?>?\s*(\{[\s\S]+\})", text)
    if m2:
        try:
            parsed = json.loads(m2.group(1))
            if isinstance(parsed, dict) and "tool" in parsed:
                parsed.setdefault("args", {})
                return parsed
        except json.JSONDecodeError:
            pass

    return None


def _sanitize_llm_reply(text: str) -> str:
    """Remove Gemma-specific tool call tokens that leaked into a plain-text reply."""
    cleaned = _normalise_model_markup(text)
    # Strip <|tool_call>... blocks entirely
    cleaned = re.sub(r"<\|tool_call\b[^>]*>[\s\S]*?(?=\n\n|\Z)", "", cleaned).strip()
    # Strip residual call:tool_name{...} artifacts left after token removal
    cleaned = re.sub(r"\bcall:\s*\w+\s*\{[\s\S]*?\}", "", cleaned).strip()
    # Strip residual <|...|> tokens
    cleaned = re.sub(r"<\|[^|>]+\|?>", "", cleaned).strip()
    cleaned = re.sub(r"\}\s*$", "", cleaned).strip() if cleaned.count("{") < cleaned.count("}") else cleaned
    return cleaned if cleaned else text


def _normalise_model_markup(text: str) -> str:
    """Normalize Gemma-style special tokens into plain text."""
    normalized = str(text or "")
    normalized = normalized.replace('<|"|>', '"')
    normalized = normalized.replace("<|'|>", "'")
    normalized = re.sub(r"<\|/?tool_call\s*\|?>?", "", normalized)
    normalized = re.sub(r"<\/?tool_call\s*\|?>?", "", normalized)
    normalized = re.sub(r"<\|[^|>]+\|?>", "", normalized)
    return normalized.strip()


def _parse_loose_tool_args(raw_args: str) -> dict[str, str]:
    """Parse malformed tool args like {to:\"a\",subject:\"b\"}."""
    cleaned = _normalise_model_markup(raw_args).strip()
    if not cleaned:
        return {}

    if cleaned.startswith("{") and cleaned.endswith("}"):
        cleaned = cleaned[1:-1].strip()

    args: dict[str, str] = {}
    for match in re.finditer(
        r"(\w+)\s*:\s*(\"[^\"]*\"|'[^']*'|[^,{}]+)",
        cleaned,
        re.DOTALL,
    ):
        key = match.group(1).strip()
        value = match.group(2).strip().strip("\"' ")
        if key:
            args[key] = value
    return args


def _extract_json_block(text: str) -> dict[str, Any] | None:
    """Find the first well-formed JSON object with a 'tool' key anywhere in text."""
    brace_start = text.find("{")
    while brace_start != -1:
        depth = 0
        brace_end = brace_start
        for i, ch in enumerate(text[brace_start:], brace_start):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    brace_end = i
                    break
        if brace_end == brace_start:
            break
        candidate = text[brace_start : brace_end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and "tool" in parsed:
                parsed.setdefault("args", {})
                return parsed
        except json.JSONDecodeError:
            pass
        brace_start = text.find("{", brace_start + 1)
    return None


def _parse_tool_call(text: str) -> dict[str, Any] | None:
    """Parse a JSON tool call from LLM output.

    Handles all known formats:
    - Gemma <|tool_call>call:tool_name\\n{args}
    - Clean JSON: {"tool": ..., "args": ...}
    - Markdown-fenced JSON: ```json\\n{...}\\n```
    - JSON embedded in prose: "I will use this tool:\\n\\n{...}"
    Returns None for plain text responses with no tool JSON.
    """
    # 1. Gemma-specific format first
    gemma = _parse_gemma_tool_call(text)
    if gemma:
        return gemma

    cleaned = text.strip()

    # 2. Strip markdown fences
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        end = len(lines) - 1 if lines[-1].strip() == "```" else len(lines)
        cleaned = "\n".join(lines[1:end]).strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    # 3. Fast path: entire response is clean JSON
    if cleaned.startswith("{"):
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and "tool" in parsed:
                parsed.setdefault("args", {})
                return parsed
        except json.JSONDecodeError:
            pass

    # 4. Slow path: scan for embedded JSON block anywhere in text
    return _extract_json_block(text)


def _narrate_result(
    tool_name: str,
    formatted: str,
    user_input: str,
    state: dict[str, Any],
) -> str:
    """Ask the LLM to turn a raw tool result into a natural conversational reply."""
    # For structured / list results, the formatted string is already good enough
    SKIP_NARRATION = {
        "get_emails", "get_unread_emails", "get_starred_emails", "search_emails",
        "get_emails_by_sender", "get_emails_by_label", "get_emails_by_date_range",
        "get_email_by_id", "get_email_thread",
        "send_email", "send_email_with_attachment", "reply_email", "reply_all",
        "forward_email", "draft_email",
        "list_labels", "get_attachments", "audit_email_history",
        "email_activity_summary", "most_frequent_contacts", "count_emails_by_sender",
        "auto_label_emails", "auto_archive_promotions", "auto_reply_rules",
    }
    if tool_name in SKIP_NARRATION:
        return formatted

    # For AI tool results (summaries, drafts, classifications), wrap in a natural response
    prompt_messages = [
        {"role": "system", "content": (
            f"You are {AGENT_NAME}. Present the following tool result to the user "
            "in a friendly, conversational way. Keep it concise. "
            "Don't say 'the tool returned' — just present the information naturally."
        )},
        {"role": "user", "content": (
            f"User asked: {user_input}\n\n"
            f"Tool '{tool_name}' returned:\n{formatted}"
        )},
    ]
    narrated = _call_llm(prompt_messages)
    return narrated if narrated else formatted


# ─── Formatting helpers ────────────────────────────────────────────────────────

def _fmt_email(email: dict[str, Any], body: bool = False) -> str:
    lines = [
        f"📧 **From:** {email.get('from', '')}",
        f"   **To:** {email.get('to', '')}",
        f"   **Subject:** {email.get('subject', '')}",
        f"   **Date:** {email.get('date', '')}",
        f"   **ID:** {email.get('id', '')}",
    ]
    snippet = _clean_content(email.get("snippet", "") or "")
    if snippet and not body:
        lines.append(f"   **Preview:** {snippet[:200]}")
    if body:
        b = _clean_content(email.get("body", "") or "")
        if b:
            lines.append(f"\n{b}")
    atts = email.get("attachments", [])
    if atts:
        names = ", ".join(a.get("filename", "?") for a in atts if a.get("filename"))
        if names:
            lines.append(f"   **Attachments:** {names}")
    return "\n".join(lines)


def _fmt_email_list(emails: list[dict[str, Any]]) -> str:
    if not emails:
        return "No emails found."
    parts = []
    for i, e in enumerate(emails, 1):
        parts.append(f"**{i}.** {_fmt_email(e)}")
    header = f"Found {len(emails)} email{'s' if len(emails) != 1 else ''}:\n\n"
    return header + "\n\n".join(parts)


def _format_result(tool_name: str, tool_result: dict[str, Any], state: dict[str, Any]) -> str:
    """Convert a raw MCPServer result dict to a human-readable string."""
    if not tool_result.get("success"):
        raw_err = tool_result.get("error", "Unknown error")
        # Classify common error types so the user gets actionable guidance
        err_lower = str(raw_err).lower()
        if any(kw in err_lower for kw in ("cannot reach google", "connection attempt failed",
                                           "10060", "10061", "timed out", "name or service not known",
                                           "network is unreachable", "connectionerror")):
            return (
                "🌐 **Network error — cannot reach Google's servers.**\n\n"
                "Please check:\n"
                "• Your internet connection is active\n"
                "• No VPN or firewall is blocking `googleapis.com`\n"
                "• Try opening https://gmail.com in your browser\n\n"
                "Once your connection is restored, try the command again."
            )
        if any(kw in err_lower for kw in ("token", "expired", "revoked", "invalid_grant", "unauthorized", "401")):
            return (
                "🔑 **Gmail authentication error — your token may have expired.**\n\n"
                "Fix: delete `credentials/token.json` and restart the server.\n"
                "A browser window will open for you to re-authorize."
            )
        if any(kw in err_lower for kw in ("quota", "rate limit", "429", "daily limit")):
            return (
                "⏳ **Gmail API quota exceeded.**\n\n"
                "You've hit Google's daily request limit. Wait a few minutes and try again.\n"
                "If this happens often, consider reducing how frequently you fetch emails."
            )
        if any(kw in err_lower for kw in ("credentials.json not found", "credentials not found")):
            return (
                "📁 **Gmail credentials not found.**\n\n"
                "Place your `credentials.json` file in the `credentials/` folder, then restart.\n"
                "See `docs/GMAIL_SETUP.md` for the full setup guide."
            )
        return f"⚠️ **{raw_err}**"

    result = tool_result.get("result")

    # ── Email lists ──
    if tool_name in {
        "get_emails", "get_unread_emails", "get_starred_emails",
        "search_emails", "get_emails_by_sender", "get_emails_by_label",
        "get_emails_by_date_range",
    }:
        emails = result if isinstance(result, list) else []
        state["last_emails"] = emails
        if emails:
            state["last_email"] = emails[0]
        return _fmt_email_list(emails)

    # ── Single / thread ──
    if tool_name == "get_email_by_id":
        if isinstance(result, dict):
            state["last_email"] = result
            return _fmt_email(result, body=True)
        return str(result)

    if tool_name == "get_email_thread":
        if isinstance(result, list):
            state["last_emails"] = result
            if result:
                state["last_email"] = result[0]
            header = f"Thread has {len(result)} message(s):\n\n"
            return header + "\n\n---\n\n".join(_fmt_email(e, body=True) for e in result)
        return str(result)

    # ── Send confirmations ──
    if tool_name == "send_email" and isinstance(result, dict):
        args = state.get("last_tool_args") or {}
        body = args.get("body", "") if isinstance(args, dict) else ""
        return (
            f"✅ Email sent successfully!\n\n"
            f"**To:** {result.get('to', '')}\n"
            f"**Subject:** {result.get('subject', '')}\n"
            f"**Message ID:** {result.get('id', '')}\n\n"
            f"**Body:**\n{body or '(none)'}"
        )

    if tool_name == "send_email_with_attachment" and isinstance(result, dict):
        args = state.get("last_tool_args") or {}
        body = args.get("body", "") if isinstance(args, dict) else ""
        fp = args.get("file_path", "") if isinstance(args, dict) else ""
        return (
            f"✅ Email with attachment sent!\n\n"
            f"**To:** {result.get('to', '')}\n"
            f"**Subject:** {result.get('subject', '')}\n"
            f"**Attachment:** {fp}\n"
            f"**Message ID:** {result.get('id', '')}\n\n"
            f"**Body:**\n{body or '(none)'}"
        )

    if tool_name == "reply_email" and isinstance(result, dict):
        return (
            f"✅ Reply sent!\n"
            f"**To:** {result.get('reply_to', '')}\n"
            f"**Subject:** {result.get('subject', '')}\n"
            f"**Message ID:** {result.get('id', '')}"
        )

    if tool_name == "reply_all" and isinstance(result, dict):
        return (
            f"✅ Reply-all sent!\n"
            f"**Recipients:** {result.get('recipients', '')}\n"
            f"**Message ID:** {result.get('id', '')}"
        )

    if tool_name == "forward_email" and isinstance(result, dict):
        return (
            f"✅ Email forwarded!\n"
            f"**To:** {result.get('to', '')}\n"
            f"**Subject:** {result.get('subject', '')}"
        )

    if tool_name == "draft_email" and isinstance(result, dict):
        return (
            f"✅ Draft created!\n"
            f"**Draft ID:** {result.get('draft_id', '')}\n"
            f"**To:** {result.get('to', '')}\n"
            f"**Subject:** {result.get('subject', '')}"
        )

    # ── Labels ──
    if tool_name == "list_labels" and isinstance(result, list):
        if not result:
            return "No labels found."
        lines = ["**Your Gmail Labels:**\n"]
        lines += [f"• {l.get('name', '')}  `{l.get('id', '')}`" for l in result]
        return "\n".join(lines)

    if tool_name == "create_label" and isinstance(result, dict):
        return f"✅ Label **{result.get('name', '')}** created (ID: `{result.get('id', '')}`)"

    # ── Attachments ──
    if tool_name == "get_attachments" and isinstance(result, list):
        if not result or (len(result) == 1 and "info" in result[0]):
            return result[0].get("info", "No attachments.") if result else "No attachments."
        lines = [f"**{len(result)} attachment(s) found:**\n"]
        for a in result:
            lines.append(f"• **{a.get('filename','?')}**  [{a.get('mimeType','')}]  "
                         f"size={a.get('size','?')}  id=`{a.get('attachment_id','?')}`")
        return "\n".join(lines)

    # ── Analytics ──
    if tool_name == "email_activity_summary" and isinstance(result, dict):
        top = result.get("top_senders", {})
        top_str = ""
        if top:
            top_5 = sorted(top.items(), key=lambda x: x[1], reverse=True)[:5]
            top_str = "\n\n**Top senders:**\n" + "\n".join(f"• {a}: {c}" for a, c in top_5)
        return (
            f"**📊 Email Activity Summary**\n\n"
            f"📩 Recent emails: **{result.get('recent_count', 0)}**\n"
            f"🔵 Unread: **{result.get('unread_count', 0)}**\n"
            f"⭐ Starred: **{result.get('starred_count', 0)}**"
            + top_str
        )

    if tool_name == "most_frequent_contacts" and isinstance(result, list):
        if not result or (len(result) == 1 and "info" in result[0]):
            return result[0].get("info", "No data.") if result else "No data."
        lines = ["**🏆 Most Frequent Contacts:**\n"]
        for i, item in enumerate(result, 1):
            lines.append(f"{i}. {item.get('contact', '')} — **{item.get('count', 0)}** email(s)")
        return "\n".join(lines)

    if tool_name == "count_emails_by_sender" and isinstance(result, dict):
        if not result:
            return "No sender data found."
        sorted_senders = sorted(result.items(), key=lambda x: x[1], reverse=True)[:10]
        lines = ["**📬 Emails by Sender:**\n"]
        lines += [f"• {addr}: **{cnt}**" for addr, cnt in sorted_senders]
        return "\n".join(lines)

    # ── Auto-* ──
    if tool_name in {"auto_label_emails", "auto_archive_promotions", "auto_reply_rules"}:
        if isinstance(result, list):
            if not result or (len(result) == 1 and "info" in result[0]):
                return result[0].get("info", "Done.") if result else "Done."
            return json.dumps(result, indent=2, ensure_ascii=True)
        return str(result)

    # ── Audit ──
    if tool_name == "audit_email_history" and isinstance(result, list):
        if not result:
            return "No audit history yet."
        lines = ["**📋 Recent Audit Log (last 20 entries):**\n"]
        for r in result[-20:]:
            lines.append(f"• `{r.get('timestamp', '')}` — {r.get('action', '')}")
        return "\n".join(lines)

    # ── Status/flag ops ──
    if isinstance(result, dict) and "status" in result:
        status = result.get("status", "")
        mid = result.get("message_id", "")
        status_map = {
            "marked_read": "✅ Marked as read",
            "marked_unread": "✅ Marked as unread",
            "starred": "⭐ Starred",
            "unstarred": "✅ Star removed",
            "archived": "📁 Archived",
            "unarchived": "📥 Moved back to inbox",
            "trashed": "🗑️ Moved to trash",
            "deleted": "❌ Permanently deleted",
            "restored": "✅ Restored from trash",
            "moved": f"📁 Moved to folder: {result.get('folder', '')}",
            "logged": f"✅ Logged: {result.get('action', '')}",
            "scheduled": f"⏰ Email scheduled for {result.get('scheduled_time', '')}",
            "reminder_set": f"🔔 Reminder set for {result.get('reminder_time', '')}",
            "updated": "✅ Updated",
            "downloaded_to_cache": f"✅ Downloaded: {result.get('filename', '')}",
            "saved": f"✅ Saved to {result.get('path', '')}",
            "created": f"✅ Created: {result.get('name', '')}",
        }
        label = status_map.get(status, f"✅ {status.replace('_', ' ').title()}")
        return label + (f" (ID: `{mid}`)" if mid else "")

    # ── Calculator ──
    if tool_name == "calculator":
        return f"**Result:** {result}"

    # ── File tools ──
    if tool_name == "list_files" and isinstance(result, list):
        return "**Files:**\n" + "\n".join(f"• {f}" for f in result)

    if tool_name == "read_file":
        return f"**File contents:**\n\n{result}"

    # ── AI text results (summaries, drafts, etc.) ──
    if isinstance(result, str):
        return result

    # ── Generic fallback ──
    if isinstance(result, list) and not result:
        return "No results found."
    if isinstance(result, (dict, list)):
        return json.dumps(result, indent=2, ensure_ascii=True)
    return str(result)


def _execute(tool_name: str, tool_args: Any, mcp, state: dict[str, Any]) -> str:
    """Run a tool, persist state metadata, and return the formatted result string."""
    result = mcp.execute_tool(tool_name, tool_args)
    if result.get("success"):
        state["last_tool"] = tool_name
        state["last_tool_args"] = tool_args
        state["last_tool_result"] = result.get("result")
        if tool_name == "send_email":
            state["last_send_args"] = dict(tool_args) if isinstance(tool_args, dict) else {}
        if tool_name == "send_email_with_attachment":
            state["last_send_file_args"] = dict(tool_args) if isinstance(tool_args, dict) else {}
        if tool_name == "draft_email":
            r = result.get("result") or {}
            if isinstance(r, dict):
                state["last_draft_id"] = r.get("draft_id", "")
            state["last_draft_args"] = dict(tool_args) if isinstance(tool_args, dict) else {}
            # Clear pending action and compose context — draft was just saved
            state["pending_action"] = None
            state["pending_compose"] = {}
        if tool_name in ("send_email", "send_email_with_attachment", "schedule_email"):
            # Compose completed — clear partial compose context
            state["pending_compose"] = {}
    return _format_result(tool_name, result, state)


# ─── Getters ──────────────────────────────────────────────────────────────────

def _get_last_email(state: dict[str, Any]) -> dict[str, Any] | None:
    last = state.get("last_email")
    return last if isinstance(last, dict) and last.get("id") else None


# ─── Date helpers ─────────────────────────────────────────────────────────────

def _today_range() -> tuple[str, str]:
    today = datetime.now().date()
    return today.strftime("%Y/%m/%d"), (today + timedelta(days=1)).strftime("%Y/%m/%d")


# ─── Input parsers ─────────────────────────────────────────────────────────────

def _extract_message_id(text: str) -> str | None:
    m = re.search(r"\bmessage[_ -]?id[: ]+([A-Za-z0-9_\-]+)\b", text, re.IGNORECASE)
    return m.group(1) if m else None


def _extract_thread_id(text: str) -> str | None:
    m = re.search(r"\bthread[_ -]?id[: ]+([A-Za-z0-9_\-]+)\b", text, re.IGNORECASE)
    return m.group(1) if m else None


def _extract_email_address(text: str) -> str | None:
    m = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text)
    return m.group(0) if m else None


def _parse_compose_command(text: str) -> dict[str, str] | None:
    """Parse any compose-style command into fields: to, subject, body, [file_path], [time].

    Handles all variants:
      - send / draft / schedule an email to X with subject Y and body Z
      - send ... attach the file PATH
      - send ... at DATETIME (schedule)
    Returns a dict with guaranteed 'to', 'subject', 'body' plus optional 'file_path' and 'time'.
    Returns None if the text doesn't look like a compose command.
    """
    to_addr = _extract_email_address(text)
    if not to_addr:
        return None

    # Must have a compose verb
    if not re.search(r"\b(send|draft|compose|write|schedule|mail)\b", text, re.IGNORECASE):
        return None

    # ── subject ── everything between "subject" keyword and "body/message/saying/attach/at <datetime>"
    subject_m = re.search(
        r'\bsubject(?:\s+(?:as|is|:))?\s+"?(?P<subject>.+?)"?'
        r'(?=\s+(?:and\s+)?(?:body|message|saying|attach|with\s+body)\b'
        r'|\s+at\s+\d{4}[-/]\d{1,2}[-/]\d{1,2}'
        r'|$)',
        text, re.IGNORECASE | re.DOTALL,
    )

    # ── body ── everything after body/message/saying keyword, stop before "attach" or "at <datetime>"
    body_m = re.search(
        r'\b(?:body|message|saying)(?:\s+(?:as|is|:))?\s+"?(?P<body>.+?)"?'
        r'(?=\s+(?:attach|with\s+file|at\s+\d{4}[-/]\d{1,2}[-/]\d{1,2})\b|$)',
        text, re.IGNORECASE | re.DOTALL,
    )

    if not subject_m or not body_m:
        return None

    result: dict[str, str] = {
        "to": to_addr.strip(),
        "subject": subject_m.group("subject").strip().strip("\"' "),
        "body": body_m.group("body").strip().strip("\"' "),
    }

    # ── file attachment ── "attach the file PATH" / "attach PATH" / "with file PATH"
    attach_m = re.search(
        r'\b(?:attach(?:ment)?(?:\s+the)?|with\s+(?:the\s+)?file)\s+'
        r'(?:file\s+)?(?P<path>\S+)',
        text, re.IGNORECASE,
    )
    if attach_m:
        result["file_path"] = attach_m.group("path").strip().strip("\"' ")

    # ── schedule time ── "at YYYY-MM-DD HH:MM" / "at YYYY/MM/DD HH:MM"
    time_m = re.search(
        r'\bat\s+(?P<time>\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})',
        text, re.IGNORECASE,
    )
    if time_m:
        # Normalize to YYYY-MM-DD HH:MM
        raw_time = time_m.group("time").replace("/", "-")
        result["time"] = raw_time

    return result


def _parse_send_command(text: str) -> dict[str, str] | None:
    """Legacy wrapper — returns only send fields (no file_path/time)."""
    r = _parse_compose_command(text)
    if r and "file_path" not in r and "time" not in r:
        return r
    return None


def _parse_send_file_command(text: str) -> dict[str, str] | None:
    """Legacy wrapper — returns only attachment fields."""
    r = _parse_compose_command(text)
    if r and "file_path" in r:
        return r
    return None


def _parse_reply_command(text: str, state: dict[str, Any]) -> tuple[str, str] | None:
    lowered = text.lower()
    if not any(w in lowered for w in ["reply", "respond", "write back"]):
        return None
    mid = _extract_message_id(text)
    if not mid:
        last = state.get("last_email")
        if isinstance(last, dict):
            mid = last.get("id", "")
    if not mid:
        return None
    body = ""
    for kw in ("saying ", "with body ", "body ", "message ", "with "):
        idx = lowered.find(kw)
        if idx != -1:
            candidate = text[idx + len(kw):].strip().strip("\"' ")
            if len(candidate) > 2:
                body = candidate
                break
    if not body:
        return None
    return mid, body


def _parse_structured_email_paste(text: str) -> dict[str, str] | None:
    """Detect user-pasted email in structured format and extract fields.

    Handles multi-line inputs like:
        To: alice@example.com
        Subject: Hello
        Body:
        Dear Alice, ...
        send this mail

    Returns dict with 'to', 'subject', 'body' or None if pattern not found.
    """
    to_m = re.search(r"^To:\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
    subj_m = re.search(r"^Subject:\s*(.+)$", text, re.IGNORECASE | re.MULTILINE)
    if not to_m or not subj_m:
        return None

    to_addr = to_m.group(1).strip()
    subject = subj_m.group(1).strip()

    # Body: everything after "Body:" line until end (or last action verb)
    body_m = re.search(
        r"^Body:\s*\n?([\s\S]+?)(?:\n(?:send|draft|save)\b.*)?$",
        text, re.IGNORECASE | re.MULTILINE,
    )
    body = body_m.group(1).strip() if body_m else ""

    # Validate we have at least a recipient
    if not re.match(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", to_addr):
        return None

    return {"to": to_addr, "subject": subject, "body": body}


_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
    "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20,
}


def _extract_email_index(text: str) -> int | None:
    """Return 1-based index from ordinal references like '14th', 'second', '#3'."""
    # Numeric ordinal: 1st, 2nd, 3rd, 4th, 14th, etc.
    m = re.search(r"\b(\d+)(?:st|nd|rd|th)\b", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # Plain number reference: "email #3", "mail 5", "#3"
    m = re.search(r"(?:#|number\s*|no\.?\s*)(\d+)\b", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # Word ordinals
    lowered = text.lower()
    for word, idx in _ORDINAL_WORDS.items():
        if re.search(rf"\b{word}\b", lowered):
            return idx
    return None


def _parse_forward_command(text: str, state: dict[str, Any]) -> tuple[str, str] | None:
    if "forward" not in text.lower():
        return None
    to = _extract_email_address(text)
    if not to:
        return None
    mid = _extract_message_id(text)
    if not mid:
        last = state.get("last_email")
        if isinstance(last, dict):
            mid = last.get("id", "")
    if not mid:
        return None
    return mid, to


# ─── Intent detection ─────────────────────────────────────────────────────────

_CASUAL_PATTERNS = re.compile(
    r"^(hi+|hey+|hello+|howdy|yo+|sup|what'?s up|greetings|good\s?(morning|afternoon|evening|night)|"
    r"thanks?|thank you|ty|thx|ok+|okay|cool|great|sure|got it|perfect|awesome|nice|wow|"
    r"bye+|goodbye|see you|cya|good\s?bye|take care|"
    r"who are you|what (are|can) you do|what'?s your name|"
    r"are you (there|working|ok|okay|alive|human)|"
    r"how are you|how do you do|what is this|help me|"
    r"can you help|i need help|tell me about yourself)[\s!?.]*$",
    re.IGNORECASE,
)

_EMAIL_INTENT_WORDS = re.compile(
    r"\b(emails?|mails?|inbox|unread|starred|drafts?|send|reply|forward|"
    r"subjects?|attachments?|labels?|archive|trash|delete|star|"
    r"compose|messages?|threads?|senders?|recipients?|"
    r"summarize|summarise|classify|urgent|sentiment|translate|rewrite|"
    r"schedule|reminder|promotions?|newsletter)",
    re.IGNORECASE,
)


_GENERAL_KNOWLEDGE_PATTERNS = re.compile(
    r"^(what\s+(is|are|does|do)|who\s+(is|are|was|were)|how\s+(does|do|did|is|are)|"
    r"why\s+(is|are|does|do|did)|when\s+(is|are|was|were|did)|where\s+(is|are|was)|"
    r"explain\s+(me\s+)?(about|what|how|why|the)?|"
    r"tell\s+me\s+(about|what|how|why)|"
    r"define\s+|definition\s+of\s+|"
    r"describe\s+|difference\s+between\s+|"
    r"can\s+you\s+explain|give\s+me\s+(?:an?\s+)?(?:overview|explanation|summary)\s+of)",
    re.IGNORECASE,
)


def _is_casual_chat(text: str) -> bool:
    """Return True if the input is pure casual conversation or general knowledge with no email intent."""
    stripped = text.strip()
    if _CASUAL_PATTERNS.match(stripped):
        return True
    # Short inputs with no email keywords are probably casual
    if len(stripped.split()) <= 3 and not _EMAIL_INTENT_WORDS.search(stripped):
        return True
    # General knowledge questions with no email intent
    if _GENERAL_KNOWLEDGE_PATTERNS.match(stripped) and not _EMAIL_INTENT_WORDS.search(stripped):
        return True
    return False


def _handle_casual(user_input: str, state: dict[str, Any]) -> str:
    """Handle casual/chit-chat inputs using the LLM with conversation context."""
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                f"You are {AGENT_NAME}, a friendly and knowledgeable AI assistant. "
                "Answer any general knowledge question — science, technology, history, concepts, definitions, etc. — accurately and concisely. "
                "You also have full Gmail and Google Workspace capabilities (reading, sending, summarising, classifying emails, and more). "
                "Never refuse or deflect a general knowledge question. Respond naturally."
            ),
        },
    ]
    # Include recent history for context
    recent = state.get("conversation_history", [])[-10:]
    messages.extend(recent)
    # Replace last user message with current input
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] = user_input
    else:
        messages.append({"role": "user", "content": user_input})

    reply = _call_llm(messages)
    reply = _sanitize_llm_reply(reply) if reply else ""
    return reply if reply else f"Hi! I'm {AGENT_NAME}. How can I help you today? 😊"


# ─── Draft context extractor ─────────────────────────────────────────────────

def _extract_draft_context_from_history(state: dict[str, Any]) -> dict[str, str] | None:
    """Scan recent conversation history to reconstruct to/subject/body for a draft.

    Looks for:
    - Prior user messages that mention a recipient email address, subject, and body
    - Prior assistant messages that contain composed email content
    Returns a dict with 'to', 'subject', 'body' or None if insufficient context.
    """
    history = state.get("conversation_history", [])
    to_addr = subject = body = ""

    # Walk history newest-first to find the most recent context
    for msg in reversed(history[-20:]):
        content = _history_text(msg.get("content", ""))
        if not content:
            continue

        # Extract email address (recipient)
        if not to_addr:
            m = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", content)
            if m:
                to_addr = m.group(0)

        # Extract subject — look for "subject:" or "subject as" or quoted subject
        if not subject:
            sm = re.search(
                r"subject[:\s]+(?:as\s+)?[\"']?([^\n\"']+)[\"']?",
                content, re.IGNORECASE,
            )
            if sm:
                subject = sm.group(1).strip().strip(".,")

        # Extract body — look for "body:" or content after "body as" or large paragraph
        if not body:
            bm = re.search(
                r"body[:\s]+(?:as\s+)?[\"']?(.+?)(?:[\"']?\s*$|(?=\n\n))",
                content, re.IGNORECASE | re.DOTALL,
            )
            if bm:
                body = bm.group(1).strip()[:2000]

        # If we found all three, stop early
        if to_addr and subject and body:
            break

    # If body still empty, try to find the email compose content from assistant messages
    if not body:
        for msg in reversed(history[-20:]):
            if msg.get("role") == "assistant":
                content = _history_text(msg.get("content", ""))
                # Look for something that looks like an email body (multi-sentence paragraph)
                lines = [l.strip() for l in content.splitlines() if len(l.strip()) > 30]
                if len(lines) >= 2:
                    body = "\n".join(lines[:10])
                    break

    # Last resort: try to extract from a pending action stored in state
    if not to_addr and state.get("pending_action"):
        pending_raw = state["pending_action"].get("raw", "")
        tc = _parse_tool_call(pending_raw)
        if tc and isinstance(tc.get("args"), dict):
            args = tc["args"]
            to_addr = args.get("to", "") or to_addr
            subject = args.get("subject", "") or subject
            body = args.get("body", "") or body

    if not to_addr:
        return None

    return {
        "to": to_addr,
        "subject": subject or "(No Subject)",
        "body": body or "",
    }


def _history_text(content: str) -> str:
    """Normalize assistant/user history so context extraction ignores markdown wrappers."""
    cleaned = str(content or "")
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = cleaned.replace("`", "")
    return cleaned.strip()


# ─── Direct route (deterministic, no LLM cost) ────────────────────────────────

_CONFIRM_PATTERNS = re.compile(
    r"^(yes|yeah|yep|yup|correct|that'?s?\s+(?:correct|right|fine|good|perfect)|"
    r"ok+|okay|sure|go\s+ahead|proceed|confirm|do\s+it|"
    r"sounds?\s+good|perfect|great|alright|looks?\s+good|this\s+is\s+correct|"
    r"this\s+looks?\s+(good|correct|fine|perfect|great))[\s!.?]*$",
    re.IGNORECASE,
)


def _run_direct_route(user_input: str, mcp, state: dict[str, Any]) -> str | None:  # noqa: C901
    """Handle unambiguous email intents without LLM. Returns None to fall through."""
    lowered = user_input.lower().strip()

    # ── Pending action confirmation ──────────────────────────────────────────
    # When Gemma leaked a raw tool call and the user confirms it, execute now.
    if _CONFIRM_PATTERNS.match(lowered) and state.get("pending_action"):
        pending = state.pop("pending_action")
        tc = _parse_tool_call(pending.get("raw", ""))
        if tc:
            tool_name = str(tc.get("tool", "")).strip()
            tool_args = tc.get("args", {})
            if not isinstance(tool_args, dict):
                tool_args = {}
            return _execute(tool_name, tool_args, mcp, state)
        # Couldn't re-parse — fall through to LLM

    # ── Pending compose accumulation ─────────────────────────────────────────
    # When the user is mid-compose (pending_compose has a 'to' but is missing
    # subject/body), treat their next message as providing those missing pieces.
    pc = state.get("pending_compose") or {}
    if pc.get("to") and not (pc.get("subject") and pc.get("body")):
        # Check if this message provides subject/topic
        subj_m = re.search(
            r'\bsubject\s*(?:as\s*|[:\-])?\s*"?(?P<s>[^"]+)"?', user_input, re.IGNORECASE
        )
        body_m = re.search(
            r'\bbody\s*(?:as\s*|[:\-])?\s*"?(?P<b>.+)"?', user_input, re.IGNORECASE | re.DOTALL
        )
        # "about/regarding/for/re:/topic: X" → treat as subject/topic
        topic_m = re.search(
            r'\b(?:about|regarding|asking\s+about|re:|topic[:\s]+|for\s+(?:a\s+)?(?:request|leave|meeting|report|application|query|letter|proposal))\s*(?P<t>[^,]+)',
            user_input, re.IGNORECASE
        )
        # "from DATE to DATE" / "DATE to DATE" → date range for leave/event body
        date_range_m = re.search(
            r'\bfrom\s+(?P<start>[A-Za-z]+\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:\s+\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+(?:\s+\d{4})?)\s+'
            r'to\s+(?P<end>[A-Za-z]+\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:\s+\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+(?:\s+\d{4})?)',
            user_input, re.IGNORECASE
        )
        if subj_m:
            pc["subject"] = subj_m.group("s").strip().strip("\"'")
        elif topic_m and not pc.get("subject"):
            topic = topic_m.group("t").strip().strip("\"'.,")
            # Capitalise first letter and use as subject
            pc["subject"] = (topic[:1].upper() + topic[1:])[:80].split("\n")[0]

        if body_m:
            pc["body"] = body_m.group("b").strip().strip("\"'")
        elif date_range_m and not pc.get("body"):
            # User gave a date range as a follow-up — store as an annotation so
            # the LLM can weave it into the body.  Don't generate body here;
            # let the LLM compose it properly using the date info.
            pc["_date_range"] = f"{date_range_m.group('start')} to {date_range_m.group('end')}"

        # If we have no subject yet but have a date range, try to infer the subject
        # from the original user message in conversation history.
        if not pc.get("subject") and pc.get("_date_range"):
            for msg in reversed(state.get("conversation_history", [])[-8:]):
                if msg.get("role") == "user":
                    hist_topic_m = re.search(
                        r'\b(?:for|about|regarding)\s+(?P<t>[a-zA-Z][^,\.]+)',
                        msg.get("content", ""), re.IGNORECASE
                    )
                    if hist_topic_m:
                        t = hist_topic_m.group("t").strip()
                        pc["subject"] = (t[:1].upper() + t[1:])[:80].split("\n")[0]
                        break

        # If we now have to+subject (from any source), auto-generate body and execute
        if pc.get("to") and pc.get("subject") and not pc.get("body"):
            date_note = f" from {pc.pop('_date_range')}" if pc.get("_date_range") else ""
            # Write a professional body from the subject
            pc["body"] = (
                f"Hi,\n\nI am writing to request {pc['subject'].lower()}{date_note}. "
                f"Please let me know if you need any additional information.\n\n"
                f"Best regards"
            )
        if pc.get("to") and pc.get("subject") and pc.get("body"):
            # Clean up any temp annotations
            pc.pop("_date_range", None)
            # All fields ready — execute
            _draft_now = bool(re.search(r"\bdraft\b", lowered))
            tool = "draft_email" if _draft_now else "send_email"
            state["pending_compose"] = {}
            return _execute(tool, {"to": pc["to"], "subject": pc["subject"], "body": pc["body"]}, mcp, state)

    # ── Capture recipient for future compose (pending_compose seeding) ────────
    # If user says "send email to X" with no subject/body, start a compose context.
    # Also extract any "for X" / "about X" topic hints in the same message.
    _only_recipient = (
        re.search(r"\b(send|draft|compose|write|mail)\b", lowered)
        and bool(_extract_email_address(user_input))
        and not _parse_compose_command(user_input)
    )
    if _only_recipient:
        addr = _extract_email_address(user_input)
        if addr:
            seed: dict[str, str] = {"to": addr}
            # Try to extract a topic from the same message ("for X", "about X", etc.)
            seed_topic_m = re.search(
                r'\b(?:for\s+(?:a\s+)?(?:request|leave|meeting|report|application|query|letter|proposal|'
                r'complaint|grievance|apology|update|reminder|follow-?up|invitation|feedback|'
                r'inquiry|clarification|introduction|proposal|confirmation|approval|rejection)|'
                r'about|regarding|re:)\s+(?P<t>[^,\.\n]+)',
                user_input, re.IGNORECASE
            )
            if not seed_topic_m:
                # Broader: "for paid leave / sick leave / casual leave / etc."
                seed_topic_m = re.search(
                    r'\bfor\s+(?P<t>(?:paid|sick|casual|annual|earned|medical|maternity|paternity|'
                    r'emergency|study|sabbatical|bereavement)\s+leave[^,\.\n]*)',
                    user_input, re.IGNORECASE
                )
            if seed_topic_m:
                t = seed_topic_m.group("t").strip().strip("\"'.,")
                seed["subject"] = (t[:1].upper() + t[1:])[:80].split("\n")[0]
            state["pending_compose"] = seed
            # Don't return — let the LLM respond naturally asking for missing fields
            # But fall through without clearing so the context is available next turn

    # ── Multi-recipient initial send: "send email to a@b.com and c@d.com saying ..." ──
    _INITIAL_SEND = re.compile(
        r"\b(send|email|mail)\b.*(to\s+\w+\s+with)?\b", re.IGNORECASE
    )
    if _INITIAL_SEND.search(lowered) and any(w in lowered for w in ["send", "mail", "email"]):
        all_addrs = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", user_input)
        if len(all_addrs) >= 2:
            # Extract subject and body from the message
            subject = "(No Subject)"
            body_text = ""
            # "saying X" or "with message X" or "body X"
            for kw_pat in (r"saying\s+(.+)$", r"with\s+(?:message|body)\s+(.+)$",
                           r"body\s*[:\s]\s*(.+)$", r"message\s*[:\s]\s*(.+)$"):
                bm = re.search(kw_pat, user_input, re.IGNORECASE)
                if bm:
                    body_text = bm.group(1).strip().strip("\"'")
                    break
            # Subject from "subject ... body" pattern
            sm = re.search(r"subject\s*(?:as\s+|[:\s])\s*([^\n]+?)(?:\s+(?:body|saying|and\s+body)|\s*$)",
                           user_input, re.IGNORECASE)
            if sm:
                subject = sm.group(1).strip().strip("\"'.,")
            if not body_text:
                body_text = f"Hi {', '.join(a.split('@')[0] for a in all_addrs)},"
            results = []
            for addr in all_addrs[:5]:
                results.append(_execute("send_email",
                                        {"to": addr, "subject": subject, "body": body_text},
                                        mcp, state))
            return "\n\n".join(results)

    # ── Structured paste: "To: ... Subject: ... Body: ... send this mail" ──
    _SEND_TRIGGER = re.compile(
        r"\b(send|email|mail|dispatch)\b.*(this|it|now|please)?\s*$",
        re.IGNORECASE | re.DOTALL,
    )
    if "To:" in user_input and "Subject:" in user_input and _SEND_TRIGGER.search(user_input):
        sp = _parse_structured_email_paste(user_input)
        if sp:
            return _execute("send_email", sp, mcp, state)

    # Also handle structured paste with "draft" trigger
    if "To:" in user_input and "Subject:" in user_input and re.search(r"\bdraft\b", user_input, re.IGNORECASE):
        sp = _parse_structured_email_paste(user_input)
        if sp:
            return _execute("draft_email", sp, mcp, state)

    # ── Compose dispatcher — handles send / draft / schedule / attachment ──────
    # Detect intent FIRST, then parse fields.  Order matters:
    #   draft intent   → draft_email
    #   schedule intent → schedule_email
    #   attachment intent → send_email_with_attachment
    #   send intent    → send_email

    _composed = _parse_compose_command(user_input)

    # ── "send this file to X" shortcut — uploaded file without full compose syntax ──
    _send_file_shortcut = re.search(
        r"\b(?:send|mail|share)\s+(?:this\s+|the\s+|my\s+)?(?:file|attachment|it)\s+(?:to\s+)?",
        lowered,
    )
    if _send_file_shortcut and not _composed:
        _to_addr = _extract_email_address(user_input)
        _uploaded = state.get("last_uploaded_file")
        _uploaded_name = state.get("last_uploaded_file_name", "")
        if _to_addr and _uploaded:
            _subj = f"Attachment: {_uploaded_name}" if _uploaded_name else "File attachment"
            _body = f"Please find the attached file: {_uploaded_name}" if _uploaded_name else "Please find the attached file."
            return _execute("send_email_with_attachment", {
                "to": _to_addr,
                "subject": _subj,
                "body": _body,
                "file_path": str(_uploaded),
            }, mcp, state)

    # Is the user asking to DRAFT (not send)?
    _draft_now_pat = re.compile(
        r"\b(draft|save\s+as\s+draft|create\s+draft|keep\s+as\s+draft)\b",
        re.IGNORECASE,
    )
    _draft_now = bool(_draft_now_pat.search(lowered))

    # Is there an explicit file attachment in the parsed command?
    _has_attachment = _composed and "file_path" in _composed

    # Is there a schedule time in the parsed command?
    _has_schedule = _composed and "time" in _composed

    if _composed:
        if _draft_now and not _has_schedule:
            # "draft an email to X..."
            args = {k: _composed[k] for k in ("to", "subject", "body")}
            return _execute("draft_email", args, mcp, state)

        if _has_schedule:
            # "schedule an email... at 2026-12-01 10:00"
            args = {k: _composed[k] for k in ("to", "subject", "body", "time")}
            return _execute("schedule_email", args, mcp, state)

        if _has_attachment:
            # "send... attach the file PATH"
            fp = _composed["file_path"]
            # Resolve uploaded file if user said "attach my file" without a path
            if not fp and state.get("last_uploaded_file"):
                fp = str(state["last_uploaded_file"])
            if not fp:
                return "Please specify the file path to attach."
            args = {k: _composed[k] for k in ("to", "subject", "body")}
            args["file_path"] = fp
            return _execute("send_email_with_attachment", args, mcp, state)

        # Plain send
        if re.search(r"\b(send|mail)\b", lowered):
            args = {k: _composed[k] for k in ("to", "subject", "body")}
            return _execute("send_email", args, mcp, state)

    # ── Draft it / save as draft (follow-up, no inline content) ──
    _DRAFT_TRIGGERS = re.compile(
        r"^(draft\s+it|save\s+(it|this|the\s+email)\s*(as\s+a?\s*draft)?|"
        r"save\s+as\s+(a\s+)?draft(\s+as\s+of\s+now)?(\s+please)?|"
        r"create\s+(a\s+)?draft|save\s+it\s+as\s+(a\s+)?draft|"
        r"draft\s+and\s+save|save\s+(?:it\s+)?as\s+of\s+now|"
        r"save\s+(?:it\s+)?for\s+now|just\s+(?:save|draft)\s+it|"
        r"keep\s+(?:it\s+)?as\s+(a\s+)?draft)[\s!.?]*$",
        re.IGNORECASE,
    )
    _is_draft_intent = (
        _DRAFT_TRIGGERS.match(lowered)
        or (
            "draft" in lowered
            and ("save" in lowered or "keep" in lowered)
            and len(lowered.split()) <= 10
        )
    )
    if _is_draft_intent:
        ctx = _extract_draft_context_from_history(state)
        if ctx:
            return _execute("draft_email", ctx, mcp, state)
        return (
            "I need a bit more info to create the draft. "
            "Please tell me the recipient, subject, and body."
        )

    # ── Multi-recipient: "send to both emails" / "send them" ──
    _MULTI_SEND = re.compile(
        r"\b(send\s+(to\s+)?(both|all|them|these)|send\s+both)\b", re.IGNORECASE
    )
    if _MULTI_SEND.search(lowered):
        addrs = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", user_input)
        if not addrs:
            # Pull addresses from history
            for msg in reversed(state.get("conversation_history", [])[-20:]):
                found = re.findall(
                    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
                    msg.get("content", ""),
                )
                for a in found:
                    if a not in addrs:
                        addrs.append(a)
                if len(addrs) >= 2:
                    break
        if len(addrs) >= 2:
            # Find subject and body from history
            ctx = _extract_draft_context_from_history(state)
            if ctx:
                results = []
                for addr in addrs[:5]:  # safety cap
                    args = {**ctx, "to": addr}
                    results.append(_execute("send_email", args, mcp, state))
                return "\n\n".join(results)

    # ── "Also send same to other email / second address" ──
    _ALSO_SEND = re.compile(
        r"\b(also\s+send|send\s+(the\s+)?(same|it|this)\s+(to\s+)?(the\s+)?(other|second|another|remaining))\b",
        re.IGNORECASE,
    )
    if _ALSO_SEND.search(lowered):
        # Get last send args for subject/body
        last_args = state.get("last_send_args") or state.get("last_send_file_args")
        if last_args:
            # Find email addresses in current message first, else scan history
            new_addrs = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", user_input)
            if not new_addrs:
                last_sent_to = last_args.get("to", "")
                for msg in reversed(state.get("conversation_history", [])[-20:]):
                    found = re.findall(
                        r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
                        msg.get("content", ""),
                    )
                    for a in found:
                        if a != last_sent_to and a not in new_addrs:
                            new_addrs.append(a)
                    if new_addrs:
                        break
            if new_addrs:
                results = []
                for addr in new_addrs[:3]:
                    args = {**last_args, "to": addr}
                    results.append(_execute("send_email", args, mcp, state))
                return "\n\n".join(results)

    # ── Send from recent compose context / resend ──
    _SEND_CONFIRM_PAT = re.compile(
        r"^(send\s+it|send\s+this|send\s+email|send\s+mail|send\s+now|"
        r"send\s+the\s+mail|send\s+the\s+email|"
        r"send\s+the\s+mail\s+(now|please|now\s+please)|"
        r"send\s+the\s+email\s+(now|please|now\s+please)|"
        r"send\s+it\s+(now|please|now\s+please)|"
        r"send\s+this\s+(now|please|now\s+please)|"
        r"please\s+send\s+(it|this|the\s+mail|the\s+email)|"
        r"go\s+ahead\s+and\s+send(\s+it)?|"
        r"send\s+(it\s+)?now\s+please|yes\s+send\s+it)[\s!.?]*$",
        re.IGNORECASE,
    )
    if _SEND_CONFIRM_PAT.match(lowered):
        if state.get("last_send_file_args"):
            return _execute("send_email_with_attachment", state["last_send_file_args"], mcp, state)
        if state.get("last_send_args"):
            return _execute("send_email", state["last_send_args"], mcp, state)
        # If a draft was just created, send using the exact draft args (preserves full body)
        if state.get("last_draft_args") and isinstance(state["last_draft_args"], dict):
            draft_args = state["last_draft_args"]
            if draft_args.get("to"):
                return _execute("send_email", draft_args, mcp, state)
        ctx = _extract_draft_context_from_history(state)
        if ctx and ctx.get("to"):
            return _execute("send_email", ctx, mcp, state)
        return "No previous email to send. Please tell me who to send it to."

    # ── Reply ──
    rp = _parse_reply_command(user_input, state)
    if rp:
        return _execute("reply_email", {"message_id": rp[0], "body": rp[1]}, mcp, state)

    # ── Forward ──
    fw = _parse_forward_command(user_input, state)
    if fw:
        return _execute("forward_email", {"message_id": fw[0], "to": fw[1]}, mcp, state)

    # ── Explicit inbox reads ──
    _READ_INBOX_PATTERNS = [
        "read my emails", "read emails", "show my emails", "check my emails",
        "show inbox", "open inbox", "check inbox", "get my emails", "fetch emails",
        "list my emails", "list emails", "show me my emails", "show all emails",
        "my recent emails", "recent emails", "latest emails",
    ]
    if any(p in lowered for p in _READ_INBOX_PATTERNS):
        return _execute("get_emails", {"limit": 10}, mcp, state)

    # ── Dynamic date-aware email search ──────────────────────────────────────────
    # Resolves any date expression relative to the current system date/time.
    # Supports: today, yesterday, last N days/weeks/months, this week/month,
    #           specific dates ("10th April", "April 10 2026", "10/04/2026"), and
    #           combinations with "unread".
    # Returns (gmail_query_string | None, is_unread_filter)
    def _resolve_date_query(text: str) -> tuple[str | None, bool]:
        t = text.lower()
        now = datetime.now()
        today = now.date()
        is_unread = bool(re.search(r"\bunread\b", t))

        def _range_query(start, end=None, *, use_newer_than: int | None = None) -> str:
            prefix = "is:unread " if is_unread else ""
            if use_newer_than is not None:
                return f"{prefix}newer_than:{use_newer_than}d"
            if end is None:
                end = start + timedelta(days=1)
            return f"{prefix}after:{start.strftime('%Y/%m/%d')} before:{end.strftime('%Y/%m/%d')}"

        # ── "today" ──
        if re.search(r"\btoday\b", t):
            # newer_than:1d is more reliable than after/before for same-day timezone edge cases
            prefix = "is:unread " if is_unread else ""
            return f"{prefix}newer_than:1d", is_unread

        # ── "yesterday" ──
        if re.search(r"\byesterday\b", t):
            yesterday = today - timedelta(days=1)
            return _range_query(yesterday, today), is_unread

        # ── "last N days" / "past N days" ──
        m = re.search(r"\b(?:last|past)\s+(\d+)\s+days?\b", t)
        if m:
            n = max(1, min(int(m.group(1)), 365))
            return _range_query(None, use_newer_than=n), is_unread

        # ── "last N weeks" / "past N weeks" ──
        m = re.search(r"\b(?:last|past)\s+(\d+)\s+weeks?\b", t)
        if m:
            n = max(1, min(int(m.group(1)), 52))
            return _range_query(None, use_newer_than=n * 7), is_unread

        # ── "last N months" / "past N months" ──
        m = re.search(r"\b(?:last|past)\s+(\d+)\s+months?\b", t)
        if m:
            n = max(1, min(int(m.group(1)), 12))
            return _range_query(None, use_newer_than=n * 30), is_unread

        # ── "this week" ──
        if re.search(r"\bthis\s+week\b", t):
            return _range_query(None, use_newer_than=7), is_unread

        # ── "this month" ──
        if re.search(r"\bthis\s+month\b", t):
            start_of_month = today.replace(day=1)
            return _range_query(start_of_month, today + timedelta(days=1)), is_unread

        # ── "last week" ──
        if re.search(r"\blast\s+week\b", t):
            start_of_this_week = today - timedelta(days=today.weekday())
            start_of_last_week = start_of_this_week - timedelta(weeks=1)
            return _range_query(start_of_last_week, start_of_this_week), is_unread

        # ── "last month" ──
        if re.search(r"\blast\s+month\b", t):
            first_of_this_month = today.replace(day=1)
            last_month_end = first_of_this_month - timedelta(days=1)
            last_month_start = last_month_end.replace(day=1)
            return _range_query(last_month_start, first_of_this_month), is_unread

        # ── Specific date formats ──
        _MONTH_MAP = {
            "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
            "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
            "july": 7, "jul": 7, "august": 8, "aug": 8,
            "september": 9, "sep": 9, "sept": 9,
            "october": 10, "oct": 10, "november": 11, "nov": 11,
            "december": 12, "dec": 12,
        }
        month_names = "|".join(_MONTH_MAP)

        # "10th April 2026" / "10 April" / "10-April-2026"
        m = re.search(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/]+({month_names})[\s\-/,]*(\d{{4}})?\b",
            t, re.IGNORECASE,
        )
        if m:
            try:
                day = int(m.group(1))
                month = _MONTH_MAP[m.group(2).lower()]
                year = int(m.group(3)) if m.group(3) else today.year
                from datetime import date as _date_cls
                d = _date_cls(year, month, day)
                return _range_query(d, d + timedelta(days=1)), is_unread
            except (ValueError, KeyError):
                pass

        # "April 10, 2026" / "April 10th"
        m = re.search(
            rf"\b({month_names})[\s\-/]+(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/,]*(\d{{4}})?\b",
            t, re.IGNORECASE,
        )
        if m:
            try:
                month = _MONTH_MAP[m.group(1).lower()]
                day = int(m.group(2))
                year = int(m.group(3)) if m.group(3) else today.year
                from datetime import date as _date_cls
                d = _date_cls(year, month, day)
                return _range_query(d, d + timedelta(days=1)), is_unread
            except (ValueError, KeyError):
                pass

        # "DD/MM/YYYY" or "MM/DD/YYYY" (try DD/MM first for non-US)
        m = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b", t)
        if m:
            try:
                from datetime import date as _date_cls
                # Try DD/MM/YYYY
                d = _date_cls(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                return _range_query(d, d + timedelta(days=1)), is_unread
            except ValueError:
                try:
                    # Fallback: MM/DD/YYYY
                    d = _date_cls(int(m.group(3)), int(m.group(1)), int(m.group(2)))
                    return _range_query(d, d + timedelta(days=1)), is_unread
                except ValueError:
                    pass

        # "YYYY-MM-DD"
        m = re.search(r"\b(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})\b", t)
        if m:
            try:
                from datetime import date as _date_cls
                d = _date_cls(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                return _range_query(d, d + timedelta(days=1)), is_unread
            except ValueError:
                pass

        return None, is_unread

    # Apply dynamic date resolution when the message is about emails
    _is_email_query = any(w in lowered for w in ["email", "mail", "inbox", "messages"])

    # Context carry-over: if prior interaction fetched emails, short date-only follow-ups
    # like "give me today's" / "what about yesterday?" / "show last week" count as email queries.
    _prior_email_context = bool(state.get("last_emails") or state.get("last_email"))
    _short_followup = len(lowered.split()) <= 8  # short phrase — likely a follow-up
    _date_words = [
        "today", "yesterday", "last", "past", "this week", "this month",
        "last week", "last month", "january", "february", "march", "april",
        "may", "june", "july", "august", "september", "october", "november", "december",
        "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
    ]
    _has_date_hint = (
        any(w in lowered for w in _date_words)
        or re.search(r"\b\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b|\b\d{4}[/\-]\d{1,2}[/\-]\d{1,2}\b", lowered)
    )
    # Treat as email query if: explicitly mentions email/mail OR (prior context + date hint + short)
    _treat_as_email_query = _is_email_query or (_prior_email_context and _has_date_hint and _short_followup)

    if _treat_as_email_query and _has_date_hint:
        _date_query, _is_unread_only = _resolve_date_query(lowered)
        if _date_query:
            result = _execute("search_emails", {"query": _date_query}, mcp, state)
            return result

    # ── Unread emails (no date filter) ──
    if "unread" in lowered and any(w in lowered for w in ["email", "mail", "inbox", "messages"]):
        return _execute("get_unread_emails", {}, mcp, state)

    if "starred" in lowered and any(w in lowered for w in ["email", "mail"]):
        return _execute("get_starred_emails", {}, mcp, state)

    # ── Latest emails (list) ──
    if re.search(r"\b(read|show|get|fetch|list)\s+(my\s+)?(latest|recent|newest)\s+(emails?|mails?)\b",
                 lowered):
        return _execute("get_emails", {"limit": 10}, mcp, state)

    # ── Latest single email ──
    if any(p in lowered for p in ["latest email", "latest mail", "last email", "last mail",
                                   "most recent email", "newest email"]):
        result = mcp.execute_tool("get_emails", {"limit": 1})
        if not result.get("success"):
            return _format_result("get_emails", result, state)
        emails = result.get("result", [])
        state["last_emails"] = emails
        if emails:
            state["last_email"] = emails[0]
            return _fmt_email(emails[0], body=True)
        return "No emails found."

    # ── Ordinal lookup from last email list ──
    idx = _extract_email_index(user_input)
    if idx is not None:
        last_list = state.get("last_emails", [])
        # Auto-fetch if list is empty or index is out of range
        if not last_list or idx > len(last_list):
            fetch_limit = max(idx + 2, 10)
            fetch_result = mcp.execute_tool("get_emails", {"limit": fetch_limit})
            if fetch_result.get("success"):
                fetched = fetch_result.get("result", [])
                state["last_emails"] = fetched
                last_list = fetched
        if last_list and 1 <= idx <= len(last_list):
            target = last_list[idx - 1]
            target_id = target.get("id", "")
            if target_id:
                # Extract reply body — try quoted string first, then keyword-based
                body = ""
                # Quoted: saying "..." or with "..." (straight or curly quotes)
                qm = re.search(
                    r'(?:saying|with body|body|message|with)\s+[\u201c"\u2018\']([^\u201d"\u2019\']+)[\u201d"\u2019\']',
                    user_input, re.IGNORECASE,
                )
                if qm:
                    body = qm.group(1).strip()
                else:
                    lowered_for_reply = user_input.lower()
                    for kw in ("saying ", "with body ", "body ", "message "):
                        ki = lowered_for_reply.find(kw)
                        if ki != -1:
                            candidate = user_input[ki + len(kw):].strip().strip("\u201c\u201d\u2018\u2019\"' ")
                            if len(candidate) > 2 and not re.search(r"\b(mail|email)\b", candidate[:20], re.I):
                                body = candidate
                                break

                _is_reply_all = bool(re.search(r"\breply[\s\-]all\b", lowered))
                _is_reply = any(w in lowered for w in ["reply", "respond", "write back"])

                if _is_reply_all and body:
                    return _execute("reply_all", {"message_id": target_id, "body": body}, mcp, state)
                if _is_reply_all:
                    return _execute("reply_all", {"message_id": target_id, "body": ""}, mcp, state)
                if _is_reply and body:
                    return _execute("reply_email", {"message_id": target_id, "body": body}, mcp, state)
                if _is_reply:
                    return _format_result("draft_reply",
                                         mcp.execute_tool("draft_reply", {"email": target}), state)
                if any(w in lowered for w in ["forward"]):
                    to2 = _extract_email_address(user_input)
                    if to2:
                        return _execute("forward_email", {"message_id": target_id, "to": to2}, mcp, state)
                if any(w in lowered for w in ["summarize", "summarise", "summary"]):
                    return _format_result("summarize_email",
                                         mcp.execute_tool("summarize_email", {"email": target}), state)
                if any(w in lowered for w in ["archive"]):
                    return _execute("archive_email", {"message_id": target_id}, mcp, state)
                if any(w in lowered for w in ["trash", "delete"]):
                    return _execute("trash_email", {"message_id": target_id}, mcp, state)
                if any(w in lowered for w in ["star"]) and "unstar" not in lowered:
                    return _execute("star_email", {"message_id": target_id}, mcp, state)
                if "unstar" in lowered:
                    return _execute("unstar_email", {"message_id": target_id}, mcp, state)
                if "mark" in lowered and "unread" in lowered:
                    return _execute("mark_as_unread", {"message_id": target_id}, mcp, state)
                if "mark" in lowered and "read" in lowered:
                    return _execute("mark_as_read", {"message_id": target_id}, mcp, state)
                # add/remove label with ordinal
                add_lbl2 = re.search(r"\badd\s+label\s+[\"']?([A-Za-z0-9_\-]+)[\"']?", user_input, re.IGNORECASE)
                if add_lbl2:
                    return _execute("add_label", {"message_id": target_id, "label": add_lbl2.group(1).strip()}, mcp, state)
                rem_lbl2 = re.search(r"\b(?:remove|delete)\s+label\s+[\"']?([A-Za-z0-9_\-]+)[\"']?", user_input, re.IGNORECASE)
                if rem_lbl2:
                    return _execute("remove_label", {"message_id": target_id, "label": rem_lbl2.group(1).strip()}, mcp, state)
                # download attachment — always fetch fresh attachment list for real attachment_id
                _is_dl = re.search(r"\bdownload\b.*\battachment\b|\battachment\b.*\bdownload\b|\bdownload\s+(?:it|this|the\s+file)\b|\bdownload\s+(?:the\s+)?attachment\b", lowered)
                # get attachments (only if not a download request) — also cache + show download buttons
                if not _is_dl and re.search(r"\b(get|show|list|view)\s+(?:the\s+)?attachments?\b|\battachments?\b", lowered):
                    ar2 = mcp.execute_tool("get_attachments", {"message_id": target_id})
                    atts2 = ar2.get("result", []) if ar2.get("success") else []
                    if not atts2 or (atts2 and "info" in atts2[0]):
                        return "No attachments found on that email."
                    state["last_attachments"] = atts2
                    state["last_attachment_msg_id"] = target_id
                    lines2 = [f"**{len(atts2)} attachment(s) found:**\n"]
                    btns2 = []
                    for a2 in atts2:
                        aid2 = a2.get("attachment_id", "")
                        fn2 = a2.get("filename", "attachment")
                        lines2.append(f"• **{fn2}**  [{a2.get('mimeType','')}]  size={a2.get('size','?')}")
                        if aid2:
                            mcp.execute_tool("download_attachment", {"message_id": target_id, "attachment_id": aid2, "filename": fn2})
                            btns2.append(f"[DOWNLOAD_BUTTON|{fn2}|{aid2}]")
                    return "\n".join(lines2 + btns2)
                if _is_dl:
                    ar = mcp.execute_tool("get_attachments", {"message_id": target_id})
                    atts = ar.get("result", []) if ar.get("success") else []
                    if not atts or (atts and "info" in atts[0]):
                        return "No attachments found on that email."
                    state["last_attachments"] = atts
                    state["last_attachment_msg_id"] = target_id
                    results = []
                    for att in atts:
                        att_id = att.get("attachment_id", "")
                        filename = att.get("filename", "attachment")
                        if att_id:
                            results.append(_execute("download_attachment", {"message_id": target_id, "attachment_id": att_id, "filename": filename}, mcp, state))
                            results.append(f"[DOWNLOAD_BUTTON|{filename}|{att_id}]")
                    return "\n".join(results) if results else "No downloadable attachments found."
                # set reminder
                if re.search(r"\breminder\b|\bremind\b", lowered):
                    now2 = datetime.now()
                    rel_m2 = re.search(r'\bin\s+(\d+)\s+(minute|hour|day)s?\b', lowered)
                    if rel_m2:
                        n2, unit2 = int(rel_m2.group(1)), rel_m2.group(2)
                        delta2 = {"minute": 1, "hour": 60, "day": 1440}[unit2]
                        rt = (now2 + timedelta(minutes=n2 * delta2)).strftime("%Y-%m-%d %H:%M")
                    else:
                        rt = (now2 + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
                    return _execute("set_email_reminder", {"message_id": target_id, "time": rt}, mcp, state)
                # ── AI analysis on specific ordinal email ──
                ai_ops = [
                    (["classify", "category", "categorize", "what type"], "classify_email"),
                    (["urgent", "urgency", "how urgent", "priority"], "detect_urgency"),
                    (["action required", "need action", "requires action", "check if.*action", "requires any action"], "detect_action_required"),
                    (["sentiment", "feeling", "mood"], "sentiment_analysis"),
                    (["extract tasks", "what tasks", "to-do", "action items"], "extract_tasks"),
                    (["extract dates", "deadlines", "when is", "dates mentioned"], "extract_dates"),
                    (["extract contacts", "contact info", "contacts from"], "extract_contacts"),
                    (["links", "urls", "hyperlinks", "extract.*links", "all links"], "extract_links"),
                    (["draft.*reply", "write.*reply", "suggest.*reply", "generate.*reply"], "draft_reply"),
                    (["follow.?up", "follow up"], "generate_followup"),
                    (["auto.?reply", "auto reply", "acknowledge", "quick reply"], "auto_reply"),
                ]
                for kws, ai_tool in ai_ops:
                    if any(re.search(kw, lowered) for kw in kws):
                        return _format_result(ai_tool, mcp.execute_tool(ai_tool, {"email": target}), state)
                # Translate
                lang_m2 = re.search(r"translate\s+(?:this\s+|the\s+)?(?:email\s+)?(?:to|into)\s+([A-Za-z]+)", user_input, re.IGNORECASE)
                if lang_m2:
                    return _format_result("translate_email", mcp.execute_tool("translate_email", {"email": target, "language": lang_m2.group(1).strip()}), state)
                # Rewrite
                tone_m2 = re.search(r"rewrite\s+(?:this\s+|the\s+)?(?:email\s+)?(?:in\s+a?\s*)?([A-Za-z]+)\s+tone", user_input, re.IGNORECASE)
                if tone_m2:
                    return _format_result("rewrite_email", mcp.execute_tool("rewrite_email", {"email": target, "tone": tone_m2.group(1).strip()}), state)
                if "rewrite" in lowered:
                    return _format_result("rewrite_email", mcp.execute_tool("rewrite_email", {"email": target, "tone": "professional"}), state)
                # Default: show the email detail
                return _execute("get_email_by_id", {"message_id": target_id}, mcp, state)

    # ── By ID ──
    mid = _extract_message_id(user_input)
    if mid and any(w in lowered for w in ["show", "detail", "open", "get", "fetch", "read", "view"]):
        return _execute("get_email_by_id", {"message_id": mid}, mcp, state)

    # ── Thread ──
    tid = _extract_thread_id(user_input)
    if tid:
        return _execute("get_email_thread", {"thread_id": tid}, mcp, state)

    # ── Search by sender (with fuzzy fallback) ──
    sender_m = re.search(
        r"(?:(?:find|get|show|search|fetch)\s+(?:me\s+)?)?(?:emails?|mail)\s+from\s+[\"']?(.+?)[\"']?\s*$"
        r"|(?:find|get|show|search)\s+(?:me\s+)?(?:an?\s+)?email\s+from\s+[\"']?(.+?)[\"']?\s*$",
        user_input, re.IGNORECASE
    )
    if sender_m:
        raw_sender = (sender_m.group(1) or sender_m.group(2) or "").strip().strip("\"'")
        # Build a list of query variants to try (most specific → least specific)
        _sender_variants = []
        if "@" in raw_sender:
            _sender_variants.append(f"from:{raw_sender}")
        else:
            # Remove spaces for domain-style match, also try keyword in from:
            no_spaces = raw_sender.replace(" ", "")
            _sender_variants.append(f"from:{no_spaces}")          # thefixedincome
            _sender_variants.append(f"from:({raw_sender})")       # from:(the fixed income)
            _sender_variants.append(raw_sender)                    # plain keyword fallback
        for variant in _sender_variants:
            sr = mcp.execute_tool("search_emails", {"query": variant})
            if sr.get("success") and sr.get("result"):
                emails = sr["result"]
                state["last_emails"] = emails
                if emails:
                    state["last_email"] = emails[0]
                res = _fmt_email_list(emails)
                if any(w in lowered for w in ["last", "latest", "recent"]) and emails:
                    return _fmt_email(emails[0], body=True)
                return res
        return f"No emails found from **{raw_sender}**."

    # ── Search by topic ──
    topic_m = re.search(
        r"emails?\s+(?:about|related to|regarding|mentioning|containing)\s+(.+)$",
        user_input, re.IGNORECASE,
    )
    if topic_m:
        return _execute("search_emails", {"query": topic_m.group(1).strip().strip("\"'")}, mcp, state)

    # ── Summarise today ──
    if "today" in lowered and "summar" in lowered and any(w in lowered for w in ["email", "mail"]):
        sr = mcp.execute_tool("search_emails", {"query": "newer_than:1d"})
        if not sr.get("success"):
            return _format_result("search_emails", sr, state)
        emails = sr.get("result", [])
        state["last_emails"] = emails
        # Use compact (snippet-only) representation to stay within model context
        compact = [
            {k: e.get(k, "") for k in ("from", "subject", "date", "snippet")}
            for e in emails[:10]
        ]
        return _format_result("summarize_emails",
                               mcp.execute_tool("summarize_emails", {"emails": compact}), state)

    # ── General summarise ──
    if "summar" in lowered and any(w in lowered for w in ["email", "mail", "inbox"]):
        last = _get_last_email(state)
        if last and any(w in lowered for w in ["this", "it", "the email"]):
            return _format_result("summarize_email",
                                  mcp.execute_tool("summarize_email", {"email": last}), state)
        er = mcp.execute_tool("get_emails", {"limit": 5})
        if not er.get("success"):
            return _format_result("get_emails", er, state)
        emails = er.get("result", [])
        state["last_emails"] = emails
        compact = [
            {k: e.get(k, "") for k in ("from", "subject", "date", "snippet")}
            for e in emails
        ]
        return _format_result("summarize_emails",
                               mcp.execute_tool("summarize_emails", {"emails": compact}), state)

    # ── AI ops on last email ──
    last = _get_last_email(state)
    if last:
        op_map = [
            (["classify", "category", "categorize", "what type of email"],
             "classify_email", {"email": last}),
            (["urgent", "urgency", "how urgent", "priority"],
             "detect_urgency", {"email": last}),
            (["action required", "need action", "requires action", "do i need to"],
             "detect_action_required", {"email": last}),
            (["sentiment", "tone", "feeling", "mood"],
             "sentiment_analysis", {"email": last}),
            (["extract tasks", "what tasks", "to-do", "action items"],
             "extract_tasks", {"email": last}),
            (["extract dates", "deadlines", "when is"],
             "extract_dates", {"email": last}),
            (["extract contacts", "contact info"],
             "extract_contacts", {"email": last}),
            (["links", "urls", "hyperlinks"],
             "extract_links", {"email": last}),
            (["draft a reply", "write a reply", "draft reply", "help me reply", "suggest a reply", "generate reply"],
             "draft_reply", {"email": last}),
            (["follow up", "follow-up", "followup"],
             "generate_followup", {"email": last}),
            (["auto reply", "auto-reply", "acknowledge", "quick reply"],
             "auto_reply", {"email": last}),
        ]
        for keywords, tool_name, args in op_map:
            if any(kw in lowered for kw in keywords):
                return _format_result(tool_name, mcp.execute_tool(tool_name, args), state)

        # Translate
        lang_m = re.search(r"translate\s+(?:this\s+|the\s+)?(?:email\s+)?(?:to|into)\s+([A-Za-z]+)",
                           user_input, re.IGNORECASE)
        if lang_m:
            lang = lang_m.group(1).strip()
            return _format_result("translate_email",
                                  mcp.execute_tool("translate_email", {"email": last, "language": lang}), state)

        # Rewrite
        tone_m = re.search(r"rewrite\s+(?:this\s+|the\s+)?(?:email\s+)?(?:in\s+a?\s*)?([A-Za-z]+)\s+tone",
                           user_input, re.IGNORECASE)
        if tone_m:
            return _format_result("rewrite_email",
                                  mcp.execute_tool("rewrite_email",
                                                   {"email": last, "tone": tone_m.group(1).strip()}), state)
        if "rewrite" in lowered:
            return _format_result("rewrite_email",
                                  mcp.execute_tool("rewrite_email",
                                                   {"email": last, "tone": "professional"}), state)

    # ── Label ops ──
    if any(p in lowered for p in ["list labels", "show labels", "my labels", "all labels", "all my labels"]):
        return _execute("list_labels", {}, mcp, state)

    # "create a label called X" / "create label X" / "new label X" / "make a label X"
    create_lbl_m = re.search(
        r"\b(?:create|make|new)\s+(?:a\s+)?label\s+(?:called|named|as)?\s*[\"']?([A-Za-z0-9 _\-]+)[\"']?",
        user_input, re.IGNORECASE,
    )
    if create_lbl_m:
        return _execute("create_label", {"label_name": create_lbl_m.group(1).strip()}, mcp, state)

    # "add label X to the Nth email" / "add label X to email ID"
    add_lbl_m = re.search(
        r"\badd\s+label\s+[\"']?([A-Za-z0-9_\-]+)[\"']?\s+to\b",
        user_input, re.IGNORECASE,
    )
    if add_lbl_m:
        label_name = add_lbl_m.group(1).strip()
        # Resolve target email — ordinal or explicit ID
        idx2 = _extract_email_index(user_input)
        mid_lbl = None
        if idx2 is not None:
            last_list = state.get("last_emails", [])
            if not last_list or idx2 > len(last_list):
                fr = mcp.execute_tool("get_emails", {"limit": max(idx2 + 2, 10)})
                if fr.get("success"):
                    state["last_emails"] = fr.get("result", [])
                    last_list = state["last_emails"]
            if last_list and 1 <= idx2 <= len(last_list):
                mid_lbl = last_list[idx2 - 1].get("id", "")
        if not mid_lbl:
            mid_lbl = _extract_message_id(user_input)
        if mid_lbl:
            return _execute("add_label", {"message_id": mid_lbl, "label": label_name}, mcp, state)

    # "remove label X from the Nth email" / "remove label X from email ID"
    rem_lbl_m = re.search(
        r"\b(?:remove|delete|unset)\s+label\s+[\"']?([A-Za-z0-9_\-]+)[\"']?\s+from\b",
        user_input, re.IGNORECASE,
    )
    if rem_lbl_m:
        label_name = rem_lbl_m.group(1).strip()
        idx2 = _extract_email_index(user_input)
        mid_lbl = None
        if idx2 is not None:
            last_list = state.get("last_emails", [])
            if not last_list or idx2 > len(last_list):
                fr = mcp.execute_tool("get_emails", {"limit": max(idx2 + 2, 10)})
                if fr.get("success"):
                    state["last_emails"] = fr.get("result", [])
                    last_list = state["last_emails"]
            if last_list and 1 <= idx2 <= len(last_list):
                mid_lbl = last_list[idx2 - 1].get("id", "")
        if not mid_lbl:
            mid_lbl = _extract_message_id(user_input)
        if mid_lbl:
            return _execute("remove_label", {"message_id": mid_lbl, "label": label_name}, mcp, state)

    # ── Attachment operations (ordinal + explicit ID) ─────────────────────────
    def _resolve_email_id_from_input(text: str, s: dict) -> tuple[str | None, dict | None]:
        """Return (message_id, email_dict) by ordinal or explicit ID, auto-fetching if needed."""
        i = _extract_email_index(text)
        if i is not None:
            lst = s.get("last_emails", [])
            if not lst or i > len(lst):
                fr = mcp.execute_tool("get_emails", {"limit": max(i + 2, 10)})
                if fr.get("success"):
                    s["last_emails"] = fr.get("result", [])
                    lst = s["last_emails"]
            if lst and 1 <= i <= len(lst):
                e = lst[i - 1]
                return e.get("id", ""), e
        mid = _extract_message_id(text)
        if mid:
            last = s.get("last_email")
            if last and last.get("id") == mid:
                return mid, last
            return mid, None
        # fallback: last_email
        last = s.get("last_email")
        if last:
            return last.get("id", ""), last
        return None, None

    _is_attach_get = re.search(
        r"\b(get|show|list|find|view)\s+(?:the\s+)?attachments?\b"
        r"|\battachments?\s+(?:from|of|in)\b"
        r"|\bwhat\s+(?:are\s+)?(?:the\s+)?attachments?\b",
        lowered,
    )
    _is_attach_download = re.search(
        r"\b(download|fetch|save|get)\s+(?:the\s+)?attachment\b"
        r"|\bdownload\s+(?:it|this|the\s+file)\b",
        lowered,
    )
    _is_save_disk = re.search(
        r"\bsave\s+(?:the\s+)?attachment\s+to\b"
        r"|\bsave\s+(?:it\s+)?to\s+(?:disk|file|path|folder|downloads?)\b",
        lowered,
    )
    _is_reminder = re.search(r"\b(set|add|create)\s+(?:a\s+)?reminder\b|\bremind\s+me\b", lowered)

    if _is_attach_get and not _is_attach_download:
        mid_a, _ = _resolve_email_id_from_input(user_input, state)
        if mid_a:
            ar3 = mcp.execute_tool("get_attachments", {"message_id": mid_a})
            atts3 = ar3.get("result", []) if ar3.get("success") else []
            if not atts3 or (atts3 and "info" in atts3[0]):
                return "No attachments found on that email."
            state["last_attachments"] = atts3
            state["last_attachment_msg_id"] = mid_a
            lines3 = [f"**{len(atts3)} attachment(s) found:**\n"]
            btns3 = []
            for a3 in atts3:
                aid3 = a3.get("attachment_id", "")
                fn3 = a3.get("filename", "attachment")
                lines3.append(f"• **{fn3}**  [{a3.get('mimeType','')}]  size={a3.get('size','?')}")
                if aid3:
                    mcp.execute_tool("download_attachment", {"message_id": mid_a, "attachment_id": aid3, "filename": fn3})
                    btns3.append(f"[DOWNLOAD_BUTTON|{fn3}|{aid3}]")
            return "\n".join(lines3 + btns3)

    if _is_attach_download:
        mid_a, email_obj = _resolve_email_id_from_input(user_input, state)
        if mid_a:
            # Always call get_attachments to get the real attachment_id list
            att_res = mcp.execute_tool("get_attachments", {"message_id": mid_a})
            atts = att_res.get("result", []) if att_res.get("success") else []
            if not atts or (isinstance(atts, list) and atts and "info" in atts[0]):
                return "No attachments found on that email."
            state["last_attachments"] = atts
            state["last_attachment_msg_id"] = mid_a
            results = []
            for att in atts:
                att_id = att.get("attachment_id") or att.get("id", "")
                filename = att.get("filename", "attachment")
                if att_id:
                    r = _execute("download_attachment", {"message_id": mid_a, "attachment_id": att_id, "filename": filename}, mcp, state)
                    results.append(r)
                    # Append a special marker the UI will detect to render a download button
                    results.append(f"[DOWNLOAD_BUTTON|{filename}|{att_id}]")
            return "\n".join(results) if results else "Could not download attachment."

    if _is_save_disk:
        # Extract target path from input
        path_m = re.search(
            r'\bto\s+(?:disk\s+at\s+|path\s+|folder\s+|file\s+)?["\']?([^\s"\']+)["\']?\s*$',
            user_input, re.IGNORECASE,
        )
        path = path_m.group(1).strip() if path_m else "data/downloads"
        return _execute("save_attachment_to_disk", {"path": path}, mcp, state)

    if _is_reminder:
        mid_a, _ = _resolve_email_id_from_input(user_input, state)
        if mid_a:
            # Parse time — "in N minutes/hours" or absolute datetime
            now = datetime.now()
            rel_m = re.search(r'\bin\s+(\d+)\s+(minute|hour|day)s?\b', lowered)
            abs_m = re.search(r'\bat\s+(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})', lowered)
            if rel_m:
                n, unit = int(rel_m.group(1)), rel_m.group(2)
                delta = {"minute": 1, "hour": 60, "day": 1440}[unit]
                reminder_dt = now + timedelta(minutes=n * delta)
                reminder_time = reminder_dt.strftime("%Y-%m-%d %H:%M")
            elif abs_m:
                reminder_time = abs_m.group(1).replace("/", "-")
            else:
                reminder_time = (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
            return _execute("set_email_reminder", {"message_id": mid_a, "time": reminder_time}, mcp, state)

    # ── Message flag ops (explicit message ID only) ──
    mid2 = _extract_message_id(user_input)
    if mid2:
        flag_map = {
            ("mark as read", "mark read"): ("mark_as_read", {"message_id": mid2}),
            ("mark as unread", "mark unread"): ("mark_as_unread", {"message_id": mid2}),
            ("archive",): ("archive_email", {"message_id": mid2}),
            ("unarchive",): ("unarchive_email", {"message_id": mid2}),
            ("trash",): ("trash_email", {"message_id": mid2}),
            ("restore",): ("restore_email", {"message_id": mid2}),
            ("delete",): ("delete_email", {"message_id": mid2}),
        }
        for phrases, (tname, targs) in flag_map.items():
            if any(p in lowered for p in phrases):
                return _execute(tname, targs, mcp, state)
        if re.search(r"\bstar\b", lowered) and "unstar" not in lowered:
            return _execute("star_email", {"message_id": mid2}, mcp, state)
        if "unstar" in lowered:
            return _execute("unstar_email", {"message_id": mid2}, mcp, state)

    # ── Automation ──
    if any(p in lowered for p in ["auto label", "auto-label", "label my emails", "suggest labels"]):
        return _execute("auto_label_emails", {}, mcp, state)
    if any(p in lowered for p in ["archive promotions", "auto archive", "clean promotions"]):
        return _execute("auto_archive_promotions", {}, mcp, state)
    if any(p in lowered for p in ["auto reply rules", "suggest replies", "auto reply suggestions"]):
        return _execute("auto_reply_rules", {}, mcp, state)

    # ── Analytics ──
    if any(p in lowered for p in ["who emails me most", "frequent contacts", "top senders", "top contacts"]):
        return _execute("most_frequent_contacts", {}, mcp, state)
    if any(p in lowered for p in ["email activity", "activity summary", "email stats",
                                   "inbox summary", "how many unread"]):
        return _execute("email_activity_summary", {}, mcp, state)
    if any(p in lowered for p in ["count emails by sender"]):
        return _execute("count_emails_by_sender", {}, mcp, state)
    if any(p in lowered for p in ["audit history", "action history"]):
        return _execute("audit_email_history", {}, mcp, state)

    return None


# ─── LLM route ────────────────────────────────────────────────────────────────

_HALLUCINATION_PHRASES = re.compile(
    r"\b(i\s+have\s+(drafted|sent|created|saved|archived|forwarded|replied|deleted|composed)|"
    r"(has|have)\s+been\s+(drafted|sent|created|saved|archived|forwarded|replied|deleted)|"
    r"the\s+(draft|email)\s+(has|have|was)\s+been\s+(created|saved|sent)|"
    r"draft\s+(has|was)\s+saved|"
    r"successfully\s+(drafted|sent|created|saved)|"
    r"i('ve| have)\s+gone\s+ahead\s+and)",
    re.IGNORECASE,
)


def _llm_route(user_input: str, mcp, state: dict[str, Any]) -> str:
    """Full LLM-backed routing with tool execution loop."""
    messages = _build_llm_messages(state, user_input)

    for attempt in range(MAX_TOOL_LOOPS):
        raw = _call_llm(messages)
        if not raw:
            return "I didn't get a response. Please try again."

        tool_call = _parse_tool_call(raw)
        if tool_call is None:
            # Check for hallucination: LLM claims it did something without calling a tool
            if _HALLUCINATION_PHRASES.search(raw):
                # Force the LLM to call the actual tool instead
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": (
                        "⚠️ You described an action as done but did NOT call any tool. "
                        "You MUST respond with ONLY a JSON tool call now — no text. "
                        "Extract the to/subject/body from the conversation and call the tool immediately."
                    ),
                })
                continue  # retry with correction injected

            sanitized = _sanitize_llm_reply(raw)

            # Escape hatch: sanitization stripped <|tool_call> tokens but left
            # call:tool_name{...} artifacts — try once more to parse and execute.
            _LEFTOVER_TOOL = re.compile(r'\bcall:\s*(\w+)\s*\{|"tool"\s*:\s*"(\w+)"')
            if _LEFTOVER_TOOL.search(raw) and not _LEFTOVER_TOOL.search(sanitized):
                # We successfully sanitized — good, return clean text
                return sanitized

            if _LEFTOVER_TOOL.search(raw):
                # Parsing failed; store as pending so the user's next "yes" will execute it.
                state["pending_action"] = {"raw": raw}
                # Show the composed content to the user so they can review it,
                # but strip the raw tokens from what's displayed.
                return sanitized if sanitized else (
                    "I've composed the email. Reply **yes** or **save as draft** to save it, "
                    "or **send it** to send."
                )

            return sanitized

        tool_name = str(tool_call.get("tool", "")).strip()
        tool_args = tool_call.get("args", {})

        # Safety: redirect file tools when user is asking about email
        if tool_name in {"list_files", "read_file"} and _EMAIL_INTENT_WORDS.search(user_input):
            tool_name = "get_emails"
            tool_args = {"limit": 5}

        # Safety: LLM sometimes calls update_draft with a message_id (not a real draft_id).
        # If we have a real last_draft_id, use it; otherwise redirect to draft_email.
        if tool_name == "update_draft" and isinstance(tool_args, dict):
            given_id = tool_args.get("draft_id", "")
            real_draft_id = state.get("last_draft_id", "")
            last_email_id = (state.get("last_email") or {}).get("id", "")
            if given_id and given_id == last_email_id:
                # LLM confused message_id with draft_id
                if real_draft_id:
                    tool_args["draft_id"] = real_draft_id
                else:
                    # No saved draft — create one instead
                    ctx = state.get("last_draft_args") or _extract_draft_context_from_history(state)
                    if ctx and isinstance(tool_args.get("body"), str):
                        ctx["body"] = tool_args["body"]
                    if ctx:
                        tool_name = "draft_email"
                        tool_args = ctx

        # Inject last email for AI tools that need it
        AI_EMAIL_TOOLS = {
            "summarize_email", "classify_email", "detect_urgency",
            "detect_action_required", "sentiment_analysis", "extract_tasks",
            "extract_dates", "extract_contacts", "extract_links",
            "draft_reply", "generate_followup", "auto_reply",
            "rewrite_email", "translate_email",
        }
        if tool_name in AI_EMAIL_TOOLS and isinstance(tool_args, dict):
            if not tool_args.get("email"):
                last = _get_last_email(state)
                if last:
                    tool_args["email"] = last

        if not isinstance(tool_args, dict):
            tool_args = {}
        if tool_name == "get_emails":
            tool_args.setdefault("limit", 5)

        formatted = _execute(tool_name, tool_args, mcp, state)

        # Let the LLM narrate the result naturally (only for AI/analysis tools)
        narrated = _narrate_result(tool_name, formatted, user_input, state)

        # For multi-step reasoning, add tool result to context and loop
        # For most cases, return immediately
        return narrated

    return "I wasn't able to complete that request. Please try rephrasing."


# ─── Main entry point ─────────────────────────────────────────────────────────

def run_agent(user_input: str, mcp, state: dict[str, Any] | None = None) -> str:
    """Run the G-Assistant agent with intent detection and conversation memory.

    Flow:
      1. Initialise state (conversation history, context vars)
      2. If casual chat → respond conversationally (no tools)
      3. If clear email intent → fast direct route (no LLM cost)
      4. Otherwise → full LLM route with conversation history + tools
      5. Store exchange in conversation memory
    """
    if state is None:
        state = {}

    _init_state(state)
    user_input = user_input.strip()
    if not user_input:
        return "I'm here — what can I help you with?"

    # Add user message to history first
    _add_to_history(state, "user", user_input)

    # ── 1. Casual chat (no Gmail intent) ──
    if _is_casual_chat(user_input):
        reply = _handle_casual(user_input, state)
        _add_to_history(state, "assistant", reply)
        return reply

    # ── 2. Direct route (fast, no LLM for common patterns) ──
    direct = _run_direct_route(user_input, mcp, state)
    if direct is not None:
        _add_to_history(state, "assistant", direct)
        return direct

    # ── 3. Full LLM route (intent detection + tool use) ──
    reply = _llm_route(user_input, mcp, state)
    _add_to_history(state, "assistant", reply)
    return reply
