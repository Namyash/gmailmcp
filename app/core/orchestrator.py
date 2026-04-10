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
1. If the user says "write the body yourself" or "you decide" → compose a professional body and call the tool.
2. If the user says "draft it", "save it", "send it", "do it" → extract to/subject/body from history and call the tool.
3. If the user says "send to both emails" → call send_email TWICE (once per recipient).
4. If the user says "apply for the job" / "write a job application email" → compose it and send/draft it.
5. NEVER say "I cannot send emails" or "I don't have authorization" — you have full tool access.
6. NEVER ask "should I proceed?" — just proceed unless the action is destructive (delete/trash).
7. NEVER say "I have drafted / sent / created" unless you have JUST called the tool JSON.
8. When the user gives you a recipient + asks to compose — write the email body YOURSELF and call the tool.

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


_MAX_HISTORY_MSG_CHARS = 1500  # cap any single message stored in history


def _trim_for_history(content: str) -> str:
    """Truncate a message so the rolling history doesn't overflow the model context."""
    if len(content) <= _MAX_HISTORY_MSG_CHARS:
        return content
    return content[:_MAX_HISTORY_MSG_CHARS] + "\n…[truncated for context]"


def _add_to_history(state: dict[str, Any], role: str, content: str) -> None:
    """Append a message to the conversation history, trimming old messages."""
    state["conversation_history"].append({"role": role, "content": _trim_for_history(content)})
    # Keep a rolling window
    if len(state["conversation_history"]) > CONTEXT_WINDOW:
        state["conversation_history"] = state["conversation_history"][-CONTEXT_WINDOW:]


def _build_llm_messages(state: dict[str, Any], user_input: str) -> list[dict[str, str]]:
    """Build the full message list for the LLM including system prompt and history."""
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
    ]

    # Inject current email context so the LLM can reference "last email"
    last = _get_last_email(state)
    if last:
        ctx = {k: last.get(k, "") for k in
               ("id", "thread_id", "from", "to", "subject", "date", "snippet", "body")}
        messages.append({
            "role": "system",
            "content": (
                f"[Context] Most recently fetched email:\n{json.dumps(ctx, indent=2)}\n"
                "The user may refer to this as 'this email', 'last email', 'it', etc."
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
    # (it was already added to history before this call, so pop it then re-add)
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] = user_input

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
    snippet = email.get("snippet", "").strip()
    if snippet and not body:
        lines.append(f"   **Preview:** {snippet}")
    if body:
        b = email.get("body", "").strip()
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
        return f"❌ Error: {tool_result.get('error', 'Unknown error')}"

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


def _parse_send_command(text: str) -> dict[str, str] | None:
    email = _extract_email_address(text)
    if not email:
        return None

    if not re.search(r"\b(send|mail|email|write)\b", text, re.IGNORECASE):
        return None

    subject_match = re.search(
        r"subject(?:\s+as)?\s+(?P<subject>.+?)(?=\s+(?:and\s+)?(?:body|message|saying)\b|$)",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    body_match = re.search(
        r"(?:\b(?:body|message)(?:\s+as)?\s+|(?:\bsaying\s+))(?P<body>.+)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )

    if subject_match and body_match:
        return {
            "to": email.strip().strip(".,"),
            "subject": subject_match.group("subject").strip().strip("\"' "),
            "body": body_match.group("body").strip().strip("\"' "),
        }

    m = re.search(
        r"send\s+(?:an?\s+)?(?:mail|email)\s+to\s+(?P<to>\S+)"
        r"(?:\s+with)?\s+subject(?:\s+as)?\s+(?P<subject>.+?)"
        r"(?:\s+and)?\s+body(?:\s+as)?\s+(?P<body>.+)$",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return None
    return {
        "to": m.group("to").strip().strip(".,"),
        "subject": m.group("subject").strip().strip("\"' "),
        "body": m.group("body").strip().strip("\"' "),
    }


def _parse_send_file_command(text: str) -> dict[str, str] | None:
    pattern = (
        r"send\s+(?:this\s+|the\s+|attached\s+)?file\s+to\s+(?P<to>\S+)"
        r"(?:\s+with\s+subject(?:\s+as)?\s+(?P<subject>[^,]+?))?"
        r"(?:\s+(?:and\s+)?body(?:\s+as)?\s+(?P<body>.+))?$"
    )
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    return {
        "to": m.group("to").strip().strip(".,"),
        "subject": (m.group("subject") or "File from G-Assistant").strip().strip("\"' "),
        "body": (m.group("body") or "Please find the attached file.").strip().strip("\"' "),
    }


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


def _is_casual_chat(text: str) -> bool:
    """Return True if the input is pure casual conversation with no email intent."""
    stripped = text.strip()
    if _CASUAL_PATTERNS.match(stripped):
        return True
    # Short inputs with no email keywords are probably casual
    if len(stripped.split()) <= 3 and not _EMAIL_INTENT_WORDS.search(stripped):
        return True
    return False


def _handle_casual(user_input: str, state: dict[str, Any]) -> str:
    """Handle casual/chit-chat inputs using the LLM with conversation context."""
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                f"You are {AGENT_NAME}, a friendly AI workspace assistant. "
                "Respond naturally and warmly to the user's message. "
                "You specialise in Gmail and Google Workspace. "
                "If the user asks what you can do, mention email tasks like reading, "
                "sending, summarising, classifying emails, and more. "
                "Keep responses concise and friendly."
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

def _run_direct_route(user_input: str, mcp, state: dict[str, Any]) -> str | None:  # noqa: C901
    """Handle unambiguous email intents without LLM. Returns None to fall through."""
    lowered = user_input.lower().strip()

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

    # ── File send ──
    sf = _parse_send_file_command(user_input)
    if sf:
        lf = state.get("last_uploaded_file")
        if not lf:
            return "No uploaded file available. Please upload a file first, then ask me to send it."
        sf["file_path"] = str(lf)
        return _execute("send_email_with_attachment", sf, mcp, state)

    # ── Send email ──
    se = _parse_send_command(user_input)
    if se:
        return _execute("send_email", se, mcp, state)

    # ── Draft it / save as draft ──
    _DRAFT_TRIGGERS = re.compile(
        r"^(draft\s+it|save\s+(it|this|the\s+email)\s*(as\s+a?\s*draft)?|"
        r"save\s+as\s+(a\s+)?draft|create\s+(a\s+)?draft|"
        r"save\s+it\s+as\s+(a\s+)?draft|draft\s+and\s+save)[\s!.?]*$",
        re.IGNORECASE,
    )
    if _DRAFT_TRIGGERS.match(lowered):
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
    send_confirm_patterns = {
        "send it", "send this", "send email", "send mail", "send now",
        "send the mail", "send the email", "send the mail please", "send the email please",
        "please send it", "please send the mail", "please send the email",
    }
    if lowered in send_confirm_patterns:
        if state.get("last_send_file_args"):
            return _execute("send_email_with_attachment", state["last_send_file_args"], mcp, state)
        if state.get("last_send_args"):
            return _execute("send_email", state["last_send_args"], mcp, state)
        ctx = _extract_draft_context_from_history(state)
        if ctx and ctx.get("to"):
            return _execute("send_email", ctx, mcp, state)
        return "No previous send request to resend."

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

    # "today's emails" / "emails of today" / "read my today's emails"
    if re.search(r"\btoday'?s?\s+(?:emails?|mails?)\b|\bemails?\s+(?:of|from)\s+today\b"
                 r"|\bread\s+my\s+today'?s?\b", lowered):
        start, end = _today_range()
        return _execute("search_emails",
                        {"query": f"after:{start} before:{end}"}, mcp, state)

    if "unread" in lowered and any(w in lowered for w in ["email", "mail", "inbox", "messages"]):
        # "unread of today" / "today's unread"
        if "today" in lowered:
            start, end = _today_range()
            return _execute("search_emails",
                            {"query": f"is:unread after:{start} before:{end}"}, mcp, state)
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
        if last_list and 1 <= idx <= len(last_list):
            target = last_list[idx - 1]
            target_id = target.get("id", "")
            if target_id:
                # "reply to the Nth email saying ..."
                lowered_for_reply = user_input.lower()
                body = ""
                for kw in ("saying ", "with body ", "body ", "message ", "with ", "reply "):
                    ki = lowered_for_reply.find(kw)
                    if ki != -1:
                        candidate = user_input[ki + len(kw):].strip().strip("\"' ")
                        if len(candidate) > 2 and not re.search(r"\b(mail|email)\b", candidate[:20], re.I):
                            body = candidate
                            break
                if any(w in lowered for w in ["reply", "respond", "write back"]) and body:
                    return _execute("reply_email", {"message_id": target_id, "body": body}, mcp, state)
                if any(w in lowered for w in ["reply", "draft reply", "draft a reply"]):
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
        start, end = _today_range()
        sr = mcp.execute_tool("search_emails", {"query": f"after:{start} before:{end}"})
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
    if any(p in lowered for p in ["list labels", "show labels", "my labels"]):
        return _execute("list_labels", {}, mcp, state)

    lbl_m = re.search(r"(?:create|new|add)\s+label\s+[\"']?([A-Za-z0-9 _\-]+)[\"']?",
                      user_input, re.IGNORECASE)
    if lbl_m:
        return _execute("create_label", {"label_name": lbl_m.group(1).strip()}, mcp, state)

    # ── Message flag ops ──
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
            ("attachment",): ("get_attachments", {"message_id": mid2}),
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
            # Plain text answer — sanitize any leaked model tokens then return
            return _sanitize_llm_reply(raw)

        tool_name = str(tool_call.get("tool", "")).strip()
        tool_args = tool_call.get("args", {})

        # Safety: redirect file tools when user is asking about email
        if tool_name in {"list_files", "read_file"} and _EMAIL_INTENT_WORDS.search(user_input):
            tool_name = "get_emails"
            tool_args = {"limit": 5}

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
