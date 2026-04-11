"""Browser-based chat UI server for the Gmail MCP agent."""

from __future__ import annotations

import json
import mimetypes
import re
from email.parser import BytesParser
from email.policy import default
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app.core.config import UPLOADS_DIR
from app.core.orchestrator import run_agent

STATIC_DIR = Path(__file__).resolve().parent / "static"


class AgentWebServer:
    """Serve a small web app and proxy chat requests to the Gmail agent."""

    def __init__(self, mcp, host: str = "127.0.0.1", port: int = 8000) -> None:
        self.mcp = mcp
        self.host = host
        self.port = port
        self.agent_state: dict[str, Any] = {}
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    def _make_handler(self):
        """Create a request handler bound to this server instance."""
        parent = self

        class Handler(BaseHTTPRequestHandler):
            """HTTP handler for the agent UI."""

            def do_GET(self) -> None:  # noqa: N802
                if self.path in {"/", "/index.html"}:
                    self._serve_file("index.html")
                    return

                if self.path == "/api/health":
                    self._send_json({"status": "ok"})
                    return

                if self.path == "/api/inbox":
                    self._handle_inbox()
                    return

                if self.path.startswith("/api/email"):
                    self._handle_email_detail()
                    return

                if self.path.startswith("/api/download_attachment"):
                    self._handle_download_attachment()
                    return

                if self.path.startswith("/assets/"):
                    relative_path = self.path.removeprefix("/")
                    self._serve_file(relative_path)
                    return

                self.send_error(HTTPStatus.NOT_FOUND, "Not found")

            def do_POST(self) -> None:  # noqa: N802
                if self.path == "/api/upload":
                    self._handle_upload()
                    return

                if self.path != "/api/chat":
                    self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                    return

                content_length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(content_length)

                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send_json({"error": "Invalid JSON body."}, status=HTTPStatus.BAD_REQUEST)
                    return

                user_message = str(payload.get("message", "")).strip()
                if not user_message:
                    self._send_json({"error": "Message is required."}, status=HTTPStatus.BAD_REQUEST)
                    return

                try:
                    reply = run_agent(user_message, parent.mcp, parent.agent_state)
                except Exception as exc:  # noqa: BLE001
                    self._send_json(
                        {"error": f"Unexpected server error: {exc}"},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                    return

                self._send_json({"reply": reply})

            def log_message(self, format: str, *args: object) -> None:
                """Keep the console output focused on useful startup info."""
                return

            def _serve_file(self, relative_path: str) -> None:
                file_path = (STATIC_DIR / relative_path).resolve()
                try:
                    file_path.relative_to(STATIC_DIR.resolve())
                except ValueError:
                    self.send_error(HTTPStatus.FORBIDDEN, "Forbidden")
                    return

                if not file_path.exists() or not file_path.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                    return

                mime_type, _ = mimetypes.guess_type(str(file_path))
                content = file_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime_type or "application/octet-stream")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def _handle_inbox(self) -> None:
                """Return a recent inbox view for the web UI."""
                result = parent.mcp.execute_tool("get_emails", {"limit": 20})
                if not result.get("success"):
                    self._send_json(
                        {"error": result.get("error", "Failed to load inbox.")},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                    return

                emails = result.get("result", [])
                items = [
                    {
                        "id": email.get("id", ""),
                        "from": email.get("from", ""),
                        "subject": email.get("subject", ""),
                        "date": email.get("date", ""),
                        "snippet": email.get("snippet", ""),
                    }
                    for email in emails
                ]
                self._send_json({"emails": items})

            def _handle_email_detail(self) -> None:
                """Return detailed email data for a selected message."""
                message_id_match = re.search(r"[?&]message_id=([^&]+)", self.path)
                if not message_id_match:
                    self._send_json(
                        {"error": "message_id query parameter is required."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return

                message_id = message_id_match.group(1)
                result = parent.mcp.execute_tool("get_email_by_id", {"message_id": message_id})
                if not result.get("success"):
                    self._send_json(
                        {"error": result.get("error", "Failed to load email.")},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                    return

                self._send_json({"email": result.get("result", {})})

            def _handle_download_attachment(self) -> None:
                """Serve the cached attachment as a browser file download."""
                import base64
                from app.core.config import ATTACHMENT_CACHE_FILE
                from app.integrations.gmail.core import load_json_file

                cache = load_json_file(ATTACHMENT_CACHE_FILE, {})
                if not cache or "content_b64" not in cache:
                    self._send_json({"error": "No attachment cached. Download it via chat first."}, status=HTTPStatus.NOT_FOUND)
                    return

                filename = cache.get("filename", "attachment.bin")
                data = base64.b64decode(cache["content_b64"].encode("utf-8"))
                mime_type, _ = mimetypes.guess_type(filename)
                mime_type = mime_type or "application/octet-stream"

                safe_filename = re.sub(r'[^\w.\-]', '_', filename)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition", f'attachment; filename="{safe_filename}"')
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass

            def _handle_upload(self) -> None:
                """Accept a multipart file upload and remember it for this session."""
                content_type = self.headers.get("Content-Type", "")
                content_length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(content_length)

                if "multipart/form-data" not in content_type:
                    self._send_json(
                        {"error": "Expected multipart/form-data upload."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return

                try:
                    filename, payload = self._parse_multipart_upload(content_type, raw_body)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return

                safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name).strip("._")
                if not safe_name:
                    self._send_json(
                        {"error": "Uploaded file must have a valid filename."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return

                target_path = self._make_unique_upload_path(safe_name)
                target_path.write_bytes(payload)

                parent.agent_state["last_uploaded_file"] = str(target_path)
                parent.agent_state["last_uploaded_file_name"] = safe_name

                self._send_json(
                    {
                        "filename": safe_name,
                        "message": f"Uploaded {safe_name}. You can now say 'send this file to someone@example.com'.",
                    }
                )

            def _parse_multipart_upload(self, content_type: str, raw_body: bytes) -> tuple[str, bytes]:
                """Parse multipart file data with the stdlib email parser."""
                header_bytes = (
                    f"Content-Type: {content_type}\r\n"
                    "MIME-Version: 1.0\r\n\r\n"
                ).encode("utf-8")
                message = BytesParser(policy=default).parsebytes(header_bytes + raw_body)

                for part in message.iter_parts():
                    if part.get_content_disposition() == "form-data" and part.get_filename():
                        return part.get_filename(), part.get_payload(decode=True) or b""

                raise ValueError("No file part found in upload.")

            def _make_unique_upload_path(self, filename: str) -> Path:
                """Avoid overwriting files with the same name."""
                candidate = UPLOADS_DIR / filename
                if not candidate.exists():
                    return candidate

                stem = candidate.stem
                suffix = candidate.suffix
                counter = 1
                while True:
                    alternate = UPLOADS_DIR / f"{stem}_{counter}{suffix}"
                    if not alternate.exists():
                        return alternate
                    counter += 1

            def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                try:
                    self.wfile.write(encoded)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    pass  # client disconnected before response was fully sent

        return Handler

    def run(self) -> None:
        """Start the local web server."""
        server = ThreadingHTTPServer((self.host, self.port), self._make_handler())
        print(f"Gmail MCP web UI running at http://{self.host}:{self.port}")
        print("Open that URL in your browser. Press Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping web UI.")
        finally:
            server.server_close()
