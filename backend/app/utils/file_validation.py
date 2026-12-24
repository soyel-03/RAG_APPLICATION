import hashlib
import re
from pathlib import Path
from typing import Tuple

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg"}


def sanitize_filename(filename: str) -> str:
    """Sanitize filename to prevent path traversal and unsafe characters."""
    base = Path(filename).name
    sanitized = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return sanitized or "uploaded_file"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_file_content(filename: str, data: bytes, max_size_bytes: int) -> Tuple[str, str]:
    """
    Validate file size, extension, and magic bytes/content.
    Returns (sanitized_filename, file_type).
    Raises ValueError on invalid input.
    """
    if not data:
        raise ValueError("Uploaded file is empty.")

    if len(data) > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise ValueError(f"File exceeds maximum allowed size of {max_mb} MB.")

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")

    # Magic-byte / content validation
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise ValueError("Invalid PDF file: missing %PDF header.")
    elif ext == ".docx" and not data.startswith(b"PK"):
        raise ValueError("Invalid DOCX file: expected ZIP/PK container.")
    elif ext == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG file: bad magic bytes.")
    elif ext in {".jpg", ".jpeg"} and not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Invalid JPEG file: bad magic bytes.")
    elif ext in {".txt", ".md"}:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise ValueError("Text/Markdown file is not valid readable text.") from exc

    return safe_name, ext.lstrip(".")
