# Architecture Overview

This document explains how G-Assistant is built — how the pieces fit together, how a message flows through the system, and how to extend it.

---

## High-Level Architecture

```
User (Browser / CLI / Desktop)
         │
         ▼
   UI Layer (web.py / desktop.py)
         │  HTTP POST /api/chat
         ▼
   run_agent()  ←── orchestrator.py
         │
         ├── Direct Route (fast pattern matching, no LLM)
         │       │
         │       └── MCPServer.execute_tool()
         │               │
         │               └── Gmail API / Tools
         │
         └── LLM Route (intent → tool JSON → execution)
                 │
                 ├── _call_llm()  →  LM Studio (local)
                 │
                 └── MCPServer.execute_tool()
                         │
                         └── Gmail API / Tools
```

---

## Component Breakdown

### `app/core/config.py`
Single source of truth for all settings and file paths. Every module imports from here. Override any value with environment variables or `.env`.

### `app/core/mcp.py` — MCP Server
The Model Context Protocol server. It:
- Maintains a registry of `tool_name → function`
- `execute_tool(name, args)` calls the function and wraps result in `{"success": bool, "result": ...}`
- Tool functions can raise exceptions — MCP catches them and returns `{"success": False, "error": "..."}`

### `app/core/orchestrator.py` — Agent Brain
The largest and most complex file. It does:

1. **State management** — tracks conversation history, last viewed email, last uploaded file, drafts, etc.
2. **Direct routing** — fast regex pattern matching for common commands (no LLM needed). Examples: "show my inbox", "mark 1st email as read", "classify the 2nd email"
3. **LLM routing** — for complex or ambiguous inputs, builds a prompt with tool descriptions and conversation history, calls LM Studio, parses the tool JSON from the response, executes it
4. **Result formatting** — converts raw tool results into readable Markdown for the chat UI

Key functions:
- `run_agent(user_input, mcp, state)` — main entry point
- `_run_direct_route()` — fast path, no LLM
- `_llm_route()` — slow path with LM Studio
- `_resolve_date_query()` — dynamic date range calculator
- `_parse_compose_command()` — unified email compose parser
- `_format_tool_result()` — result → readable text
- `_enforce_payload_limit()` — prevents context overflow

### `app/integrations/gmail/core.py`
All Gmail API functions. Each function:
- Authenticates via `authenticate_gmail()`
- Calls the Gmail API
- Returns a plain Python dict/list

Key areas:
- **Auth**: `authenticate_gmail()`, token refresh
- **Read**: `get_emails()`, `search_emails()`, `get_email_by_id()`
- **Send**: `send_email()`, `send_email_with_attachment()`, `draft_email()`
- **Actions**: `mark_as_read()`, `star_email()`, `archive_email()`, `trash_email()`
- **Labels**: `list_labels()`, `create_label()`, `add_label()`, `remove_label()`
- **Attachments**: `get_attachments()`, `download_attachment()`, `save_attachment_to_disk()`
- **Scheduler**: `_scheduler_worker()`, `_ensure_scheduler_running()`, `schedule_email()`
- **AI Tools**: `classify_email()`, `summarize_email()`, `sentiment_analysis()`, etc. (these call the local LLM internally)

### `app/integrations/gmail/registry.py`
Maps tool names to functions:
```python
GMAIL_TOOLS = {
    "get_emails": get_emails,
    "send_email": send_email,
    ...
}
```

### Integration stubs (Calendar, Drive, Docs, Sheets)
Each future integration follows the exact same three-file pattern:
- `core.py` — Google API wrapper functions
- `registry.py` — `<SERVICE>_TOOLS` dict mapping tool names to functions
- `__init__.py` — module docstring with implementation instructions

When an integration is ready, one uncommented block in `app/main.py` activates it:
```python
from app.integrations.calendar.registry import CALENDAR_TOOLS
for tool_name, tool_func in CALENDAR_TOOLS.items():
    mcp.register_tool(tool_name, tool_func)
```

### `app/ui/web.py`
A minimal `ThreadingHTTPServer` that:
- Serves the static web app (`index.html`, `app.js`, `styles.css`)
- `POST /api/chat` → calls `run_agent()` → returns JSON
- `GET /api/inbox` → fetches recent emails for the sidebar
- `GET /api/email?message_id=X` → fetches a single email for the detail panel
- `POST /api/upload` → saves an uploaded file to `data/uploads/`
- `GET /api/download_attachment` → serves the cached attachment for browser download

### `app/ui/static/` — Web Frontend
Plain HTML + vanilla JS + CSS. No framework dependencies.

- `index.html` — layout: sidebar (inbox), main (chat), drawer (email detail)
- `app.js` — chat logic, inbox rendering, download button rendering (`[DOWNLOAD_BUTTON|filename|id]` markers)
- `styles.css` — dark-themed UI

---

## Request Flow: "classify the 2nd email"

```
1. User types "classify the 2nd email" → app.js POSTs to /api/chat

2. web.py receives request → calls run_agent("classify the 2nd email", mcp, state)

3. orchestrator._run_direct_route():
   - _extract_email_index("classify the 2nd email") → idx = 2
   - Looks up state["last_emails"][1] → target email object
   - Detects "classify" keyword → calls mcp.execute_tool("classify_email", {"email": target})

4. mcp.execute_tool():
   - Finds classify_email in registry
   - Calls gmail.core.classify_email(email=target)

5. gmail.core.classify_email():
   - Builds a prompt for the local LLM
   - Calls _call_llm() → LM Studio → returns "Promotional"
   - Returns {"category": "Promotional", "reason": "..."}

6. orchestrator._format_tool_result("classify_email", result):
   - Returns "Category: Promotional\nReason: ..."

7. web.py sends {"reply": "Category: Promotional\n..."} back to app.js

8. app.js renders the reply in the chat bubble
```

---

## Data Flow: Download Attachment

```
1. "download the attachment from the 1st email"
   ↓
2. orchestrator detects download intent + ordinal
   ↓
3. Calls get_attachments(message_id) → gets [{filename, attachment_id, ...}]
   ↓
4. For each attachment:
   a. Calls download_attachment(message_id, attachment_id, filename)
      → fetches binary data from Gmail API
      → saves to data/attachment_cache.json (base64 encoded)
   b. Appends marker: [DOWNLOAD_BUTTON|filename.pdf|att_id]
   ↓
5. app.js renderAgentMessage() detects the marker
   → creates <a href="/api/download_attachment" download="filename.pdf">
   ↓
6. User clicks button → GET /api/download_attachment
   → web.py reads attachment_cache.json → decodes base64
   → sends with Content-Disposition: attachment header
   ↓
7. Browser downloads the file
```

---

## Email Scheduling Flow

Gmail's API does not support native scheduling. G-Assistant implements it locally:

```
1. "schedule an email... at 2026-04-15 10:00"
   ↓
2. orchestrator parses time → calls schedule_email(to, subject, body, time)
   ↓
3. gmail.core.schedule_email():
   - Saves job to data/scheduled_emails.json
   - Ensures scheduler daemon is running
   ↓
4. _scheduler_worker() (daemon thread, polls every 30s):
   - Reads scheduled_emails.json
   - If datetime.now() >= scheduled_time:
     → calls send_email()
     → removes job from store
```

---

## Adding a New Tool

1. **Write the function** in `app/integrations/gmail/core.py` (or create a new integration file):
   ```python
   def my_new_tool(param: str) -> dict:
       ...
       return {"status": "done", "result": "..."}
   ```

2. **Register it** in `app/integrations/gmail/registry.py`:
   ```python
   GMAIL_TOOLS = {
       ...
       "my_new_tool": my_new_tool,
   }
   ```

3. **Document it** in the system prompt in `orchestrator.py` (the `SYSTEM_PROMPT` string) so the LLM knows it exists.

4. **Add a schema hint** in the `_TOOL_SCHEMAS` dict in `orchestrator.py`.

5. **Add direct routing** (optional) in `_run_direct_route()` for common phrases.

6. **Add result formatting** in `_format_tool_result()` if the raw result needs prettifying.

---

## State Object

The `state` dict persists across all turns in a session:

| Key | Type | Description |
|---|---|---|
| `conversation_history` | list | Full chat history for LLM context |
| `last_emails` | list | Most recent email list fetched |
| `last_email` | dict | Most recently opened single email |
| `last_uploaded_file` | str | Path to last uploaded file |
| `last_uploaded_file_name` | str | Filename of last uploaded file |
| `last_draft_id` | str | ID of most recently saved draft |
| `last_tool` | str | Name of last tool called |
| `last_tool_args` | dict | Args used in last tool call |
| `last_attachment_msg_id` | str | Message ID of last attachment op |

---

## Adding a New Integration (e.g. Google Calendar)

1. Create `app/integrations/calendar/core.py` with your API functions
2. Create `app/integrations/calendar/registry.py` with `CALENDAR_TOOLS = {...}`
3. In `app/main.py`, uncomment/add:
   ```python
   from app.integrations.calendar.registry import CALENDAR_TOOLS
   for tool_name, tool_func in CALENDAR_TOOLS.items():
       mcp.register_tool(tool_name, tool_func)
   ```
4. Add tool descriptions to `SYSTEM_PROMPT` in `orchestrator.py`
5. Add direct routing patterns in `_run_direct_route()`
