"""Safe file-system tools constrained to the project workspace."""

from __future__ import annotations

from app.core.config import PROJECT_ROOT

BASE_DIR = PROJECT_ROOT


def _resolve_safe_path(path_value: str):
    """Resolve *path_value* and ensure it stays inside the workspace."""
    from pathlib import Path

    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("Path must be a non-empty string.")

    candidate = Path(path_value.strip()).expanduser()
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate

    resolved = candidate.resolve()
    try:
        resolved.relative_to(BASE_DIR.resolve())
    except ValueError as exc:
        raise ValueError("Access denied: path is outside the project workspace.") from exc

    return resolved


def read_file(path: str) -> str:
    """Read a UTF-8 text file from the workspace and return its contents."""
    file_path = _resolve_safe_path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if not file_path.is_file():
        raise ValueError(f"Path is not a file: {file_path}")
    try:
        return file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return file_path.read_text(encoding="latin-1", errors="replace")


def list_files(directory: str = ".") -> list[str]:
    """List files and sub-directories inside a workspace directory.

    Returns names sorted alphabetically, directories marked with a trailing '/'.
    """
    dir_path = _resolve_safe_path(directory)
    if not dir_path.exists():
        raise FileNotFoundError(f"Directory not found: {dir_path}")
    if not dir_path.is_dir():
        raise ValueError(f"Path is not a directory: {dir_path}")

    entries = []
    for item in sorted(dir_path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        entries.append(item.name + ("/" if item.is_dir() else ""))
    return entries
