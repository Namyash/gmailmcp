"""Application bootstrap — builds the MCP server and starts the chosen UI."""

from __future__ import annotations

import sys
import warnings

# Force UTF-8 stdout/stderr on Windows so the startup banner prints correctly
# regardless of the terminal's default code page (cp1252, etc.).
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Suppress Google's Python EOL notice during startup. This is advisory for the
# interpreter version in the current virtualenv, not an application bug.
warnings.filterwarnings(
    "ignore",
    message=r".*Google will stop supporting.*google\.api_core.*",
    category=FutureWarning,
    module=r"google\.api_core\._python_version_support",
)

from app.core.mcp import MCPServer
from app.integrations.gmail.core import _ensure_scheduler_running
from app.integrations.gmail.registry import GMAIL_TOOLS
from app.tools.calculator import calculator
from app.tools.filesystem import list_files, read_file


def build_server() -> MCPServer:
    """Create the MCP server and register all available tools."""
    mcp = MCPServer()

    # ── Generic utilities ──────────────────────────────────────────────────
    mcp.register_tool("calculator", calculator)
    mcp.register_tool("read_file", read_file)
    mcp.register_tool("list_files", list_files)

    # ── Gmail tools ────────────────────────────────────────────────────────
    for tool_name, tool_func in GMAIL_TOOLS.items():
        mcp.register_tool(tool_name, tool_func)

    # ── Google Calendar (coming soon) ──────────────────────────────────────
    # from app.integrations.calendar.registry import CALENDAR_TOOLS
    # for tool_name, tool_func in CALENDAR_TOOLS.items():
    #     mcp.register_tool(tool_name, tool_func)

    # ── Google Drive (coming soon) ─────────────────────────────────────────
    # from app.integrations.drive.registry import DRIVE_TOOLS
    # for tool_name, tool_func in DRIVE_TOOLS.items():
    #     mcp.register_tool(tool_name, tool_func)

    # ── Google Docs (coming soon) ──────────────────────────────────────────
    # from app.integrations.docs.registry import DOCS_TOOLS
    # for tool_name, tool_func in DOCS_TOOLS.items():
    #     mcp.register_tool(tool_name, tool_func)

    # ── Google Sheets (coming soon) ────────────────────────────────────────
    # from app.integrations.sheets.registry import SHEETS_TOOLS
    # for tool_name, tool_func in SHEETS_TOOLS.items():
    #     mcp.register_tool(tool_name, tool_func)

    # Start the email scheduler watcher (picks up any pending jobs from store)
    _ensure_scheduler_running()

    return mcp


def run_cli() -> None:
    """Run the command-line chat loop."""
    from app.core.router import WorkspaceRouter  # noqa: PLC0415

    mcp = build_server()
    router = WorkspaceRouter()
    agent_state: dict[str, object] = {}

    print("G-Assistant Workspace Agent  (type 'exit' or 'quit' to stop)")

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if not user_input:
            continue

        reply, service = router.route_query(user_input, mcp, agent_state)
        print(f"\n[{service.upper()}] Agent: {reply}")


def run_web() -> None:
    """Run the browser-based chat UI."""
    from app.core.router import WorkspaceRouter  # noqa: PLC0415
    from app.ui.web import AgentWebServer

    mcp    = build_server()
    router = WorkspaceRouter()
    app    = AgentWebServer(mcp, router=router)
    app.run()


def run_desktop() -> None:
    """Run the Tkinter desktop chat UI."""
    from app.ui.desktop import GmailAgentUI

    mcp = build_server()
    ui = GmailAgentUI(mcp)
    ui.run()


def main() -> None:
    """Entry point.  Modes: web (default) | --cli | --desktop."""
    if "--cli" in sys.argv:
        run_cli()
    elif "--desktop" in sys.argv:
        run_desktop()
    else:
        run_web()


if __name__ == "__main__":
    main()
