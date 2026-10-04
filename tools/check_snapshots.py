"""Round-trips the snapshot store against a throwaway data tree.

Covers the two things the move to a file per note had to preserve: a snapshot
saved by the reader comes back to the listing under the note it was saved
against, and a library still holding the phone's one-file pack keeps every row
in it. Run it from the repo root with `python tools/check_snapshots.py`.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cnl_desktop import paths, posters  # noqa: E402

DOC = "Cardiology/09_Cardiomyopathy.docx"
KEY = "abc123"

failures: list[str] = []


def check(label: str, got, want) -> None:
    if got == want:
        print(f"  ok    {label}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          got  {got!r}\n          want {want!r}")


def payload(title: str, scope_key: str, label: str, heading: int | None) -> dict:
    return {
        "scope": {"scopeKey": scope_key, "scopeLabel": label, "headingIndex": heading},
        "data": {"title": title, "sections": [{"heading": "Why", "body": "Because."}]},
    }


def library_row() -> list:
    return [
        {
            "path": DOC,
            "fileName": "09_Cardiomyopathy.docx",
            "displayName": "Cardiomyopathy",
            "subject": "Cardiology",
        }
    ]


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="cortex-snap-"))
    try:
        paths.ensure_data_tree(root)
        study = paths.study_dir(root)

        print("\nsaving two snapshots against one note")
        posters.write_poster(study, DOC, KEY, "h1-0-overview", payload("Overview", "h1-0-overview", "Overview", 0))
        posters.write_poster(study, DOC, KEY, "h1-1-causes", payload("Causes", "h1-1-causes", "Causes", 1))

        note_file = paths.snapshot_file("Cardiology", "09_Cardiomyopathy.docx", root)
        check("one file per note, named after the note", note_file.name, "09_Cardiomyopathy.json")
        check("filed under the subject folder", note_file.parent.name, "Cardiology")
        check("the note's file exists", note_file.is_file(), True)

        pack = json.loads(note_file.read_text(encoding="utf-8"))
        check("both snapshots share the one file", len(pack["posters"]), 2)
        check("the header names the note", pack["fileName"], "09_Cardiomyopathy.docx")
        check("the header names the folder", pack["folder"], "Cardiology")

        print("\nreading one back")
        got = posters.read_poster(study, DOC, KEY, "h1-1-causes")
        check("the payload survives the round trip", got["data"]["title"], "Causes")
        check("a heading never saved reads as absent", posters.read_poster(study, DOC, KEY, "nope"), None)

        print("\nrenaming")
        posters.rename_poster(study, DOC, KEY, "h1-0-overview", "Overview, revised")
        got = posters.read_poster(study, DOC, KEY, "h1-0-overview")
        check("the new name is stored", got["data"]["title"], "Overview, revised")
        check("its neighbour is untouched",
              posters.read_poster(study, DOC, KEY, "h1-1-causes")["data"]["title"], "Causes")

        print("\nlisting")
        tree = posters.scan_posters(study, library_row())
        entries = tree["subjects"][0]["documents"][0]["posters"]
        check("both are listed", len(entries), 2)
        check("they list in heading order", [e["headingIndex"] for e in entries], [0, 1])
        check("the listing carries the name", entries[0]["title"], "Overview, revised")

        print("\na slide deck saved against the same note")
        # A deck is generated from a note and saved beside it through this same
        # store, so the one thing that keeps it from turning up in Snapshots as a
        # duplicate of the note is its scope prefix. Worth a check of its own,
        # because the cost of the prefix being missed is a listing that looks
        # right until the user opens the row and gets a player instead.
        posters.write_poster(
            study, DOC, KEY, "slides-h1-0-overview",
            payload("Overview deck", "slides-h1-0-overview", "Overview", 0),
        )
        tree = posters.scan_posters(study, library_row())
        listed = tree["subjects"][0]["documents"][0]["posters"]
        check("the deck is not a snapshot row", len(listed), 2)
        check("no row claims the deck's scope",
              [e["scopeKey"] for e in listed if e["scopeKey"].startswith("slides-")], [])
        check("the deck still reads back by its own key",
              posters.read_poster(study, DOC, KEY, "slides-h1-0-overview")["data"]["title"],
              "Overview deck")

        print("\ndeleting")
        posters.delete_poster(study, paths.trash_dir(root), DOC, KEY, "h1-0-overview")
        check("the deleted one is gone", posters.read_poster(study, DOC, KEY, "h1-0-overview"), None)
        check("the other one stays", posters.read_poster(study, DOC, KEY, "h1-1-causes") is not None, True)
        check("a copy lands in the trash", len(list(paths.trash_dir(root).glob("*.poster.json"))), 1)

        try:
            posters.delete_poster(study, paths.trash_dir(root), DOC, KEY, "h1-0-overview")
            check("deleting one that is not there is refused", "no error", "PosterError")
        except posters.PosterError as err:
            check("deleting one that is not there is refused", str(err), "That snapshot is no longer saved.")

        posters.delete_poster(study, paths.trash_dir(root), DOC, KEY, "h1-1-causes")
        check("an emptied note leaves no file behind", note_file.exists(), False)

        print("\nimporting the phone's one-file pack")
        legacy = paths.snapshots_pack(root)
        legacy.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        for index, (name, folder, scope) in enumerate(
            [
                ("09_Cardiomyopathy.docx", "Cardiology", "h1-0-overview"),
                ("09_Cardiomyopathy.docx", "Cardiology", "h1-2-workup"),
                ("II._ECG_interpretation.docx", "Cardiology", "full-document"),
            ]
        ):
            body = payload(f"From phone {index}", scope, scope, index)
            body["source"] = {"fileName": name, "folderName": folder}
            rows.append({"key": f"phone-{index}", "payload": body})
        legacy.write_text(json.dumps({"posters": rows}), encoding="utf-8")

        moved = posters.import_legacy_pack(study)
        check("every row is imported", moved, 3)
        check("the pack is left in place", legacy.is_file(), True)
        check("rows are split by note",
              sorted(p.name for p in paths.snapshots_dir(root).rglob("*.json") if p != legacy),
              ["09_Cardiomyopathy.json", "II._ECG_interpretation.json"])
        check("an imported snapshot reads back",
              posters.read_poster(study, DOC, KEY, "h1-2-workup")["data"]["title"], "From phone 1")

        check("importing twice adds nothing", posters.import_legacy_pack(study), 0)

        print("\na snapshot saved after the import sits beside the imported ones")
        posters.write_poster(study, DOC, KEY, "h1-9-new", payload("Fresh", "h1-9-new", "Fresh", 9))
        pack = json.loads(paths.snapshot_file("Cardiology", "09_Cardiomyopathy.docx", root).read_text("utf-8"))
        check("three rows in the note's file", len(pack["posters"]), 3)
        check("still nothing re-imported", posters.import_legacy_pack(study), 0)

        print("\nnames that are not safe as paths")
        for nasty in ("Cardio/logy: notes*/09?.docx", "../../escape/x.docx", "..\\..\\x.docx", "  ..  /  .  .docx"):
            written = posters.write_poster(study, nasty, KEY, "s", payload("Odd", "s", "Odd", 0))
            check(f"{nasty!r} reads back", posters.read_poster(study, nasty, KEY, "s")["data"]["title"], "Odd")
            check(f"{nasty!r} stays inside Snapshots",
                  paths.snapshots_dir(root).resolve() in written.resolve().parents, True)

    finally:
        shutil.rmtree(root, ignore_errors=True)

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: " + ", ".join(failures))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
