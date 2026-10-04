"""End-to-end checks for importing a PDF through the app.

Run: python tools/check_pdf_import.py

Drives /api/pdf/import the way the Import PDF button does - a base64 body - and
checks that what comes back is a shelf row that the reader's own routes then
answer for. Also checks what the route refuses, since the file dialog filters by
extension and an extension is not a guarantee of anything.
"""

from __future__ import annotations

import base64
import json
import shutil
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
            return response.status, response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def post(path: str, payload: dict):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE}{path}", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw or b"{}")
        except ValueError:
            return err.code, {"error": raw.decode("utf-8", "replace")}


def a_pdf(pages: int = 6) -> bytes:
    doc = pymupdf.open()
    for index in range(pages):
        page = doc.new_page()
        page.insert_text((72, 120), f"Imported page {index + 1}", fontsize=20)
    blob = doc.tobytes()
    doc.close()
    return blob


def importing(data: Path) -> None:
    print("\nimporting")

    blob = a_pdf()
    status, reply = post(
        "/api/pdf/import",
        {"name": "Physiology Review.pdf", "base64": base64.b64encode(blob).decode("ascii")},
    )
    check("the import is accepted", status == 200, f"{status} {reply}")

    row = reply.get("pdf") or {}
    check("a shelf row comes back", bool(row.get("path")), str(reply))
    check("it is named off the file", row.get("name") == "Physiology Review", str(row.get("name")))
    check("its pages were counted", row.get("pages") == 6, str(row.get("pages")))

    landed = paths.pdfs_dir(data) / "Physiology Review.pdf"
    check("the PDF is in the shelf folder", landed.is_file(), str(landed))
    check("it is byte-for-byte what was sent", landed.read_bytes() == blob)

    status, raw = get("/api/paper", {})
    listed = [r["name"] for r in (json.loads(raw).get("pdfs") or [])]
    check("the shelf lists it", "Physiology Review" in listed, str(listed))

    # The point of importing is that the thing is then readable, so the reader's
    # own route is what says the import actually worked.
    status, png = get(
        "/api/pdf/page", {"doc": row["path"], "page": 0, "width": 760, "quality": 1}
    )
    check(
        "its first page renders",
        status == 200 and png[:8] == b"\x89PNG\r\n\x1a\n",
        f"{status} doc={row['path']!r} {png[:200]!r}",
    )


def same_name(data: Path) -> None:
    print("\nimporting a second one under the same name")

    blob = a_pdf(3)
    status, reply = post(
        "/api/pdf/import",
        {"name": "Physiology Review.pdf", "base64": base64.b64encode(blob).decode("ascii")},
    )
    check("it is accepted too", status == 200, f"{status} {reply}")

    row = reply.get("pdf") or {}
    check("it did not overwrite the first", row.get("pages") == 3, str(row.get("pages")))
    check(
        "it was given a free name",
        row.get("path", "") != "Physiology Review.pdf",
        str(row.get("path")),
    )

    first = paths.pdfs_dir(data) / "Physiology Review.pdf"
    check("the first is still six pages", len(pymupdf.open(str(first))) == 6)

    status, raw = get("/api/paper", {})
    check("both are on the shelf", len(json.loads(raw).get("pdfs") or []) == 2)


def refusals() -> None:
    print("\nwhat it refuses")

    status, reply = post(
        "/api/pdf/import",
        {"name": "Not really.pdf", "base64": base64.b64encode(b"PK\x03\x04 this is a docx" * 8).decode()},
    )
    check("a non-PDF is refused", status >= 400, f"{status} {reply}")
    check("and says so in words", "not a pdf" in str(reply.get("error", "")).lower(), str(reply))

    status, reply = post("/api/pdf/import", {"name": "Empty.pdf", "base64": ""})
    check("an empty body is refused", status >= 400, f"{status} {reply}")

    status, reply = post("/api/pdf/import", {"name": "Bad.pdf", "base64": "not base64 at all!!"})
    check("unreadable base64 is refused", status >= 400, f"{status} {reply}")


def escaping(data: Path) -> None:
    print("\na name that tries to leave the folder")

    blob = a_pdf(2)
    status, reply = post(
        "/api/pdf/import",
        {
            "name": r"..\..\..\escaped.pdf",
            "base64": base64.b64encode(blob).decode("ascii"),
        },
    )

    if status == 200:
        landed = paths.pdfs_dir(data) / (reply.get("pdf") or {}).get("path", "")
        try:
            inside = landed.resolve().is_relative_to(paths.pdfs_dir(data).resolve())
        except (OSError, ValueError):
            inside = False
        check("it stayed inside the shelf folder", inside, str(landed))
    else:
        check("it was refused outright", True)

    check(
        "nothing was written above the data folder",
        not (data.parent / "escaped.pdf").exists(),
        str(data.parent / "escaped.pdf"),
    )


def main() -> int:
    global BASE

    tmp = Path(tempfile.mkdtemp(prefix="cnl-pdf-import-"))
    try:
        data = tmp / "data"
        (data / "files").mkdir(parents=True, exist_ok=True)
        paths.pdfs_dir(data).mkdir(parents=True, exist_ok=True)

        from cnl_desktop.server import start_server

        server = start_server(data)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        BASE = f"http://127.0.0.1:{server.port}"
        print(f"server: {BASE}")

        try:
            importing(data)
            same_name(data)
            refusals()
            escaping(data)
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
    print("all PDF import checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
