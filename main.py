"""Entry point for the Gmail MCP agent."""

from __future__ import annotations

import sys

from orchestrator import run_agent
from server import MCPServer
from tools.calculator import calculator
from tools.file_tool import list_files, read_file
from tools.gmail_tool import GMAIL_TOOLS
from web_ui import AgentWebServer


def build_server() -> MCPServer:
    """Create the MCP server and register all available tools."""
    mcp = MCPServer()
    mcp.register_tool("calculator", calculator)
    mcp.register_tool("read_file", read_file)
    mcp.register_tool("list_files", list_files)

    for tool_name, tool_func in GMAIL_TOOLS.items():
        mcp.register_tool(tool_name, tool_func)

    return mcp


def run_cli() -> None:
    """Run the command-line chat loop."""
    mcp = build_server()
    agent_state: dict[str, object] = {}

    print("Gmail MCP AI Agent")
    print("Type 'exit' or 'quit' to stop.")

    while True:
        user_input = input("\nYou: ").strip()
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if not user_input:
            continue

        response = run_agent(user_input, mcp, agent_state)
        print(f"\nAgent: {response}")


def run_web() -> None:
    """Run the browser-based chat UI."""
    mcp = build_server()
    app = AgentWebServer(mcp)
    app.run()


def main() -> None:
    """Start the agent in web mode by default, or CLI with --cli."""
    if "--cli" in sys.argv:
        run_cli()
        return
    run_web()


if __name__ == "__main__":
    main()
