"""Checks the study tabs' Deep-Dive-style navigation survived into the page.

Run: python tools/check_study_nav.py

The Flashcards and Qbank tabs are browsed by walking to a heading - subject,
chapter, Heading 1 - the way Deep Dive walks to a note. What they are made of is
worth locking down, because the shape is spread over three files: the painter and
its CSS in study_navigation.py, the single-heading argument added to
cnlRunLibraryH1 in save_js.py, and two rules in the desktop sheet that the pages
have to override rather than inherit. The dropdowns this replaced are checked for
absence for the same reason: a resurrected caller of a deleted helper is a
ReferenceError on the first click and nothing before it.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl_desktop import html_transform  # noqa: E402

FAILED = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}" + (f" - {detail}" if detail else ""))


def main() -> int:
    raw = (ROOT / "assets" / "app.html").read_text(encoding="utf-8")
    page = html_transform.transform_html(raw)

    print("\nthe drill-down is in the page")
    for needle in (
        "function cnlStudyTree",          # folders -> chapters -> Heading 1s
        "function cnlStudySaved",         # decks and quizzes, by provenance
        "function cnlStudyRender",        # the painter all three levels share
        "function cnlStudyPaintSubjects",
        "function cnlStudyPaintChapters",
        "function cnlStudyPaintHeadings",
        "cnl-study-bar",                  # the breadcrumb, from level 1 up
        "subject-card",
        "chapter-card",
        ".cnl-study-row b{",              # the heading row's own typography
    ):
        check(f"{needle} is present", needle in page)

    print("\nthe dropdowns it replaced are gone")
    for needle in (
        "cnlStudySetup",
        "cnlFillSubjectSelect",
        "cnlLibraryFolders",
        ".cnl-field-label",
    ):
        check(f"{needle} is gone", needle not in page)

    print("\none heading at a time is reachable")
    # A tapped row makes cards for that heading alone, which is the fourth
    # argument of the library-wide run; without it every row would rebuild the
    # whole note.
    check(
        "cnlRunLibraryH1 takes onlyLabel",
        "async function cnlRunLibraryH1(kind, selection = null, quizOptions = null, onlyLabel = null)"
        in page,
    )
    check("the walk skips the other headings", "if (onlyFold != null && cnlFoldHeading(item.label) !== onlyFold) continue;" in page)

    print("\nthe two desktop rules the pages answer")
    # The desktop sheet hides .chapter-meta outright. Deep Dive is right to, but
    # on these pages that line is the coverage count, so it is put back scoped.
    check(
        "the study pages un-hide the chapter's coverage line",
        "#cnlFlashPage .chapter-meta,#cnlQuizPage .chapter-meta{display:block!important}" in page,
    )
    check(
        "Deep Dive still hides it everywhere else",
        ".chapter-meta{display:none!important}" in page,
    )
    # The mount outlives whatever it held; an empty one would be a blank card.
    check("an empty mount draws nothing", ".cnl-study-mount:empty{display:none}" in page)

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for name in FAILED:
            print(f"  - {name}")
        return 1
    print("the study navigation is intact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
