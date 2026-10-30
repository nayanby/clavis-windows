"""Smoke-test the packaged .exe before it is deployed.

Run: python tools/check_packaged.py [path to the built folder]

A PyInstaller build can succeed and still be missing a module, because a hidden
import is only reached when the route that uses it is called. So this starts the
real .exe against a throwaway data folder, calls every route the app serves, and
stops it again. Anything missing from the spec shows up here as a 500.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "dist" / "Clinical Notes Library"
PORT = 8973

FAILED = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}" + (f" - {detail}" if detail else ""))


def hit(path: str):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=20) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read(), dict(err.headers)
    except Exception as err:  # noqa: BLE001
        return 0, str(err).encode(), {}


def wait_for_server(process, seconds: float = 45.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if process.poll() is not None:
            return False
        status, _, _ = hit("/api/prefs")
        if status:
            return True
        time.sleep(0.5)
    return False


def routes() -> None:
    print("\nthe page itself")
    status, body, headers = hit("/")
    check("the app is served", status == 200, str(status))
    check("it is HTML", "text/html" in headers.get("Content-Type", ""))
    page = body.decode("utf-8", "replace")
    check("the reader was injected", "cnlInstallPdfShelf" in page)
    check("the notebook was injected", "cnlNbRender" in page)
    check("Master refresh is in the page", "cnlRefreshLibrary" in page)
    check("library reload is wired", "async function loadServerLibrary(" in page
          and "await loadServerLibrary();" in page)
    check("the styles were injected", ".cnl-nb-sheet" in page)
    check("snapshot Pen is in the page", "cnlPosterPenBtn" in page)
    check("PDF Pen is in the page", "cnlPdfPenBtn" in page)
    check("Consumer UI is bundled", 'id="cnlConsumerUi"' in page)
    check("structured Qbank explanations are bundled", "cnlRenderQbankExplanation" in page
          and 'id="cnlQbankExplanations"' in page)
    for icon in ("home", "snapshot", "pen", "settings"):
        status, image, headers = hit(f"/icons/consumer/art_{icon}.png")
        check(f"Consumer {icon} PNG is served", status == 200
              and image.startswith(b"\x89PNG\r\n\x1a\n")
              and "image/png" in headers.get("Content-Type", ""))

    print("\nevery route the features depend on")
    for path, label in (
        ("/api/library", "the library scan"),
        ("/api/refresh", "the Master refresh"),
        ("/api/posters", "the snapshot listing"),
        ("/api/performance", "the performance report"),
        ("/api/pdfs", "the PDF folder"),
        ("/api/paper", "the shelf and notebooks"),
    ):
        status, body, _ = hit(path)
        detail = body[:180].decode("utf-8", "replace")
        check(f"{label} answers", status == 200, f"{status}: {detail}")

    # 404 here is the documented "nothing chosen yet", and this data folder is one
    # the test made a moment ago, so that is the answer to expect rather than a fault.
    status, body, _ = hit("/api/prefs")
    check("preferences answer", status in (200, 404), f"{status}: {body[:150]}")

    print("\nthe modules that are only reached by a route")
    # Each of these proves one hidden import survived the freeze: a module missing
    # from the spec raises on first use and the route answers 500, not 400.
    status, body, _ = hit("/api/listen?key=Smoke.docx%7CTest")
    check("listen is in the build", status == 200, f"{status}: {body[:150]}")
    if status == 200:
        state = json.loads(body)
        check("it reports an unspoken section", state.get("script") is None, str(state))

    status, body, _ = hit("/api/pdf/page?doc=nothing.pdf&page=0&width=600")
    check(
        "pdf_engine is in the build",
        status == 400,
        f"{status} (500 would mean MuPDF did not load): {body[:150]}",
    )

    status, body, _ = hit("/api/ink?doc=Smoke.docx&scope=note")
    check("ink is in the build", status == 404, f"{status}: {body[:150]}")

    status, body, _ = hit("/api/paper/outline?key=nb:smoke:0")
    check("the paper outline answers", status == 200, f"{status}: {body[:150]}")

    print("\na route that does not exist")
    status, _, _ = hit("/api/nonsense")
    check("is a clean 404, not a crash", status == 404, str(status))


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    exe = target / "Clinical Notes Library.exe"
    if not exe.is_file():
        print(f"No build at {exe}")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="cnl-smoke-"))
    process = None
    try:
        data = tmp / "data"
        (data / "files").mkdir(parents=True, exist_ok=True)

        print(f"exe:  {exe}")
        print(f"data: {data}")
        process = subprocess.Popen(
            [str(exe), "--server-only", "--port", str(PORT), "--data-dir", str(data)],
            cwd=str(target),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        if not wait_for_server(process):
            code = process.poll()
            print(f"  FAIL  the packaged app never answered (exit code {code})")
            return 1
        print("  ok    the packaged app started")

        routes()
    finally:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for label in FAILED:
            print(f"  - {label}")
        return 1
    print("the packaged build is sound")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
