"""Turn rendered HTML into a PDF or a PNG using the Edge that is already installed.

pywebview's EdgeChromium backend exposes only ``ExecuteScriptAsync`` and
``WebMessageReceived`` - it has no hook for ``PrintToPdfAsync`` or
``CapturePreviewAsync``, and ``CapturePreviewAsync`` would only grab the visible
viewport anyway, which is useless for a poster taller than the window. Driving a
headless Edge instead gives real print pagination for PDFs and true full-page
capture for images, with no new dependency: Edge ships with Windows and is the
same engine WebView2 is already using, so an export matches what the user sees.

The HTML arrives from our own page over the loopback server and is written to a
throwaway temp folder, never to ``data``. Each run gets its own
``--user-data-dir`` so it cannot collide with the running WebView2 profile or
with the user's own Edge profile.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

log = logging.getLogger("cnl_desktop.render")

TIMEOUT_SECONDS = 90

# A poster or note is rendered at its natural size; beyond these bounds the
# request is a mistake rather than a document, and Edge would allocate it anyway.
MAX_WIDTH = 4000
MAX_HEIGHT = 40000
MIN_WIDTH = 200
MIN_HEIGHT = 100

_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


class RenderError(RuntimeError):
    """A failure whose message is safe to show the user."""


def find_edge() -> Path:
    """Locate msedge.exe, or explain why export cannot work."""
    for candidate in _CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            return path
    on_path = shutil.which("msedge")
    if on_path:
        return Path(on_path)
    raise RenderError(
        "Microsoft Edge was not found, so saving as PDF or image is unavailable."
    )


def _clamp(value, low: int, high: int, fallback: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def _render(html: str, args: list[str], out_name: str, magic: bytes, what: str) -> bytes:
    """Run headless Edge once over a temp page and return the file it produced."""
    if not html or not html.strip():
        raise RenderError("Nothing to export yet.")

    edge = find_edge()

    with tempfile.TemporaryDirectory(prefix="cnl-render-") as work:
        root = Path(work)
        page = root / "page.html"
        page.write_text(html, encoding="utf-8")
        out = root / out_name

        command = [
            str(edge),
            f"--user-data-dir={root / 'profile'}",
            "--headless=new",
            # Without this, Edge's compat-layer relaunch hands the launch to the
            # user's already-running browser, which drops --headless and the
            # output flag: the export then waits on a file that never appears.
            "--edge-skip-compat-layer-relaunch",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--mute-audio",
            # Let web fonts and any layout settle before the page is captured,
            # otherwise text can be measured in a fallback face.
            "--virtual-time-budget=10000",
            *args,
            f"--{'print-to-pdf' if out_name.endswith('.pdf') else 'screenshot'}={out}",
            page.as_uri(),
        ]

        try:
            proc = subprocess.run(
                command, capture_output=True, timeout=TIMEOUT_SECONDS, check=False
            )
        except subprocess.TimeoutExpired:
            log.error("%s export timed out after %ds", what, TIMEOUT_SECONDS)
            raise RenderError(f"Saving as {what} took too long and was cancelled.")
        except OSError:
            log.exception("could not launch Edge for %s export", what)
            raise RenderError(f"Could not launch Microsoft Edge to save as {what}.")

        if not out.is_file() or out.stat().st_size == 0:
            tail = (proc.stderr or b"")[-500:].decode("utf-8", "replace").strip()
            log.error("%s export produced no file (exit=%s): %s", what, proc.returncode, tail)
            raise RenderError(f"Microsoft Edge could not produce the {what} file.")

        data = out.read_bytes()

    if not data.startswith(magic):
        log.error("%s export is not a valid %s file", what, what)
        raise RenderError(f"The {what} file came back malformed.")

    log.info("%s export: %d bytes", what, len(data))
    return data


def to_pdf(html: str, outline=None) -> bytes:
    """Paginated PDF. --no-pdf-header-footer drops the URL/date strip Edge adds."""
    data = _render(
        html,
        ["--no-pdf-header-footer"],
        "out.pdf",
        b"%PDF",
        "PDF",
    )
    return _with_outline(data, outline)


def _outline_rows(raw) -> list[list]:
    """Turn posted heading rows into a PyMuPDF TOC: [level, title, page]."""
    if not isinstance(raw, list):
        return []
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())
        if not title:
            continue
        try:
            level = int(item.get("level") or 1)
        except (TypeError, ValueError):
            level = 1
        rows.append([max(1, min(level, 4)), title[:180]])
    return rows


def _page_for_title(doc, title: str) -> int:
    needle = title[:48]
    if not needle:
        return 1
    for index in range(doc.page_count):
        try:
            if doc[index].search_for(needle):
                return index + 1
        except Exception:
            continue
    # Shorter fragment if the heading wrapped or lost punctuation in print.
    short = needle.split(" ")
    if len(short) >= 3:
        chunk = " ".join(short[:3])
        for index in range(doc.page_count):
            try:
                if doc[index].search_for(chunk):
                    return index + 1
            except Exception:
                continue
    return 1


def _with_outline(pdf: bytes, outline) -> bytes:
    """Stamp a bookmark tree from the note's headings, or return the PDF as-is."""
    rows = _outline_rows(outline)
    if not rows:
        return pdf
    try:
        doc = pymupdf.open(stream=pdf, filetype="pdf")
    except Exception:
        log.exception("could not open the exported PDF to add an outline")
        return pdf
    try:
        toc = [[level, title, _page_for_title(doc, title)] for level, title in rows]
        doc.set_toc(toc)
        return doc.tobytes()
    except Exception:
        log.exception("could not write the PDF outline")
        return pdf
    finally:
        doc.close()


def to_png(html: str, width, height, scale=2.0) -> bytes:
    """Full-page PNG at the poster's or note's own pixel size."""
    wide = _clamp(width, MIN_WIDTH, MAX_WIDTH, 1200)
    tall = _clamp(height, MIN_HEIGHT, MAX_HEIGHT, 1600)
    factor = _clamp(scale, 1, 3, 2)
    return _render(
        html,
        [
            "--hide-scrollbars",
            f"--force-device-scale-factor={factor}",
            f"--window-size={wide},{tall}",
        ],
        "out.png",
        b"\x89PNG\r\n\x1a\n",
        "image",
    )
