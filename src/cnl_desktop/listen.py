"""Spoken notes: the script, the clips it is read from, and where both are kept.

Listening to a chapter is two separate costs. Writing the script is one AI call
that turns a note into something worth reading aloud, and speaking it is one call
per chunk to a voice service. Both are slow and both are paid for, so neither is
ever done twice for the same note: the script and every clip land on disk under a
key naming the note, the section and the voice, and a second listen plays from
there.

The synthesis itself is not here. The app keeps its API keys in the browser and
makes its own AI calls from the page, so the audio arrives at this module already
made; what this module owns is the chunking that decides what a clip is, and the
shelf the clips sit on. Keeping the keys where the rest of the app keeps them
matters more than the tidiness of proxying the call.

Audio is regenerable, which is why paths.listen_dir() puts it outside the data
tree: a chapter read aloud is tens of megabytes, the data tree is normally inside
OneDrive, and none of it is worth syncing when it can be made again.

A missing clip is not an error. Nothing has been spoken yet, and the app treats
HTTP 404 as exactly that.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
from pathlib import Path

from . import paths

log = logging.getLogger("cnl_desktop.listen")


class ListenError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# What one clip may hold, and the phone's own number. It is a limit on the request
# the voice service will accept rather than on anything here, so the two apps have
# to agree or a note chunked on one would be re-chunked on the other and every clip
# already paid for would miss.
CHUNK_LIMIT = 2000

# The silence the app leaves between two sections when it plays them back to back.
# Stored with the script rather than decided by the player, so a pause is part of
# how the note reads rather than a property of one screen.
SECTION_GAP_MS = 700

# A script is a chapter rewritten for the ear. Past this it is not one.
_MAX_SCRIPT_CHARS = 400_000

# One clip of speech at a conversational rate is a few hundred kilobytes. This is
# the point past which the upload is not a clip.
_MAX_CLIP_BYTES = 32 * 1024 * 1024

# What a key may name, and how long each part of it may be. The phone caps its own
# path segments at 96, so this matches rather than being chosen.
_MAX_KEY_PARTS = 8
_MAX_PART = 96

# The two the browser can record and this can serve back with a type the page will
# play. Anything else is refused rather than stored under a name that lies.
_FORMATS = {"mp3": "audio/mpeg", "wav": "audio/wav"}

_SCRIPT_FILE = "script.txt"
_MANIFEST_FILE = "clips.json"

_LOCK = threading.RLock()

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")


# ---- chunking ----------------------------------------------------------------


def _split_long(piece: str) -> list:
    """One over-long block broken at sentence ends, never mid-word.

    Sentences are packed rather than taken one per clip: a clip is a network call,
    and a paragraph of eight short sentences should be one of them rather than
    eight. A single sentence longer than the limit is left over the limit, because
    the alternative is cutting a clinical statement in half and speaking the halves
    with a pause between them.
    """
    piece = piece.strip()
    if len(piece) <= CHUNK_LIMIT:
        return [piece] if piece else []

    packed: list = []
    buffer = ""

    for sentence in (s.strip() for s in _SENTENCE_BREAK.split(piece)):
        if not sentence:
            continue
        if buffer and len(buffer) + len(sentence) + 1 > CHUNK_LIMIT:
            packed.append(buffer)
            buffer = ""
        buffer = f"{buffer} {sentence}" if buffer else sentence
        if len(buffer) >= CHUNK_LIMIT:
            packed.append(buffer)
            buffer = ""

    if buffer:
        packed.append(buffer)
    return packed


def segment(script) -> list:
    """Break a script into the clips it will be spoken as.

    Paragraphs first and sentences only inside one that is too long, because a
    paragraph break is where the writer already decided a thought ended, and a clip
    boundary the listener can hear should fall there rather than wherever 2000
    characters happens to land.
    """
    text = str(script or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    if len(text) > _MAX_SCRIPT_CHARS:
        raise ListenError("That script is too long to read aloud.")

    blocks = [b.strip() for b in _PARAGRAPH_BREAK.split(text)]
    blocks = [b for b in blocks if b]
    if not blocks:
        return _split_long(text)

    chunks: list = []
    for block in blocks:
        if len(block) <= CHUNK_LIMIT:
            chunks.append(block)
        else:
            chunks.extend(_split_long(block))
    return [c for c in chunks if c]


# ---- where a note's audio lives -----------------------------------------------


def _part(value: str) -> str:
    """One segment of a key, reduced to something that can be a folder."""
    return paths.file_key(value)[:_MAX_PART] or "_"


def slot_dir(key) -> Path:
    """The folder holding one note-and-section's script and its voices.

    The key is pipe-separated the way the phone writes it - note, then section -
    and each part becomes a folder, so everything spoken from one chapter sits
    together and can be thrown away together.
    """
    parts = [p for p in str(key or "").split("|") if p.strip()]
    if not parts:
        raise ListenError("That audio has no note.")
    if len(parts) > _MAX_KEY_PARTS:
        raise ListenError("That audio key is too long.")

    folder = paths.listen_dir()
    for piece in parts[:_MAX_KEY_PARTS]:
        folder = folder / _part(piece)

    # Every part was reduced to one legal component, so this cannot fail; it stays
    # because it is the actual boundary and must not depend on that.
    if paths.listen_dir().resolve() not in folder.resolve().parents:
        raise ListenError("That audio key is not usable.")
    return folder


def voice_dir(key, voice) -> Path:
    """Where one voice's clips for one section sit.

    Kept apart per voice because the same script read by two voices is two sets of
    audio, and switching voice should not mean deleting what the other one made.
    """
    return slot_dir(key) / _part(str(voice or "default"))


# ---- the script ---------------------------------------------------------------


def read_script(key) -> str | None:
    """The script written for one section, or None if there is none yet."""
    path = slot_dir(key) / _SCRIPT_FILE
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        log.exception("could not read script: %s", path)
        return None


def write_script(key, script) -> Path:
    """Store the script for one section and return where it landed."""
    text = str(script or "").strip()
    if not text:
        raise ListenError("A script needs some words in it.")
    if len(text) > _MAX_SCRIPT_CHARS:
        raise ListenError("That script is too long to read aloud.")

    path = slot_dir(key) / _SCRIPT_FILE
    with _LOCK:
        _write_bytes(path, text.encode("utf-8"))
    log.info("saved listen script: %s (%d chars)", path.parent.name, len(text))
    return path


# ---- the clips ----------------------------------------------------------------


def _clip_name(index: int, fmt: str) -> str:
    return f"{index:04d}.{fmt}"


def clip_path(key, voice, index, fmt: str) -> Path:
    """Where one clip of one voice's reading sits."""
    fmt = str(fmt or "").lower().lstrip(".")
    if fmt not in _FORMATS:
        raise ListenError("That is not an audio format this can store.")
    return voice_dir(key, voice) / _clip_name(_index(index), fmt)


def _index(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ListenError("That is not a clip number.") from None
    if number < 0 or number > 9999:
        raise ListenError("That clip number is out of range.")
    return number


def content_type(fmt: str) -> str:
    return _FORMATS.get(str(fmt or "").lower().lstrip("."), "application/octet-stream")


def find_clip(key, voice, index) -> Path | None:
    """One stored clip whatever format it was saved in, or None."""
    folder = voice_dir(key, voice)
    for fmt in _FORMATS:
        candidate = folder / _clip_name(_index(index), fmt)
        if candidate.is_file():
            return candidate
    return None


def write_clip(key, voice, index, audio: bytes, fmt: str) -> Path:
    """Store one spoken clip and return where it landed."""
    if not isinstance(audio, (bytes, bytearray)) or not audio:
        raise ListenError("That clip has no audio in it.")
    if len(audio) > _MAX_CLIP_BYTES:
        raise ListenError("That clip is too large to store.")

    path = clip_path(key, voice, index, fmt)
    with _LOCK:
        # The same clip in the other format would otherwise be played instead of
        # this one, since find_clip takes whichever it meets first.
        for other in _FORMATS:
            stale = path.with_suffix(f".{other}")
            if stale != path and stale.is_file():
                stale.unlink()
        _write_bytes(path, bytes(audio))
        _write_manifest(path.parent)
    return path


def list_clips(key, voice) -> list:
    """Every clip stored for one voice, in the order they are spoken."""
    folder = voice_dir(key, voice)
    if not folder.is_dir():
        return []

    found = []
    for path in folder.iterdir():
        fmt = path.suffix.lower().lstrip(".")
        if not path.is_file() or fmt not in _FORMATS:
            continue
        try:
            index = int(path.stem)
        except ValueError:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        found.append({"index": index, "format": fmt, "bytes": size})

    found.sort(key=lambda c: c["index"])
    return found


def _write_manifest(folder: Path) -> None:
    """Leave a readable list beside the clips.

    Nothing here reads it back - list_clips walks the folder, which cannot fall out
    of step with what is actually there. It exists so a folder of numbered audio
    files in Explorer says which note it belongs to.
    """
    try:
        payload = {
            "clips": sorted(
                p.name for p in folder.iterdir()
                if p.is_file() and p.suffix.lower().lstrip(".") in _FORMATS
            ),
            "gapMs": SECTION_GAP_MS,
        }
        (folder / _MANIFEST_FILE).write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
    except OSError:
        log.exception("could not write the clip manifest in %s", folder)


def describe(key, voice) -> dict:
    """What is already on disk for one section, for the app to decide what to ask for."""
    script = read_script(key)
    clips = list_clips(key, voice)
    return {
        "script": script,
        "chunks": len(segment(script)) if script else 0,
        "clips": clips,
        "gapMs": SECTION_GAP_MS,
    }


def clear(key, voice=None) -> int:
    """Throw away one voice's clips, or everything spoken for a section.

    Returns how many files went. The script survives clearing one voice, because it
    is what the other voice would be read from and it cost an AI call to write.
    """
    with _LOCK:
        folder = voice_dir(key, voice) if voice else slot_dir(key)
        if not folder.is_dir():
            return 0
        gone = sum(1 for p in folder.rglob("*") if p.is_file())
        shutil.rmtree(folder, ignore_errors=True)

    log.info("cleared %d listen file(s) from %s", gone, folder.name)
    return gone


def _write_bytes(path: Path, body: bytes) -> None:
    """Persist atomically so an interrupted save cannot leave half a clip."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def script_digest(script) -> str:
    """A short stable name for one script's text.

    What makes a cached reading stale is the script changing, and the app compares
    this rather than the whole text so the check is one short string in a listing
    rather than a chapter of prose per row.
    """
    body = str(script or "").strip().encode("utf-8")
    return hashlib.sha256(body).hexdigest()[:16]
