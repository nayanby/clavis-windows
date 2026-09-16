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

# Dropped into a notebook's folder so the folder is recognisable as one in Explorer
# rather than looking like an empty directory somebody could tidy away.
NOTEBOOK_MARKER = ".cortex-notebook.json"

# A name is display text on one row of a list, not a path, so the cap is about the
# row. The folder made from it is sanitised separately.
_MAX_NAME = 120

# A notebook is a pad, not a book. Past this the page list is not something anyone
# scrolls, and every page costs an ink record.
_MAX_NOTEBOOK_PAGES = 500

# What a shelf holds before the listing stops being a listing.
_MAX_ITEMS = 2000
_MAX_FOLDERS = 200

# A page of user-added bookmarks per document. These are typed by hand, one row at
# a time, so this is far past anything real.
_MAX_OUTLINE_ROWS = 2000

_UNSAFE_FILE = re.compile(r'[\\/:*?"<>|\x00-\x1F]')

_LOCK = threading.RLock()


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


def list_pdfs(data_root: Path) -> list:
    """Every PDF on the shelf, newest first, with the missing ones left out.

    Dropped rather than shown greyed out: the file was the thing, and a row for a
    PDF the user deleted in Explorer is a row that can do nothing when tapped.
    """
    root = paths.pdfs_dir(data_root)
    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        alive = [r for r in rows if (root / _relative_of(r)).is_file()]
        if len(alive) != len(rows):
            log.info("dropped %d PDF row(s) whose file is gone", len(rows) - len(alive))
            _write_index(data_root, PDFS_INDEX, alive)
    alive.sort(key=lambda r: (-r["addedAt"], r["name"].lower()))

    # The path is derived rather than stored, and folder_name() can change the
    # folder on the way through, so the view cannot rebuild it from the name it is
    # shown. It is handed over already made: it is what every later request about
    # this PDF - pages, outline, ink - is keyed on.
    return [dict(row, path=_relative_of(row)) for row in alive]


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
    for path in sorted(root.glob("*.pdf"), key=lambda p: p.name.lower()):
        found.append(("", path.name))
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
        for path in sorted(folder.glob("*.pdf"), key=lambda p: p.name.lower()):
            found.append((folder.name, path.name))

    with _LOCK:
        rows = [r for r in (_pdf_row(raw) for raw in _rows(data_root, PDFS_INDEX)) if r]
        known = {(r["folder"].lower(), r["file"].lower()) for r in rows}

        added = 0
        for folder, file_name in found:
            if (folder.lower(), file_name.lower()) in known:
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
            known.add((folder.lower(), file_name.lower()))
            added += 1

        if added:
            _write_index(data_root, PDFS_INDEX, rows)
            log.info("took %d new PDF(s) onto the shelf", added)
    return added


def list_pdf_folders(data_root: Path) -> list:
    """Every PDF group: the ones on disk and the empty ones the user made."""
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

        _write_index(data_root, PDFS_INDEX, rows)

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


def list_notebooks(data_root: Path) -> list:
    """Every notebook, newest first.

    A notebook whose folder has gone is kept and the folder remade. Unlike a PDF the
    index is the notebook itself - the pages are a number and the ink is filed
    elsewhere - so there is nothing lost to drop the row over.
    """
    with _LOCK:
        rows = [r for r in (_notebook_row(raw) for raw in _rows(data_root, NOTEBOOKS_INDEX)) if r]
        for row in rows:
            _ensure_notebook_folder(data_root, row)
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
        marker = folder / NOTEBOOK_MARKER
        if not marker.is_file():
            marker.write_text(
                json.dumps({"id": row["id"], "name": row["name"], "ruled": row["ruled"]}, indent=2),
                encoding="utf-8",
            )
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
        _write_index(data_root, NOTEBOOKS_INDEX, rows + [row])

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

        _write_index(data_root, NOTEBOOKS_INDEX, rows)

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
