"""Google Docs tool registry — coming soon.

Once core.py is implemented, import functions here and add them to DOCS_TOOLS.
Then in app/main.py, uncomment the Docs block to register the tools with MCP.

Example:
    from app.integrations.docs.core import (
        get_document,
        create_document,
        append_text,
        insert_text,
        replace_text,
        export_as_pdf,
        export_as_text,
        share_document,
    )

    DOCS_TOOLS: dict[str, object] = {
        "get_document": get_document,
        "create_document": create_document,
        "append_to_doc": append_text,
        "insert_into_doc": insert_text,
        "replace_in_doc": replace_text,
        "export_doc_as_pdf": export_as_pdf,
        "export_doc_as_text": export_as_text,
        "share_document": share_document,
    }
"""

from __future__ import annotations

# Stub — replace with real exports when core.py is implemented.
DOCS_TOOLS: dict[str, object] = {}
