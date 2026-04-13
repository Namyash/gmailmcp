"""Browser-based chat UI server for the Gmail MCP agent."""

from __future__ import annotations

import json
import mimetypes
import re
import traceback
from email.parser import BytesParser
from email.policy import default
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.core.config import UPLOADS_DIR

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Tools that can be called directly by the quick-action endpoint
_SAFE_QUICK_ACTIONS = {
    "star_email",
    "unstar_email",
    "archive_email",
    "unarchive_email",
    "trash_email",
    "restore_email",
    "mark_as_read",
    "mark_as_unread",
}


class AgentWebServer:
    """Serve the web app and proxy chat + quick-action requests to the Gmail agent."""

    def __init__(
        self,
        mcp,
        host: str = "127.0.0.1",
        port: int = 8000,
        router=None,
    ) -> None:
        self.mcp    = mcp
        self.router = router   # WorkspaceRouter instance; None → legacy direct mode
        self.host   = host
        self.port   = port
        self.agent_state: dict[str, Any] = {}
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    # ── Handler factory ───────────────────────────────────────────────────────
    def _make_handler(self):
        parent = self

        class Handler(BaseHTTPRequestHandler):

            # ── GET routing ──────────────────────────────────────────────────
            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path

                if path in {"/", "/index.html"}:
                    self._serve_file("index.html"); return

                routes = {
                    "/api/health":              self._handle_health,
                    "/api/inbox":               self._handle_inbox,
                    "/api/unread_count":        self._handle_unread_count,
                }
                if path in routes:
                    routes[path](); return

                if path == "/api/email":
                    self._handle_email_detail(); return

                if path == "/api/search":
                    self._handle_search(); return

                if path == "/api/download_attachment":
                    self._handle_download_attachment(); return

                if path.startswith("/assets/"):
                    self._serve_file(path.removeprefix("/")); return

                self.send_error(HTTPStatus.NOT_FOUND, "Not found")

            # ── POST routing ─────────────────────────────────────────────────
            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path

                if path == "/api/chat":
                    self._handle_chat(); return

                if path == "/api/upload":
                    self._handle_upload(); return

                if path == "/api/action":
                    self._handle_quick_action(); return

                self.send_error(HTTPStatus.NOT_FOUND, "Not found")

            # ── Silence default request logging ──────────────────────────────
            def log_message(self, fmt: str, *args: object) -> None:
                return

            # ── Static files ─────────────────────────────────────────────────
            def _serve_file(self, relative_path: str) -> None:
                file_path = (STATIC_DIR / relative_path).resolve()
                try:
                    file_path.relative_to(STATIC_DIR.resolve())
                except ValueError:
                    self.send_error(HTTPStatus.FORBIDDEN, "Forbidden"); return

                if not file_path.exists() or not file_path.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "Not found"); return

                mime_type, _ = mimetypes.guess_type(str(file_path))
                content = file_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime_type or "application/octet-stream")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(content)

            # ── Health ───────────────────────────────────────────────────────
            def _handle_health(self) -> None:
                self._send_json({"status": "ok", "tools": len(parent.mcp.tools)})

            # ── Inbox ────────────────────────────────────────────────────────
            def _handle_inbox(self) -> None:
                result = parent.mcp.execute_tool("get_emails", {"limit": 25})
                if not result.get("success"):
                    raw = str(result.get("error", ""))
                    if any(k in raw.lower() for k in ("10060", "10061", "cannot reach", "connection", "timed out")):
                        friendly = "No internet connection. Check your network and refresh."
                    elif any(k in raw.lower() for k in ("token", "expired", "unauthorized", "401")):
                        friendly = "Gmail token expired. Delete credentials/token.json and restart."
                    else:
                        friendly = result.get("error", "Failed to load inbox.")
                    self._send_json(
                        {"error": friendly},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    ); return

                emails = result.get("result", [])
                items = []
                for email in emails:
                    labels = email.get("labels", [])
                    items.append({
                        "id":      email.get("id", ""),
                        "from":    email.get("from", ""),
                        "subject": email.get("subject", ""),
                        "date":    email.get("date", ""),
                        "snippet": email.get("snippet", ""),
                        "unread":  "UNREAD" in labels,
                        "starred": "STARRED" in labels,
                        "labels":  labels,
                    })
                self._send_json({"emails": items})

            # ── Unread count ─────────────────────────────────────────────────
            def _handle_unread_count(self) -> None:
                result = parent.mcp.execute_tool("get_unread_emails", {})
                if not result.get("success"):
                    self._send_json({"count": 0}); return
                emails = result.get("result", [])
                self._send_json({"count": len(emails) if isinstance(emails, list) else 0})

            # ── Email detail ─────────────────────────────────────────────────
            def _handle_email_detail(self) -> None:
                qs = parse_qs(urlparse(self.path).query)
                message_id = (qs.get("message_id") or [""])[0]
                if not message_id:
                    self._send_json(
                        {"error": "message_id query parameter is required."},
                        status=HTTPStatus.BAD_REQUEST,
                    ); return

                result = parent.mcp.execute_tool("get_email_by_id", {"message_id": message_id})
                if not result.get("success"):
                    self._send_json(
                        {"error": result.get("error", "Failed to load email.")},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    ); return

                self._send_json({"email": result.get("result", {})})

            # ── Search ───────────────────────────────────────────────────────
            def _handle_search(self) -> None:
                qs = parse_qs(urlparse(self.path).query)
                query = (qs.get("q") or [""])[0].strip()
                if not query:
                    self._send_json({"emails": []}); return

                result = parent.mcp.execute_tool("search_emails", {"query": query})
                if not result.get("success"):
                    self._send_json(
                        {"error": result.get("error", "Search failed.")},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    ); return

                emails = result.get("result", [])
                items = [
                    {
                        "id":      e.get("id", ""),
                        "from":    e.get("from", ""),
                        "subject": e.get("subject", ""),
                        "date":    e.get("date", ""),
                        "snippet": e.get("snippet", ""),
                        "unread":  "UNREAD" in e.get("labels", []),
                        "starred": "STARRED" in e.get("labels", []),
                    }
                    for e in emails
                ]
                self._send_json({"emails": items})

            # ── Quick action ─────────────────────────────────────────────────
            def _handle_quick_action(self) -> None:
                """Execute a safe, pre-approved email action (star, archive, etc.)."""
                body = self._read_json_body()
                if body is None: return

                action     = str(body.get("action", "")).strip()
                message_id = str(body.get("message_id", "")).strip()

                if action not in _SAFE_QUICK_ACTIONS:
                    self._send_json(
                        {"error": f"Action '{action}' is not permitted via this endpoint."},
                        status=HTTPStatus.FORBIDDEN,
                    ); return

                if not message_id:
                    self._send_json(
                        {"error": "message_id is required."},
                        status=HTTPStatus.BAD_REQUEST,
                    ); return

                result = parent.mcp.execute_tool(action, {"message_id": message_id})
                if result.get("success"):
                    self._send_json({"success": True, "result": result.get("result")})
                else:
                    self._send_json(
                        {"success": False, "error": result.get("error", "Action failed.")},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )

            # ── Chat ─────────────────────────────────────────────────────────
            def _handle_chat(self) -> None:
                body = self._read_json_body()
                if body is None: return

                user_message = str(body.get("message", "")).strip()
                if not user_message:
                    self._send_json(
                        {"error": "Message is required."},
                        status=HTTPStatus.BAD_REQUEST,
                    ); return

                try:
                    if parent.router is not None:
                        reply, service = parent.router.route_query(
                            user_message, parent.mcp, parent.agent_state
                        )
                    else:
                        from app.core.orchestrator import run_agent  # noqa: PLC0415
                        reply, service = (
                            run_agent(user_message, parent.mcp, parent.agent_state),
                            "gmail",
                        )
                except Exception:
                    tb = traceback.format_exc()
                    self._send_json(
                        {"error": "An unexpected server error occurred. Check the terminal for details."},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                    print(f"\n[ERROR] Chat handler:\n{tb}")
                    return

                self._send_json({"reply": reply, "service": service})

            # ── Download attachment ──────────────────────────────────────────
            def _handle_download_attachment(self) -> None:
                import base64
                from app.core.config import ATTACHMENT_CACHE_FILE
                from app.integrations.gmail.core import load_json_file

                cache = load_json_file(ATTACHMENT_CACHE_FILE, {})
                if not cache or "content_b64" not in cache:
                    self._send_json(
                        {"error": "No attachment cached. Download it via chat first."},
                        status=HTTPStatus.NOT_FOUND,
                    ); return

                filename = cache.get("filename", "attachment.bin")
                data = base64.b64decode(cache["content_b64"].encode("utf-8"))
                mime_type, _ = mimetypes.guess_type(filename)
                mime_type = mime_type or "application/octet-stream"
                safe_name = re.sub(r"[^\w.\-]", "_", filename)

                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition", f'attachment; filename="{safe_name}"')
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass

            # ── File upload ──────────────────────────────────────────────────
            def _handle_upload(self) -> None:
                content_type   = self.headers.get("Content-Type", "")
                content_length = int(self.headers.get("Content-Length", "0"))
                raw_body       = self.rfile.read(content_length)

                if "multipart/form-data" not in content_type:
                    self._send_json(
                        {"error": "Expected multipart/form-data upload."},
                        status=HTTPStatus.BAD_REQUEST,
                    ); return

                try:
                    filename, payload = self._parse_multipart(content_type, raw_body)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST); return

                safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name).strip("._")
                if not safe_name:
                    self._send_json(
                        {"error": "Uploaded file must have a valid filename."},
                        status=HTTPStatus.BAD_REQUEST,
                    ); return

                target_path = self._unique_upload_path(safe_name)
                target_path.write_bytes(payload)

                parent.agent_state["last_uploaded_file"]      = str(target_path)
                parent.agent_state["last_uploaded_file_name"] = safe_name

                self._send_json({
                    "filename": safe_name,
                    "message":  f"Uploaded {safe_name}. Say 'send this file to someone@example.com' to attach it.",
                })

            # ── Helpers ──────────────────────────────────────────────────────
            def _read_json_body(self) -> dict | None:
                content_length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(content_length)
                try:
                    return json.loads(raw.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._send_json(
                        {"error": "Invalid JSON body."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return None

            def _parse_multipart(self, content_type: str, raw_body: bytes) -> tuple[str, bytes]:
                header_bytes = (
                    f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n"
                ).encode("utf-8")
                message = BytesParser(policy=default).parsebytes(header_bytes + raw_body)
                for part in message.iter_parts():
                    if part.get_content_disposition() == "form-data" and part.get_filename():
                        return part.get_filename(), part.get_payload(decode=True) or b""
                raise ValueError("No file part found in upload.")

            def _unique_upload_path(self, filename: str) -> Path:
                candidate = UPLOADS_DIR / filename
                if not candidate.exists():
                    return candidate
                stem, suffix, counter = candidate.stem, candidate.suffix, 1
                while True:
                    alt = UPLOADS_DIR / f"{stem}_{counter}{suffix}"
                    if not alt.exists():
                        return alt
                    counter += 1

            def _send_json(
                self,
                payload: dict[str, Any],
                status: HTTPStatus = HTTPStatus.OK,
            ) -> None:
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                try:
                    self.wfile.write(encoded)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass

        return Handler

    # ── Run ───────────────────────────────────────────────────────────────────
    def run(self) -> None:
        server = ThreadingHTTPServer((self.host, self.port), self._make_handler())
        print(f"\n{'='*55}")
        print(f"  G-Assistant is running!")
        print(f"  Open:  http://{self.host}:{self.port}")
        print(f"  Registered tools: {len(self.mcp.tools)}")
        print(f"{'='*55}\n")
        print("  Press Ctrl+C to stop.\n")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n  Stopping G-Assistant.")
        finally:
            server.server_close()
