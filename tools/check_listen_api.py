"""End-to-end checks for the /api/listen routes.

Run: python tools/check_listen_api.py

Starts the real server against a temporary data folder and a temporary listen
folder, then drives the routes over HTTP the way the page does.
"""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cnl_desktop import listen, paths  # noqa: E402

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
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read(), dict(err.headers)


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
            return err.code, {"raw": raw.decode("utf-8", "replace")}


def run() -> None:
    key = "Cardiology.docx|Heart failure"
    voice = "openai-ash"

    print("\nan unspoken section")
    status, raw, _ = get("/api/listen", {"key": key, "voice": voice})
    state = json.loads(raw)
    check("the state is served", status == 200, str(status))
    check("no script yet", state["script"] is None)
    check("no clips yet", state["clips"] == [])
    check("the gap is reported", state["gapMs"] == listen.SECTION_GAP_MS)

    status, _, _ = get("/api/listen", {"voice": voice})
    check("a missing key is refused", status == 400, str(status))

    status, _, _ = get("/api/listen/clip", {"key": key, "voice": voice, "index": 0})
    check("an unspoken clip is a 404", status == 404, str(status))

    print("\nstoring the script")
    script = (
        "Heart failure is the heart failing to meet the body's demand.\n\n"
        "It splits by ejection fraction into reduced and preserved."
    )
    status, reply = post("/api/listen", {"key": key, "script": script})
    check("the script is accepted", status == 200, str(reply))
    check("it comes back chunked", len(reply.get("chunks", [])) == 2, str(reply.get("chunks")))
    check("a digest comes back", len(reply.get("digest", "")) == 16)

    status, raw, _ = get("/api/listen", {"key": key, "voice": voice})
    state = json.loads(raw)
    check("the script is served back", state["script"] == script)
    check("the chunk count is served", state["chunks"] == 2)

    status, reply = post("/api/listen", {"key": key, "script": "   "})
    check("an empty script is refused", status == 400, str(reply))
    check("the refusal is worded for the user", "words" in reply.get("error", ""), str(reply))

    print("\nstoring the clips")
    first = b"ID3\x04\x00" + b"first clip audio" * 40
    second = b"ID3\x04\x00" + b"second clip audio" * 40

    status, reply = post("/api/listen", {
        "key": key, "voice": voice, "index": 0,
        "audio": base64.b64encode(first).decode(), "format": "mp3",
    })
    check("the first clip is accepted", status == 200, str(reply))
    check("the size is reported", reply.get("bytes") == len(first), str(reply))

    post("/api/listen", {
        "key": key, "voice": voice, "index": 1,
        "audio": base64.b64encode(second).decode(), "format": "mp3",
    })

    status, body, headers = get("/api/listen/clip", {"key": key, "voice": voice, "index": 0})
    check("the clip plays back", status == 200 and body == first, str(status))
    check("it is served as audio", headers.get("Content-Type") == "audio/mpeg", str(headers.get("Content-Type")))
    check("it is cached", "max-age" in headers.get("Cache-Control", ""))

    status, body, _ = get("/api/listen/clip", {"key": key, "voice": voice, "index": 1})
    check("the second clip plays back", status == 200 and body == second)

    status, raw, _ = get("/api/listen", {"key": key, "voice": voice})
    state = json.loads(raw)
    check("both clips are listed", len(state["clips"]) == 2, str(state["clips"]))
    check(
        "a fully spoken section shows as such",
        state["chunks"] == len(state["clips"]),
    )

    status, reply = post("/api/listen", {
        "key": key, "voice": voice, "index": 2, "audio": "not base64!!", "format": "mp3",
    })
    check("unreadable audio is refused", status == 400, str(reply))

    status, reply = post("/api/listen", {
        "key": key, "voice": voice, "index": 2,
        "audio": base64.b64encode(b"x" * 100).decode(), "format": "ogg",
    })
    check("an unknown format is refused", status == 400, str(reply))

    status, reply = post("/api/listen", {"key": key, "voice": voice})
    check("a request with nothing in it is refused", status == 400, str(reply))

    status, reply = post("/api/listen", {"voice": voice, "script": "x"})
    check("a missing key is refused", status == 400, str(reply))

    print("\nvoices are kept apart")
    post("/api/listen", {
        "key": key, "voice": "gemini-fenrir", "index": 0,
        "audio": base64.b64encode(b"RIFF other voice").decode(), "format": "wav",
    })
    status, raw, _ = get("/api/listen", {"key": key, "voice": "gemini-fenrir"})
    other = json.loads(raw)
    check("the other voice has its own clip", len(other["clips"]) == 1, str(other["clips"]))
    check("it shares the script", other["script"] == script)

    status, _, headers = get("/api/listen/clip", {"key": key, "voice": "gemini-fenrir", "index": 0})
    check("wav is served as wav", headers.get("Content-Type") == "audio/wav")

    print("\nclearing")
    status, reply = post("/api/listen", {"key": key, "voice": voice, "clear": True})
    check("clearing one voice works", status == 200 and reply.get("removed", 0) >= 2, str(reply))

    status, raw, _ = get("/api/listen", {"key": key, "voice": voice})
    state = json.loads(raw)
    check("that voice is empty", state["clips"] == [])
    check("the script survives", state["script"] == script)

    status, raw, _ = get("/api/listen", {"key": key, "voice": "gemini-fenrir"})
    check("the other voice survives", len(json.loads(raw)["clips"]) == 1)

    post("/api/listen", {"key": key, "clear": True, "all": True})
    status, raw, _ = get("/api/listen", {"key": key, "voice": "gemini-fenrir"})
    state = json.loads(raw)
    check("clearing everything takes the script", state["script"] is None)
    check("and every voice", state["clips"] == [])

    print("\nthe key cannot escape")
    status, reply = post("/api/listen", {
        "key": "..|..|..|Windows|System32|evil", "script": "owned",
    })
    if status == 200:
        landed = listen.slot_dir("..|..|..|Windows|System32|evil")
        check(
            "traversal stays inside the listen folder",
            paths.listen_dir().resolve() in landed.resolve().parents,
            str(landed),
        )
    else:
        check("traversal is refused outright", status == 400, str(reply))


def main() -> int:
    global BASE

    with tempfile.TemporaryDirectory(prefix="cnl-listen-api-") as tmp:
        root = Path(tmp)
        (root / "files").mkdir(parents=True, exist_ok=True)
        listen_root = root / "listen"
        listen_root.mkdir(parents=True, exist_ok=True)

        # Keep the run off the user's real audio and real library.
        paths.listen_dir = lambda: listen_root

        from cnl_desktop.server import start_server

        server = start_server(root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        BASE = f"http://127.0.0.1:{server.port}"
        print(f"server: {BASE}")
        print(f"listen folder: {listen_root}")

        try:
            run()
        finally:
            server.shutdown()
            server.server_close()

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for label in FAILED:
            print(f"  - {label}")
        return 1
    print("all listen API checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
