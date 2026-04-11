"""Google Calendar API wrapper — coming soon.

Implement functions here following the same pattern as app/integrations/gmail/core.py:
- Each function authenticates via authenticate_calendar() and calls the Google Calendar API.
- Returns plain Python dicts/lists (no HTTP objects).
- Raises on error so MCPServer can catch and wrap them.

Suggested functions to implement:
    list_events(calendar_id, time_min, time_max, max_results)
    get_event(calendar_id, event_id)
    create_event(calendar_id, summary, start, end, attendees, description)
    update_event(calendar_id, event_id, **fields)
    delete_event(calendar_id, event_id)
    list_calendars()
    find_free_slots(attendees, duration_minutes, time_min, time_max)

OAuth scope to add to config.py:
    CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar"]
"""

from __future__ import annotations

# ── Placeholder ───────────────────────────────────────────────────────────────
# Remove this file's body and implement the functions above to activate the
# Google Calendar integration.  Then export them from registry.py and register
# them in app/main.py.
