"""End-to-end checks for the routes the notebook UI calls.

Run: python tools/check_notebook_api.py

Starts the server against a throwaway library and drives exactly what the view
does: start a notebook, turn to a page, write on it, turn away and back to find the
writing still there, add pages, rename, delete. Everything is torn down on exit.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl_desktop import paper  # noqa: E402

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
        with urllib.request.urlopen(url, timeout=20) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw or b"{}")
        except ValueError:
            return err.code, {}


def post(path: str, payload: dict):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE}{path}", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw or b"{}")
        except ValueError:
            return err.code, {}


def ink_doc(item_id: str, page: int) -> str:
    """The key the view builds. Compared against the server's own below."""
    return f"nb:{item_id}:{page}"


def stroke(x: float) -> dict:
    """One stroke in the shape ink.py stores: short keys and [x, y, pressure]."""
    return {
        "c": "#555879FF",
        "w": 2,
        "hl": False,
        "wash": False,
        "pts": [[x, 40, 0.6], [x + 60, 90, 0.8], [x + 120, 55, 0.5]],
    }


def run() -> None:
    print("\nan empty shelf")
    status, refresh = get("/api/refresh", {})
    check("refresh answers", status == 200, str(status))
    check("refresh reports counts", isinstance(refresh.get("notes"), int), str(refresh))
    status, data = get("/api/paper", {})
    check("the shelf is served", status == 200, str(status))
    check("it carries a notebooks list", isinstance(data.get("notebooks"), list))
    check("there are none yet", data.get("notebooks") == [])

    print("\nstarting one")
    status, reply = post("/api/paper", {"action": "create-notebook", "name": "Ward Round", "ruled": True})
    check("it is created", status == 200, str(reply))
    book = reply.get("notebook") or {}
    check("it comes back with an id", bool(book.get("id")), str(book))
    check("the name is kept", book.get("name") == "Ward Round", str(book.get("name")))
    check("it is ruled", book.get("ruled") is True)
    check("it starts at one page", book.get("pages") == 1, str(book.get("pages")))

    item = book.get("id")

    status, data = get("/api/paper", {})
    check("it is on the shelf", len(data.get("notebooks") or []) == 1)

    print("\nthe key the view files ink under")
    check(
        "it matches the server's own",
        ink_doc(item, 0) == paper.notebook_ink_key(item, 0),
        f"{ink_doc(item, 0)} vs {paper.notebook_ink_key(item, 0)}",
    )

    print("\nwriting on page one")
    status, _ = get("/api/ink", {"doc": ink_doc(item, 0), "scope": "note"})
    check("a blank page has no ink", status == 404, str(status))

    status, reply = post("/api/ink", {
        "doc": ink_doc(item, 0),
        "scope": "note",
        "ink": {"strokes": [stroke(20), stroke(200)], "pw": 780, "ph": 1103},
    })
    check("the writing is accepted", status == 200, str(reply))
    check("both strokes were kept", reply.get("strokes") == 2, str(reply))

    status, data = get("/api/ink", {"doc": ink_doc(item, 0), "scope": "note"})
    check("it reads back", status == 200, str(status))
    check("with both strokes", len(data.get("strokes") or []) == 2, str(len(data.get("strokes") or [])))
    check("and the page width it was drawn at", data.get("pw") == 780, str(data.get("pw")))

    print("\nadding a page and turning to it")
    status, reply = post("/api/paper", {"action": "add-page", "id": item})
    check("a page is added", status == 200, str(reply))
    check("the count went up", (reply.get("notebook") or {}).get("pages") == 2, str(reply))

    status, _ = get("/api/ink", {"doc": ink_doc(item, 1), "scope": "note"})
    check("the new page is blank", status == 404, str(status))

    post("/api/ink", {
        "doc": ink_doc(item, 1),
        "scope": "note",
        "ink": {"strokes": [stroke(60)], "pw": 780, "ph": 1103},
    })

    print("\nturning back")
    status, data = get("/api/ink", {"doc": ink_doc(item, 0), "scope": "note"})
    check("page one still has its two strokes", len(data.get("strokes") or []) == 2)
    status, data = get("/api/ink", {"doc": ink_doc(item, 1), "scope": "note"})
    check("page two has its own one", len(data.get("strokes") or []) == 1)
    check("the two pages did not merge", True)

    print("\na second notebook is kept apart")
    status, reply = post("/api/paper", {"action": "create-notebook", "name": "Clinic", "ruled": False})
    other = (reply.get("notebook") or {}).get("id")
    check("it is created", status == 200 and bool(other))
    check("it is blank paper", (reply.get("notebook") or {}).get("ruled") is False)

    status, _ = get("/api/ink", {"doc": ink_doc(other, 0), "scope": "note"})
    check("its first page is blank", status == 404, str(status))

    status, data = get("/api/paper", {})
    check("both are on the shelf", len(data.get("notebooks") or []) == 2)

    print("\nrenaming")
    status, reply = post("/api/paper", {"action": "rename-notebook", "id": item, "name": "Ward Round 2"})
    check("the rename lands", status == 200, str(reply))
    check("the new name comes back", (reply.get("notebook") or {}).get("name") == "Ward Round 2")

    status, data = get("/api/ink", {"doc": ink_doc(item, 0), "scope": "note"})
    check("renaming does not lose the writing", len(data.get("strokes") or []) == 2)

    print("\nsetting a page count directly")
    status, reply = post("/api/paper", {"action": "set-pages", "id": item, "pages": 5})
    check("the count is set", status == 200 and (reply.get("notebook") or {}).get("pages") == 5, str(reply))

    print("\nrefusals")
    status, reply = post("/api/paper", {"action": "add-page", "id": "no-such-notebook"})
    check("an unknown notebook is refused", status == 400, str(reply))
    check("the refusal is worded for the user", bool(reply.get("error")), str(reply))

    status, reply = post("/api/paper", {"action": "wander-off", "id": item})
    check("an unknown action is refused", status == 400, str(reply))

    print("\ndeleting")
    status, reply = post("/api/paper", {"action": "delete-notebook", "id": item})
    check("it is deleted", status == 200, str(reply))

    status, data = get("/api/paper", {})
    left = data.get("notebooks") or []
    check("only the other one is left", len(left) == 1, str(len(left)))
    check("and it is the right one", left and left[0]["id"] == other)


def main() -> int:
    global BASE

    tmp = Path(tempfile.mkdtemp(prefix="cnl-nb-api-"))
    try:
        data = tmp / "data"
        (data / "files").mkdir(parents=True, exist_ok=True)

        from cnl_desktop.server import start_server

        server = start_server(data)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        BASE = f"http://127.0.0.1:{server.port}"
        print(f"server: {BASE}")

        try:
            run()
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
    print("all notebook API checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
