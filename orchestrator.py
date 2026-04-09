"""Agent orchestration loop for the Gmail MCP project."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from model import call_model


TOOL_DESCRIPTIONS = {
    "calculator": '{"a": number, "b": number, "operation": "add" | "multiply"}',
    "read_file": '{"path": "relative/or/absolute/path"}',
    "list_files": '{"directory": "relative/or/absolute/path"}',
    "get_emails": '{"limit": 5}',
    "get_unread_emails": "{}",
    "get_starred_emails": "{}",
    "search_emails": '{"query": "from:alice has:attachment"}',
    "get_emails_by_sender": '{"sender": "alice@example.com"}',
    "get_emails_by_label": '{"label": "IMPORTANT"}',
    "get_emails_by_date_range": '{"start_date": "YYYY/MM/DD", "end_date": "YYYY/MM/DD"}',
    "get_email_by_id": '{"message_id": "gmail-message-id"}',
    "get_email_thread": '{"thread_id": "gmail-thread-id"}',
    "send_email": '{"to": "recipient@example.com", "subject": "text", "body": "text"}',
    "send_email_with_attachment": '{"to": "recipient@example.com", "subject": "text", "body": "text", "file_path": "path"}',
    "summarize_emails": '{"emails": [...]}',
}


TOOLS_PROMPT = """You are an autonomous Gmail AI agent connected to a custom MCP tool server.

Available tools and argument shapes:
""" + "\n".join(
    f"- {tool_name}: {schema}" for tool_name, schema in TOOL_DESCRIPTIONS.items()
) + """

Rules:
- If you need a tool, respond with JSON only in this exact format:
  {"tool": "tool_name", "args": {...}}
- If you already have enough information, respond with plain text only.
- Never include markdown code fences around JSON.
- Never invent tool results.
- Prefer Gmail tools over file tools for email requests.
"""


def _extract_assistant_text(model_response: dict[str, Any]) -> str:
    """Safely extract assistant text from the model response."""
    choices = model_response.get("choices", [])
    if not choices:
        return "The model returned no choices."

    message = choices[0].get("message", {})
    content = message.get("content", "")

    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts).strip()

    return str(content).strip()


def _parse_tool_call(content: str) -> dict[str, Any] | None:
    """Parse a tool call from model output, tolerating fenced JSON."""
    cleaned = content.strip()
    if cleaned.startswith("```") and cleaned.endswith("```"):
        cleaned = "\n".join(cleaned.splitlines()[1:-1]).strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Tool call JSON must be an object.")
    if "tool" not in parsed:
        return None
    if "args" not in parsed:
        parsed["args"] = {}
    return parsed


def _format_email(email: dict[str, Any], include_body: bool = False) -> str:
    """Format a single email for terminal output."""
    lines = [
        f"ID: {email.get('id', '')}",
        f"From: {email.get('from', '')}",
        f"Subject: {email.get('subject', '')}",
        f"Date: {email.get('date', '')}",
        f"Snippet: {email.get('snippet', '')}",
    ]
    if include_body:
        body = email.get("body", "").strip()
        if body:
            lines.append(f"Body: {body}")
    return "\n".join(lines)


def _format_result(tool_name: str, tool_result: dict[str, Any], state: dict[str, Any]) -> str:
    """Render common tool results into readable CLI text."""
    if not tool_result.get("success"):
        return f"Error: {tool_result.get('error', 'Unknown tool error')}"

    result = tool_result.get("result")

    if tool_name in {"get_emails", "get_unread_emails", "get_starred_emails", "search_emails"}:
        emails = result if isinstance(result, list) else []
        state["last_emails"] = emails
        if emails:
            state["last_email"] = emails[0]
        if not emails:
            return "No emails found."
        return "\n\n".join(
            f"Email {index}:\n{_format_email(email)}"
            for index, email in enumerate(emails, start=1)
        )

    if tool_name == "get_email_by_id":
        if isinstance(result, dict):
            state["last_email"] = result
            return _format_email(result, include_body=True)
        return str(result)

    if tool_name == "summarize_emails":
        return str(result)

    if tool_name == "send_email" and isinstance(result, dict):
        sent_args = state.get("last_tool_args", {})
        body = ""
        if isinstance(sent_args, dict):
            body = str(sent_args.get("body", "")).strip()
        return (
            "Email sent successfully.\n"
            "\n"
            "Sent Email\n"
            f"To: {result.get('to', '')}\n"
            f"Subject: {result.get('subject', '')}\n"
            f"Message ID: {result.get('id', '')}\n"
            "\n"
            "Body:\n"
            f"{body or '(No body provided)'}"
        )

    if tool_name == "send_email_with_attachment" and isinstance(result, dict):
        sent_args = state.get("last_tool_args", {})
        body = ""
        file_path = ""
        if isinstance(sent_args, dict):
            body = str(sent_args.get("body", "")).strip()
            file_path = str(sent_args.get("file_path", "")).strip()
        return (
            "Email with attachment sent successfully.\n"
            "\n"
            "Sent Email\n"
            f"To: {result.get('to', '')}\n"
            f"Subject: {result.get('subject', '')}\n"
            f"Attachment: {file_path or '(Unknown file)'}\n"
            f"Message ID: {result.get('id', '')}\n"
            "\n"
            "Body:\n"
            f"{body or '(No body provided)'}"
        )

    if isinstance(result, list) and not result:
        return "No matching results found."

    return json.dumps(result, indent=2, ensure_ascii=True) if isinstance(result, (dict, list)) else str(result)


def _execute(tool_name: str, tool_args: dict[str, Any], mcp, state: dict[str, Any]) -> str:
    """Execute a tool and format the result."""
    result = mcp.execute_tool(tool_name, tool_args)
    if result.get("success"):
        state["last_tool"] = tool_name
        state["last_tool_args"] = tool_args
        state["last_tool_result"] = result.get("result")
        if tool_name == "send_email":
            state["last_send_args"] = dict(tool_args)
        if tool_name == "send_email_with_attachment":
            state["last_send_file_args"] = dict(tool_args)
    return _format_result(tool_name, result, state)


def _today_range() -> tuple[str, str]:
    """Return an inclusive today window for Gmail search."""
    today = datetime.now().date()
    tomorrow = today + timedelta(days=1)
    return today.strftime("%Y/%m/%d"), tomorrow.strftime("%Y/%m/%d")


def _parse_send_command(user_input: str) -> dict[str, str] | None:
    """Parse a natural-language send email request."""
    pattern = (
        r"send (?:a )?(?:mail|email) to (?P<to>\S+)"
        r"(?: with)? subject(?: as)? (?P<subject>.+?)"
        r"(?: and)? body(?: as)? (?P<body>.+)$"
    )
    match = re.search(pattern, user_input, flags=re.IGNORECASE)
    if not match:
        return None
    return {
        "to": match.group("to").strip().strip(".,"),
        "subject": match.group("subject").strip().strip("\"' "),
        "body": match.group("body").strip().strip("\"' "),
    }


def _parse_send_file_command(user_input: str) -> dict[str, str] | None:
    """Parse a natural-language send-file request."""
    pattern = (
        r"send (?:this |the |attached )?file to (?P<to>\S+)"
        r"(?: with subject(?: as)? (?P<subject>.+?))?"
        r"(?: and body(?: as)? (?P<body>.+))?$"
    )
    match = re.search(pattern, user_input, flags=re.IGNORECASE)
    if not match:
        return None
    return {
        "to": match.group("to").strip().strip(".,"),
        "subject": (match.group("subject") or "File from Gmail MCP").strip().strip("\"' "),
        "body": (match.group("body") or "Please find the attached file.").strip().strip("\"' "),
    }


def _parse_sender_search(user_input: str) -> tuple[str, dict[str, Any]] | None:
    """Parse sender/domain search requests."""
    sender_match = re.search(
        r"(?:last|latest).*(?:mail|email) from ([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9._-]+)",
        user_input,
        flags=re.IGNORECASE,
    )
    if sender_match:
        sender = sender_match.group(1).strip()
        if "@" in sender or "." in sender:
            return "search_emails", {"query": f"from:{sender}"}
        return "search_emails", {"query": sender}

    related_match = re.search(
        r"(?:mail|email).*(?:related to|about|saying something related to) (.+)$",
        user_input,
        flags=re.IGNORECASE,
    )
    if related_match:
        phrase = related_match.group(1).strip().strip("\"'")
        return "search_emails", {"query": phrase}

    return None


def _run_direct_route(user_input: str, mcp, state: dict[str, Any]) -> str | None:
    """Execute common Gmail intents without relying on the model."""
    lowered = user_input.lower().strip()

    send_file_args = _parse_send_file_command(user_input)
    if send_file_args:
        last_uploaded_file = state.get("last_uploaded_file")
        if not last_uploaded_file:
            return "Error: No uploaded file is available yet. Upload a file first, then ask me to send it."
        send_file_args["file_path"] = str(last_uploaded_file)
        return _execute("send_email_with_attachment", send_file_args, mcp, state)

    send_args = _parse_send_command(user_input)
    if send_args:
        return _execute("send_email", send_args, mcp, state)

    if lowered in {"send it", "send this", "send email", "send mail"}:
        last_send_args = state.get("last_send_args")
        if last_send_args:
            return _execute("send_email", last_send_args, mcp, state)
        last_send_file_args = state.get("last_send_file_args")
        if last_send_file_args:
            return _execute("send_email_with_attachment", last_send_file_args, mcp, state)
        return "Error: I do not have a previous send-email request to reuse."

    if any(phrase in lowered for phrase in ["latest email", "latest mail", "last email", "last mail"]):
        if any(word in lowered for word in ["detail", "details", "show", "give me", "find me"]):
            result = mcp.execute_tool("get_emails", {"limit": 1})
            if not result.get("success"):
                return _format_result("get_emails", result, state)
            emails = result.get("result", [])
            state["last_emails"] = emails
            if emails:
                state["last_email"] = emails[0]
                return _format_email(emails[0], include_body=True)
            return "No emails found."

    if any(phrase in lowered for phrase in ["read my emails", "read emails", "show my emails", "check my emails"]):
        return _execute("get_emails", {"limit": 5}, mcp, state)

    if "unread" in lowered and "email" in lowered:
        return _execute("get_unread_emails", {}, mcp, state)

    if "starred" in lowered and "email" in lowered:
        return _execute("get_starred_emails", {}, mcp, state)

    sender_route = _parse_sender_search(user_input)
    if sender_route:
        tool_name, tool_args = sender_route
        formatted = _execute(tool_name, tool_args, mcp, state)
        emails = state.get("last_emails", [])
        if emails and any(word in lowered for word in ["last", "latest"]):
            return _format_email(emails[0], include_body=True)
        if not emails and tool_name == "search_emails":
            query = str(tool_args.get("query", "")).strip()
            if query and not query.startswith("from:"):
                fallback = _execute("search_emails", {"query": f"from:{query}"}, mcp, state)
                emails = state.get("last_emails", [])
                if emails and any(word in lowered for word in ["last", "latest"]):
                    return _format_email(emails[0], include_body=True)
                return fallback
        return formatted

    if "summary" in lowered and "today" in lowered and "email" in lowered:
        start_date, end_date = _today_range()
        search_result = mcp.execute_tool(
            "search_emails",
            {"query": f"after:{start_date} before:{end_date}"},
        )
        if not search_result.get("success"):
            return _format_result("search_emails", search_result, state)
        emails = search_result.get("result", [])
        state["last_emails"] = emails
        summary_result = mcp.execute_tool("summarize_emails", {"emails": emails})
        return _format_result("summarize_emails", summary_result, state)

    if "summarize" in lowered and "email" in lowered:
        emails_result = mcp.execute_tool("get_emails", {"limit": 5})
        if not emails_result.get("success"):
            return _format_result("get_emails", emails_result, state)
        emails = emails_result.get("result", [])
        state["last_emails"] = emails
        summary_result = mcp.execute_tool("summarize_emails", {"emails": emails})
        return _format_result("summarize_emails", summary_result, state)

    return None


def _extract_message_id(user_input: str) -> str | None:
    """Try to pull a Gmail message id from the user input."""
    match = re.search(r"\bmessage[_ -]?id[: ]+([A-Za-z0-9_-]+)\b", user_input, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    return None


def run_agent(user_input: str, mcp, state: dict[str, Any] | None = None) -> str:
    """Run the agent with deterministic routing and model fallback."""
    if state is None:
        state = {}

    direct_result = _run_direct_route(user_input, mcp, state)
    if direct_result is not None:
        return direct_result

    message_id = _extract_message_id(user_input)
    if message_id and any(word in user_input.lower() for word in ["detail", "details", "show", "email"]):
        return _execute("get_email_by_id", {"message_id": message_id}, mcp, state)

    messages: list[dict[str, str]] = [
        {"role": "system", "content": TOOLS_PROMPT},
        {"role": "user", "content": user_input},
    ]

    for correction_attempt in range(2):
        try:
            model_response = call_model(messages)
            assistant_text = _extract_assistant_text(model_response)
        except Exception as exc:  # noqa: BLE001
            return f"Model call failed: {exc}"

        if not assistant_text:
            return "The model returned an empty response."

        try:
            tool_call = _parse_tool_call(assistant_text)
        except json.JSONDecodeError:
            if assistant_text.strip() in TOOL_DESCRIPTIONS:
                tool_call = {"tool": assistant_text.strip(), "args": {}}
            elif correction_attempt == 0:
                messages.append({"role": "assistant", "content": assistant_text})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Reply with either plain text or JSON only. "
                            'For tool use, the exact format is {"tool": "tool_name", "args": {...}}.'
                        ),
                    }
                )
                continue
            return assistant_text
        except Exception as exc:  # noqa: BLE001
            return f"Failed to parse model output: {exc}"

        if not tool_call:
            return assistant_text

        tool_name = str(tool_call.get("tool", "")).strip()
        tool_args = tool_call.get("args", {})
        if tool_name in {"list_files", "read_file"} and "email" in user_input.lower():
            tool_name = "get_emails"
            tool_args = {"limit": 5}

        if not isinstance(tool_args, dict):
            tool_args = {}

        if tool_name == "get_emails":
            tool_args.setdefault("limit", 5)

        return _execute(tool_name, tool_args, mcp, state)

    return "I could not determine a reliable action for that request."
