"""Scan the data/files folder into the JSON shape the app expects.

Ported from the reference server.py shipped with Clinical_Notes_AutoScan_Package,
keeping its natural_name() and subject/URL derivation. The scan runs on every
/api/library request, so notes added in Explorer appear on "Refresh Files"
without a restart.
"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

DOCX_SUFFIX = ".docx"

# Word writes "~$Name.docx" owner files while a document is open. They are not
# readable as OOXML and would surface as a corrupt entry in the library.
LOCK_FILE_PREFIX = "~$"

# Folders the app or the OS owns; never treat their contents as notes.
SKIP_DIR_PREFIXES = ("_", ".")


def natural_name(name: str) -> str:
    """Turn "03_Heart_Failure.docx" into "Heart Failure"."""
    stem = re.sub(r"\.docx$", "", name, flags=re.I)
    stem = re.sub(r"^\d+[\s._-]*", "", stem)
    return stem.replace("_", " ").strip() or re.sub(r"\.docx$", "", name, flags=re.I)


def _is_skipped_dir(part: str) -> bool:
    return part.startswith(SKIP_DIR_PREFIXES)


def _docx_url(parts: tuple[str, ...]) -> str:
    return "/files/" + "/".join(urllib.parse.quote(part) for part in parts)


def scan_library(files_root: Path, master_name: str = "Clinical Notes") -> dict:
    files_root = Path(files_root)
    files_root.mkdir(parents=True, exist_ok=True)

    documents = []
    for path in sorted(files_root.rglob(f"*{DOCX_SUFFIX}"), key=lambda p: str(p).lower()):
        if not path.is_file():
            continue
        if path.name.startswith(LOCK_FILE_PREFIX):
            continue

        rel = path.relative_to(files_root)
        parts = rel.parts

        # A note buried under "_archive" or ".sync" is not part of the library.
        if any(_is_skipped_dir(part) for part in parts[:-1]):
            continue

        documents.append(
            {
                "subject": parts[0] if len(parts) >= 2 else "Unfiled",
                "fileName": path.name,
                "displayName": natural_name(path.name),
                "path": rel.as_posix(),
                "url": _docx_url(parts),
            }
        )

    return {"masterName": master_name, "documents": documents}


def resolve_docx(files_root: Path, relative: str) -> Path | None:
    """Map a "/files/..." style relative path to a real file, safely.

    Returns None if the path escapes files_root or does not exist. The URL is
    built from user-controlled folder and file names, so containment is checked
    after resolution rather than by string inspection.
    """
    files_root = Path(files_root).resolve()
    relative = (relative or "").strip().lstrip("/")
    if not relative:
        return None

    decoded = urllib.parse.unquote(relative).replace("\\", "/")
    candidate = (files_root / decoded).resolve()

    if not candidate.is_relative_to(files_root):
        return None
    if not candidate.is_file():
        return None
    return candidate
