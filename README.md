# G-Assistant — Local AI Gmail Agent (MCP)

> A fully local, privacy-first AI assistant for Gmail built on the **Model Context Protocol (MCP)**.  
> Powered by a local LLM via [LM Studio](https://lmstudio.ai) — no data ever leaves your machine.

---

## What Is This?

G-Assistant is an intelligent email agent that connects your Gmail inbox to a local language model. You chat with it in plain English and it reads, sends, summarises, classifies, and manages your emails — all through a clean browser UI or a desktop app.

**Everything runs locally.** Your emails and credentials never touch any cloud AI service.

---

## Features

### Email Management
- Read inbox, unread, starred, and searched emails
- Fetch emails by date, sender, label, or keyword
- Get full email threads and individual messages
- Mark as read/unread, star/unstar, archive, trash, restore

### Send & Compose
- Send plain emails
- Send emails with file attachments
- Draft and save emails
- Reply, reply-all, and forward
- Schedule emails to send at a future time

### AI Analysis (Local LLM)
- Summarise individual emails or your whole inbox
- Classify emails (work, personal, spam, promo, etc.)
- Detect urgency and required actions
- Sentiment analysis
- Extract tasks, dates, contacts, and links
- Draft replies, follow-ups, and auto-replies
- Rewrite emails in formal, casual, or friendly tone
- Translate emails to any language

### Labels & Organisation
- List, create labels
- Add or remove labels from emails
- Auto-label emails
- Auto-archive promotions

### Attachments
- List attachments on any email
- Download attachments with a one-click button in the chat UI
- Save attachments to disk
- Upload local files and send them as email attachments

### Reminders & Scheduling
- Set reminders on specific emails
- Schedule emails with local persistent scheduler (no Gmail API dependency)

### Analytics
- Count emails by sender
- Email activity summary
- Most frequent contacts
- Full audit history of all actions taken

---

## Project Structure

```
gmailmcp/
├── app/
│   ├── core/
│   │   ├── config.py          # All settings, paths, and OAuth scopes
│   │   ├── llm_client.py      # LM Studio HTTP client
│   │   ├── mcp.py             # MCP server — tool registration & dispatch
│   │   └── orchestrator.py    # Agent brain — intent routing + LLM interaction
│   │
│   ├── integrations/          # One sub-package per Google service
│   │   ├── gmail/             # ✅ Active
│   │   │   ├── core.py        # All Gmail API functions
│   │   │   ├── ai.py          # LLM-powered email analysis tools
│   │   │   └── registry.py    # Tool name → function mapping
│   │   ├── calendar/          # 🔜 Coming soon
│   │   │   ├── core.py        # Calendar API wrapper (stub)
│   │   │   └── registry.py    # CALENDAR_TOOLS dict (stub)
│   │   ├── drive/             # 🔜 Coming soon
│   │   │   ├── core.py        # Drive API wrapper (stub)
│   │   │   └── registry.py    # DRIVE_TOOLS dict (stub)
│   │   ├── docs/              # 🔜 Coming soon
│   │   │   ├── core.py        # Docs API wrapper (stub)
│   │   │   └── registry.py    # DOCS_TOOLS dict (stub)
│   │   └── sheets/            # 🔜 Coming soon
│   │       ├── core.py        # Sheets API wrapper (stub)
│   │       └── registry.py    # SHEETS_TOOLS dict (stub)
│   │
│   ├── tools/
│   │   ├── calculator.py      # Built-in calculator tool
│   │   └── filesystem.py      # File read/list tools
│   │
│   ├── ui/
│   │   ├── web.py             # Browser UI server (default)
│   │   ├── desktop.py         # Tkinter desktop UI
│   │   └── static/
│   │       ├── index.html
│   │       ├── assets/app.js
│   │       └── assets/styles.css
│   │
│   └── main.py                # Entry point — registers all integration tools
│
├── credentials/               # OAuth credentials (gitignored)
│   ├── credentials.json       # Google Cloud OAuth client secret
│   └── token.json             # Saved access token (auto-generated on first run)
├── data/                      # Runtime data, uploads, downloads (gitignored)
│   ├── uploads/               # Files uploaded via the UI for sending
│   ├── downloads/             # Attachment downloads cache
│   └── logs/                  # Audit logs and scheduled jobs
├── docs/                      # Documentation
│   ├── GMAIL_SETUP.md
│   ├── LM_STUDIO_SETUP.md
│   ├── CHATBOT_TESTING.md
│   ├── ARCHITECTURE.md
│   └── TROUBLESHOOTING.md
├── .env.example               # All environment variable options
├── pyproject.toml             # Dependencies
└── test_all_tools.py          # Integration test suite
```

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.10+ | Required |
| LM Studio | Latest | Download from [lmstudio.ai](https://lmstudio.ai) |
| Google Cloud account | — | For Gmail OAuth credentials |
| Git | Any | To clone the repo |

---

## Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/gmailmcp.git
cd gmailmcp
```

### 2. Create and activate a virtual environment

```bash
# Windows
python -m venv .venv
.venv\Scripts\activate

# macOS / Linux
python -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -e .
```

### 4. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` with your settings:

```env
LM_STUDIO_URL=http://127.0.0.1:1234/v1/chat/completions
MODEL_NAME=gemma-4-e2b-it          # must match model loaded in LM Studio
LLM_TIMEOUT=120
LLM_TEMPERATURE=0.2
AGENT_NAME=G-Assistant
CONTEXT_WINDOW=30
WEB_HOST=127.0.0.1
WEB_PORT=8000
```

### 5. Set up Gmail credentials

See **[docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md)** for the full step-by-step guide.

Short version:
1. Create a Google Cloud project
2. Enable the Gmail API
3. Create OAuth 2.0 credentials (Desktop app type)
4. Download `credentials.json` → place it in `credentials/credentials.json`

### 6. Set up LM Studio

See **[docs/LM_STUDIO_SETUP.md](docs/LM_STUDIO_SETUP.md)** for the full guide.

Short version:
1. Download and install LM Studio
2. Download a model (recommended: `gemma-2-2b-it` or `gemma-3-4b-it`)
3. Start the local server on port `1234`
4. Set `MODEL_NAME` in `.env` to match exactly

### 7. Run the agent

```bash
# Web UI (default — opens at http://127.0.0.1:8000)
python -m app.main

# Command-line interface
python -m app.main --cli

# Desktop GUI (Tkinter)
python -m app.main --desktop
```

On first run, a browser window will open asking you to authorise Gmail access. After that, a `token.json` is saved and future runs skip this step.

---

## Running Modes

| Mode | Command | Description |
|---|---|---|
| Web UI | `python -m app.main` | Browser chat at `http://127.0.0.1:8000` |
| CLI | `python -m app.main --cli` | Terminal chat loop |
| Desktop | `python -m app.main --desktop` | Tkinter window |

---

## Testing

Run the integration test suite to verify all tools are working:

```bash
python test_all_tools.py
```

This tests all registered MCP tools and reports pass/fail for each one.

---

## Environment Variables Reference

| Variable | Default | Description |
|---|---|---|
| `LM_STUDIO_URL` | `http://127.0.0.1:1234/v1/chat/completions` | LM Studio API endpoint |
| `MODEL_NAME` | `gemma-4-e2b-it` | Model identifier in LM Studio |
| `LLM_TIMEOUT` | `120` | Request timeout in seconds |
| `LLM_TEMPERATURE` | `0.2` | Sampling temperature (0 = deterministic) |
| `AGENT_NAME` | `G-Assistant` | Display name in the UI |
| `CONTEXT_WINDOW` | `30` | Max messages in rolling conversation history |
| `MAX_TOOL_LOOPS` | `3` | Max tool calls per turn |
| `WEB_HOST` | `127.0.0.1` | Web server bind address |
| `WEB_PORT` | `8000` | Web server port |

---

## Security & Privacy

- **100% local** — the LLM runs on your machine via LM Studio
- **No telemetry** — nothing is sent to Anthropic, OpenAI, or any cloud AI
- **Credentials gitignored** — `credentials.json` and `token.json` are never committed
- **OAuth scope** — uses `gmail.modify` (read + send + label). Does NOT use full account deletion scope.
- **Uploads/downloads** stored locally in `data/` which is also gitignored

---

## Documentation

| Document | Description |
|---|---|
| [docs/GMAIL_SETUP.md](docs/GMAIL_SETUP.md) | Step-by-step Gmail OAuth credentials setup |
| [docs/LM_STUDIO_SETUP.md](docs/LM_STUDIO_SETUP.md) | LM Studio install, model download, server setup |
| [docs/CHATBOT_TESTING.md](docs/CHATBOT_TESTING.md) | Full list of test questions for every feature |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system works, request flows, how to extend it |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common issues and fixes |

---

## Contributing

Pull requests are welcome. For major changes, open an issue first.

1. Fork the repo
2. Create a feature branch: `git checkout -b feat/my-feature`
3. Make your changes
4. Run `ruff check .` and `python test_all_tools.py`
5. Open a PR

---

## Roadmap

- [ ] Google Calendar integration
- [ ] Google Drive integration  
- [ ] Google Docs / Sheets support
- [ ] Voice input support
- [ ] Multi-account Gmail support
- [ ] Docker container

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Acknowledgements

- [LM Studio](https://lmstudio.ai) — local LLM server
- [Google Gmail API](https://developers.google.com/gmail/api) — email backend
- [Model Context Protocol](https://modelcontextprotocol.io) — tool-calling architecture
