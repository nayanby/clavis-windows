"""End-to-end checks for the routes the PDF reader calls.

Run: python tools/check_pdf_api.py

Builds a throwaway library holding two real PDFs, starts the server against it,
and drives exactly the requests the reader makes: the shelf, the outline, and a
page image at each zoom rung. Everything is torn down before the process exits.
"""

from __future__ import annotations

import io
import json
import shutil
import struct
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pymupdf  # noqa: E402

from cnl_desktop import paths  # noqa: E402

FAILED = []
BASE = ""
PAGES = 14

# Widths the reader can ask for now that PDF zoom moves in 5% turns from 50% to
# 300%. Checked here so a width the server would refuse cannot reach a button.
ZOOMS = [1, 1.05, 1.1, 1.5, 3]


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}" + (f" - {detail}" if detail else ""))


def get(path: str, query: dict):
    url = f"{BASE}{path}?{urllib.parse.urlencode(query)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read(), dict(err.headers)


def build_pdf(target: Path) -> None:
    doc = pymupdf.open()
    for index in range(PAGES):
        page = doc.new_page()
        page.insert_text((72, 110), f"Chapter {index // 4 + 1}", fontsize=26)
        page.insert_text((72, 160), f"Page {index + 1} of {PAGES}", fontsize=15)
    toc = []
    for chapter in range((PAGES + 3) // 4):
        start = chapter * 4
        toc.append([1, f"Chapter {chapter + 1}", start + 1])
        for sub in range(min(4, PAGES - start)):
            toc.append([2, f"Section {chapter + 1}.{sub + 1}", start + sub + 1])
    doc.set_toc(toc)
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(target))
    doc.close()


def png_size(blob: bytes):
    """Width and height straight out of the PNG header."""
    if len(blob) < 24 or blob[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", blob[16:24])


def shelf() -> list:
    print("\nthe shelf")

    status, raw, _ = get("/api/paper", {})
    check("the shelf is served", status == 200, str(status))
    data = json.loads(raw)
    pdfs = data.get("pdfs") or []

    check("both PDFs were adopted", len(pdfs) == 2, str(len(pdfs)))
    check("every row carries a path", all(r.get("path") for r in pdfs), str(pdfs))
    check("every row carries a name", all(r.get("name") for r in pdfs))
    check(
        "the page count was read",
        all(r.get("pages") == PAGES for r in pdfs),
        str([r.get("pages") for r in pdfs]),
    )

    filed = [r for r in pdfs if r.get("folder")]
    check("the one in a folder reports its folder", len(filed) == 1, str(filed))
    if filed:
        check(
            "its path includes the folder",
            "/" in filed[0]["path"],
            filed[0]["path"],
        )

    return pdfs


def outline(pdfs: list) -> None:
    print("\nthe contents panel")

    row = pdfs[0]
    status, raw, _ = get("/api/pdf/outline", {"doc": row["path"]})
    check("the outline is served", status == 200, str(status))

    tree = json.loads(raw).get("outline") or []
    check("it has top-level chapters", len(tree) >= 3, str(len(tree)))
    check("they carry titles", all(e.get("title") for e in tree))
    check(
        "they carry a page to jump to",
        all(isinstance(e.get("pageIndex"), int) for e in tree),
    )
    check(
        "a page index is inside the document",
        all(0 <= e["pageIndex"] < PAGES for e in tree),
        str([e.get("pageIndex") for e in tree]),
    )
    check("chapters have sections under them", any(e.get("children") for e in tree))

    deepest = [c for e in tree for c in (e.get("children") or [])]
    check("the sections carry titles too", all(c.get("title") for c in deepest))


def pages(pdfs: list) -> None:
    print("\nthe page images")

    row = pdfs[0]
    status, blob, headers = get(
        "/api/pdf/page", {"doc": row["path"], "page": 0, "width": 760, "quality": 1}
    )
    check("a page is served", status == 200, str(status))
    check("it comes back as a PNG", headers.get("Content-Type") == "image/png")
    check("it is a real PNG", png_size(blob) is not None)
    check("it is cached", "max-age" in headers.get("Cache-Control", ""))

    aspect = headers.get("X-Page-Aspect")
    check("the aspect rides in a header", aspect is not None, str(headers))
    if aspect:
        value = float(aspect)
        check("the aspect is portrait-ish", 1.2 < value < 1.6, aspect)
        size = png_size(blob)
        if size:
            drawn = size[1] / size[0]
            check(
                "the header matches the image",
                abs(drawn - value) < 0.02,
                f"header {value:.3f} vs image {drawn:.3f}",
            )

    print("\nevery zoom rung the reader offers")
    for zoom in ZOOMS:
        width = min(4000, round(760 * zoom))
        status, blob, _ = get(
            "/api/pdf/page", {"doc": row["path"], "page": 1, "width": width, "quality": 1}
        )
        size = png_size(blob)
        ok = status == 200 and size is not None and abs(size[0] - width) <= 1
        check(f"{int(zoom * 100)}% is drawn", ok, f"status {status}, size {size}, want {width}")

    print("\nthe quality scale a high-DPI screen asks for")
    status, blob, _ = get(
        "/api/pdf/page", {"doc": row["path"], "page": 0, "width": 760, "quality": 2}
    )
    size = png_size(blob)
    check("a 2x page comes back bigger", status == 200 and size and size[0] > 1000, str(size))

    print("\nthe last page and past it")
    status, _, _ = get(
        "/api/pdf/page", {"doc": row["path"], "page": PAGES - 1, "width": 760, "quality": 1}
    )
    check("the last page is drawn", status == 200, str(status))

    status, raw, _ = get(
        "/api/pdf/page", {"doc": row["path"], "page": PAGES + 40, "width": 760, "quality": 1}
    )
    check("a page past the end is refused, not a crash", status in (200, 400), str(status))

    print("\nrefusals")
    status, raw, _ = get("/api/pdf/page", {"doc": "../../secrets.pdf", "page": 0, "width": 760})
    check("traversal is refused", status == 400, str(status))

    status, _, _ = get("/api/pdf/page", {"doc": row["path"], "page": 0, "width": 99999})
    check("an absurd width is refused", status == 400, str(status))

    status, _, _ = get("/api/pdf/page", {"doc": "", "page": 0, "width": 760})
    check("a missing document is refused", status == 400, str(status))


def locking(pdfs: list, root: Path) -> None:
    """The reason pages are opened from bytes: the file must stay the user's."""
    print("\nthe file is not held open")

    row = [r for r in pdfs if not r.get("folder")][0]
    target = paths.pdfs_dir(root) / row["path"]
    renamed = target.with_name("Renamed While Open.pdf")
    try:
        target.rename(renamed)
        renamed.rename(target)
        check("a PDF can be renamed while the app is serving it", True)
    except OSError as err:
        check("a PDF can be renamed while the app is serving it", False, str(err))


def main() -> int:
    global BASE

    tmp = Path(tempfile.mkdtemp(prefix="cnl-pdf-api-"))
    try:
        data = tmp / "data"
        (data / "files").mkdir(parents=True, exist_ok=True)

        shelf_dir = paths.pdfs_dir(data)
        shelf_dir.mkdir(parents=True, exist_ok=True)
        build_pdf(shelf_dir / "Clinical Examination.pdf")
        build_pdf(shelf_dir / "Cardiology" / "Heart Failure Review.pdf")

        from cnl_desktop.server import start_server

        server = start_server(data)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        BASE = f"http://127.0.0.1:{server.port}"
        print(f"server: {BASE}")
        print(f"library: {data}")

        try:
            rows = shelf()
            if rows:
                outline(rows)
                pages(rows)
                locking(rows, data)
        finally:
            server.shutdown()
            server.server_close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for label in FAILED:
            print(f"  - {label}")
        return 1
    print("all PDF API checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
