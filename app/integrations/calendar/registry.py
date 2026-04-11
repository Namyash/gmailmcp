"""Google Calendar tool registry — coming soon.

Once core.py is implemented, import functions here and add them to CALENDAR_TOOLS.
Then in app/main.py, uncomment the Calendar block to register the tools with MCP.

Example:
    from app.integrations.calendar.core import (
        list_events,
        get_event,
        create_event,
        update_event,
        delete_event,
        list_calendars,
        find_free_slots,
    )

    CALENDAR_TOOLS: dict[str, object] = {
        "list_events": list_events,
        "get_event": get_event,
        "create_event": create_event,
        "update_event": update_event,
        "delete_event": delete_event,
        "list_calendars": list_calendars,
        "find_free_slots": find_free_slots,
    }
"""

from __future__ import annotations

# Stub — replace with real exports when core.py is implemented.
CALENDAR_TOOLS: dict[str, object] = {}
