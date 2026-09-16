"""Round-trip checks for the listen script and clip cache.

Run: python tools/check_listen.py

Points the listen folder at a temporary directory first, so a run cannot touch
audio the user has actually paid a voice service to make.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cnl_desktop import listen, paths  # noqa: E402

FAILED = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}" + (f" - {detail}" if detail else ""))


def raises(label: str, fn) -> None:
    try:
        fn()
    except listen.ListenError:
        print(f"  ok    {label}")
    except Exception as err:  # noqa: BLE001
        FAILED.append(label)
        print(f"  FAIL  {label} - raised {type(err).__name__}: {err}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label} - did not refuse")


def chunking() -> None:
    print("\nchunking")

    check("empty script yields nothing", listen.segment("") == [])
    check("whitespace yields nothing", listen.segment("   \n\n  ") == [])

    short = "One short paragraph.\n\nAnd a second one."
    check("paragraphs split on blank lines", listen.segment(short) == [
        "One short paragraph.", "And a second one."
    ])

    check(
        "CRLF is normalised",
        listen.segment("One.\r\n\r\nTwo.") == ["One.", "Two."],
    )

    # A paragraph over the limit has to come back as several, each under it.
    sentence = "The patient presented with a fever of thirty nine degrees. "
    long_block = sentence * 80
    pieces = listen.segment(long_block)
    check("an over-long paragraph is split", len(pieces) > 1, f"got {len(pieces)}")
    check(
        "every piece fits the limit",
        all(len(p) <= listen.CHUNK_LIMIT for p in pieces),
        f"longest {max(len(p) for p in pieces)}",
    )
    check(
        "splitting loses no words",
        " ".join(pieces).split() == long_block.split(),
    )

    # Sentences are packed, not one per clip: this would be 80 clips if not.
    check("short sentences are packed together", len(pieces) < 20, f"got {len(pieces)}")

    # One sentence longer than the limit is left whole rather than cut mid-clause.
    giant = "word " * 900
    single = listen.segment(giant)
    check("an unsplittable sentence stays whole", len(single) == 1, f"got {len(single)}")

    raises("an absurd script is refused", lambda: listen.segment("x" * 500_000))


def keys() -> None:
    print("\nkeys and folders")

    a = listen.slot_dir("Cardiology.docx|Heart failure")
    b = listen.slot_dir("Cardiology.docx|Valve disease")
    check("two sections differ", a != b)
    check("they share a note folder", a.parent == b.parent)

    check(
        "voices are kept apart",
        listen.voice_dir("n|s", "openai-ash") != listen.voice_dir("n|s", "gemini-fenrir"),
    )

    # The key reaches this straight from the page, so a traversal attempt in it
    # must collapse into a harmless name rather than climb out of the folder.
    escape = listen.slot_dir("..|..|..|Windows|System32")
    check(
        "traversal cannot escape the listen folder",
        paths.listen_dir().resolve() in escape.resolve().parents,
        str(escape),
    )

    colon = listen.slot_dir("C:note|sec*tion")
    check("illegal characters are replaced", ":" not in colon.name and "*" not in colon.name)

    raises("an empty key is refused", lambda: listen.slot_dir(""))
    raises("a key with too many parts is refused", lambda: listen.slot_dir("|".join("abcdefghij")))


def script_cache() -> None:
    print("\nthe script")

    key = "Neurology.docx|Stroke"
    check("nothing is cached at first", listen.read_script(key) is None)

    text = "Stroke is a sudden loss of brain function.\n\nIt is an emergency."
    listen.write_script(key, text)
    check("the script comes back", listen.read_script(key) == text)

    listen.write_script(key, "Rewritten.")
    check("rewriting replaces it", listen.read_script(key) == "Rewritten.")

    raises("an empty script is refused", lambda: listen.write_script(key, "   "))

    first = listen.script_digest(text)
    check("the digest is stable", first == listen.script_digest(text))
    check("a changed script changes it", first != listen.script_digest(text + "!"))
    check("surrounding space does not", first == listen.script_digest(f"  {text}  "))
    check("the digest is short", len(first) == 16, first)


def clip_cache() -> None:
    print("\nthe clips")

    key = "Renal.docx|Dialysis"
    voice = "openai-ash"
    check("no clips at first", listen.list_clips(key, voice) == [])
    check("nothing is found", listen.find_clip(key, voice, 0) is None)

    listen.write_clip(key, voice, 0, b"ID3 first clip", "mp3")
    listen.write_clip(key, voice, 1, b"RIFF second clip", "wav")

    clips = listen.list_clips(key, voice)
    check("both clips are listed", len(clips) == 2, str(clips))
    check("they are in spoken order", [c["index"] for c in clips] == [0, 1])
    check("the format is recorded", [c["format"] for c in clips] == ["mp3", "wav"])
    check("the size is recorded", clips[0]["bytes"] == len(b"ID3 first clip"))

    found = listen.find_clip(key, voice, 1)
    check("a stored clip is found", found is not None and found.read_bytes() == b"RIFF second clip")

    # Re-recording a clip in the other format must not leave the old one behind for
    # find_clip to serve instead.
    listen.write_clip(key, voice, 1, b"ID3 replaced", "mp3")
    again = listen.list_clips(key, voice)
    check("re-recording does not duplicate", len(again) == 2, str(again))
    replaced = listen.find_clip(key, voice, 1)
    check("the new recording wins", replaced.read_bytes() == b"ID3 replaced")

    check("the other voice is empty", listen.list_clips(key, "gemini-fenrir") == [])
    listen.write_clip(key, "gemini-fenrir", 0, b"other voice", "wav")
    check("the first voice is untouched", len(listen.list_clips(key, voice)) == 2)

    check("mp3 is served as audio", listen.content_type("mp3") == "audio/mpeg")
    check("wav is served as audio", listen.content_type("wav") == "audio/wav")

    raises("an unknown format is refused", lambda: listen.write_clip(key, voice, 2, b"x", "ogg"))
    raises("empty audio is refused", lambda: listen.write_clip(key, voice, 2, b"", "mp3"))
    raises("a bad clip number is refused", lambda: listen.write_clip(key, voice, "later", b"x", "mp3"))
    raises("a negative clip number is refused", lambda: listen.write_clip(key, voice, -1, b"x", "mp3"))


def describing() -> None:
    print("\nwhat the app is told")

    key = "Resp.docx|Asthma"
    empty = listen.describe(key, "openai-ash")
    check("an unspoken section reports nothing", empty["script"] is None and empty["clips"] == [])
    check("the gap is always reported", empty["gapMs"] == listen.SECTION_GAP_MS)

    listen.write_script(key, "First part.\n\nSecond part.")
    listen.write_clip(key, "openai-ash", 0, b"ID3 one", "mp3")

    state = listen.describe(key, "openai-ash")
    check("the script is reported", state["script"] == "First part.\n\nSecond part.")
    check("the chunk count is reported", state["chunks"] == 2, str(state["chunks"]))
    check("the clip is reported", len(state["clips"]) == 1)
    check(
        "a half-spoken section is visible as such",
        state["chunks"] > len(state["clips"]),
    )


def clearing() -> None:
    print("\nclearing")

    key = "Endo.docx|Diabetes"
    listen.write_script(key, "Something to read.")
    listen.write_clip(key, "openai-ash", 0, b"ID3 a", "mp3")
    listen.write_clip(key, "openai-ash", 1, b"ID3 b", "mp3")
    listen.write_clip(key, "gemini-fenrir", 0, b"RIFF c", "wav")

    gone = listen.clear(key, "openai-ash")
    check("clearing one voice reports its files", gone >= 2, str(gone))
    check("that voice is empty", listen.list_clips(key, "openai-ash") == [])
    check("the other voice survives", len(listen.list_clips(key, "gemini-fenrir")) == 1)
    check("the script survives", listen.read_script(key) == "Something to read.")

    listen.clear(key)
    check("clearing the section takes the script", listen.read_script(key) is None)
    check("and the other voice", listen.list_clips(key, "gemini-fenrir") == [])
    check("clearing nothing is not an error", listen.clear(key) == 0)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="cnl-listen-") as tmp:
        root = Path(tmp)
        # Redirect the real listen folder so nothing here touches the user's audio.
        paths.listen_dir = lambda: _made(root / "listen")
        listen.paths = paths

        print(f"listen folder: {root / 'listen'}")
        chunking()
        keys()
        script_cache()
        clip_cache()
        describing()
        clearing()

    print()
    if FAILED:
        print(f"{len(FAILED)} check(s) failed:")
        for label in FAILED:
            print(f"  - {label}")
        return 1
    print("all listen checks passed")
    return 0


def _made(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


if __name__ == "__main__":
    raise SystemExit(main())
