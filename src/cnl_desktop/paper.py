"""The PDF shelf and the notebooks, and the indexes that order them.

Two kinds of thing live here and they are not symmetric. A PDF is a file the user
put in the PDFs folder and this module only records what the folder cannot say: the
name it is listed under, which group it sits in, and when it arrived. A notebook has
no file at all - it is a count of blank pages and the ink drawn on them, so the
index is the notebook and the folder beside it only exists to hold what gets
attached to its pages.

That difference decides what happens when the two disagree with the disk. A PDF
missing from the folder is dropped from the listing, because the file was the thing
and it is gone. A notebook whose folder is missing is kept and its folder remade,
because the index was the thing and a folder is cheap to recreate.

Everything is stored as a small JSON file under data/paper, rewritten whole. These
are lists of tens of rows, not thousands, and rewriting one is cheaper than any
scheme that would let two writers interleave. A lock serialises them because the
server is threaded.

Nothing here opens a PDF. Page counts come from pdf_engine, and are asked for once
when a file is taken onto the shelf rather than every time the shelf is drawn.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path

from . import paths

log = logging.getLogger("cnl_desktop.paper")


class PaperError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# The index files, all under data/paper.
PDFS_INDEX = "pdfs.json"
PDF_FOLDERS_INDEX = "pdf_folders.json"
NOTEBOOKS_INDEX = "notebooks.json"
OUTLINES_INDEX = "outlines.json"
DROPPED_INDEX = "dropped.json"

# Dropped into a notebook's folder so the folder is recognisable as one in Explorer
# rather than looking like an empty directory somebody could tidy away.
NOTEBOOK_MARKER = ".cortex-notebook.json"
NOTEBOOK_VISIBLE_MARKER = "notebook.json"
NOTEBOOK_MARKERS = (NOTEBOOK_VISIBLE_MARKER, NOTEBOOK_MARKER)

# A name is display text on one row of a list, not a path, so the cap is about the
# row. The folder made from it is sanitised separately.
_MAX_NAME = 120

# A notebook is a pad, not a book. Past this the page list is not something anyone
# scrolls, and every page costs an ink record.
_MAX_NOTEBOOK_PAGES = 500

# What a shelf holds before the listing stops being a listing.
_MAX_ITEMS = 2000
_MAX_FOLDERS = 200

# The largest PDF that may be imported through the app. Matches pdf_engine's own
# ceiling, since a file this side would accept and that side would refuse to open is
# a file that lands on the shelf and then fails at every page.
_MAX_PDF_BYTES = 512 * 1024 * 1024

# A page of user-added bookmarks per document. These are typed by hand, one row at
# a time, so this is far past anything real.
_MAX_OUTLINE_ROWS = 2000

_UNSAFE_FILE = re.compile(r'[\\/:*?"<>|\x00-\x1F]')

_LOCK = threading.RLock()

# Paper indexes and Storage listings are pulled once, then again from Refresh.
# The shelf is polled every few seconds; asking Firebase each time would stall it.
_INDEX_PULLED = False
_REMOTE_PAPER_AT = 0.0
_REMOTE_PDF_ROWS: list[dict] = []
_REMOTE_NB_ROWS: list[dict] = []
_REMOTE_PAPER_TTL = 30.0
_DROPPED_PDFS: set[tuple[str, str]] = set()
_DROPPED_NOTEBOOKS: set[str] = set()
_REMOTE_PAPER_OK = False


# ---- names and ids -----------------------------------------------------------


def clean_name(value, fallback: str = "Untitled") -> str:
    """One display name, trimmed and capped. Never a path."""
    name = " ".join(str(value or "").split())
    return name[:_MAX_NAME] or fallback


def folder_name(value: str, fallback: str = "Notebook") -> str:
    """A display name reduced to something that can be a folder on NTFS.

    Trailing dots and spaces go as well as the illegal characters: Windows accepts
    them in a string and then resolves the path to a different name, so a notebook
    called "Ch. 1 ." would be made in one folder and looked for in another.
    """
    cleaned = _UNSAFE_FILE.sub("_", str(value or "")).strip(" .")
    return cleaned[:_MAX_NAME] or fallback


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


def _now_ms() -> int:
    return int(time.time() * 1000)


# ---- the index files ---------------------------------------------------------


def _index_path(data_root: Path, name: str) -> Path:
    return paths.paper_dir(data_root) / name


def _read_index(data_root: Path, name: str, default):
    """One index file, or `default` when it is absent or unreadable.

    Unreadable is treated as absent rather than raised, on the same policy the rest
    of the app follows: a corrupt index should cost the ordering of a list, which
    the user can redo, and not the ability to open the app.
    """
    path = _index_path(data_root, name)
    if not path.is_file():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.exception("corrupt paper index: %s", path)
        return default
    return payload if isinstance(payload, type(default)) else default


def _write_index(data_root: Path, name: str, payload) -> Path:
    """Replace one index atomically, so a crash cannot leave half a list."""
    path = _index_path(data_root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def _rows(data_root: Path, name: str) -> list:
    """One index as a list of dicts, with anything else in it dropped."""
    stored = _read_index(data_root, name, [])
    return [row for row in stored if isinstance(row, dict)]


def _stable_id(kind: str, *parts: str) -> str:
    raw = "|".join((kind,) + tuple(str(part).casefold() for part in parts))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def pull_paper_indexes(data_root: Path, force: bool = False) -> None:
    """Bring Master's paper indexes into the local cache.

    Notes already read ``library_catalog.json``. PDFs and notebooks live in
    ``paper/*.json`` plus the Storage listing, and Windows was only reading the
    local copies - which stay empty until this pull runs.
    """
    global _INDEX_PULLED
    if _INDEX_PULLED and not force:
        return
    _INDEX_PULLED = True
    _load_dropped(data_root)
    _prune_ghost_paper(data_root)


def refresh_from_master(data_root: Path) -> None:
    """Force the same pull Master's pull-to-refresh does for paper."""
    global _INDEX_PULLED, _REMOTE_PAPER_AT
    _INDEX_PULLED = False
    _REMOTE_PAPER_AT = 0.0
    pull_paper_indexes(data_root, force=True)
    _remote_paper_rows(force=True)
    adopt_pdfs(data_root)


def _catalog_payload(data_root: Path) -> dict:
    dest = paths.study_dir(data_root) / "library_catalog.json"
    if not dest.is_file():
        return {}
    try:
        payload = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _pdfs_from_catalog(data_root: Path) -> list[dict]:
    rows = []
    for raw in _catalog_payload(data_root).get("pdfs") or []:
        if not isinstance(raw, dict):
            continue
        path = str(raw.get("path") or raw.get("file") or "").replace("\\", "/").lstrip("/")
        if path.lower().startswith("pdfs/"):
            path = path[5:]
        parts = [part for part in path.split("/") if part]
        file_name = str(raw.get("file") or (parts[-1] if parts else "")).strip()
        if not file_name.lower().endswith(".pdf"):
            if file_name:
                file_name += ".pdf"
        folder = str(raw.get("folder") or (parts[0] if len(parts) >= 2 else "")).strip()
        row = _pdf_row(
            {
                "id": str(raw.get("id") or "").strip() or _stable_id("pdf", folder, file_name),
                "name": raw.get("name") or raw.get("displayName"),
                "file": file_name,
                "pages": raw.get("pages") or 1,
                "addedAt": raw.get("addedAt") or 0,
                "folder": folder,
            }
        )
        if row:
            rows.append(row)
    return rows


def _notebooks_from_catalog(data_root: Path) -> list[dict]:
    rows = []
    for raw in _catalog_payload(data_root).get("notebooks") or []:
        if not isinstance(raw, dict):
            continue
        folder = str(raw.get("folder") or raw.get("name") or "").strip()
        name = raw.get("name") or folder
        row = _notebook_row(
            {
                "id": str(raw.get("id") or "").strip() or _stable_id("nb", folder or name),
                "name": name,
                "ruled": raw.get("ruled", True),
                "pages": raw.get("pages") or 1,
                "createdAt": raw.get("createdAt") or 0,
                "folder": folder or name,
            }
        )
        if row:
            rows.append(row)
    return rows


def _load_dropped(data_root: Path) -> None:
    raw = _read_index(data_root, DROPPED_INDEX, {})
    if not isinstance(raw, dict):
        return
    for item in raw.get("pdfs") or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            _DROPPED_PDFS.add((str(item[0]).lower(), str(item[1]).lower()))
        elif isinstance(item, dict):
            _DROPPED_PDFS.add(
                (str(item.get("folder") or "").lower(), str(item.get("file") or "").lower())
            )
    for item in raw.get("notebooks") or []:
        _DROPPED_NOTEBOOKS.add(str(item).lower())


def _persist_dropped(data_root: Path) -> None:
    _write_index(
        data_root,
        DROPPED_INDEX,
        {
            "pdfs": [list(key) for key in sorted(_DROPPED_PDFS)],
            "notebooks": sorted(_DROPPED_NOTEBOOKS),
        },
    )


def _pdf_is_local(data_root: Path, row: dict) -> bool:
    return (paths.pdfs_dir(data_root) / _relative_of(row)).is_file()


def _notebook_is_local(data_root: Path, row: dict) -> bool:
    """A folder on disk is enough. New notebooks only have the marker until a page is saved."""
    return notebook_dir(data_root, row).is_dir()


def _prune_ghost_paper(data_root: Path) -> None:
    """Drop index rows that were deleted or that no longer exist in Storage."""
    _load_dropped(data_root)
    remote_pdfs, remote_nbs = _remote_paper_rows(force=False)
    remote_pdf_keys = {_pdf_drop_key(row) for row in remote_pdfs}
    remote_nb_keys = {_nb_drop_key(row) for row in remote_nbs}

    pdfs = [row for row in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if row]
    kept_pdfs = []
    for row in pdfs:
        key = _pdf_drop_key(row)
        if _pdf_is_local(data_root, row):
            _DROPPED_PDFS.discard(key)
            kept_pdfs.append(row)
            continue
        if key in _DROPPED_PDFS:
            continue
        if _REMOTE_PAPER_OK and key not in remote_pdf_keys:
            _DROPPED_PDFS.add(key)
            continue
        kept_pdfs.append(row)
    if kept_pdfs != pdfs:
        _write_index(data_root, PDFS_INDEX, kept_pdfs)

    notebooks = [row for row in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if row]
    kept_nbs = []
    for row in notebooks:
        key = _nb_drop_key(row)
        if _notebook_is_local(data_root, row):
            _DROPPED_NOTEBOOKS.discard(key)
            kept_nbs.append(row)
            continue
        if key in _DROPPED_NOTEBOOKS:
            continue
        if _REMOTE_PAPER_OK and key not in remote_nb_keys:
            _DROPPED_NOTEBOOKS.add(key)
            continue
        kept_nbs.append(row)
    if kept_nbs != notebooks:
        _write_index(data_root, NOTEBOOKS_INDEX, kept_nbs)
    if kept_pdfs != pdfs or kept_nbs != notebooks:
        _persist_dropped(data_root)


def _remote_paper_rows(force: bool = False) -> tuple[list[dict], list[dict]]:
    """PDF and notebook rows from Storage when the local index has not caught up."""
    global _REMOTE_PAPER_AT, _REMOTE_PDF_ROWS, _REMOTE_NB_ROWS, _REMOTE_PAPER_OK
    now = time.time()
    if not force and _REMOTE_PAPER_AT and now - _REMOTE_PAPER_AT < _REMOTE_PAPER_TTL:
        return _REMOTE_PDF_ROWS, _REMOTE_NB_ROWS

    _REMOTE_PDF_ROWS = []
    _REMOTE_NB_ROWS = []
    _REMOTE_PAPER_AT = now
    _REMOTE_PAPER_OK = False
    return _REMOTE_PDF_ROWS, _REMOTE_NB_ROWS


def _pdf_drop_key(row: dict) -> tuple[str, str]:
    return (str(row.get("folder") or "").lower(), str(row.get("file") or "").lower())


def _nb_drop_key(row: dict) -> str:
    return str(row.get("folder") or row.get("name") or "").lower()


def _forget_remote_paper() -> None:
    global _REMOTE_PAPER_AT, _REMOTE_PDF_ROWS, _REMOTE_NB_ROWS, _REMOTE_PAPER_OK
    _REMOTE_PAPER_AT = 0.0
    _REMOTE_PDF_ROWS = []
    _REMOTE_NB_ROWS = []
    _REMOTE_PAPER_OK = False


def _drop_remote_pdf(row: dict) -> None:
    _forget_remote_paper()


def _drop_remote_notebook(row: dict) -> None:
    _forget_remote_paper()


def _merge_pdf_rows(data_root: Path, rows: list[dict], live: bool = False) -> list[dict]:
    rows = [row for row in rows if _pdf_drop_key(row) not in _DROPPED_PDFS]
    known = {_pdf_drop_key(row) for row in rows}
    if not live:
        return rows
    remote, _ = _remote_paper_rows(force=True)
    for extra in remote:
        key = _pdf_drop_key(extra)
        if key in known or key in _DROPPED_PDFS:
            continue
        known.add(key)
        rows.append(extra)
    return rows


def _merge_notebook_rows(data_root: Path, rows: list[dict], live: bool = False) -> list[dict]:
    rows = [row for row in rows if _nb_drop_key(row) not in _DROPPED_NOTEBOOKS]
    known = {row["id"] for row in rows}
    folders = {row["folder"].lower() for row in rows}
    if not live:
        return rows
    _, remote = _remote_paper_rows(force=True)
    for extra in remote:
        folder = extra["folder"].lower()
        if extra["id"] in known or folder in folders or folder in _DROPPED_NOTEBOOKS:
            continue
        known.add(extra["id"])
        folders.add(folder)
        rows.append(extra)
    return rows


def _read_notebook_marker(folder: Path) -> dict:
    for name in NOTEBOOK_MARKERS:
        path = folder / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def _merge_notebook_rows_from_disk(data_root: Path, rows: list[dict]) -> list[dict]:
    """Pick up notebooks Master uploaded into Notebooks/ once OneDrive syncs them."""
    root = paths.notebooks_dir(data_root)
    if not root.is_dir():
        return rows
    known_ids = {row["id"] for row in rows}
    folders = {row["folder"].lower() for row in rows}
    changed = False
    for folder in root.iterdir():
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        key = folder.name.lower()
        if key in _DROPPED_NOTEBOOKS:
            continue
        marker = _read_notebook_marker(folder)
        extra = _notebook_row(
            {
                "id": str(marker.get("id") or "").strip() or _stable_id("nb", folder.name),
                "name": marker.get("name") or folder.name,
                "ruled": marker.get("ruled", True),
                "pages": marker.get("pages") or 1,
                "createdAt": marker.get("createdAt") or 0,
                "folder": folder.name,
            }
        )
        if not extra:
            continue
        if extra["id"] in known_ids or key in folders:
            continue
        known_ids.add(extra["id"])
        folders.add(key)
        rows.append(extra)
        changed = True
    if changed:
        with _LOCK:
            _write_index(data_root, NOTEBOOKS_INDEX, rows)
    return rows


# ---- the PDF shelf -----------------------------------------------------------


def _pdf_row(row: dict) -> dict | None:
    """One stored PDF row, or None when it is missing what identifies it."""
    item_id = str(row.get("id") or "").strip()
    file_name = str(row.get("file") or "").strip()
    if not item_id or not file_name:
        return None

    try:
        pages = max(1, int(row.get("pages") or 1))
    except (TypeError, ValueError):
        pages = 1
    try:
        added = int(row.get("addedAt") or 0)
    except (TypeError, ValueError):
        added = 0

    return {
        "id": item_id,
        "name": clean_name(row.get("name"), Path(file_name).stem),
        "file": file_name,
        "pages": pages,
        "addedAt": added,
        "folder": clean_name(row.get("folder"), ""),
    }


def _relative_of(row: dict) -> str:
    """Where a row's file sits under the PDFs folder."""
    folder = folder_name(row["folder"], "") if row["folder"] else ""
    return f"{folder}/{row['file']}" if folder else row["file"]


def list_pdfs(data_root: Path, refresh: bool = False, live: bool = False) -> list:
    """Every PDF on the shelf, newest first.

    Startup uses the catalog and cached indexes. Live / refresh also lists Storage
    so a book that has not been downloaded yet still appears.
    """
    live = live or refresh
    pull_paper_indexes(data_root, force=refresh)
    _prune_ghost_paper(data_root)
    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
    rows = _merge_pdf_rows(data_root, rows, live=live)
    rows.sort(key=lambda r: (-r["addedAt"], r["name"].lower()))

    # The path is derived rather than stored, and folder_name() can change the
    # folder on the way through, so the view cannot rebuild it from the name it is
    # shown. It is handed over already made: it is what every later request about
    # this PDF - pages, outline, ink - is keyed on.
    return [dict(row, path=_relative_of(row)) for row in rows]


def _unused_pdf_name(folder: Path, stem: str) -> Path:
    """A free path keeping the name the file arrived with.

    Not _free_name, which stamps the time onto the front. That is right for the
    trash, where the name only has to be unique and nobody reads it, and wrong for
    a shelf, where the name is the row: importing "Physiology Review.pdf" should
    shelve Physiology Review, not 20260916-175550__Physiology Review.
    """
    candidate = folder / f"{stem}.pdf"
    for n in range(2, 1000):
        if not candidate.exists():
            return candidate
        candidate = folder / f"{stem} ({n}).pdf"
    raise PaperError("Too many PDFs already share that name.")


def import_pdf(data_root: Path, name, blob: bytes, folder=None) -> dict:
    """Copy a PDF the user picked into the shelf folder, and return its row.

    The folder beside their notes is the store, so importing is a copy into it and
    then the same adoption a file dropped there by hand goes through. Copied rather
    than referenced in place: the shelf has to keep working when the PDF came off a
    USB stick or a Downloads folder they later empty.

    The bytes are checked for a PDF header before anything is written. The picker
    filters by extension, which says nothing about what is actually in the file, and
    a renamed .docx would otherwise land on the shelf and fail at every page.
    """
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 32:
        raise PaperError("That file has nothing in it.")
    if not bytes(blob[:5]).startswith(b"%PDF-"):
        raise PaperError("That is not a PDF.")
    if len(blob) > _MAX_PDF_BYTES:
        raise PaperError("That PDF is too large to import.")

    # folder_name, not clean_name: clean_name is for a row's display text and lets
    # separators through, and this string is about to be a file name. A picked file
    # is named by whoever made it, which need not have been this user.
    stem = folder_name(re.sub(r"\.pdf$", "", str(name or ""), flags=re.I), "Document")
    root = paths.pdfs_dir(data_root)
    target_dir = root / folder_name(folder, "") if folder else root
    target_dir.mkdir(parents=True, exist_ok=True)

    with _LOCK:
        target = _unused_pdf_name(target_dir, stem)
        fd, tmp_name = tempfile.mkstemp(dir=str(target_dir), prefix=".tmp-", suffix=".pdf")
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

    log.info("imported PDF: %s (%d bytes)", target.name, len(blob))

    # Adoption is what puts it on the shelf and reads its page count, and it is the
    # same path a hand-dropped file takes, so there is one way a PDF becomes a row.
    adopt_pdfs(data_root)

    wanted = target.name.lower()
    for row in list_pdfs(data_root):
        if row["file"].lower() == wanted:
            return row
    raise PaperError("That PDF was saved but could not be listed.")


def adopt_pdfs(data_root: Path) -> int:
    """Take any unlisted PDF in the folder onto the shelf, and say how many.

    The folder is the user's own and they will drop files into it directly, so the
    shelf has to notice. Page counts are read here because this runs once per new
    file rather than once per listing.
    """
    from . import pdf_engine

    root = paths.pdfs_dir(data_root)
    if not root.is_dir():
        return 0

    found: list[tuple[str, str]] = []
    for path in _pdf_files(root):
        found.append(("", path.name))
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
        for path in _pdf_files(folder):
            found.append((folder.name, path.name))

    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        known = {(r["folder"].lower(), r["file"].lower()) for r in rows}

        added = 0
        dropped_changed = False
        for folder, file_name in found:
            key = (folder.lower(), file_name.lower())
            if key in _DROPPED_PDFS:
                _DROPPED_PDFS.discard(key)
                dropped_changed = True
            if key in known:
                continue
            if len(rows) >= _MAX_ITEMS:
                log.warning("PDF shelf is full at %d rows", _MAX_ITEMS)
                break
            rows.append(
                {
                    "id": _new_id(),
                    "name": clean_name(Path(file_name).stem, "Document"),
                    "file": file_name,
                    "pages": pdf_engine.page_count(root / folder / file_name if folder else root / file_name),
                    "addedAt": _now_ms(),
                    "folder": clean_name(folder, ""),
                }
            )
            known.add(key)
            added += 1

        if added:
            _write_index(data_root, PDFS_INDEX, rows)
            log.info("took %d new PDF(s) onto the shelf", added)
        if dropped_changed:
            _persist_dropped(data_root)
    return added


def _pdf_files(folder: Path) -> list[Path]:
    """PDFs sitting in one directory, ignoring temp names and non-files."""
    if not folder.is_dir():
        return []
    return sorted(
        (
            path
            for path in folder.iterdir()
            if path.is_file()
            and path.suffix.lower() == ".pdf"
            and not path.name.startswith(".")
        ),
        key=lambda path: path.name.lower(),
    )


def list_pdf_folders(data_root: Path) -> list:
    """Every PDF group: the ones on disk and the empty ones the user made."""
    pull_paper_indexes(data_root)
    root = paths.pdfs_dir(data_root)
    named: dict[str, str] = {}

    with _LOCK:
        for name in _read_index(data_root, PDF_FOLDERS_INDEX, []):
            clean = clean_name(name, "")
            if clean:
                named.setdefault(clean.lower(), clean)

    if root.is_dir():
        for path in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
            named.setdefault(path.name.lower(), path.name)

    return [named[key] for key in sorted(named)]


def create_pdf_folder(data_root: Path, name) -> str:
    """Make one PDF group and return the name it was made under."""
    clean = clean_name(name, "")
    if not clean:
        raise PaperError("A folder needs a name.")

    with _LOCK:
        existing = list_pdf_folders(data_root)
        if any(f.lower() == clean.lower() for f in existing):
            raise PaperError(f"There is already a folder called {clean}.")
        if len(existing) >= _MAX_FOLDERS:
            raise PaperError("There are too many folders already.")

        (paths.pdfs_dir(data_root) / folder_name(clean, "Folder")).mkdir(parents=True, exist_ok=True)
        _write_index(data_root, PDF_FOLDERS_INDEX, existing + [clean])

    log.info("made PDF folder: %s", clean)
    return clean


def _find(rows: list, item_id: str) -> int:
    wanted = str(item_id or "").strip()
    for index, row in enumerate(rows):
        if row["id"] == wanted:
            return index
    raise PaperError("That is no longer on the shelf.")


def rename_pdf(data_root: Path, item_id, name) -> dict:
    """Change the name one PDF is listed under. The file keeps its own name."""
    clean = clean_name(name, "")
    if not clean:
        raise PaperError("A PDF needs a name.")

    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        index = _find(rows, item_id)
        rows[index]["name"] = clean
        _write_index(data_root, PDFS_INDEX, rows)
    return rows[index]


def move_pdf(data_root: Path, item_id, folder) -> dict:
    """Move one PDF into a group, or out of every group when folder is blank."""
    target = clean_name(folder, "")

    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        index = _find(rows, item_id)
        row = rows[index]
        if row["folder"].lower() == target.lower():
            return row

        root = paths.pdfs_dir(data_root)
        source = root / _relative_of(row)
        if not source.is_file():
            raise PaperError("That PDF is no longer there.")

        destination = root / folder_name(target, "Folder") if target else root
        destination.mkdir(parents=True, exist_ok=True)
        landing = destination / row["file"]
        if landing.exists() and landing != source:
            raise PaperError(f"There is already a PDF called {row['file']} there.")

        os.replace(source, landing)
        row["folder"] = target
        _write_index(data_root, PDFS_INDEX, rows)

    log.info("moved PDF %s to %s", row["file"], target or "the shelf root")
    return row


def delete_pdf(data_root: Path, item_id) -> dict:
    """Take one PDF off the shelf and leave the file in the trash folder.

    Moved rather than unlinked, on the policy the rest of the app follows: a
    mis-click is recoverable from Explorer without the app needing an undo.
    """
    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        index = _find(rows, item_id)
        row = rows.pop(index)

        source = paths.pdfs_dir(data_root) / _relative_of(row)
        if source.is_file():
            trash = paths.trash_dir(data_root)
            trash.mkdir(parents=True, exist_ok=True)
            os.replace(source, _free_name(trash, row["file"]))

        _DROPPED_PDFS.add(_pdf_drop_key(row))
        _write_index(data_root, PDFS_INDEX, rows)
        _persist_dropped(data_root)

    _drop_remote_pdf(row)
    log.info("took PDF off the shelf: %s", row["file"])
    return row


def _free_name(folder: Path, file_name: str) -> Path:
    """A path in `folder` that nothing is using yet."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    stem, suffix = Path(file_name).stem, Path(file_name).suffix
    candidate = folder / f"{stamp}__{stem}{suffix}"
    for n in range(2, 1000):
        if not candidate.exists():
            return candidate
        candidate = folder / f"{stamp}__{n}_{stem}{suffix}"
    raise PaperError("Too many files share that name. Empty the trash folder first.")


# ---- notebooks ---------------------------------------------------------------


def _notebook_row(row: dict) -> dict | None:
    item_id = str(row.get("id") or "").strip()
    if not item_id:
        return None

    try:
        pages = min(_MAX_NOTEBOOK_PAGES, max(1, int(row.get("pages") or 1)))
    except (TypeError, ValueError):
        pages = 1
    try:
        created = int(row.get("createdAt") or 0)
    except (TypeError, ValueError):
        created = 0

    name = clean_name(row.get("name"), "Notebook")
    return {
        "id": item_id,
        "name": name,
        "ruled": bool(row.get("ruled")),
        "pages": pages,
        "createdAt": created,
        "folder": clean_name(row.get("folder"), name),
    }


def list_notebooks(data_root: Path, refresh: bool = False, live: bool = False) -> list:
    """Every notebook, newest first.

    Startup uses the catalog and cached indexes. Live / refresh also lists Storage.
    A notebook whose folder has gone is kept and the folder remade.
    """
    live = live or refresh
    pull_paper_indexes(data_root, force=refresh)
    _prune_ghost_paper(data_root)
    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
    rows = _merge_notebook_rows(data_root, rows, live=live)
    rows = _merge_notebook_rows_from_disk(data_root, rows)
    rows.sort(key=lambda r: (-r["createdAt"], r["name"].lower()))
    return rows


def notebook_dir(data_root: Path, row: dict) -> Path:
    """Where one notebook's folder is."""
    return paths.notebooks_dir(data_root) / folder_name(row["folder"] or row["name"])


def _ensure_notebook_folder(data_root: Path, row: dict) -> Path:
    """Make a notebook's folder and its marker if either has gone missing."""
    folder = notebook_dir(data_root, row)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        body = json.dumps(
            {"id": row["id"], "name": row["name"], "ruled": row["ruled"], "pages": row["pages"]},
            indent=2,
        )
        for name in NOTEBOOK_MARKERS:
            marker = folder / name
            if not marker.is_file():
                marker.write_text(body, encoding="utf-8")
    except OSError:
        log.exception("could not make the folder for notebook %s", row["id"])
    return folder


def create_notebook(data_root: Path, name, ruled: bool = True) -> dict:
    """Start a notebook of one blank page, and return it."""
    clean = clean_name(name, "Notebook")

    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        if len(rows) >= _MAX_ITEMS:
            raise PaperError("There are too many notebooks already.")

        row = {
            "id": _new_id(),
            "name": clean,
            "ruled": bool(ruled),
            "pages": 1,
            "createdAt": _now_ms(),
            "folder": _free_folder(data_root, clean, rows),
        }
        _ensure_notebook_folder(data_root, row)
        _DROPPED_NOTEBOOKS.discard(_nb_drop_key(row))
        _write_index(data_root, NOTEBOOKS_INDEX, rows + [row])
        _persist_dropped(data_root)

    log.info("started notebook: %s (%s)", clean, "ruled" if ruled else "blank")
    return row


def _free_folder(data_root: Path, name: str, rows: list) -> str:
    """A folder name no other notebook is using, and nothing is on disk under.

    Two notebooks may share a display name - they are the user's to name - so the
    folder is what has to be made unique, by the same "(2)" suffix Explorer uses.
    """
    stem = folder_name(name)
    taken = {r["folder"].lower() for r in rows}
    root = paths.notebooks_dir(data_root)

    if stem.lower() not in taken and not (root / stem).exists():
        return stem
    for n in range(2, 1000):
        candidate = f"{stem} ({n})"
        if candidate.lower() not in taken and not (root / candidate).exists():
            return candidate
    raise PaperError("Too many notebooks share that name.")


def rename_notebook(data_root: Path, item_id, name) -> dict:
    """Rename a notebook. Its folder keeps the name it was made under.

    The folder is left alone because the ink on its pages is keyed to the notebook's
    id rather than its folder, and renaming the folder would only risk colliding
    with another one for no gain the user can see.
    """
    clean = clean_name(name, "")
    if not clean:
        raise PaperError("A notebook needs a name.")

    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        index = _find(rows, item_id)
        rows[index]["name"] = clean
        _ensure_notebook_folder(data_root, rows[index])
        _write_index(data_root, NOTEBOOKS_INDEX, rows)
    return rows[index]


def set_notebook_pages(data_root: Path, item_id, pages) -> dict:
    """Set how many pages a notebook has.

    Pages are only ever added from the app, but the count is set rather than
    incremented so the one route also covers a page being taken back off the end.
    """
    try:
        wanted = int(pages)
    except (TypeError, ValueError):
        raise PaperError("That is not a number of pages.") from None
    if not (1 <= wanted <= _MAX_NOTEBOOK_PAGES):
        raise PaperError(f"A notebook holds between 1 and {_MAX_NOTEBOOK_PAGES} pages.")

    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        index = _find(rows, item_id)
        rows[index]["pages"] = wanted
        _write_index(data_root, NOTEBOOKS_INDEX, rows)
    return rows[index]


def add_notebook_page(data_root: Path, item_id) -> dict:
    """Add one blank page to the end of a notebook."""
    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        index = _find(rows, item_id)
        if rows[index]["pages"] >= _MAX_NOTEBOOK_PAGES:
            raise PaperError(f"A notebook holds at most {_MAX_NOTEBOOK_PAGES} pages.")
        rows[index]["pages"] += 1
        _write_index(data_root, NOTEBOOKS_INDEX, rows)
    return rows[index]


def delete_notebook(data_root: Path, item_id) -> dict:
    """Take a notebook off the list and move its folder into the trash."""
    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        index = _find(rows, item_id)
        row = rows.pop(index)

        folder = notebook_dir(data_root, row)
        if folder.is_dir():
            trash = paths.trash_dir(data_root)
            trash.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(folder, _free_name(trash, folder.name))
            except OSError:
                log.exception("could not move notebook folder to the trash: %s", folder)

        _DROPPED_NOTEBOOKS.add(_nb_drop_key(row))
        _write_index(data_root, NOTEBOOKS_INDEX, rows)
        _persist_dropped(data_root)

    _drop_remote_notebook(row)
    log.info("took notebook off the list: %s", row["name"])
    return row


# ---- the outline rows the user typed ------------------------------------------


def _outline_rows(raw) -> list:
    """One document's user-added outline rows, cleaned."""
    if not isinstance(raw, list):
        return []

    rows = []
    for item in raw[:_MAX_OUTLINE_ROWS]:
        if not isinstance(item, dict):
            continue
        title = clean_name(item.get("title"), "")
        if not title:
            continue
        try:
            page = max(0, int(item.get("pageIndex") or 0))
        except (TypeError, ValueError):
            page = 0
        rows.append({"title": title, "pageIndex": page})
    return rows


def read_outline(data_root: Path, key) -> list:
    """The rows the user added to one document's outline, in page order."""
    wanted = str(key or "").strip()
    if not wanted:
        return []
    with _LOCK:
        stored = _read_index(data_root, OUTLINES_INDEX, {})
    rows = _outline_rows(stored.get(wanted) if isinstance(stored, dict) else None)
    rows.sort(key=lambda r: r["pageIndex"])
    return rows


def write_outline(data_root: Path, key, rows) -> list:
    """Replace one document's user-added outline rows, and return what was kept.

    Replaced whole rather than added to one row at a time, because the view already
    holds the list it is editing and sending it back is one round trip instead of
    one per edit. An emptied list drops the key rather than storing [].
    """
    wanted = str(key or "").strip()
    if not wanted:
        raise PaperError("That outline has no document.")

    cleaned = _outline_rows(rows)
    cleaned.sort(key=lambda r: r["pageIndex"])

    with _LOCK:
        stored = _read_index(data_root, OUTLINES_INDEX, {})
        stored = stored if isinstance(stored, dict) else {}
        if cleaned:
            stored[wanted] = cleaned
        else:
            stored.pop(wanted, None)
        _write_index(data_root, OUTLINES_INDEX, stored)
    return cleaned


# ---- the keys ink is filed under ----------------------------------------------

# The same two shapes the phone uses, so a page drawn on here and a page drawn on
# there are the same record. Ink itself is stored by ink.py; these only name it.


def pdf_ink_key(item_id: str, page: int) -> str:
    return f"pdf:{item_id}:{int(page)}"


def notebook_ink_key(item_id: str, page: int) -> str:
    return f"nb:{item_id}:{int(page)}"
