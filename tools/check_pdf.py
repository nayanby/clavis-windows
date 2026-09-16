"""Draws pages out of a made-up PDF and checks what comes back.

The document is built here rather than kept in the repo so the expected page
count, page shapes and bookmark tree are written next to the assertions about
them. Run it from the repo root with `python tools/check_pdf.py`.
"""

from __future__ import annotations

import shutil
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pymupdf  # noqa: E402

from cnl_desktop import paths, pdf_engine  # noqa: E402

failures: list[str] = []


def check(label: str, got, want) -> None:
    if got == want:
        print(f"  ok    {label}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          got  {got!r}\n          want {want!r}")


def refused(label: str, call) -> None:
    try:
        call()
    except pdf_engine.PdfError as err:
        print(f"  ok    {label}  ({err})")
    except Exception as err:  # noqa: BLE001
        failures.append(label)
        print(f"  FAIL  {label}\n          raised {type(err).__name__}: {err}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          it was allowed")


def png_size(blob: bytes) -> tuple[int, int]:
    """Width and height straight out of the PNG header."""
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("not a PNG")
    width, height = struct.unpack(">II", blob[16:24])
    return width, height


def build(path: Path) -> None:
    """A four-page PDF: three A4 portrait and one landscape, with a bookmark tree."""
    doc = pymupdf.open()
    for index in range(3):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 120), f"Page {index + 1}", fontsize=24)
    wide = doc.new_page(width=842, height=595)
    wide.insert_text((72, 120), "Landscape", fontsize=24)

    doc.set_toc(
        [
            [1, "Chapter One", 1],
            [2, "First part", 1],
            [2, "Second part", 2],
            [1, "Chapter Two", 3],
            [2, "Only part", 4],
        ]
    )
    doc.save(path)
    doc.close()


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="cortex-pdf-"))
    try:
        paths.ensure_data_tree(root)
        pdfs = paths.pdfs_dir(root)
        (pdfs / "Cardiology").mkdir(parents=True, exist_ok=True)

        book = pdfs / "Sample Book.pdf"
        build(book)
        build(pdfs / "Cardiology" / "Grouped.pdf")

        print("\nlisting")
        rows = pdf_engine.list_pdfs(root)
        check("both PDFs are listed", len(rows), 2)
        check("a loose one has no folder", rows[0]["folder"], "")
        check("its title drops the extension", rows[0]["title"], "Sample Book")
        check("its path is relative and posix", rows[0]["path"], "Sample Book.pdf")
        check("a grouped one names its folder", rows[1]["folder"], "Cardiology")
        check("and its path carries it", rows[1]["path"], "Cardiology/Grouped.pdf")

        print("\nresolving a path")
        check("a listed path resolves", pdf_engine.resolve(root, "Sample Book.pdf"), book)
        check("backslashes are accepted", pdf_engine.resolve(root, "Cardiology\\Grouped.pdf").name, "Grouped.pdf")
        refused("escaping the folder is refused", lambda: pdf_engine.resolve(root, "../../secrets.pdf"))
        refused("an absolute path is refused", lambda: pdf_engine.resolve(root, "C:/Windows/x.pdf"))
        refused("a non-PDF is refused", lambda: pdf_engine.resolve(root, "notes.docx"))
        refused("a missing PDF is refused", lambda: pdf_engine.resolve(root, "Nope.pdf"))
        refused("an empty name is refused", lambda: pdf_engine.resolve(root, "   "))

        print("\ncounting and measuring")
        check("four pages", pdf_engine.page_count(book), 4)
        check("A4 portrait aspect", round(pdf_engine.page_aspect(book, 0), 3), round(842 / 595, 3))
        check("the landscape page is wider than tall", pdf_engine.page_aspect(book, 3) < 1, True)
        refused("a page past the end is refused", lambda: pdf_engine.page_aspect(book, 99))
        refused("a negative page is refused", lambda: pdf_engine.page_aspect(book, -1))

        print("\ndrawing")
        png, aspect = pdf_engine.render_page(book, 0, 600)
        width, height = png_size(png)
        check("it is drawn at the width asked for", width, 600)
        # Within a pixel, not exactly: the library lays the page out itself and
        # rounds the last row up, so the height it returns can sit one above the
        # one the aspect predicts.
        check("its height follows the page's shape", abs(height - 600 * aspect) <= 1, True)
        check("the aspect comes back with it", round(aspect, 3), round(842 / 595, 3))

        sharp, _ = pdf_engine.render_page(book, 0, 600, quality=2.0)
        check("quality 2 doubles the pixels", png_size(sharp)[0], 1200)
        check("and it is a bigger image", len(sharp) > len(png), True)

        blunt, _ = pdf_engine.render_page(book, 0, 600, quality=0.25)
        check("quality below 1 never shrinks it", png_size(blunt)[0], 600)

        tall, _ = pdf_engine.render_page(book, 0, 4096, quality=4.0)
        w, h = png_size(tall)
        check("the pixel cap holds on both sides", max(w, h) <= 4096, True)
        check("and the shape survives the cap", abs(h / w - aspect) < 0.01, True)

        wide_png, wide_aspect = pdf_engine.render_page(book, 3, 600)
        check("the landscape page draws short", abs(png_size(wide_png)[1] - 600 * wide_aspect) <= 1, True)

        refused("a width of zero is refused", lambda: pdf_engine.render_page(book, 0, 0))
        refused("an absurd width is refused", lambda: pdf_engine.render_page(book, 0, 99999))
        refused("a page past the end is refused", lambda: pdf_engine.render_page(book, 9, 600))

        print("\nbookmarks")
        tree = pdf_engine.outline(book)
        check("two chapters at the top", len(tree), 2)
        check("the first is named", tree[0]["title"], "Chapter One")
        check("and starts on page one", tree[0]["pageIndex"], 0)
        check("it has two children", len(tree[0]["children"]), 2)
        check("nested under it", tree[0]["children"][1]["title"], "Second part")
        check("counted from zero", tree[0]["children"][1]["pageIndex"], 1)
        check("the second chapter has one child", len(tree[1]["children"]), 1)
        check("and it is on the last page", tree[1]["children"][0]["pageIndex"], 3)

        print("\na PDF with no bookmarks")
        plain = pdfs / "Plain.pdf"
        doc = pymupdf.open()
        doc.new_page()
        doc.save(plain)
        doc.close()
        check("an empty outline is a list, not an error", pdf_engine.outline(plain), [])
        check("and it still has a page", pdf_engine.page_count(plain), 1)

        print("\nsomething that is not a PDF")
        broken = pdfs / "Broken.pdf"
        broken.write_bytes(b"this is not a PDF at all")
        refused("opening it is refused", lambda: pdf_engine.render_page(broken, 0, 600))
        check("its page count falls back to one", pdf_engine.page_count(broken), 1)
        check("its outline is empty", pdf_engine.outline(broken), [])

        print("\nthe file is never held open")
        check("it is cached after being drawn", pdf_engine.page_count(book), 4)

        # The point of reading the bytes rather than opening the file: on Windows an
        # open handle makes both of these raise, so a user could not tidy the folder
        # while the app was running.
        spare = pdfs / "Renamed.pdf"
        book.rename(spare)
        check("a cached PDF can still be renamed", spare.is_file(), True)
        spare.rename(book)

        doomed = pdfs / "Plain.pdf"
        pdf_engine.page_count(doomed)
        doomed.unlink()
        check("a cached PDF can still be deleted", doomed.exists(), False)

        print("\nreopening after the file changes")
        doc = pymupdf.open()
        doc.new_page()
        doc.new_page()
        doc.save(book, incremental=False)
        doc.close()
        check("the replaced file is reread", pdf_engine.page_count(book), 2)

    finally:
        pdf_engine.close_all()
        shutil.rmtree(root, ignore_errors=True)

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: " + ", ".join(failures))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
