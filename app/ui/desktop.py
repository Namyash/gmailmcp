"""Tkinter chat UI for the Gmail MCP agent."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Any

from app.core.orchestrator import run_agent


class GmailAgentUI:
    """Desktop chat interface for the Gmail MCP agent."""

    def __init__(self, mcp) -> None:
        self.mcp = mcp
        self.agent_state: dict[str, Any] = {}
        self.pending_responses: queue.Queue[tuple[str, str]] = queue.Queue()

        self.root = tk.Tk()
        self.root.title("Gmail MCP Agent")
        self.root.geometry("980x720")
        self.root.minsize(760, 560)
        self.root.configure(bg="#f4efe6")

        self.status_var = tk.StringVar(value="Ready")

        self._build_layout()
        self._append_message(
            "Agent",
            "Chat here with your Gmail agent.\n\nTry:\n- read my emails\n- give me the latest email detail\n- send a mail to someone@example.com with subject as hi and body as hello",
        )
        self.root.after(150, self._poll_responses)

    def _build_layout(self) -> None:
        """Build the main interface."""
        header = tk.Frame(self.root, bg="#17324d", padx=20, pady=18)
        header.pack(fill=tk.X)

        title = tk.Label(
            header,
            text="Gmail MCP Agent",
            font=("Segoe UI Semibold", 20),
            fg="#f9f4ec",
            bg="#17324d",
        )
        title.pack(anchor="w")

        subtitle = tk.Label(
            header,
            text="A local Gmail assistant connected to LM Studio and your Gmail tools.",
            font=("Segoe UI", 10),
            fg="#d2dfec",
            bg="#17324d",
        )
        subtitle.pack(anchor="w", pady=(4, 0))

        body = tk.Frame(self.root, bg="#f4efe6", padx=18, pady=18)
        body.pack(fill=tk.BOTH, expand=True)

        self.chat_area = scrolledtext.ScrolledText(
            body,
            wrap=tk.WORD,
            font=("Consolas", 11),
            bg="#fffdf8",
            fg="#1f2933",
            relief=tk.FLAT,
            padx=14,
            pady=14,
            insertbackground="#17324d",
        )
        self.chat_area.pack(fill=tk.BOTH, expand=True)
        self.chat_area.tag_configure("agent_name", foreground="#9a3412", font=("Segoe UI Semibold", 10, "bold"))
        self.chat_area.tag_configure("user_name", foreground="#0f766e", font=("Segoe UI Semibold", 10, "bold"))
        self.chat_area.tag_configure("agent_text", foreground="#2f2a24", spacing1=2, spacing3=12)
        self.chat_area.tag_configure("user_text", foreground="#12324a", spacing1=2, spacing3=12)
        self.chat_area.tag_configure("meta", foreground="#6b7280", font=("Segoe UI", 9))
        self.chat_area.config(state=tk.DISABLED)

        composer = tk.Frame(body, bg="#f4efe6", pady=14)
        composer.pack(fill=tk.X)

        self.input_box = tk.Text(
            composer,
            height=4,
            wrap=tk.WORD,
            font=("Segoe UI", 11),
            bg="#fffdf8",
            fg="#1f2933",
            relief=tk.FLAT,
            padx=12,
            pady=10,
            insertbackground="#17324d",
        )
        self.input_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.input_box.bind("<Return>", self._handle_enter_key)
        self.input_box.bind("<Shift-Return>", lambda event: None)

        controls = tk.Frame(composer, bg="#f4efe6", padx=12)
        controls.pack(side=tk.LEFT, fill=tk.Y)

        self.send_button = tk.Button(
            controls,
            text="Send",
            command=self._send_message,
            font=("Segoe UI Semibold", 11),
            bg="#c2410c",
            fg="#fff7ed",
            activebackground="#9a3412",
            activeforeground="#fff7ed",
            relief=tk.FLAT,
            padx=22,
            pady=10,
            cursor="hand2",
        )
        self.send_button.pack(fill=tk.X)

        hint = tk.Label(
            controls,
            text="Enter to send\nShift+Enter for newline",
            justify=tk.LEFT,
            font=("Segoe UI", 9),
            fg="#6b7280",
            bg="#f4efe6",
        )
        hint.pack(anchor="w", pady=(10, 0))

        footer = tk.Frame(self.root, bg="#e9e1d4", padx=18, pady=8)
        footer.pack(fill=tk.X)

        self.status_label = tk.Label(
            footer,
            textvariable=self.status_var,
            font=("Segoe UI", 9),
            fg="#4b5563",
            bg="#e9e1d4",
        )
        self.status_label.pack(anchor="w")

    def _append_message(self, speaker: str, text: str) -> None:
        """Append a chat message to the transcript."""
        self.chat_area.config(state=tk.NORMAL)
        name_tag = "user_name" if speaker == "You" else "agent_name"
        text_tag = "user_text" if speaker == "You" else "agent_text"
        self.chat_area.insert(tk.END, f"{speaker}\n", name_tag)
        self.chat_area.insert(tk.END, f"{text}\n\n", text_tag)
        self.chat_area.config(state=tk.DISABLED)
        self.chat_area.see(tk.END)

    def _set_busy(self, busy: bool) -> None:
        """Toggle busy state for the UI."""
        self.send_button.config(state=tk.DISABLED if busy else tk.NORMAL)
        self.status_var.set("Thinking..." if busy else "Ready")

    def _handle_enter_key(self, event: tk.Event) -> str | None:
        """Send on Enter, allow Shift+Enter newlines."""
        if event.state & 0x0001:
            return None
        self._send_message()
        return "break"

    def _send_message(self) -> None:
        """Collect input and start background processing."""
        user_input = self.input_box.get("1.0", tk.END).strip()
        if not user_input:
            return

        self.input_box.delete("1.0", tk.END)
        self._append_message("You", user_input)
        self._set_busy(True)

        worker = threading.Thread(
            target=self._run_agent_worker,
            args=(user_input,),
            daemon=True,
        )
        worker.start()

    def _run_agent_worker(self, user_input: str) -> None:
        """Run the agent in a worker thread."""
        try:
            response = run_agent(user_input, self.mcp, self.agent_state)
        except Exception as exc:  # noqa: BLE001
            response = f"Unexpected error: {exc}"
        self.pending_responses.put(("Agent", response))

    def _poll_responses(self) -> None:
        """Flush completed worker responses into the UI."""
        try:
            while True:
                speaker, response = self.pending_responses.get_nowait()
                self._append_message(speaker, response)
                self._set_busy(False)
        except queue.Empty:
            pass

        self.root.after(150, self._poll_responses)

    def run(self) -> None:
        """Start the Tkinter event loop."""
        self.root.mainloop()
