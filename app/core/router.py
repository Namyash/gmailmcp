"""Universal Workspace Intent Router.

Receives every user query, classifies it into a service (gmail / calendar /
drive / docs / sheets / general), and dispatches to the appropriate handler.

The Gmail handler delegates straight to the existing run_agent() orchestrator —
no changes to orchestrator.py are required.  All other handlers are LLM-powered
stubs that acknowledge the request and describe what they would do once the
integration is fully implemented.
"""

from __future__ import annotations

import re
import traceback
from abc import ABC, abstractmethod
from typing import Any, Literal

# ── Type alias ────────────────────────────────────────────────────────────────

ServiceLabel = Literal["gmail", "calendar", "drive", "docs", "sheets", "general"]

_VALID_LABELS: frozenset[str] = frozenset(
    {"gmail", "calendar", "drive", "docs", "sheets", "general"}
)

# ── Keyword patterns (checked in priority order) ──────────────────────────────
#
# Specific services are checked BEFORE the broad "gmail" vocabulary so that
# "schedule a meeting" is routed to Calendar, not Gmail.

_SERVICE_PATTERNS: dict[str, re.Pattern[str]] = {
    "calendar": re.compile(
        r"\b("
        r"calendar|event|meeting|appointment|schedule\s+a|reschedule|"
        r"invite|availability|free\s+time|busy\s+(?:slot|time)|block\s+time|"
        r"gcal|google\s+calendar|agenda|"
        r"daily\s+standup|recurring\s+event|"
        r"set\s+up\s+(a\s+)?meeting|book\s+(a\s+)?meeting|"
        r"add\s+to\s+(my\s+)?calendar|check\s+(my\s+)?calendar"
        r")\b",
        re.IGNORECASE,
    ),
    "drive": re.compile(
        r"\b("
        r"google\s+drive|my\s+drive|"
        r"upload\s+(to|a|the)|download\s+(from|a|the)|"
        r"share\s+(file|folder)|file\s+permission|"
        r"create\s+folder|move\s+(file|folder)|rename\s+(file|folder)|"
        r"delete\s+(file|folder)|drive\s+storage|drive\s+link"
        r")\b",
        re.IGNORECASE,
    ),
    "docs": re.compile(
        r"\b("
        r"google\s+docs?|"
        r"create\s+(a\s+)?(report|letter|proposal|memo|brief|essay)|"
        r"write\s+(a\s+)?(report|letter|proposal|memo|brief|essay)|"
        r"open\s+(the\s+)?doc(ument)?|edit\s+(the\s+)?(document|doc)|"
        r"append\s+to\s+(the\s+)?doc|insert\s+paragraph|"
        r"export\s+(as\s+)?(pdf|docx)|table\s+of\s+contents"
        r")\b",
        re.IGNORECASE,
    ),
    "sheets": re.compile(
        r"\b("
        r"spreadsheet|google\s+sheets?|"
        r"cell|row|column|range|formula|pivot\s+(table)?|"
        r"vlookup|hlookup|sumif|countif|"
        r"append\s+row|update\s+(cell|row|column|range)|"
        r"clear\s+(range|sheet)|create\s+spreadsheet|"
        r"chart|graph\s+data"
        r")\b",
        re.IGNORECASE,
    ),
    "gmail": re.compile(
        r"\b("
        r"email|mail|inbox|unread|starred|draft|"
        r"send\s+(an?\s+)?email|reply|forward|"
        r"subject|attachment|label|archive|trash|compose|"
        r"thread|sender|recipient|newsletter|spam|gmail"
        r")\b",
        re.IGNORECASE,
    ),
}


# ── Classification ────────────────────────────────────────────────────────────


# Calendar keywords that are strong enough to override an active Gmail context.
# Plain date words (tomorrow, monday, april 15) are NOT included — those appear
# naturally in email composition and must NOT pull the user into Calendar.
_CALENDAR_EXPLICIT = re.compile(
    r"\b(calendar|gcal|google\s+calendar|create\s+(an?\s+)?event|new\s+event|"
    r"book\s+(a\s+)?meeting|schedule\s+a\s+meeting|set\s+up\s+(a\s+)?meeting|"
    r"arrange\s+(a\s+)?meeting|plan\s+(a\s+)?meeting|"
    r"find\s+free\s+(time|slot)|check\s+(my\s+)?availability|"
    r"add\s+to\s+(my\s+)?calendar|event\s+invite|block\s+(my\s+)?calendar)\b",
    re.IGNORECASE,
)

# Signals that Gmail is the active context in state
_EMAIL_HISTORY_SIGNALS = re.compile(
    r"\b(email|send|draft|subject|inbox|recipient|reply|forward|compose|"
    r"wrote|writing|message|mail|attachment)\b",
    re.IGNORECASE,
)


def _has_active_gmail_context(state: dict[str, Any]) -> bool:
    """Return True when state shows an ongoing Gmail conversation or compose.

    Checks multiple signals in priority order:
      1. _last_service tracker set by the router
      2. pending_compose dict has any fields (non-empty)
      3. last_send_args / last_draft_args / last_email / last_emails
      4. Any conversation history exists (at least 2 messages = 1 full turn)
    """
    # Primary signal: router set this explicitly after last successful routing
    if state.get("_last_service") == "gmail":
        return True

    # pending_compose with at least one key (non-empty dict check)
    pc = state.get("pending_compose")
    if isinstance(pc, dict) and len(pc) > 0:
        return True

    # Prior send/draft/email lookups
    if state.get("last_send_args") or state.get("last_draft_args"):
        return True
    if state.get("last_email") or state.get("last_emails"):
        return True

    # Any established Gmail conversation (>= 1 full turn of history)
    history = state.get("conversation_history", [])
    if len(history) >= 2:
        # The first user message is almost always a Gmail request in this app;
        # if we have history it means Gmail already started the conversation.
        return True

    return False


def classify(query: str, state: dict[str, Any] | None = None) -> ServiceLabel:
    """Classify a user query into a workspace service.

    Algorithm (GOD-level context-sticky routing):
      1. Empty / whitespace → "general"
      2. Read _last_service + conversation history from state
      3. If we are mid-conversation with a known service:
           a. Check for EXPLICIT vocabulary of a DIFFERENT service → switch
           b. Otherwise → STAY in the current service
         This handles: date follow-ups, clarifying questions, pronouns ("it",
         "them", "those"), short replies like "yes", "ok", "from X to Y", etc.
      4. Fresh conversation (no history) → keyword pattern matching
      5. Nothing matched → LLM fallback WITH conversation context
      6. LLM fails → "general" → Gmail agent handles it
    """
    stripped = query.strip()
    if not stripped:
        return "general"

    _state = state or {}
    last_service: str = _state.get("_last_service", "") or ""
    history = _state.get("conversation_history", [])
    has_history = len(history) >= 2  # at least 1 full user+assistant exchange

    # ── Sticky mid-conversation routing ──────────────────────────────────────
    # Once a service conversation is active, only switch on EXPLICIT vocabulary.
    # All ambiguous queries (dates, follow-ups, short replies, pronouns) stay.
    if last_service and has_history:
        # Drive / Docs / Sheets are unmistakable; always safe to switch
        for svc in ("drive", "docs", "sheets"):
            if _SERVICE_PATTERNS[svc].search(stripped):
                return svc  # type: ignore[return-value]

        if last_service == "gmail":
            # Only leave Gmail for a strict calendar-specific phrase or a
            # very clear non-Gmail keyword. Date words like "15th", "April",
            # "tomorrow" are NOT sufficient — they appear in email drafting.
            if _CALENDAR_EXPLICIT.search(stripped):
                return "calendar"
            # Everything else — follow-ups, dates, "yes/no", "from X to Y" — stays Gmail
            return "gmail"

        if last_service == "calendar":
            # Switch back to Gmail only on explicit email vocabulary
            if _SERVICE_PATTERNS["gmail"].search(stripped):
                return "gmail"
            if _CALENDAR_EXPLICIT.search(stripped) or _SERVICE_PATTERNS["calendar"].search(stripped):
                return "calendar"
            # Short/ambiguous reply in an ongoing Calendar conversation → stay
            return "calendar"

        # drive / docs / sheets: stay unless explicit switch
        if _SERVICE_PATTERNS["gmail"].search(stripped):
            return "gmail"
        if _CALENDAR_EXPLICIT.search(stripped):
            return "calendar"
        if _SERVICE_PATTERNS.get(last_service, re.compile("(?!)"
                                                           )).search(stripped):
            return last_service  # type: ignore[return-value]
        # Ambiguous follow-up → stay in current service
        return last_service  # type: ignore[return-value]

    # ── Context from state signals even without _last_service ────────────────
    # (first turn of a new session that already has compose/email state)
    if _has_active_gmail_context(_state):
        for svc in ("drive", "docs", "sheets"):
            if _SERVICE_PATTERNS[svc].search(stripped):
                return svc  # type: ignore[return-value]
        if _CALENDAR_EXPLICIT.search(stripped):
            return "calendar"
        return "gmail"

    # ── Fresh conversation: keyword classification ────────────────────────────
    for service, pattern in _SERVICE_PATTERNS.items():
        if pattern.search(stripped):
            return service  # type: ignore[return-value]

    # ── LLM fallback with conversation context ────────────────────────────────
    return _classify_with_llm(stripped, _state)


def _classify_with_llm(query: str, state: dict[str, Any] | None = None) -> ServiceLabel:
    """One-shot LLM classification — only reached when keyword patterns don't fire.

    Passes recent conversation history as context so the LLM can correctly
    classify ambiguous follow-ups like "from apr 15th to apr 17th" within an
    email-drafting conversation.
    """
    try:
        from app.core.llm_client import call_model  # noqa: PLC0415

        # Build context block from recent history
        context_block = ""
        if state:
            history = state.get("conversation_history", [])[-6:]  # last 3 turns
            if history:
                lines: list[str] = []
                for msg in history:
                    role = "User" if msg.get("role") == "user" else "Assistant"
                    text = msg.get("content", "")[:300]
                    lines.append(f"{role}: {text}")
                context_block = "Recent conversation:\n" + "\n".join(lines) + "\n\n"

        prompt = (
            "Classify which Google Workspace service the following request belongs to.\n"
            "If the conversation context shows an ongoing Gmail/email task, "
            "treat the request as 'gmail' even if it mentions dates or times.\n"
            "Reply with ONLY one word — no punctuation, no explanation:\n"
            "gmail, calendar, drive, docs, sheets, or general\n\n"
            + context_block
            + f"Current request: {query[:300]}"
        )
        resp = call_model(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a workspace intent classifier. "
                        "Use the conversation context to resolve ambiguous requests. "
                        "Reply with exactly one word from: gmail, calendar, drive, docs, sheets, general."
                    ),
                },
                {"role": "user", "content": prompt},
            ]
        )
        label = (
            resp.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
            .lower()
        )
        # Strip punctuation that some models add
        label = re.sub(r"[^a-z]", "", label)
        if label in _VALID_LABELS:
            return label  # type: ignore[return-value]
    except Exception:
        pass
    return "general"


# ── Base handler ──────────────────────────────────────────────────────────────


class BaseServiceHandler(ABC):
    """Contract that every service handler must implement."""

    service_name: str  # class-level label, also used as state namespace key

    @abstractmethod
    def handle(self, query: str, mcp: Any, state: dict[str, Any]) -> str:
        """Process *query* and return a plain-text / markdown reply."""
        ...

    def _service_state(self, state: dict[str, Any]) -> dict[str, Any]:
        """Return the namespaced sub-dict for this service.

        Creates the sub-dict on first access so the handler never has to
        check for its existence explicitly.
        """
        key = self.service_name
        if key not in state or not isinstance(state[key], dict):
            state[key] = {}
        return state[key]  # type: ignore[return-value]

    def _append_history(
        self,
        service_state: dict[str, Any],
        user_text: str,
        assistant_text: str,
        max_turns: int = 20,
    ) -> None:
        """Append a user/assistant turn to the service-scoped history."""
        history: list[dict[str, str]] = service_state.setdefault(
            "conversation_history", []
        )
        history.append({"role": "user",      "content": user_text[:800]})
        history.append({"role": "assistant",  "content": assistant_text[:800]})
        if len(history) > max_turns * 2:
            service_state["conversation_history"] = history[-(max_turns * 2):]


# ── Gmail handler ─────────────────────────────────────────────────────────────


class GmailHandler(BaseServiceHandler):
    """Thin wrapper around the existing Gmail orchestrator.

    Passes the FULL state dict (not a sub-dict) so every flat key the
    Gmail orchestrator relies on (last_email, conversation_history, …)
    continues to work without any changes.
    """

    service_name = "gmail"

    def handle(self, query: str, mcp: Any, state: dict[str, Any]) -> str:
        from app.core.orchestrator import run_agent  # noqa: PLC0415

        return run_agent(query, mcp, state)


# ── Stub handler base ─────────────────────────────────────────────────────────


class _StubHandler(BaseServiceHandler):
    """Shared implementation for not-yet-connected workspace services.

    Sub-classes only need to set ``service_name``, ``_display_name``,
    and ``_tool_hints``.
    """

    _display_name: str   # human-readable, e.g. "Google Calendar"
    _tool_hints: str     # bullet-list of planned tools shown in the LLM prompt

    def handle(self, query: str, mcp: Any, state: dict[str, Any]) -> str:
        svc_state = self._service_state(state)
        history: list[dict[str, str]] = svc_state.setdefault(
            "conversation_history", []
        )

        system_prompt = (
            f"You are G-Assistant, an AI helper for Google Workspace.\n"
            f"{self._display_name} integration is coming soon and cannot execute "
            f"actions yet. When the user asks about {self._display_name}:\n"
            f"1. Warmly acknowledge exactly what they want to do.\n"
            f"2. Describe the specific steps you WOULD take once the integration "
            f"is live (reference the planned tools below).\n"
            f"3. If part of the task could be done via Gmail today, mention that.\n"
            f"4. Never say 'I can't help' — always show intent and enthusiasm.\n"
            f"Keep replies concise (3-5 sentences max).\n\n"
            f"Planned {self._display_name} tools:\n{self._tool_hints}"
        )

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        messages.extend(history[-12:])  # last 6 turns
        messages.append({"role": "user", "content": query})

        reply = self._call_llm(messages, query)
        self._append_history(svc_state, query, reply)
        return reply

    def _call_llm(
        self, messages: list[dict[str, str]], original_query: str
    ) -> str:
        try:
            from app.core.llm_client import call_model  # noqa: PLC0415

            resp = call_model(messages)
            text = (
                resp.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
            return text or self._fallback(original_query)
        except Exception:
            return self._fallback(original_query)

    def _fallback(self, query: str) -> str:
        return (
            f"{self._display_name} integration is coming soon!\n\n"
            f"I understood you want to: **{query}**\n\n"
            f"Once {self._display_name} is connected I'll be able to handle this "
            f"directly. Stay tuned!"
        )


# ── Calendar handler ──────────────────────────────────────────────────────────


class CalendarHandler(_StubHandler):
    service_name   = "calendar"
    _display_name  = "Google Calendar"
    _tool_hints    = (
        "• list_events(calendar_id, time_min, time_max)\n"
        "• get_event(calendar_id, event_id)\n"
        "• create_event(summary, start, end, attendees, description, location)\n"
        "• update_event(event_id, **fields)\n"
        "• delete_event(calendar_id, event_id)\n"
        "• find_free_slots(attendees, duration_minutes, time_min, time_max)\n"
        "• list_calendars()\n"
    )


# ── Drive handler ─────────────────────────────────────────────────────────────


class DriveHandler(_StubHandler):
    service_name   = "drive"
    _display_name  = "Google Drive"
    _tool_hints    = (
        "• list_files(folder_id, query, page_size)\n"
        "• get_file(file_id)\n"
        "• upload_file(local_path, parent_folder_id, mime_type)\n"
        "• download_file(file_id, destination_path)\n"
        "• create_folder(name, parent_folder_id)\n"
        "• share_file(file_id, email, role)\n"
        "• delete_file(file_id)\n"
        "• move_file(file_id, new_parent_id)\n"
        "• copy_file(file_id, new_name)\n"
    )


# ── Docs handler ──────────────────────────────────────────────────────────────


class DocsHandler(_StubHandler):
    service_name   = "docs"
    _display_name  = "Google Docs"
    _tool_hints    = (
        "• list_documents(query)\n"
        "• get_document(document_id)\n"
        "• create_document(title, body_text)\n"
        "• append_text(document_id, text)\n"
        "• update_paragraph(document_id, paragraph_index, new_text)\n"
        "• delete_paragraph(document_id, paragraph_index)\n"
        "• export_as_pdf(document_id, destination_path)\n"
        "• insert_table(document_id, rows, columns)\n"
    )


# ── Sheets handler ────────────────────────────────────────────────────────────


class SheetsHandler(_StubHandler):
    service_name   = "sheets"
    _display_name  = "Google Sheets"
    _tool_hints    = (
        "• list_spreadsheets(query)\n"
        "• get_values(spreadsheet_id, range)\n"
        "• update_values(spreadsheet_id, range, values)\n"
        "• append_row(spreadsheet_id, sheet_name, row_data)\n"
        "• clear_range(spreadsheet_id, range)\n"
        "• create_spreadsheet(title)\n"
        "• add_sheet(spreadsheet_id, sheet_name)\n"
        "• delete_sheet(spreadsheet_id, sheet_id)\n"
    )


# ── WorkspaceRouter ───────────────────────────────────────────────────────────


class WorkspaceRouter:
    """Top-level router: classify every query and dispatch to the right handler.

    Usage::

        router = WorkspaceRouter()
        reply, service = router.route_query(user_input, mcp, state)
    """

    def __init__(self) -> None:
        gmail = GmailHandler()
        self._handlers: dict[str, BaseServiceHandler] = {
            "gmail":    gmail,
            "calendar": CalendarHandler(),
            "drive":    DriveHandler(),
            "docs":     DocsHandler(),
            "sheets":   SheetsHandler(),
            "general":  gmail,   # ambiguous queries fall back to Gmail agent
        }

    def route_query(
        self,
        query: str,
        mcp: Any,
        state: dict[str, Any],
    ) -> tuple[str, ServiceLabel]:
        """Classify *query*, run the matching handler, return (reply, service).

        Tracks the service in ``state["_last_service"]`` after every successful
        response so that subsequent follow-up messages can be routed correctly
        without re-classification (prevents mid-conversation misfires).

        This method never raises — all exceptions are caught and a friendly
        fallback message is returned instead.
        """
        service = classify(query, state)
        handler = self._handlers[service]

        try:
            reply = handler.handle(query, mcp, state)
            # ── Persist the service label for context-sticky routing ──────────
            # Skipping "general" — it falls back to Gmail and we want _last_service
            # to reflect the actual handler used, not the ambiguous "general" label.
            effective = "gmail" if service == "general" else service
            state["_last_service"] = effective
        except Exception:
            print(
                f"[Router] Handler '{service}' raised an exception:\n"
                f"{traceback.format_exc()}"
            )
            # Attempt graceful fallback to Gmail agent
            try:
                reply   = self._handlers["gmail"].handle(query, mcp, state)
                service = "gmail"  # type: ignore[assignment]
                state["_last_service"] = "gmail"
            except Exception:
                reply = (
                    "I encountered an unexpected error. "
                    "Please check the terminal for details and try again."
                )

        return reply, service  # type: ignore[return-value]
