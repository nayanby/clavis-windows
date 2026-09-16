"""Round-trips the ink store and its route against a throwaway data tree.

The store is the gate between a canvas the user draws on and a file that is read
back and drawn again, so most of what is checked here is what it refuses. Run it
from the repo root with `python tools/check_ink.py`.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cnl_desktop import ink, paths  # noqa: E402
from cnl_desktop.server import start_server  # noqa: E402

DOC = "Cardiology/09_Cardiomyopathy.docx"

failures: list[str] = []


def check(label: str, got, want) -> None:
    if got == want:
        print(f"  ok    {label}")
    else:
        failures.append(label)
        print(f"  FAIL  {label}\n          got  {got!r}\n          want {want!r}")


def stroke(colour="#1A1A1AFF", width=2.0, hl=False, wash=False, pts=None) -> dict:
    return {"c": colour, "w": width, "hl": hl, "wash": wash,
            "pts": pts if pts is not None else [[10, 20, 0.5], [11, 21, 0.6]]}


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="cortex-ink-"))
    try:
        paths.ensure_data_tree(root)

        print("\nwhat a stroke is allowed to be")
        doc = ink.clean_document({"strokes": [
            stroke(),
            stroke(colour="#FFF9BD66", width=14.0, hl=True, wash=True),
            stroke(colour="#E89090", width=2.0, hl=True),
        ]})
        check("three good strokes survive", len(doc["strokes"]), 3)
        check("the version is stamped", doc["v"], 1)
        check("a wash highlighter keeps both flags",
              (doc["strokes"][1]["hl"], doc["strokes"][1]["wash"]), (True, True))
        check("an underliner keeps only the first",
              (doc["strokes"][2]["hl"], doc["strokes"][2]["wash"]), (True, False))
        check("six-digit colour is accepted", doc["strokes"][2]["c"], "#E89090")

        print("\nwhat it refuses")
        bad = [
            ("not a dict", "nope"),
            ("colour without a hash", stroke(colour="1A1A1AFF")),
            ("colour of the wrong length", stroke(colour="#1A1A1")),
            ("colour that is not hex", stroke(colour="#ZZZZZZ")),
            ("width of zero", stroke(width=0)),
            ("width past the cap", stroke(width=5000)),
            ("width that is text", stroke(width="wide")),
            ("no points at all", stroke(pts=[])),
            ("points that are not a list", stroke(pts="x")),
            ("a point with one number", stroke(pts=[[1]])),
            ("a point that is text", stroke(pts=["a"])),
            ("a coordinate past the cap", stroke(pts=[[1e12, 0, 1]])),
            ("a coordinate that is null", stroke(pts=[[None, 2, 1]])),
            ("a coordinate that is true", stroke(pts=[[True, 2, 1]])),
        ]
        for label, item in bad:
            got = ink.clean_document({"strokes": [item]})
            check(f"refused: {label}", len(got["strokes"]), 0)

        check("infinity is refused",
              len(ink.clean_document({"strokes": [stroke(pts=[[float("inf"), 0, 1]])]})["strokes"]), 0)
        check("nan is refused",
              len(ink.clean_document({"strokes": [stroke(pts=[[float("nan"), 0, 1]])]})["strokes"]), 0)

        try:
            ink.clean_document("not a document")
            check("a non-object document is refused", "no error", "InkError")
        except ink.InkError:
            check("a non-object document is refused", "InkError", "InkError")

        print("\nwhat it repairs rather than refuses")
        got = ink.clean_document({"strokes": [stroke(pts=[[1, 2], [3, 4, 9], [5, 6, -3]])]})
        pts = got["strokes"][0]["pts"]
        check("a missing pressure becomes full", pts[0][2], 1.0)
        check("pressure above one is clamped", pts[1][2], 1.0)
        check("pressure below zero is clamped", pts[2][2], 0.0)
        got = ink.clean_document({"strokes": [stroke(), "rubbish", stroke()]})
        check("one bad stroke costs only itself", len(got["strokes"]), 2)
        check("strokes missing entirely is empty, not an error",
              ink.clean_document({})["strokes"], [])

        print("\nthe caps")
        huge = ink.clean_document({"strokes": [stroke(pts=[[i, i, 1] for i in range(30_000)])]})
        check("one stroke is capped at 20k points", len(huge["strokes"][0]["pts"]), 20_000)
        many = ink.clean_document({"strokes": [stroke() for _ in range(25_000)]})
        check("a document is capped at 20k strokes", len(many["strokes"]), 20_000)
        budget = ink.clean_document(
            {"strokes": [stroke(pts=[[i, i, 1] for i in range(15_000)]) for _ in range(40)]})
        check("the total point budget is honoured",
              sum(len(s["pts"]) for s in budget["strokes"]) <= 400_000, True)

        print("\non disk")
        ink.write_ink(root, DOC, "note", {"strokes": [stroke()]})
        path = paths.ink_file("Cardiology", "09_Cardiomyopathy.docx", "note", root)
        check("filed beside the note it belongs to", path.parent.name, "Cardiology")
        check("the scope is in the name", path.name, "09_Cardiomyopathy__note.json")
        check("it reads back", len(ink.read_ink(root, DOC, "note")["strokes"]), 1)
        check("a surface never drawn on reads as absent", ink.read_ink(root, DOC, "poster"), None)

        ink.write_ink(root, DOC, "poster", {"strokes": [stroke(), stroke()]})
        check("the two surfaces are separate files",
              (len(ink.read_ink(root, DOC, "note")["strokes"]),
               len(ink.read_ink(root, DOC, "poster")["strokes"])), (1, 2))

        check("an unknown scope falls back to the note",
              len(ink.read_ink(root, DOC, "nonsense")["strokes"]), 1)

        print("\nerasing the last stroke removes the file")
        ink.write_ink(root, DOC, "note", {"strokes": []})
        check("the file is gone", path.exists(), False)
        check("and reads as absent", ink.read_ink(root, DOC, "note"), None)
        check("deleting nothing says so", ink.delete_ink(root, DOC, "note"), False)
        check("deleting something says so", ink.delete_ink(root, DOC, "poster"), True)

        print("\npaths that are not safe")
        for nasty in ("../../escape/x.docx", "a: b*/c?.docx", "  ..  /  .  .docx"):
            written = ink.write_ink(root, nasty, "note", {"strokes": [stroke()]})
            check(f"{nasty!r} stays inside ink",
                  paths.ink_dir(root).resolve() in written.resolve().parents, True)
            check(f"{nasty!r} reads back",
                  len(ink.read_ink(root, nasty, "note")["strokes"]), 1)

        print("\nover the route")
        server = start_server(root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.port}"

        def get(**params):
            url = base + "/api/ink?" + urllib.parse.urlencode(params)
            try:
                with urllib.request.urlopen(url, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, None

        def post(payload):
            req = urllib.request.Request(
                base + "/api/ink", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        status, _ = get(doc="Cardiology/Never_drawn.docx", scope="note")
        check("a note never drawn on is 404", status, 404)
        check("a request with no doc is 400", get(scope="note")[0], 400)

        status, body = post({"doc": DOC, "scope": "note", "ink": {"strokes": [stroke(), stroke()]}})
        check("saving answers 200", status, 200)
        check("and says how many it kept", body["strokes"], 2)

        status, body = get(doc=DOC, scope="note")
        check("reading it back answers 200", status, 200)
        check("with both strokes", len(body["strokes"]), 2)

        status, body = post({"doc": DOC, "scope": "note", "ink": {"strokes": [stroke(colour="bad")]}})
        check("a document of only bad strokes still answers 200", status, 200)
        check("having kept none of them", body["strokes"], 0)
        check("which erased what was there", get(doc=DOC, scope="note")[0], 404)

        check("a post with no doc is 400", post({"scope": "note", "ink": {"strokes": []}})[0], 400)
        check("a post whose ink is not an object is 400",
              post({"doc": DOC, "scope": "note", "ink": "nope"})[0], 400)

        post({"doc": DOC, "scope": "note", "ink": {"strokes": [stroke()]}})
        check("clear empties the surface", post({"doc": DOC, "scope": "note", "clear": True})[0], 200)
        check("and it reads as absent after", get(doc=DOC, scope="note")[0], 404)

        server.shutdown()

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
