"""The only operations that write into ``data\\files``.

Every other subject folder is strictly read-only: the library scanner only globs
and opens for reading. These functions are handed a root and refuse anything that
escapes it, so a hostile or buggy client cannot reach the user's real notes even
though it supplies the filename. Which root it gets is decided by the server from
a fixed allow-list of two folders - ``My Notes``, where a newly generated note is
saved, and ``AI Notes``, the earlier destination, kept writable so notes already
there can still be renamed or deleted.

Deletes move the file into ``data\\trash`` rather than unlinking it. The user
chose that over permanent deletion and over the Recycle Bin, so a mis-click is
recoverable from Explorer without the app needing an undo UI.

Names are always re-derived through :func:`safe_name` instead of being trusted:
the AI supplies the title, and a title containing ``..\\`` or a drive letter must
never become a path.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import time
from pathlib import Path

log = logging.getLogger("cnl_desktop.ai_notes")

DOCX_SUFFIX = ".docx"

# NTFS-reserved characters plus the control range. Backslash and slash both die
# here, which is what makes a traversal attempt collapse into a harmless name.
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MAX_STEM = 120


class AiNotesError(RuntimeError):
    """A refusal whose message is safe to show the user."""


def _drop_remote(path: Path) -> None:
    return


def safe_name(name: str) -> str | None:
    """Reduce a supplied title to one safe ``.docx`` filename, or None."""
    stem = _UNSAFE.sub("_", str(name or "")).strip(" .")
    stem = re.sub(r"\.docx$", "", stem, flags=re.I).strip(" .")
    if not stem or stem.startswith("~$"):
        return None
    if len(stem) > _MAX_STEM:
        stem = stem[:_MAX_STEM].rstrip(" .")
    return f"{stem}{DOCX_SUFFIX}" if stem else None


def _resolve(note_root: Path, name: str) -> Path | None:
    """Map a supplied name onto a path inside note_root, or None if unsafe."""
    safe = safe_name(name)
    if safe is None:
        return None
    note_root = Path(note_root).resolve()
    candidate = (note_root / safe).resolve()
    # safe_name already removed every separator, so this cannot fail; it stays
    # because it is the actual security boundary and must not depend on that.
    if not candidate.is_relative_to(note_root):
        log.warning("rejected note path escaping %s: %r", note_root.name, name)
        return None
    return candidate


def _free(target: Path) -> Path:
    """``Note.docx`` -> ``Note (2).docx`` when the name is taken.

    Overwriting would silently destroy a note the user generated earlier, and
    neither the title nor the timestamp is unique enough to assume otherwise.
    """
    if not target.exists():
        return target
    for index in range(2, 1000):
        candidate = target.with_name(f"{target.stem} ({index}){target.suffix}")
        if not candidate.exists():
            return candidate
    raise AiNotesError("Too many notes share that name. Rename one first.")


def save_note(note_root: Path, name: str, blob: bytes) -> Path:
    """Write a generated .docx into note_root atomically."""
    target = _resolve(note_root, name)
    if target is None:
        raise AiNotesError("That note name is not usable.")

    note_root = Path(note_root).resolve()
    note_root.mkdir(parents=True, exist_ok=True)
    target = _free(target)

    fd, tmp_name = tempfile.mkstemp(dir=str(note_root), prefix=".tmp-", suffix=DOCX_SUFFIX)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    log.info("saved AI note: %s (%d bytes)", target.name, len(blob))
    return target


def rename_note(note_root: Path, old: str, new: str) -> Path:
    """Rename a note inside note_root. Both ends stay inside the same folder."""
    src = _resolve(note_root, old)
    dst = _resolve(note_root, new)
    if src is None or dst is None:
        raise AiNotesError("That note name is not usable.")
    if not src.is_file():
        raise AiNotesError("That note is no longer in the folder it was listed from.")
    if dst.exists():
        raise AiNotesError("A note with that name already exists.")

    src.rename(dst)
    log.info("renamed AI note: %s -> %s", src.name, dst.name)
    return dst


def _trash_name(trash_root: Path, filename: str) -> Path:
    """Timestamp-prefixed so deleting two notes called the same thing keeps both."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return _free(trash_root / f"{stamp}__{filename}")


def delete_note(note_root: Path, trash_root: Path, name: str) -> Path:
    """Move one note out of note_root and into the trash folder."""
    src = _resolve(note_root, name)
    if src is None:
        raise AiNotesError("That note name is not usable.")
    if not src.is_file():
        raise AiNotesError("That note is no longer in the folder it was listed from.")

    trash_root = Path(trash_root).resolve()
    trash_root.mkdir(parents=True, exist_ok=True)
    dest = _trash_name(trash_root, src.name)

    # Same volume as data\files, so os.replace is an atomic move, not a copy.
    os.replace(src, dest)
    _drop_remote(src)
    log.info("moved AI note to trash: %s -> %s", src.name, dest.name)
    return dest


def delete_folder(note_root: Path, trash_root: Path) -> int:
    """Move every note in note_root to the trash and report how many went.

    The folder itself stays, because it is where the next generated note is saved
    and both the HTML app and the library scanner look for it by that name.
    """
    note_root = Path(note_root).resolve()
    if not note_root.is_dir():
        return 0

    trash_root = Path(trash_root).resolve()
    trash_root.mkdir(parents=True, exist_ok=True)

    moved = 0
    for path in sorted(note_root.glob(f"*{DOCX_SUFFIX}")):
        if path.name.startswith("~$") or not path.is_file():
            continue
        os.replace(path, _trash_name(trash_root, path.name))
        _drop_remote(path)
        moved += 1
    log.info("moved %d AI note(s) to trash", moved)
    return moved
