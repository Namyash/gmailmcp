"""Google Docs API wrapper — coming soon.

Implement functions here following the same pattern as app/integrations/gmail/core.py:
- Each function authenticates via authenticate_docs() and calls the Google Docs API.
- Returns plain Python dicts/lists.
- Raises on error so MCPServer can catch and wrap them.

Suggested functions to implement:
    get_document(document_id)
    create_document(title)
    append_text(document_id, text)
    insert_text(document_id, text, index)
    replace_text(document_id, find, replace)
    delete_content(document_id, start_index, end_index)
    export_as_pdf(document_id, destination_path)
    export_as_text(document_id)
    share_document(document_id, email, role)

OAuth scope to add to config.py:
    DOCS_SCOPES = ["https://www.googleapis.com/auth/documents"]
"""

from __future__ import annotations

# ── Placeholder ───────────────────────────────────────────────────────────────
# Remove this file's body and implement the functions above to activate the
# Google Docs integration.  Then export them from registry.py and register
# them in app/main.py.
