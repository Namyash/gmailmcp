"""Safe file system tools constrained to the project workspace."""

from __future__ import annotations

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_safe_path(path_value: str) -> Path:
    """Resolve a path and ensure it stays inside the workspace."""
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("Path must be a non-empty string.")

    candidate = Path(path_value).expanduser()
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate

    resolved = candidate.resolve()
    try:
        resolved.relative_to(BASE_DIR)
    except ValueError as exc:
        raise ValueError("Access denied: path is outside the project workspace.") from exc

    return resolved


def read_file(path: str) -> str:
    """Read a UTF-8 text file from the workspace."""
    file_path = _resolve_safe_path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if not file_path.is_file():
        raise ValueError(f"Path is not a file: {file_path}")
    return file_path.read_text(encoding="utf-8")


def list_files(directory: str = ".") -> list[str]:
    """List files and directories inside a workspace directory."""
    directory_path = _resolve_safe_path(directory)
    if not directory_path.exists():
        raise FileNotFoundError(f"Directory not found: {directory_path}")
    if not directory_path.is_dir():
        raise ValueError(f"Path is not a directory: {directory_path}")

    entries = sorted(item.name for item in directory_path.iterdir())
    return entries
