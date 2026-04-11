"""Google Drive API wrapper — coming soon.

Implement functions here following the same pattern as app/integrations/gmail/core.py:
- Each function authenticates via authenticate_drive() and calls the Google Drive API.
- Returns plain Python dicts/lists.
- Raises on error so MCPServer can catch and wrap them.

Suggested functions to implement:
    list_files(folder_id, query, max_results)
    get_file_metadata(file_id)
    download_file(file_id, destination_path)
    upload_file(local_path, parent_folder_id, mime_type)
    create_folder(name, parent_folder_id)
    delete_file(file_id)
    move_file(file_id, new_parent_folder_id)
    share_file(file_id, email, role)
    search_files(query)

OAuth scope to add to config.py:
    DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
"""

from __future__ import annotations

# ── Placeholder ───────────────────────────────────────────────────────────────
# Remove this file's body and implement the functions above to activate the
# Google Drive integration.  Then export them from registry.py and register
# them in app/main.py.
