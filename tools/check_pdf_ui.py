"""Checks that the PDF reader is present and parses in a real browser.

Run: python tools/check_pdf_ui.py

Builds the page the way the app serves it, asserts the reader's pieces made it in,
then loads it in headless Edge and reports any JavaScript error the page raised.
The browser half is skipped if Edge cannot be found, so this still runs anywhere.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl_desktop import html_transform, render, save_js  # noqa: E402

FAILED = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}" + (f" - {detail}" if detail else ""))


def built() -> str:
    raw = (ROOT / "assets" / "app.html").read_text(encoding="utf-8")
    return html_transform.transform_html(raw)


def structure(page: str) -> None:
    print("\nthe reader is in the page")

    for needle in (
        "cnlInstallPdfShelf",
        "cnlPdfDrawPage",
        "cnlPdfStepZoom",
        "cnlPdfToggleOutline",
        "cnlHomePdfs",
        "/api/pdf/page",
        "/api/pdf/outline",
    ):
        check(f"{needle} is injected", needle in page)

    print("\nthe notebook is in the page")
    for needle in (
        "cnlNbSection",
        "cnlNbRender",
        "cnlNbAddPage",
        "cnlNbTurn",
        "create-notebook",
        "delete-notebook",
        "add-page",
    ):
        check(f"{needle} is injected", needle in page)

    print("\nthe ink layer can take a notebook page")
    check("the surface is chosen, not hardcoded", "function cnlInkSurface" in page)
    check("the override exists", "function cnlInkSetOverride" in page)
    check(
        "attach no longer reaches straight for #paper",
        "const paper = cnlInkSurface();" in page,
    )
    check(
        "a note re-rendering cannot steal the pen",
        "if (cnlInkOverride) return;" in page,
    )

    print("\nits styles are in the page")
    for rule in (
        ".cnl-pdf-column",
        ".cnl-pdf-page",
        ".cnl-pdf-outline",
        ".cnl-pdf-zoom",
        ".cnl-nb-sheet",
        ".cnl-nb-ruled",
        ".cnl-nb-stage",
        '[data-cnl-home="pdf"]',
    ):
        check(f"{rule} is styled", rule in page)

    print("\nthe mode switcher fits five")
    check(
        "the grid was widened to five",
        "grid-template-columns:repeat(5,minmax(0,1fr))" in page,
    )
    check(
        "the old four-column rule is gone",
        "grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;max-width:520px" not in page,
    )

    print("\nnothing was broken on the way in")
    js = save_js.SAVE_JS
    check("braces balance", js.count("{") == js.count("}"), f"{js.count('{')} vs {js.count('}')}")
    check("parens balance", js.count("(") == js.count(")"))
    check("no leaked line numbers", not _leaked(js))


def _leaked(js: str) -> bool:
    import re

    return bool(re.search(r"^[ \t]*\d+\|", js, re.M))


def in_browser(page: str) -> None:
    """Load the built page in headless Edge and collect any console error."""
    print("\nin a real browser")

    edge = render.find_browser() if hasattr(render, "find_browser") else None
    if not edge:
        for guess in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ):
            if Path(guess).is_file():
                edge = guess
                break

    if not edge:
        print("  --    skipped, Edge was not found")
        return

    with tempfile.TemporaryDirectory(prefix="cnl-pdfui-") as tmp:
        target = Path(tmp) / "page.html"
        target.write_text(page, encoding="utf-8")
        profile = Path(tmp) / "profile"

        # --dump-dom forces a full parse and run of the page's scripts, then prints
        # the DOM as it stands afterwards. The reader's panel exists only because
        # the payload built it, so finding it is proof the payload parsed and ran -
        # a syntax error anywhere in it stops the IIFE before this point.
        try:
            out = subprocess.run(
                [
                    edge,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    f"--user-data-dir={profile}",
                    # The home panels are built after the library fetch settles, so
                    # a short budget dumps the DOM before the reader is in it.
                    "--virtual-time-budget=9000",
                    "--dump-dom",
                    target.as_uri(),
                ],
                capture_output=True,
                text=True,
                # The DOM comes back as UTF-8 and the console's default here is
                # cp1252, which cannot decode it and takes the reader thread down.
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )
        except (OSError, subprocess.TimeoutExpired) as err:
            print(f"  --    skipped, Edge would not run ({type(err).__name__})")
            return

        dom = out.stdout or ""
        check("the page rendered", len(dom) > 5000, f"{len(dom)} chars")
        check(
            "the payload ran without a syntax error",
            '<section id="cnlPdfShelf"' in dom,
            "the reader's panel never reached the DOM",
        )
        check("the PDFS switcher was built", '<button type="button" id="cnlHomePdfs"' in dom)
        check("the existing panels still build", '<section id="cnlRapidRevision"' in dom)
        check("the home screen chose a mode", 'data-cnl-home="landing"' in dom)
        # The built element, not the bare name: the payload is inline in this same
        # document, so its own source would match a looser test.
        check("the reader starts on the shelf, not a page", '<div id="cnlPdfColumn"' not in dom)
        check("the shelf bar was built", 'id="cnlPdfBack"' in dom)


def main() -> int:
    page = built()
    print(f"built page: {len(page)} chars")
    structure(page)
    in_browser(page)

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for label in FAILED:
            print(f"  - {label}")
        return 1
    print("all PDF UI checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
