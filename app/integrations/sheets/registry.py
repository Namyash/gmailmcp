"""Google Sheets tool registry — coming soon.

Once core.py is implemented, import functions here and add them to SHEETS_TOOLS.
Then in app/main.py, uncomment the Sheets block to register the tools with MCP.

Example:
    from app.integrations.sheets.core import (
        get_spreadsheet,
        get_sheet_values,
        update_sheet_values,
        append_rows,
        clear_range,
        create_spreadsheet,
        add_sheet,
        delete_sheet,
    )

    SHEETS_TOOLS: dict[str, object] = {
        "get_spreadsheet": get_spreadsheet,
        "get_sheet_values": get_sheet_values,
        "update_sheet_values": update_sheet_values,
        "append_rows_to_sheet": append_rows,
        "clear_sheet_range": clear_range,
        "create_spreadsheet": create_spreadsheet,
        "add_sheet": add_sheet,
        "delete_sheet": delete_sheet,
    }
"""

from __future__ import annotations

# Stub — replace with real exports when core.py is implemented.
SHEETS_TOOLS: dict[str, object] = {}
