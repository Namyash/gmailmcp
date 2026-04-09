"""Simple MCP server for registering and executing tools."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class MCPServer:
    """Minimal tool registry and execution layer."""

    def __init__(self) -> None:
        self.tools: dict[str, Callable[..., Any]] = {}

    def register_tool(self, name: str, func: Callable[..., Any]) -> None:
        """Register a tool function under a unique name."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tool name must be a non-empty string.")
        if not callable(func):
            raise TypeError("Tool function must be callable.")
        self.tools[name] = func

    def execute_tool(self, name: str, args: Any) -> dict[str, Any]:
        """Execute a registered tool with safe error handling."""
        if name not in self.tools:
            return {
                "success": False,
                "error": f"Tool '{name}' is not registered.",
            }

        tool = self.tools[name]

        try:
            if args is None:
                result = tool()
            elif isinstance(args, dict):
                result = tool(**args)
            elif isinstance(args, (list, tuple)):
                result = tool(*args)
            else:
                result = tool(args)
        except TypeError as exc:
            return {
                "success": False,
                "error": f"Invalid arguments for tool '{name}': {exc}",
            }
        except ValueError as exc:
            return {
                "success": False,
                "error": f"Tool '{name}' rejected the request: {exc}",
            }
        except FileNotFoundError as exc:
            return {
                "success": False,
                "error": f"Missing resource for tool '{name}': {exc}",
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "success": False,
                "error": f"Tool '{name}' failed: {exc}",
            }

        return {
            "success": True,
            "result": result,
        }
