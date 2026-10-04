"""Report which of the app's built elements actually reach the DOM.

Run: python tools/probe_dom.py [selector-ish substring ...]

Loads the built page in headless Edge and reports, for each id it is asked about,
whether the element exists as a built node rather than merely as a mention in the
inline payload's own source. Used for working out why a button is missing.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl_desktop import html_transform  # noqa: E402

WANTED = [
    "aiPosterTopBtn",
    "cnlPenBtn",
    "cnlInkMenu",
    "cnlPdfShelf",
    "cnlHomePdfs",
    "cnlHomeRapidRevision",
    "cnlRapidRevision",
    "createWithAiHomeBtn",
    "aiSettingsHomeBtn",
    "paper",
    "readerScreen",
    "homeScreen",
]


def edge() -> str | None:
    for guess in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(guess).is_file():
            return guess
    return None


def syntax_ok() -> bool:
    """Parse the injected payload before loading it, if node is about.

    A syntax error anywhere in it stops the whole script, so every element it was
    going to build goes missing at once. That reads in the DOM report exactly like
    a broken selector in one function, and the report is what gets believed.
    """
    from cnl_desktop import save_js

    with tempfile.TemporaryDirectory(prefix="cnl-syntax-") as tmp:
        target = Path(tmp) / "payload.js"
        target.write_text(save_js.SAVE_JS, encoding="utf-8")
        try:
            out = subprocess.run(
                ["node", "--check", str(target)], capture_output=True, text=True, timeout=60
            )
        except (OSError, subprocess.SubprocessError):
            print("node not available - skipping the syntax check\n")
            return True

    if out.returncode == 0:
        print("payload syntax: ok\n")
        return True

    print("payload syntax: FAILED\n")
    print((out.stderr or "").strip()[:1200])
    return False


def main() -> int:
    wanted = sys.argv[1:] or WANTED
    if not syntax_ok():
        return 1

    page = html_transform.transform_html((ROOT / "assets" / "app.html").read_text(encoding="utf-8"))

    exe = edge()
    if not exe:
        print("Edge not found")
        return 1

    with tempfile.TemporaryDirectory(prefix="cnl-probe-") as tmp:
        target = Path(tmp) / "page.html"
        target.write_text(page, encoding="utf-8")

        out = subprocess.run(
            [
                exe,
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                f"--user-data-dir={Path(tmp) / 'u'}",
                "--virtual-time-budget=9000",
                "--dump-dom",
                target.as_uri(),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        dom = out.stdout or ""

    print(f"dom: {len(dom)} chars\n")
    print(f"{'element':<26} {'in DOM':<8} {'in source'}")
    print("-" * 48)
    for name in wanted:
        # An id attribute is only written when the element is really there; the
        # payload's own source mentions the same name in quotes, which is not.
        built = re.search(rf'id="{re.escape(name)}"', dom) is not None
        mentioned = f"'{name}'" in dom or f'"{name}"' in dom
        print(f"{name:<26} {'yes' if built else 'NO':<8} {'yes' if mentioned else 'no'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
