# Troubleshooting Guide

Common issues and how to fix them.

---

## Installation Issues

### `pip install -e .` fails with "No module named setuptools"
```bash
pip install --upgrade pip setuptools wheel
pip install -e .
```

### Import errors on startup
Make sure you activated your virtual environment before running:
```bash
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

---

## Gmail / OAuth Issues

### "credentials.json not found"
- Make sure the file is at `credentials/credentials.json`
- Not in the project root, not named anything else

### "invalid_scope: Bad Request" / "Token has been expired or revoked"
Delete the existing token and re-authorise:
```bash
rm credentials/token.json   # or delete it manually on Windows
python -m app.main
```
A browser window will open — authorise again.

### "Access blocked: G-Assistant has not completed the Google verification process"
This is expected. Click **Advanced** → **Go to G-Assistant (unsafe)** → Continue.

Your app is in "Testing" mode which is fine for personal use.

### "This app is blocked"
Your Gmail account is not in the test users list:
1. Go to Google Cloud Console → OAuth consent screen
2. Click **Test users** → **Add users**
3. Add your Gmail address → Save
4. Delete `credentials/token.json` and re-authorise

### Gmail API quota exceeded
Gmail API has a daily quota. If you're running many requests, you may hit the limit. Wait 24 hours and try again.

---

## LM Studio Issues

### "Connection refused" / "LM Studio not reachable"
- Make sure LM Studio is running and the server is started
- Check the server is on port 1234 (or update `LM_STUDIO_URL` in `.env`)
- Verify with: `curl http://127.0.0.1:1234/v1/models`

### "400 Bad Request" from LM Studio
The email content is too large for the model's context window. G-Assistant automatically trims payloads, but very large HTML newsletters can still exceed limits.

Options:
- Use a model with a larger context window
- Set `MAX_HISTORY_MSG_CHARS=500` in `.env` for smaller history chunks
- The trimming is automatic — just retry the request

### Model gives wrong MODEL_NAME error
The `MODEL_NAME` in `.env` must exactly match what LM Studio shows in the server tab.

To find the exact name:
```bash
curl http://127.0.0.1:1234/v1/models
```
Copy the `id` field from the response.

### Model refuses to call tools / says "I cannot send emails"
Some models are over-aligned and refuse email operations. Switch to:
- `gemma-2-2b-it`
- `gemma-3-4b-it`
- `mistral-7b-instruct`

These work reliably with G-Assistant's tool-calling format.

### Responses are very slow
- Use a smaller model (2B params)
- Reduce context: `CONTEXT_WINDOW=15` in `.env`
- Close GPU-heavy applications

---

## Email Sending Issues

### Email sent without attachment
Make sure you upload the file first using the upload button, then say "send this file to email@example.com". The file must be uploaded in the current session.

### Scheduled email didn't send
- Check the scheduler is running (it starts automatically on `python -m app.main`)
- The scheduler polls every 30 seconds, so there may be a short delay
- Check `data/scheduled_emails.json` to see if the job was saved
- Make sure the time format is `YYYY-MM-DD HH:MM` (e.g. `2026-04-15 10:00`)

### Draft got sent instead of saved
Always use the word "draft" explicitly:
- "draft an email to X..." ✓
- "save it as a draft" ✓
- "send an email to X..." → this sends immediately

---

## Attachment Issues

### Download button doesn't appear
- Make sure you said "download the attachment" not just "get attachments" (which only lists them)
- The download button appears in the chat after the file is cached locally

### Downloaded file is a `.bin` file with wrong name
The filename lookup failed. Restart the server and try again — the fix is in the latest version.

### "No attachment cached" when clicking download button
- The attachment must be downloaded first via chat: "download the attachment from the 1st email"
- Then click the button — it reads from the local cache

---

## UI Issues

### Web UI doesn't load at `http://127.0.0.1:8000`
- Make sure you're running `python -m app.main` (not `python app/main.py`)
- Check the terminal for the startup message: `Gmail MCP web UI running at http://127.0.0.1:8000`
- Try a different port: `WEB_PORT=8001` in `.env`

### Inbox shows "Failed to load inbox"
- Gmail credentials issue — check the OAuth section above
- LM Studio is not needed for the inbox to load, only for chat

### Chat shows garbled text / broken formatting
- The LLM is outputting raw JSON instead of a response — this happens with some models
- Switch to a better instruction-tuned model
- Make sure `LLM_TEMPERATURE=0.2` in `.env`

---

## General

### "Tool X failed: ..."
Check the terminal output — the full error is printed there. Common causes:
- Gmail API error: check credentials and quota
- LM Studio not running: start the server
- File not found: check the path in your command

### Agent gives irrelevant responses
The conversation history may be confusing the model. Start a fresh session by restarting the server.

### AI analysis tools (classify, summarise, etc.) return the email instead of analysis
The AI analysis route is not matching your intent. Make sure you use the exact phrases:
- "classify the 1st email"
- "analyze the sentiment of the 2nd email"
- "extract tasks from the 3rd email"

Not just "what do you think about the 1st email?" (that's too vague).

---

## Getting Help

If you're stuck:
1. Check the terminal output — it usually shows the exact error
2. Look at the relevant setup guide: [GMAIL_SETUP.md](GMAIL_SETUP.md) or [LM_STUDIO_SETUP.md](LM_STUDIO_SETUP.md)
3. Open an issue on GitHub with:
   - The exact command you typed
   - The response you got
   - The terminal error output
   - Your OS and Python version (`python --version`)
