"""Pages of a PDF, drawn for the paper view.

The phone draws its pages with MuPDF and this draws them with the same library
through PyMuPDF, so a page fitted to a width here lands on the same pixels it would
there. What differs is who holds the document: the phone keeps one open behind a
list that scrolls, while here every page is a request, and reopening a file per
request would reparse a thousand-page book to draw one page of it. Documents are
kept open in a small cache instead, and dropped when the file on disk changes.

That cache is also why this module has a lock. MuPDF is not safe to call on one
document from two threads, and the server is threaded by design - the reader fans
out a request per visible page - so every call that touches a document holds the
lock for as long as it is inside the library.

A path arrives from the page and is joined onto the PDFs folder, so this module is
a security boundary in the same way posters.py is: the result is checked for
containment before it is opened, and a path that escapes is refused rather than
corrected.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pymupdf

from . import paths

log = logging.getLogger("cnl_desktop.pdf_engine")


class PdfError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# What the phone caps a page bitmap at, and the same reason applies: past this the
# image costs more to encode and send than the screen can show of it.
_MAX_PIXELS = 4096

# A fitted width is a CSS width the reader measured, so it is a few hundred to a
# few thousand. Outside this it is not a viewport.
_MIN_FIT_WIDTH = 16
_MAX_FIT_WIDTH = 4096

# Extra scale for sharpness on a high-DPI screen. The phone passes the same kind of
# number; 4 is past what any display asks for.
_MAX_QUALITY = 4.0

# A4 portrait, used when a page will not report its own box. The phone falls back
# to the same number.
_DEFAULT_ASPECT = 1.414

# Bookmarks are a tree and a malformed file can make a deep one. The outline is
# drawn as a list that indents, so past this depth there is nothing more to show.
_MAX_OUTLINE_DEPTH = 8
_MAX_OUTLINE_ENTRIES = 5000

# How many documents stay open. A reader looks at one book and may have another
# behind it; more than this and holding them costs more than the reparse would.
_MAX_OPEN = 4

# A document is held as the file's bytes rather than as a handle on the file, so a
# book costs its own size in memory for as long as it is open. Past this it is
# refused outright rather than opened from disk as a special case: the exception
# would be the one path that locks the file, and a limit the user is told about is
# better than a rule that holds until the file is large enough for it not to.
_MAX_PDF_BYTES = 512 * 1024 * 1024

_LOCK = threading.RLock()
_OPEN: dict[str, tuple[tuple[int, int], pymupdf.Document]] = {}


def resolve(data_root: Path, relative: str) -> Path:
    """Map a client-supplied path onto a file inside the PDFs folder.

    Raises rather than returning None, because unlike a missing study record there
    is no reading of this that means "nothing saved yet": the page asked for a
    document by name and either that name is one we will open or it is not.
    """
    cleaned = str(relative or "").strip().replace("\\", "/")
    if not cleaned:
        raise PdfError("No PDF was named.")

    root = paths.pdfs_dir(data_root).resolve()
    candidate = (root / cleaned).resolve()

    if not candidate.is_relative_to(root):
        log.warning("rejected PDF path escaping the folder: %r", relative)
        raise PdfError("That PDF is not in the PDFs folder.")
    if candidate.suffix.lower() != ".pdf":
        raise PdfError("That file is not a PDF.")
    if not candidate.is_file():
        raise PdfError("That PDF is no longer there.")
    return candidate


def _open(path: Path) -> pymupdf.Document:
    """The open document for a file, reopening it when the file has changed.

    Keyed on size and modification time rather than on the path alone, so a PDF
    replaced on disk by a newer copy is reread instead of being served out of the
    cache as the old one.

    Opened from the file's bytes rather than from the file. Windows will not let a
    file be renamed or deleted while a handle is open on it, and these are the
    user's own PDFs sitting in a folder they can see - keeping one open would mean
    the app quietly refusing to let them tidy up while it runs.

    The caller holds _LOCK.
    """
    try:
        info = path.stat()
    except OSError as err:
        raise PdfError("That PDF could not be read.") from err

    stamp = (info.st_mtime_ns, info.st_size)
    key = str(path)

    cached = _OPEN.get(key)
    if cached is not None:
        if cached[0] == stamp:
            return cached[1]
        _close(key)

    if info.st_size > _MAX_PDF_BYTES:
        raise PdfError("That PDF is too large to open.")

    try:
        document = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    except Exception as err:
        log.warning("could not open PDF %s: %s", path.name, err)
        raise PdfError("That PDF could not be opened.") from err

    if document.needs_pass:
        document.close()
        raise PdfError("That PDF is password protected.")

    while len(_OPEN) >= _MAX_OPEN:
        _close(next(iter(_OPEN)))

    _OPEN[key] = (stamp, document)
    log.info("opened PDF: %s (%d page(s))", path.name, document.page_count)
    return document


def _close(key: str) -> None:
    """Drop one open document. The caller holds _LOCK."""
    entry = _OPEN.pop(key, None)
    if entry is None:
        return
    try:
        entry[1].close()
    except Exception:
        log.exception("could not close PDF: %s", key)


def close_all() -> None:
    """Release every open document, for shutdown and for the tests."""
    with _LOCK:
        for key in list(_OPEN):
            _close(key)


def page_count(path: Path) -> int:
    """How many pages a PDF has, and never fewer than one.

    One rather than zero for an unreadable file, matching the phone: the paper view
    draws a page per row and a document reporting none would render as a blank list
    rather than as the failure it is.
    """
    with _LOCK:
        try:
            return max(1, _open(path).page_count)
        except PdfError:
            return 1


def page_aspect(path: Path, index: int) -> float:
    """One page's height over its width."""
    with _LOCK:
        document = _open(path)
        return _aspect_of(document, _page_index(document, index))


def _aspect_of(document: pymupdf.Document, index: int) -> float:
    try:
        box = document[index].rect
    except Exception:
        return _DEFAULT_ASPECT
    width = max(1.0, float(box.width))
    height = max(1.0, float(box.height))
    return height / width


def _page_index(document: pymupdf.Document, index: int) -> int:
    try:
        wanted = int(index)
    except (TypeError, ValueError):
        raise PdfError("That is not a page number.") from None
    if wanted < 0 or wanted >= document.page_count:
        raise PdfError("That page is not in this PDF.")
    return wanted


def render_page(path: Path, index: int, fit_width: int, quality: float = 1.0) -> tuple[bytes, float]:
    """Draw one page fitted to a width, and return the PNG and the page's aspect.

    Fitted to a width rather than to a box because the paper view is a column that
    scrolls: the width is the column's and the height is whatever the page's own
    shape makes it. The quality scale is drawn at and then left in the image rather
    than being scaled back down, so a high-DPI screen gets the extra pixels it can
    show and the page is asked to lay itself out only once.
    """
    try:
        width = int(fit_width)
    except (TypeError, ValueError):
        raise PdfError("That is not a page width.") from None
    if not (_MIN_FIT_WIDTH <= width <= _MAX_FIT_WIDTH):
        raise PdfError("That page width is out of range.")

    try:
        sharpness = float(quality)
    except (TypeError, ValueError):
        sharpness = 1.0
    if sharpness != sharpness or sharpness < 1.0:
        sharpness = 1.0
    sharpness = min(sharpness, _MAX_QUALITY)

    with _LOCK:
        document = _open(path)
        wanted = _page_index(document, index)
        aspect = _aspect_of(document, wanted)

        target = max(width, round(width * sharpness))
        height = max(1, round(target * aspect))

        # Both sides are capped rather than the width alone: a page far taller than
        # it is wide stays under the cap on its width and can still ask for a
        # bitmap of tens of thousands of rows.
        if target > _MAX_PIXELS or height > _MAX_PIXELS:
            down = _MAX_PIXELS / max(target, height)
            target = max(1, round(target * down))
            height = max(1, round(height * down))

        page = document[wanted]
        box = page.rect
        scale = target / max(1.0, float(box.width))

        try:
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            png = pixmap.tobytes("png")
        except Exception as err:
            log.exception("could not draw page %d of %s", wanted, path.name)
            raise PdfError("That page could not be drawn.") from err

    return png, aspect


def outline(path: Path) -> list:
    """A PDF's bookmarks as a tree of {title, pageIndex, children}.

    A tree rather than the flat list with levels that the library hands back,
    because the paper view draws it collapsed and expands a heading's children with
    it. An entry with neither a title nor children is dropped, which is what a
    bookmark pointing at nothing looks like.
    """
    with _LOCK:
        try:
            document = _open(path)
            raw = document.get_toc(simple=True)
        except PdfError:
            return []
        except Exception:
            log.exception("could not read the outline of %s", path.name)
            return []
        pages = document.page_count

    root: list = []
    stack: list[tuple[int, list]] = [(0, root)]
    made = 0

    for entry in raw:
        if made >= _MAX_OUTLINE_ENTRIES:
            break
        if not isinstance(entry, (list, tuple)) or len(entry) < 3:
            continue

        level, title, page = entry[0], entry[1], entry[2]
        try:
            level = max(1, int(level))
        except (TypeError, ValueError):
            continue

        title = str(title or "").strip()
        try:
            # The library counts pages from one here and the view counts from zero.
            # A bookmark that resolves to nothing comes back as 0 or -1 and is shown
            # against the first page rather than dropped, which is what the phone
            # does with a link it cannot resolve.
            index = max(0, min(int(page) - 1, pages - 1))
        except (TypeError, ValueError):
            index = 0

        if not title:
            continue

        while len(stack) > 1 and stack[-1][0] >= level:
            stack.pop()
        if len(stack) > _MAX_OUTLINE_DEPTH:
            continue

        node = {"title": title, "pageIndex": index, "children": []}
        stack[-1][1].append(node)
        stack.append((level, node["children"]))
        made += 1

    return root


def list_pdfs(data_root: Path) -> list:
    """Every PDF in the PDFs folder, loose ones and those inside a folder.

    Two levels and no deeper, which is the shape the phone files them in: a PDF is
    either loose or in one folder named after whatever the user grouped it under.
    Sorted by name so the list does not reorder itself between two reads.
    """
    root = paths.pdfs_dir(data_root)
    if not root.is_dir():
        return []

    found = []
    for path in _pdf_files(root):
        found.append(_described(path, "", root))
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
        for path in _pdf_files(folder):
            found.append(_described(path, folder.name, root))
    return found


def _pdf_files(folder: Path):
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


def _described(path: Path, folder: str, root: Path) -> dict:
    """One row of the PDF list.

    The page count is deliberately absent: it costs opening the file, and a folder
    of a hundred books would open all hundred to draw a list nobody has scrolled
    yet. The view asks for a count when it opens one.
    """
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return {
        "path": path.relative_to(root).as_posix(),
        "fileName": path.name,
        "title": path.stem,
        "folder": folder,
        "bytes": size,
    }
