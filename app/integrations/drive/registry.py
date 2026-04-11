"""Google Drive tool registry — coming soon.

Once core.py is implemented, import functions here and add them to DRIVE_TOOLS.
Then in app/main.py, uncomment the Drive block to register the tools with MCP.

Example:
    from app.integrations.drive.core import (
        list_files,
        get_file_metadata,
        download_file,
        upload_file,
        create_folder,
        delete_file,
        move_file,
        share_file,
        search_files,
    )

    DRIVE_TOOLS: dict[str, object] = {
        "list_drive_files": list_files,
        "get_drive_file": get_file_metadata,
        "download_drive_file": download_file,
        "upload_drive_file": upload_file,
        "create_drive_folder": create_folder,
        "delete_drive_file": delete_file,
        "move_drive_file": move_file,
        "share_drive_file": share_file,
        "search_drive_files": search_files,
    }
"""

from __future__ import annotations

# Stub — replace with real exports when core.py is implemented.
DRIVE_TOOLS: dict[str, object] = {}
