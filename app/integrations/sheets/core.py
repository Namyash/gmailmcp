"""Google Sheets API wrapper — coming soon.

Implement functions here following the same pattern as app/integrations/gmail/core.py:
- Each function authenticates via authenticate_sheets() and calls the Google Sheets API.
- Returns plain Python dicts/lists.
- Raises on error so MCPServer can catch and wrap them.

Suggested functions to implement:
    get_spreadsheet(spreadsheet_id)
    get_sheet_values(spreadsheet_id, range_)
    update_sheet_values(spreadsheet_id, range_, values)
    append_rows(spreadsheet_id, range_, values)
    clear_range(spreadsheet_id, range_)
    create_spreadsheet(title)
    add_sheet(spreadsheet_id, sheet_title)
    delete_sheet(spreadsheet_id, sheet_id)
    format_range(spreadsheet_id, range_, format_options)
    get_named_ranges(spreadsheet_id)

OAuth scope to add to config.py:
    SHEETS_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
"""

from __future__ import annotations

# ── Placeholder ───────────────────────────────────────────────────────────────
# Remove this file's body and implement the functions above to activate the
# Google Sheets integration.  Then export them from registry.py and register
# them in app/main.py.
