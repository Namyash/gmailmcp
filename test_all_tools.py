"""
Comprehensive tool test suite -- tests all 66 registered tools.

Strategy:
  Phase 0 -- Bootstrap: fetch real email IDs, draft IDs from Gmail.
  Phase 1 -- Run all 66 tools, injecting real IDs where needed.
  Phase 2 -- Print full report.

Run from the project root:
    python test_all_tools.py
"""

from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.main import build_server  # noqa: E402

mcp = build_server()


# ══════════════════════════════════════════════════════════════════════════════
# Test infrastructure
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class VariationResult:
    variation_index: int
    description: str
    args: Any
    passed: bool
    result: Any = None
    error: str = ""


@dataclass
class ToolReport:
    tool_name: str
    variations: list[VariationResult] = field(default_factory=list)

    @property
    def pass_count(self) -> int:
        return sum(1 for v in self.variations if v.passed)

    @property
    def status(self) -> str:
        if self.pass_count == len(self.variations):
            return "PASSED"
        if self.pass_count == 0:
            return "FAILED"
        return "PARTIAL"


def run_variation(tool_name: str, args: Any, description: str, idx: int) -> VariationResult:
    try:
        result = mcp.execute_tool(tool_name, args)
        passed = result.get("success", False)
        error = result.get("error", "") if not passed else ""
        return VariationResult(idx, description, args, passed, result.get("result"), error)
    except Exception:
        return VariationResult(idx, description, args, False, None, traceback.format_exc(limit=3))


def test_tool(tool_name: str, variations: list[tuple[str, Any]]) -> ToolReport:
    report = ToolReport(tool_name)
    for idx, (description, args) in enumerate(variations, 1):
        report.variations.append(run_variation(tool_name, args, description, idx))
    return report


# ══════════════════════════════════════════════════════════════════════════════
# Phase 0 -- Bootstrap: fetch REAL IDs from Gmail
# ══════════════════════════════════════════════════════════════════════════════

print("=" * 72)
print("  PHASE 0 -- Bootstrapping: fetching real Gmail data...")
print("=" * 72)

REAL_MSG_IDS: list[str] = []
REAL_THREAD_IDS: list[str] = []
REAL_DRAFT_IDS: list[str] = []
REAL_ATT_MSG_ID: str = ""
REAL_ATT_ID: str = ""
REAL_LABEL_NAMES: list[str] = []

# -- Fetch real emails --------------------------------------------------------
_email_result = mcp.execute_tool("get_emails", {"limit": 10})
if _email_result.get("success"):
    for e in (_email_result.get("result") or []):
        mid = e.get("id", "")
        tid = e.get("thread_id", "")
        atts = e.get("attachments", [])
        if mid:
            REAL_MSG_IDS.append(mid)
        if tid and tid not in REAL_THREAD_IDS:
            REAL_THREAD_IDS.append(tid)
        if atts and not REAL_ATT_MSG_ID:
            REAL_ATT_MSG_ID = mid
            REAL_ATT_ID = atts[0].get("attachment_id", "")
    print(f"  [OK]  Found {len(REAL_MSG_IDS)} real email IDs")
else:
    print(f"  [!!]  Could not fetch emails: {_email_result.get('error')}")

# Pad to 5 so we always have 5 test slots
while len(REAL_MSG_IDS) < 5:
    REAL_MSG_IDS.append(REAL_MSG_IDS[0] if REAL_MSG_IDS else "NO_REAL_ID")
while len(REAL_THREAD_IDS) < 5:
    REAL_THREAD_IDS.append(REAL_THREAD_IDS[0] if REAL_THREAD_IDS else "NO_REAL_ID")

# -- Create 5 test drafts so we can update/delete them -----------------------
_draft_ids: list[str] = []
for i in range(5):
    _dr = mcp.execute_tool("draft_email", {
        "to": "test@example.com",
        "subject": f"[TEST DRAFT {i+1}] Auto-generated",
        "body": f"This is test draft number {i+1}. Safe to delete.",
    })
    if _dr.get("success"):
        did = (_dr.get("result") or {}).get("draft_id", "")
        if did:
            _draft_ids.append(did)

REAL_DRAFT_IDS = _draft_ids
while len(REAL_DRAFT_IDS) < 5:
    REAL_DRAFT_IDS.append(REAL_DRAFT_IDS[0] if REAL_DRAFT_IDS else "NO_REAL_DRAFT")
print(f"  [OK]  Created {len(_draft_ids)} test drafts for update/delete tests")

# -- Fetch real labels --------------------------------------------------------
_lbl_result = mcp.execute_tool("list_labels", {})
if _lbl_result.get("success"):
    _existing = {l.get("name", "").upper() for l in (_lbl_result.get("result") or [])}
    REAL_LABEL_NAMES = list(_existing)[:5]
    print(f"  [OK]  Found {len(REAL_LABEL_NAMES)} labels")

# -- Find a real email that has an attachment (for attachment tests) ----------
if not REAL_ATT_MSG_ID:
    _att_search = mcp.execute_tool("search_emails", {"query": "has:attachment"})
    if _att_search.get("success"):
        for e in (_att_search.get("result") or []):
            if e.get("attachments"):
                REAL_ATT_MSG_ID = e.get("id", "")
                REAL_ATT_ID = e["attachments"][0].get("attachment_id", "")
                break

if REAL_ATT_MSG_ID:
    print(f"  [OK]  Found email with attachment: {REAL_ATT_MSG_ID[:12]}...")
else:
    print("  [!!]  No email with attachment found -- attachment download tests will fail")

# Use the first real email for single-email tests
MSG1 = REAL_MSG_IDS[0]
MSG2 = REAL_MSG_IDS[1]
MSG3 = REAL_MSG_IDS[2]
MSG4 = REAL_MSG_IDS[3]
MSG5 = REAL_MSG_IDS[4]
THR1 = REAL_THREAD_IDS[0]
THR2 = REAL_THREAD_IDS[1] if len(REAL_THREAD_IDS) > 1 else THR1
DFT1 = REAL_DRAFT_IDS[0]
DFT2 = REAL_DRAFT_IDS[1]
DFT3 = REAL_DRAFT_IDS[2]
DFT4 = REAL_DRAFT_IDS[3]
DFT5 = REAL_DRAFT_IDS[4]

print("  Bootstrap complete.\n")


# ══════════════════════════════════════════════════════════════════════════════
# Shared sample email payloads (for AI analysis tools)
# ══════════════════════════════════════════════════════════════════════════════

SAMPLE_EMAIL = {
    "from": "alice@example.com",
    "to": "me@example.com",
    "subject": "Project deadline moved to Friday",
    "date": "2024-06-01",
    "snippet": "Reminder: deadline moved to this Friday June 7.",
    "body": (
        "Hi,\n\nJust a quick reminder that the project deadline has been moved "
        "to this Friday, June 7th at 5 PM. Please make sure all deliverables are "
        "submitted by then.\n\nBest,\nAlice"
    ),
}

SAMPLE_EMAIL_2 = {
    "from": "boss@company.com",
    "to": "me@example.com",
    "subject": "Urgent: server is down",
    "date": "2024-06-02",
    "snippet": "The production server went offline at 3:00 AM.",
    "body": (
        "The production server went offline at 3:00 AM. "
        "Please fix it ASAP and send a root-cause report by EOD."
    ),
}

SAMPLE_EMAIL_3 = {
    "from": "newsletter@deals.com",
    "to": "me@example.com",
    "subject": "50% off this weekend only!",
    "date": "2024-06-03",
    "snippet": "Don't miss our biggest sale of the year.",
    "body": "Click here to shop now and save 50% on everything!",
}

SAMPLE_EMAIL_PLAIN = "Hi, can we reschedule our meeting to next Wednesday at 2 PM? Thanks, Bob"
SAMPLE_EMAIL_LIST = [SAMPLE_EMAIL, SAMPLE_EMAIL_2, SAMPLE_EMAIL_3]

# A small real attachment file to use for send_with_attachment
_ATTACH_FILE = str(PROJECT_ROOT / ".env.example")


# ══════════════════════════════════════════════════════════════════════════════
# Tool test definitions (5 variations per tool)
# ══════════════════════════════════════════════════════════════════════════════

ALL_TESTS: list[tuple[str, list[tuple[str, Any]]]] = []


def register(tool_name: str, variations: list[tuple[str, Any]]):
    ALL_TESTS.append((tool_name, variations))


# ── Generic utilities ─────────────────────────────────────────────────────────

register("calculator", [
    ("add two integers",       {"a": 10,   "b": 5,   "operation": "add"}),
    ("subtract decimals",      {"a": 3.14, "b": 1.5, "operation": "subtract"}),
    ("multiply large numbers", {"a": 100,  "b": 250, "operation": "multiply"}),
    ("divide",                 {"a": 7,    "b": 2,   "operation": "divide"}),
    ("modulo",                 {"a": 17,   "b": 5,   "operation": "modulo"}),
])

register("list_files", [
    ("list project root",    {"directory": "."}),
    ("list app directory",   {"directory": "app"}),
    ("list app/core",        {"directory": "app/core"}),
    ("list integrations",    {"directory": "app/integrations"}),
    ("list data directory",  {"directory": "data"}),
])

register("read_file", [
    ("read .env.example",            {"path": ".env.example"}),
    ("read pyproject.toml",          {"path": "pyproject.toml"}),
    ("read app/__init__.py",         {"path": "app/__init__.py"}),
    ("read app/core/config.py",      {"path": "app/core/config.py"}),
    ("read app/tools/calculator.py", {"path": "app/tools/calculator.py"}),
])


# ── Gmail Auth ────────────────────────────────────────────────────────────────

register("authenticate_gmail", [
    ("authenticate v1", None),
    ("authenticate v2", {}),
    ("authenticate v3", None),
    ("authenticate v4", None),
    ("authenticate v5", None),
])


# ── Gmail Read / Search ───────────────────────────────────────────────────────

register("get_emails", [
    ("fetch 1 email",   {"limit": 1}),
    ("fetch 3 emails",  {"limit": 3}),
    ("fetch 5 emails",  {"limit": 5}),
    ("fetch 10 emails", {"limit": 10}),
    ("default limit",   {}),
])

register("get_unread_emails", [
    ("get unread v1", {}),
    ("get unread v2", None),
    ("get unread v3", {}),
    ("get unread v4", {}),
    ("get unread v5", {}),
])

register("get_starred_emails", [
    ("get starred v1", {}),
    ("get starred v2", None),
    ("get starred v3", {}),
    ("get starred v4", {}),
    ("get starred v5", {}),
])

register("search_emails", [
    ("search by keyword",        {"query": "meeting"}),
    ("search by sender domain",  {"query": "from:google.com"}),
    ("search by subject",        {"query": "subject:invoice"}),
    ("search unread",            {"query": "is:unread"}),
    ("search with date filter",  {"query": "after:2024/01/01"}),
])

register("get_emails_by_sender", [
    ("search google sender",    {"sender": "noreply@google.com"}),
    ("search github sender",    {"sender": "noreply@github.com"}),
    ("search gmail no-reply",   {"sender": "no-reply@accounts.google.com"}),
    ("search info sender",      {"sender": "info@company.com"}),
    ("search support sender",   {"sender": "support@github.com"}),
])

register("get_emails_by_label", [
    ("label INBOX",     {"label": "INBOX"}),
    ("label UNREAD",    {"label": "UNREAD"}),
    ("label STARRED",   {"label": "STARRED"}),
    ("label SENT",      {"label": "SENT"}),
    ("label IMPORTANT", {"label": "IMPORTANT"}),
])

register("get_emails_by_date_range", [
    ("last 7 days",   {"start_date": "2024/05/25", "end_date": "2024/06/01"}),
    ("last 30 days",  {"start_date": "2024/05/01", "end_date": "2024/06/01"}),
    ("this month",    {"start_date": "2024/06/01", "end_date": "2024/06/30"}),
    ("april week",    {"start_date": "2024/04/01", "end_date": "2024/04/07"}),
    ("broad range",   {"start_date": "2024/01/01", "end_date": "2024/12/31"}),
])

register("get_email_by_id", [
    ("fetch real email 1", {"message_id": MSG1}),
    ("fetch real email 2", {"message_id": MSG2}),
    ("fetch real email 3", {"message_id": MSG3}),
    ("fetch real email 4", {"message_id": MSG4}),
    ("fetch real email 5", {"message_id": MSG5}),
])

register("get_email_thread", [
    ("fetch real thread 1", {"thread_id": THR1}),
    ("fetch real thread 2", {"thread_id": THR2}),
    ("fetch real thread 3", {"thread_id": THR1}),
    ("fetch real thread 4", {"thread_id": THR2}),
    ("fetch real thread 5", {"thread_id": THR1}),
])


# ── Send / Draft / Reply ──────────────────────────────────────────────────────

register("draft_email", [
    ("draft basic",
        {"to": "test@example.com", "subject": "Test Draft 1", "body": "Hello from test 1"}),
    ("draft with long body",
        {"to": "alice@example.com", "subject": "Meeting notes",
         "body": "Hi Alice,\n\nHere are the notes from today's meeting.\n\nBest,\nMe"}),
    ("draft professional",
        {"to": "boss@company.com", "subject": "Weekly update",
         "body": "Dear Boss,\n\nWeekly update attached.\n\nRegards,\nMe"}),
    ("draft short",
        {"to": "friend@gmail.com", "subject": "Quick note", "body": "Hey, just checking in!"}),
    ("draft reminder",
        {"to": "team@company.com", "subject": "Reminder: deadline Friday",
         "body": "Hi team,\n\nReminder: project deadline is this Friday!\n\nThanks"}),
])

register("send_email", [
    ("send basic",
        {"to": "test@example.com", "subject": "Test Send 1", "body": "Hello from test suite v1"}),
    ("send with newlines",
        {"to": "test@example.com", "subject": "Test Send 2",
         "body": "Line one.\n\nLine two.\n\nLine three."}),
    ("send short",
        {"to": "test@example.com", "subject": "Hi", "body": "Quick hello!"}),
    ("send formal",
        {"to": "test@example.com", "subject": "Formal Notice",
         "body": "Dear Recipient,\n\nThis is a formal notice.\n\nSincerely,\nSender"}),
    ("send unicode subject",
        {"to": "test@example.com", "subject": "Unicode test",
         "body": "Hello! Testing email body content."}),
])

register("send_email_with_attachment", [
    ("attach .env.example",
        {"to": "test@example.com", "subject": "Attachment test 1",
         "body": "See attached.", "file_path": _ATTACH_FILE}),
    ("attach pyproject.toml",
        {"to": "test@example.com", "subject": "Attachment test 2",
         "body": "Config attached.", "file_path": str(PROJECT_ROOT / "pyproject.toml")}),
    ("attach calculator.py",
        {"to": "test@example.com", "subject": "Attachment test 3",
         "body": "Script attached.", "file_path": str(PROJECT_ROOT / "app/tools/calculator.py")}),
    ("attach config.py",
        {"to": "test@example.com", "subject": "Attachment test 4",
         "body": "Config attached.", "file_path": str(PROJECT_ROOT / "app/core/config.py")}),
    ("attach filesystem.py",
        {"to": "test@example.com", "subject": "Attachment test 5",
         "body": "Tool attached.", "file_path": str(PROJECT_ROOT / "app/tools/filesystem.py")}),
])

register("update_draft", [
    ("update draft 1", {"draft_id": DFT1, "body": "Updated body for draft 1."}),
    ("update draft 2", {"draft_id": DFT2, "body": "Updated body for draft 2."}),
    ("update draft 3", {"draft_id": DFT3, "body": "Updated body for draft 3."}),
    ("update draft 4", {"draft_id": DFT4, "body": "Updated body for draft 4."}),
    ("update draft 5", {"draft_id": DFT5, "body": "Updated body for draft 5."}),
])

register("delete_draft", [
    ("delete draft 1", {"draft_id": DFT1}),
    ("delete draft 2", {"draft_id": DFT2}),
    ("delete draft 3", {"draft_id": DFT3}),
    ("delete draft 4", {"draft_id": DFT4}),
    ("delete draft 5", {"draft_id": DFT5}),
])

register("reply_email", [
    ("reply to real msg 1", {"message_id": MSG1, "body": "Thanks for your email!"}),
    ("reply to real msg 2", {"message_id": MSG2, "body": "Got it, will do."}),
    ("reply to real msg 3", {"message_id": MSG3, "body": "Acknowledged."}),
    ("reply to real msg 4", {"message_id": MSG4, "body": "Understood, thank you."}),
    ("reply to real msg 5", {"message_id": MSG5, "body": "Will get back to you shortly."}),
])

register("reply_all", [
    ("reply-all real msg 1", {"message_id": MSG1, "body": "Replying to all!"}),
    ("reply-all real msg 2", {"message_id": MSG2, "body": "Got it everyone."}),
    ("reply-all real msg 3", {"message_id": MSG3, "body": "Confirmed."}),
    ("reply-all real msg 4", {"message_id": MSG4, "body": "FYI for the team."}),
    ("reply-all real msg 5", {"message_id": MSG5, "body": "Thanks all."}),
])

register("forward_email", [
    ("forward real msg 1 to test1", {"message_id": MSG1, "to": "forward1@example.com"}),
    ("forward real msg 2 to test2", {"message_id": MSG2, "to": "forward2@example.com"}),
    ("forward real msg 3 to test3", {"message_id": MSG3, "to": "forward3@example.com"}),
    ("forward real msg 4 to test4", {"message_id": MSG4, "to": "forward4@example.com"}),
    ("forward real msg 5 to test5", {"message_id": MSG5, "to": "forward5@example.com"}),
])


# ── Labels / Inbox actions ────────────────────────────────────────────────────

register("list_labels", [
    ("list all labels v1", {}),
    ("list all labels v2", None),
    ("list all labels v3", {}),
    ("list all labels v4", {}),
    ("list all labels v5", {}),
])

# Use unique names with timestamp suffix to avoid 409 conflicts
import time as _time
_TS = str(int(_time.time()))[-5:]  # last 5 digits of epoch

register("create_label", [
    ("create label A", {"label_name": f"TestLbl_A_{_TS}"}),
    ("create label B", {"label_name": f"TestLbl_B_{_TS}"}),
    ("create label C", {"label_name": f"TestLbl_C_{_TS}"}),
    ("create label D", {"label_name": f"TestLbl_D_{_TS}"}),
    ("create label E", {"label_name": f"TestLbl_E_{_TS}"}),
])

register("add_label", [
    ("add STARRED to msg 1",   {"message_id": MSG1, "label": "STARRED"}),
    ("add IMPORTANT to msg 2", {"message_id": MSG2, "label": "IMPORTANT"}),
    ("add STARRED to msg 3",   {"message_id": MSG3, "label": "STARRED"}),
    ("add IMPORTANT to msg 4", {"message_id": MSG4, "label": "IMPORTANT"}),
    ("add STARRED to msg 5",   {"message_id": MSG5, "label": "STARRED"}),
])

register("remove_label", [
    ("remove STARRED from msg 1",   {"message_id": MSG1, "label": "STARRED"}),
    ("remove IMPORTANT from msg 2", {"message_id": MSG2, "label": "IMPORTANT"}),
    ("remove STARRED from msg 3",   {"message_id": MSG3, "label": "STARRED"}),
    ("remove IMPORTANT from msg 4", {"message_id": MSG4, "label": "IMPORTANT"}),
    ("remove STARRED from msg 5",   {"message_id": MSG5, "label": "STARRED"}),
])

register("mark_as_read", [
    ("mark msg 1 read", {"message_id": MSG1}),
    ("mark msg 2 read", {"message_id": MSG2}),
    ("mark msg 3 read", {"message_id": MSG3}),
    ("mark msg 4 read", {"message_id": MSG4}),
    ("mark msg 5 read", {"message_id": MSG5}),
])

register("mark_as_unread", [
    ("mark msg 1 unread", {"message_id": MSG1}),
    ("mark msg 2 unread", {"message_id": MSG2}),
    ("mark msg 3 unread", {"message_id": MSG3}),
    ("mark msg 4 unread", {"message_id": MSG4}),
    ("mark msg 5 unread", {"message_id": MSG5}),
])

register("star_email", [
    ("star msg 1", {"message_id": MSG1}),
    ("star msg 2", {"message_id": MSG2}),
    ("star msg 3", {"message_id": MSG3}),
    ("star msg 4", {"message_id": MSG4}),
    ("star msg 5", {"message_id": MSG5}),
])

register("unstar_email", [
    ("unstar msg 1", {"message_id": MSG1}),
    ("unstar msg 2", {"message_id": MSG2}),
    ("unstar msg 3", {"message_id": MSG3}),
    ("unstar msg 4", {"message_id": MSG4}),
    ("unstar msg 5", {"message_id": MSG5}),
])

register("archive_email", [
    ("archive msg 1", {"message_id": MSG1}),
    ("archive msg 2", {"message_id": MSG2}),
    ("archive msg 3", {"message_id": MSG3}),
    ("archive msg 4", {"message_id": MSG4}),
    ("archive msg 5", {"message_id": MSG5}),
])

register("unarchive_email", [
    ("unarchive msg 1", {"message_id": MSG1}),
    ("unarchive msg 2", {"message_id": MSG2}),
    ("unarchive msg 3", {"message_id": MSG3}),
    ("unarchive msg 4", {"message_id": MSG4}),
    ("unarchive msg 5", {"message_id": MSG5}),
])

register("move_to_folder", [
    ("move msg 1 to INBOX",     {"message_id": MSG1, "folder": "INBOX"}),
    ("move msg 2 to STARRED",   {"message_id": MSG2, "folder": "STARRED"}),
    ("move msg 3 to IMPORTANT", {"message_id": MSG3, "folder": "IMPORTANT"}),
    ("move msg 4 to INBOX",     {"message_id": MSG4, "folder": "INBOX"}),
    ("move msg 5 to STARRED",   {"message_id": MSG5, "folder": "STARRED"}),
])

# trash/delete/restore -- use dedicated safe-to-delete drafts emails
# We'll create 5 throwaway sent-to-self emails and trash/restore them
print("  Creating 5 throwaway emails for trash/delete/restore tests...")
_TRASH_IDS: list[str] = []
for i in range(5):
    _tr = mcp.execute_tool("send_email", {
        "to": "test+trash@example.com",
        "subject": f"[TEST-TRASH-{i+1}] Safe to delete",
        "body": "This email is a test. Safe to trash/delete.",
    })
    if _tr.get("success"):
        _tid = (_tr.get("result") or {}).get("id", "")
        if _tid:
            _TRASH_IDS.append(_tid)

# Fall back to real msgs if send didn't work
while len(_TRASH_IDS) < 5:
    _TRASH_IDS.append(MSG1)
TRS1, TRS2, TRS3, TRS4, TRS5 = _TRASH_IDS[:5]
print(f"  [OK]  {len([x for x in _TRASH_IDS if x != MSG1])} throwaway emails created\n")

register("trash_email", [
    ("trash test email 1", {"message_id": TRS1}),
    ("trash test email 2", {"message_id": TRS2}),
    ("trash msg 3",        {"message_id": TRS3}),
    ("trash msg 4",        {"message_id": TRS4}),
    ("trash msg 5",        {"message_id": TRS5}),
])

register("restore_email", [
    ("restore test email 1", {"message_id": TRS1}),
    ("restore test email 2", {"message_id": TRS2}),
    ("restore msg 3",        {"message_id": TRS3}),
    ("restore msg 4",        {"message_id": TRS4}),
    ("restore msg 5",        {"message_id": TRS5}),
])

# delete_email needs gmail.modify scope (permanently deletes) -- test with trash IDs
register("delete_email", [
    ("delete test email 1", {"message_id": TRS1}),
    ("delete test email 2", {"message_id": TRS2}),
    ("delete test email 3", {"message_id": TRS3}),
    ("delete test email 4", {"message_id": TRS4}),
    ("delete test email 5", {"message_id": TRS5}),
])


# ── Attachments ───────────────────────────────────────────────────────────────

_ATT_MSG = REAL_ATT_MSG_ID if REAL_ATT_MSG_ID else MSG1

register("get_attachments", [
    ("get attachments from att email v1", {"message_id": _ATT_MSG}),
    ("get attachments from att email v2", {"message_id": _ATT_MSG}),
    ("get attachments from msg 1",        {"message_id": MSG1}),
    ("get attachments from msg 2",        {"message_id": MSG2}),
    ("get attachments from msg 3",        {"message_id": MSG3}),
])

_ATT_ID = REAL_ATT_ID if REAL_ATT_ID else "NO_ATT_ID"

register("download_attachment", [
    ("download real attachment",    {"message_id": _ATT_MSG, "attachment_id": _ATT_ID}),
    ("download real attachment v2", {"message_id": _ATT_MSG, "attachment_id": _ATT_ID}),
    ("download real attachment v3", {"message_id": _ATT_MSG, "attachment_id": _ATT_ID}),
    ("download real attachment v4", {"message_id": _ATT_MSG, "attachment_id": _ATT_ID}),
    ("download real attachment v5", {"message_id": _ATT_MSG, "attachment_id": _ATT_ID}),
])

# save_attachment_to_disk needs download_attachment run first -- we chain here
# We'll run download first, then save
register("save_attachment_to_disk", [
    ("save after download v1", {"path": "data/downloads/test_att_1.bin"}),
    ("save after download v2", {"path": "data/downloads/test_att_2.bin"}),
    ("save after download v3", {"path": "data/downloads/test_att_3.bin"}),
    ("save after download v4", {"path": "data/downloads/test_att_4.bin"}),
    ("save after download v5", {"path": "data/downloads/test_att_5.bin"}),
])

register("set_email_reminder", [
    ("set reminder msg 1", {"message_id": MSG1, "time": "2024-12-01 09:00"}),
    ("set reminder msg 2", {"message_id": MSG2, "time": "2024-12-02 10:00"}),
    ("set reminder msg 3", {"message_id": MSG3, "time": "2024-12-03 11:00"}),
    ("set reminder msg 4", {"message_id": MSG4, "time": "2024-12-04 14:00"}),
    ("set reminder msg 5", {"message_id": MSG5, "time": "2024-12-05 16:00"}),
])


# ── AI email analysis ─────────────────────────────────────────────────────────

register("summarize_email", [
    ("summarize dict email",       {"email": SAMPLE_EMAIL}),
    ("summarize urgent email",     {"email": SAMPLE_EMAIL_2}),
    ("summarize promo email",      {"email": SAMPLE_EMAIL_3}),
    ("summarize plain text email", {"email": SAMPLE_EMAIL_PLAIN}),
    ("summarize string email",
        {"email": "Please review and sign the attached contract by end of week."}),
])

register("summarize_emails", [
    ("summarize list of 3",   {"emails": SAMPLE_EMAIL_LIST}),
    ("summarize list of 2",   {"emails": [SAMPLE_EMAIL, SAMPLE_EMAIL_2]}),
    ("summarize single item", {"emails": [SAMPLE_EMAIL]}),
    ("summarize promo list",  {"emails": [SAMPLE_EMAIL_3]}),
    ("summarize empty list",  {"emails": []}),
])

register("classify_email", [
    ("classify work email",   {"email": SAMPLE_EMAIL}),
    ("classify urgent email", {"email": SAMPLE_EMAIL_2}),
    ("classify promo email",  {"email": SAMPLE_EMAIL_3}),
    ("classify plain text",   {"email": SAMPLE_EMAIL_PLAIN}),
    ("classify order email",
        {"email": "Your order #12345 has shipped and will arrive in 3-5 days."}),
])

register("detect_urgency", [
    ("detect urgency work",   {"email": SAMPLE_EMAIL}),
    ("detect urgency urgent", {"email": SAMPLE_EMAIL_2}),
    ("detect urgency promo",  {"email": SAMPLE_EMAIL_3}),
    ("detect urgency plain",  {"email": SAMPLE_EMAIL_PLAIN}),
    ("detect urgency critical",
        {"email": "CRITICAL: Database breach detected. Call security immediately."}),
])

register("detect_action_required", [
    ("detect action work",   {"email": SAMPLE_EMAIL}),
    ("detect action urgent", {"email": SAMPLE_EMAIL_2}),
    ("detect action promo",  {"email": SAMPLE_EMAIL_3}),
    ("detect action plain",  {"email": SAMPLE_EMAIL_PLAIN}),
    ("detect action confirm",
        {"email": "Please confirm your attendance by replying to this email."}),
])

register("sentiment_analysis", [
    ("sentiment work",     {"email": SAMPLE_EMAIL}),
    ("sentiment urgent",   {"email": SAMPLE_EMAIL_2}),
    ("sentiment promo",    {"email": SAMPLE_EMAIL_3}),
    ("sentiment plain",    {"email": SAMPLE_EMAIL_PLAIN}),
    ("sentiment negative",
        {"email": "I am very disappointed with your service and demand a refund immediately."}),
])

register("extract_tasks", [
    ("extract tasks work",   {"email": SAMPLE_EMAIL}),
    ("extract tasks urgent", {"email": SAMPLE_EMAIL_2}),
    ("extract tasks multi",
        {"email": "Please review the report, call John, and send the invoice by Friday."}),
    ("extract tasks promo",  {"email": SAMPLE_EMAIL_3}),
    ("extract tasks plain",  {"email": SAMPLE_EMAIL_PLAIN}),
])

register("extract_dates", [
    ("extract dates work",   {"email": SAMPLE_EMAIL}),
    ("extract dates urgent", {"email": SAMPLE_EMAIL_2}),
    ("extract dates plain",  {"email": SAMPLE_EMAIL_PLAIN}),
    ("extract dates promo",  {"email": SAMPLE_EMAIL_3}),
    ("extract dates string",
        {"email": "The conference is on March 15th. Registration closes February 28."}),
])

register("extract_contacts", [
    ("extract contacts work",   {"email": SAMPLE_EMAIL}),
    ("extract contacts urgent", {"email": SAMPLE_EMAIL_2}),
    ("extract contacts string",
        {"email": "Please contact John Smith at john@acme.com or call +1-555-1234."}),
    ("extract contacts plain",  {"email": SAMPLE_EMAIL_PLAIN}),
    ("extract contacts promo",  {"email": SAMPLE_EMAIL_3}),
])

register("extract_links", [
    ("extract links promo",  {"email": SAMPLE_EMAIL_3}),
    ("extract links work",   {"email": SAMPLE_EMAIL}),
    ("extract links urls",
        {"email": "Check out https://example.com and also visit http://docs.example.com/guide"}),
    ("extract links plain",  {"email": SAMPLE_EMAIL_PLAIN}),
    ("extract links urgent", {"email": SAMPLE_EMAIL_2}),
])

register("draft_reply", [
    ("draft reply work",     {"email": SAMPLE_EMAIL}),
    ("draft reply urgent",   {"email": SAMPLE_EMAIL_2}),
    ("draft reply promo",    {"email": SAMPLE_EMAIL_3}),
    ("draft reply plain",    {"email": SAMPLE_EMAIL_PLAIN}),
    ("draft reply meeting",
        {"email": "Can we meet on Thursday at 3 PM to discuss the project?"}),
])

register("generate_followup", [
    ("followup work",      {"email": SAMPLE_EMAIL}),
    ("followup urgent",    {"email": SAMPLE_EMAIL_2}),
    ("followup plain",     {"email": SAMPLE_EMAIL_PLAIN}),
    ("followup no reply",
        {"email": "Just checking in - I sent you a proposal two weeks ago."}),
    ("followup interview",
        {"email": "Thank you for interviewing with us. We will be in touch."}),
])

register("auto_reply", [
    ("auto reply work",    {"email": SAMPLE_EMAIL}),
    ("auto reply urgent",  {"email": SAMPLE_EMAIL_2}),
    ("auto reply promo",   {"email": SAMPLE_EMAIL_3}),
    ("auto reply plain",   {"email": SAMPLE_EMAIL_PLAIN}),
    ("auto reply support",
        {"email": "Hi, I need help resetting my password. Please assist."}),
])

register("rewrite_email", [
    ("rewrite formal",    {"email": SAMPLE_EMAIL,       "tone": "formal"}),
    ("rewrite casual",    {"email": SAMPLE_EMAIL_2,     "tone": "casual"}),
    ("rewrite friendly",  {"email": SAMPLE_EMAIL_PLAIN, "tone": "friendly"}),
    ("rewrite assertive", {"email": SAMPLE_EMAIL_3,     "tone": "assertive"}),
    ("rewrite slang",
        {"email": "hey can u plz send me that file asap thx", "tone": "formal"}),
])

register("translate_email", [
    ("translate to Spanish",  {"email": SAMPLE_EMAIL,       "language": "Spanish"}),
    ("translate to French",   {"email": SAMPLE_EMAIL_2,     "language": "French"}),
    ("translate to German",   {"email": SAMPLE_EMAIL_3,     "language": "German"}),
    ("translate to Hindi",    {"email": SAMPLE_EMAIL_PLAIN, "language": "Hindi"}),
    ("translate to Japanese", {"email": SAMPLE_EMAIL,       "language": "Japanese"}),
])


# ── Automation ────────────────────────────────────────────────────────────────

register("auto_label_emails",       [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])
register("auto_archive_promotions", [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])
register("auto_reply_rules",        [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])

register("schedule_email", [
    ("schedule Dec 1",
        {"to": "test@example.com", "subject": "Scheduled 1", "body": "Hello!", "time": "2024-12-01 09:00"}),
    ("schedule Dec 2",
        {"to": "test@example.com", "subject": "Scheduled 2", "body": "Hello!", "time": "2024-12-02 10:00"}),
    ("schedule Dec 3",
        {"to": "test@example.com", "subject": "Scheduled 3", "body": "Hello!", "time": "2024-12-03 11:00"}),
    ("schedule Dec 4",
        {"to": "test@example.com", "subject": "Scheduled 4", "body": "Hello!", "time": "2024-12-04 14:00"}),
    ("schedule Dec 5",
        {"to": "test@example.com", "subject": "Scheduled 5", "body": "Hello!", "time": "2024-12-05 16:00"}),
])


# ── Analytics / Safety / Utility ──────────────────────────────────────────────

register("count_emails_by_sender",  [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])
register("email_activity_summary",  [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])
register("most_frequent_contacts",  [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])

register("confirm_action", [
    ("confirm delete",   {"action": "delete email #123"}),
    ("confirm send",     {"action": "send email to boss@company.com"}),
    ("confirm archive",  {"action": "archive 50 emails"}),
    ("confirm safe",     {"action": "list labels"}),
    ("confirm restore",  {"action": "restore email from trash"}),
])

register("validate_email_address", [
    ("valid email",          {"email": "user@example.com"}),
    ("valid gmail",          {"email": "hello.world+tag@gmail.com"}),
    ("invalid no domain",    {"email": "notanemail"}),
    ("invalid no tld",       {"email": "user@domain"}),
    ("valid co.uk",          {"email": "test.user@company.co.uk"}),
])

register("sanitize_email_content", [
    ("normal text",         {"content": "Hello, this is a normal email."}),
    ("null bytes",          {"content": "Hello\x00World\x00!"}),
    ("CRLF",                {"content": "Line 1\r\nLine 2\r\nLine 3"}),
    ("mixed line endings",  {"content": "A\rB\r\nC\nD"}),
    ("whitespace padding",  {"content": "   padded content   "}),
])

register("log_email_action", [
    ("log send",    {"action": "sent email to alice@example.com"}),
    ("log archive", {"action": "archived email ID 12345"}),
    ("log delete",  {"action": "deleted draft ID 67890"}),
    ("log label",   {"action": "added label IMPORTANT to message abc"}),
    ("log star",    {"action": "starred email from boss@company.com"}),
])

register("audit_email_history", [("v1",{}),("v2",None),("v3",{}),("v4",{}),("v5",{})])


# ══════════════════════════════════════════════════════════════════════════════
# Special chained test: download_attachment -> save_attachment_to_disk
# ══════════════════════════════════════════════════════════════════════════════

def _run_save_attachment_chained(variations):
    """Run download first so the cache is populated, then test save."""
    report = ToolReport("save_attachment_to_disk")
    if _ATT_ID and _ATT_ID != "NO_ATT_ID":
        mcp.execute_tool("download_attachment", {"message_id": _ATT_MSG, "attachment_id": _ATT_ID})
    for idx, (description, args) in enumerate(variations, 1):
        report.variations.append(run_variation("save_attachment_to_disk", args, description, idx))
    return report


# ══════════════════════════════════════════════════════════════════════════════
# Runner
# ══════════════════════════════════════════════════════════════════════════════

BAR = "=" * 72

def run_all() -> None:
    print(f"\n{BAR}")
    print("  GMAIL MCP -- FULL TOOL TEST SUITE (PHASE 1)")
    print(f"  {len(ALL_TESTS)} tools x 5 variations = {len(ALL_TESTS) * 5} total checks")
    print(BAR)

    reports: list[ToolReport] = []

    for tool_name, variations in ALL_TESTS:
        print(f"\n{'-' * 60}")
        print(f"  TOOL: {tool_name}")
        print(f"{'-' * 60}")

        if tool_name == "save_attachment_to_disk":
            report = _run_save_attachment_chained(variations)
        else:
            report = test_tool(tool_name, variations)

        reports.append(report)

        for v in report.variations:
            icon = "[OK]" if v.passed else "[XX]"
            print(f"  {icon}  [{v.variation_index}/5] {v.description}")
            if not v.passed:
                err = str(v.error).replace("\n", " ").strip()[:200]
                print(f"       Error: {err}")

        status_icon = {"PASSED": "[PASS]", "PARTIAL": "[PART]", "FAILED": "[FAIL]"}[report.status]
        print(f"\n  Result: {status_icon} {report.status}  ({report.pass_count}/5 passed)")

    # ── Final summary ──────────────────────────────────────────────────────────
    passed_tools  = [r for r in reports if r.status == "PASSED"]
    partial_tools = [r for r in reports if r.status == "PARTIAL"]
    failed_tools  = [r for r in reports if r.status == "FAILED"]

    total_variations = len(reports) * 5
    total_passed     = sum(r.pass_count for r in reports)

    print(f"\n\n{BAR}")
    print("  FINAL SUMMARY")
    print(BAR)
    print(f"  Total tools tested : {len(reports)}")
    print(f"  [PASS] Fully passed  : {len(passed_tools)}")
    print(f"  [PART] Partial pass  : {len(partial_tools)}")
    print(f"  [FAIL] Fully failed  : {len(failed_tools)}")
    print(f"\n  Overall score: {total_passed}/{total_variations} "
          f"({total_passed / total_variations * 100:.1f}%)\n")

    if passed_tools:
        print(f"{'-' * 60}")
        print("  [PASS]  TOOLS THAT WORK PERFECTLY:")
        print(f"{'-' * 60}")
        for r in passed_tools:
            print(f"    * {r.tool_name}")

    if partial_tools:
        print(f"\n{'-' * 60}")
        print("  [PART]  TOOLS THAT PARTIALLY WORK:")
        print(f"{'-' * 60}")
        for r in partial_tools:
            failing = [v.description for v in r.variations if not v.passed]
            print(f"    * {r.tool_name}  ({r.pass_count}/5 passed)")
            for desc in failing:
                print(f"        x {desc}")

    if failed_tools:
        print(f"\n{'-' * 60}")
        print("  [FAIL]  TOOLS THAT DO NOT WORK:")
        print(f"{'-' * 60}")
        for r in failed_tools:
            first_err = r.variations[0].error if r.variations else "unknown"
            short_err = str(first_err).replace("\n", " ").strip()[:150]
            print(f"    * {r.tool_name}")
            print(f"        Reason: {short_err}")

    print(f"\n{BAR}\n")


if __name__ == "__main__":
    run_all()
