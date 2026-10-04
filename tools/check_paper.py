"""Exercises the PDF shelf, the notebooks and the user-typed outline rows.

Run it from the repo root with `python tools/check_paper.py`.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pymupdf  # noqa: E402

from cnl_desktop import paper, paths, pdf_engine  # noqa: E402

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
    except paper.PaperError as err:
        print(f"  ok    {label}  ({err})")
    except Exception as err:  # noqa: BLE001
        failures.append(label)
        print(f"  FAIL  {label}\n          raised {type(err).__name__}: {err}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          it was allowed")


def make_pdf(path: Path, pages: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page(width=595, height=842)
    doc.save(path)
    doc.close()


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="cortex-paper-"))
    try:
        paths.ensure_data_tree(root)
        pdfs = paths.pdfs_dir(root)

        print("\ntaking PDFs off the folder onto the shelf")
        make_pdf(pdfs / "Harrison.pdf", 3)
        make_pdf(pdfs / "Cardiology" / "ECG Atlas.pdf", 2)
        check("both are adopted", paper.adopt_pdfs(root), 2)
        check("running it again adopts nothing", paper.adopt_pdfs(root), 0)

        shelf = paper.list_pdfs(root)
        check("both are on the shelf", len(shelf), 2)
        by_name = {r["name"]: r for r in shelf}
        check("a loose one is named after its file", "Harrison" in by_name, True)
        check("its page count was read", by_name["Harrison"]["pages"], 3)
        check("it is in no folder", by_name["Harrison"]["folder"], "")
        check("a grouped one knows its folder", by_name["ECG Atlas"]["folder"], "Cardiology")
        check("every row has an id", all(r["id"] for r in shelf), True)

        print("\nfolders")
        check("the folder on disk is listed", "Cardiology" in paper.list_pdf_folders(root), True)
        paper.create_pdf_folder(root, "Neurology")
        check("an empty folder is listed too", "Neurology" in paper.list_pdf_folders(root), True)
        check("and it was made on disk", (pdfs / "Neurology").is_dir(), True)
        refused("the same folder twice is refused", lambda: paper.create_pdf_folder(root, "neurology"))
        refused("a blank folder name is refused", lambda: paper.create_pdf_folder(root, "   "))

        print("\nrenaming and moving")
        harrison = by_name["Harrison"]
        paper.rename_pdf(root, harrison["id"], "Harrison's Internal Medicine")
        listed = next(r for r in paper.list_pdfs(root) if r["id"] == harrison["id"])
        check("the shelf name changes", listed["name"], "Harrison's Internal Medicine")
        check("the file on disk keeps its name", (pdfs / "Harrison.pdf").is_file(), True)

        paper.move_pdf(root, harrison["id"], "Neurology")
        check("the file moved", (pdfs / "Neurology" / "Harrison.pdf").is_file(), True)
        check("and left where it was", (pdfs / "Harrison.pdf").exists(), False)
        moved = next(r for r in paper.list_pdfs(root) if r["id"] == harrison["id"])
        check("the row followed it", moved["folder"], "Neurology")
        check("it still opens through the engine", pdf_engine.page_count(pdfs / "Neurology" / "Harrison.pdf"), 3)

        paper.move_pdf(root, harrison["id"], "")
        check("it can come back to the root", (pdfs / "Harrison.pdf").is_file(), True)
        refused("a blank rename is refused", lambda: paper.rename_pdf(root, harrison["id"], "  "))
        refused("an unknown id is refused", lambda: paper.rename_pdf(root, "nope", "x"))

        print("\na PDF deleted behind the app's back")
        atlas = next(r for r in paper.list_pdfs(root) if r["name"] == "ECG Atlas")
        (pdfs / "Cardiology" / "ECG Atlas.pdf").unlink()
        check("the index row stays, like the catalog", len(paper.list_pdfs(root)), 2)

        print("\ndeleting a PDF")
        paper.delete_pdf(root, harrison["id"])
        paper.delete_pdf(root, atlas["id"])
        check("it leaves the shelf", paper.list_pdfs(root), [])
        check("the file leaves the folder", (pdfs / "Harrison.pdf").exists(), False)
        check("and lands in the trash", len(list(paths.trash_dir(root).glob("*Harrison.pdf"))), 1)

        print("\nnotebooks")
        first = paper.create_notebook(root, "Ward Rounds", ruled=True)
        check("it starts on one page", first["pages"], 1)
        check("it is ruled", first["ruled"], True)
        check("its folder is made", paper.notebook_dir(root, first).is_dir(), True)
        check("with a marker inside", (paper.notebook_dir(root, first) / paper.NOTEBOOK_MARKER).is_file(), True)

        same = paper.create_notebook(root, "Ward Rounds", ruled=False)
        check("a second of the same name is allowed", same["name"], "Ward Rounds")
        check("but its folder is made unique", same["folder"], "Ward Rounds (2)")
        check("and both folders exist", paper.notebook_dir(root, same).is_dir(), True)

        paper.add_notebook_page(root, first["id"])
        paper.add_notebook_page(root, first["id"])
        check("pages are added", paper.set_notebook_pages(root, first["id"], 3)["pages"], 3)
        refused("zero pages is refused", lambda: paper.set_notebook_pages(root, first["id"], 0))
        refused("too many pages is refused", lambda: paper.set_notebook_pages(root, first["id"], 99999))
        refused("a page count that is not a number is refused",
                lambda: paper.set_notebook_pages(root, first["id"], "lots"))

        paper.rename_notebook(root, first["id"], "Ward Rounds 2026")
        renamed = next(r for r in paper.list_notebooks(root) if r["id"] == first["id"])
        check("the name changes", renamed["name"], "Ward Rounds 2026")
        check("the folder does not", renamed["folder"], "Ward Rounds")

        print("\na notebook folder deleted behind the app's back")
        shutil.rmtree(paper.notebook_dir(root, renamed))
        listed = paper.list_notebooks(root)
        check("the notebook is kept", len(listed), 2)
        check("and its folder is remade", paper.notebook_dir(root, renamed).is_dir(), True)

        print("\ndeleting a notebook")
        paper.delete_notebook(root, same["id"])
        check("it leaves the list", len(paper.list_notebooks(root)), 1)
        check("its folder leaves Notebooks", (paths.notebooks_dir(root) / "Ward Rounds (2)").exists(), False)

        print("\nnames that are not safe as folders")
        odd = paper.create_notebook(root, 'Ch 1: "A/B" <draft> .')
        made = paper.notebook_dir(root, odd)
        check("the display name is kept whole", odd["name"], 'Ch 1: "A/B" <draft> .')
        check("the folder is reduced", made.name, 'Ch 1_ _A_B_ _draft_')
        check("and it is inside Notebooks", made.parent, paths.notebooks_dir(root).resolve())
        check("and it was made", made.is_dir(), True)

        print("\nuser-typed outline rows")
        key = paper.notebook_ink_key(first["id"], 0)
        check("an untouched outline is empty", paper.read_outline(root, key), [])
        paper.write_outline(root, key, [
            {"title": "Later", "pageIndex": 5},
            {"title": "Start", "pageIndex": 0},
            {"title": "", "pageIndex": 2},
            "not a row",
            {"title": "Middle", "pageIndex": "3"},
        ])
        rows = paper.read_outline(root, key)
        check("junk is dropped", len(rows), 3)
        check("and the rest is in page order", [r["pageIndex"] for r in rows], [0, 3, 5])
        check("titles survive", [r["title"] for r in rows], ["Start", "Middle", "Later"])
        check("another document is unaffected", paper.read_outline(root, "pdf:x:0"), [])

        paper.write_outline(root, key, [])
        check("emptying it clears the key", paper.read_outline(root, key), [])
        refused("an outline with no document is refused", lambda: paper.write_outline(root, "", []))

        print("\nink keys match the phone's")
        check("a PDF page", paper.pdf_ink_key("abc", 4), "pdf:abc:4")
        check("a notebook page", paper.notebook_ink_key("abc", 0), "nb:abc:0")

        print("\nindexes survive being corrupted")
        (paths.paper_dir(root) / paper.NOTEBOOKS_INDEX).write_text("{ not json", encoding="utf-8")
        check("a corrupt notebook index reads as empty", paper.list_notebooks(root), [])
        check("and a new notebook can still be made", paper.create_notebook(root, "Fresh")["name"], "Fresh")

        print("\nthe shared catalog lists paper Windows has not downloaded")
        catalog = paths.study_dir(root) / "library_catalog.json"
        catalog.parent.mkdir(parents=True, exist_ok=True)
        catalog.write_text(json.dumps({
            "notes": [],
            "pdfs": [{
                "id": "catalog-pdf",
                "name": "Remote Atlas",
                "file": "Remote Atlas.pdf",
                "folder": "Cardiology",
                "pages": 12,
                "addedAt": 1,
            }],
            "notebooks": [{
                "id": "catalog-nb",
                "name": "Ward iPad",
                "folder": "Ward iPad",
                "pages": 4,
                "ruled": True,
                "createdAt": 1,
            }],
        }), encoding="utf-8")
        check(
            "the catalog PDF is listed",
            any(row["file"] == "Remote Atlas.pdf" for row in paper.list_pdfs(root)),
            True,
        )
        check(
            "the catalog notebook is listed",
            any(row["name"] == "Ward iPad" for row in paper.list_notebooks(root)),
            True,
        )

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
