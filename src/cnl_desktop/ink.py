"""Handwriting drawn over a note.

The page sends a document of strokes and gets the same document back the next time
that note is opened, so this module is the one place that decides what a stroke is
allowed to be. It matters more here than it looks: the payload is written by a
canvas the user is drawing on, it lands on disk, and it is read back and drawn
again, so anything accepted once is accepted forever.

A stroke carries no text and no path, so nothing here can escape a folder the way a
poster's scope could. What it can do instead is grow: a pen sampling at 240Hz makes
a few thousand points a minute, and a page left under a resting palm would make
them without end. Every cap below is about that - a file that stays openable, and a
page that still paints when it is read back.

Coordinates are in content space, not screen space, which is what lets a stroke
stay glued to the word it was drawn under while the reader is zoomed or its type
size is changed. Nothing here interprets them; they are numbers this module checks
are finite and stores.

A missing file is not an error. A note nobody has written on has no ink, and the
app treats HTTP 404 as exactly that.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path

from . import paths

log = logging.getLogger("cnl_desktop.ink")


class InkError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# Which surface of a note was drawn on. The reader and a snapshot sheet scroll
# independently and are sized differently, so ink drawn on one would sit in the
# wrong place on the other; each keeps its own file.
NOTE_SCOPE = "note"
POSTER_SCOPE = "poster"
_SCOPES = (NOTE_SCOPE, POSTER_SCOPE)

# A long chapter annotated through a whole revision pass is a few hundred strokes.
# These are not that; they are the point past which the file is no longer something
# a person drew, and reading it back would stall the page rather than paint it.
_MAX_STROKES = 20_000
_MAX_POINTS_PER_STROKE = 20_000
_MAX_POINTS_TOTAL = 400_000

# A tip is measured in CSS points. Below a fifth of a point it is invisible and
# above a couple of hundred it is a fill rather than a stroke.
_MIN_WIDTH = 0.1
_MAX_WIDTH = 200.0

# Content coordinates on a page that is tens of thousands of points tall at most.
# Past this the number is not a position on a page, and a canvas asked to draw it
# would spend the frame on geometry nobody can see.
_MAX_COORD = 1_000_000.0

# "#RRGGBBAA" as the page writes it, and "#RRGGBB" for a stroke with no alpha. The
# phone stores the same colour the other way round, alpha first, because it encodes
# an Android colour int - the two never meet, since ink is not among the things the
# two apps share, and the page's own order is the one that can go straight into a
# canvas without being taken apart first.
_COLOUR = re.compile(r"^#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")

_SCHEMA_VERSION = 1


def scope_name(value) -> str:
    """The surface a request names, or the reader if it names nothing known."""
    value = str(value or "").strip()
    return value if value in _SCOPES else NOTE_SCOPE


def _doc_parts(doc: str) -> tuple[str, str]:
    """A note's file name and subject folder, out of a doc reference.

    The same split posters.py makes, and made again here rather than imported: the
    two modules file their records side by side under the same names, but neither
    is the other's reason for doing it, and a change to how snapshots are laid out
    should not silently move everybody's handwriting.
    """
    parts = [p for p in re.split(r"[\\/]+", str(doc or "")) if p not in ("", ".", "..")]
    if not parts:
        return "", ""
    return parts[-1], (parts[-2] if len(parts) > 1 else "")


def ink_path(data_root: Path, doc: str, scope: str) -> Path | None:
    """Where one surface of one note keeps its ink, or None when doc is unusable."""
    name, folder = _doc_parts(doc)
    if not name:
        return None
    return paths.ink_file(folder, name, scope_name(scope), data_root)


def _number(value, limit: float) -> float | None:
    """One finite coordinate, or None when it is anything else.

    bool is refused before float sees it: JSON true would otherwise arrive as 1.0
    and be stored as a position, which is a corrupt record rather than a stroke.
    """
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number if -limit <= number <= limit else None


def _clean_point(raw) -> list | None:
    """One [x, y, pressure] triple, or None when it is not one.

    Pressure is clamped rather than refused. A mouse reports none and a pen that
    loses contact reports zero, and neither is a broken point - it is a point drawn
    at the tip's own width, which is what 1 means here.
    """
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None

    x = _number(raw[0], _MAX_COORD)
    y = _number(raw[1], _MAX_COORD)
    if x is None or y is None:
        return None

    # Read against the wide limit and clamped after, not read against 0..1: _number
    # refuses what is out of range, and refusing here would turn a pen reporting a
    # pressure this code did not expect into a full-width point rather than an
    # edge one.
    pressure = _number(raw[2], _MAX_COORD) if len(raw) > 2 else None
    pressure = 1.0 if pressure is None else min(1.0, max(0.0, pressure))
    return [x, y, pressure]


def _clean_stroke(raw, budget: int) -> tuple[dict | None, int]:
    """One stroke reduced to what will be stored, and the points it used.

    A stroke whose points are all unusable is dropped rather than stored empty: it
    would draw nothing and still be counted against the next load's budget.
    """
    if not isinstance(raw, dict):
        return None, 0

    colour = str(raw.get("c") or "")
    if not _COLOUR.match(colour):
        return None, 0

    width = _number(raw.get("w"), _MAX_WIDTH)
    if width is None or not (_MIN_WIDTH <= width <= _MAX_WIDTH):
        return None, 0

    points = raw.get("pts")
    if not isinstance(points, list) or not points:
        return None, 0

    allowed = min(_MAX_POINTS_PER_STROKE, budget)
    cleaned = []
    for item in points[:allowed]:
        point = _clean_point(item)
        if point is not None:
            cleaned.append(point)

    if not cleaned:
        return None, 0

    return (
        {
            "c": colour,
            "w": width,
            # Two flags rather than one name, because they are not exclusive: a wash
            # highlighter is both, an underliner is the first alone, and a pen is
            # neither. What the pair decides is which of the two layers the stroke
            # is painted on, and so whether it lands behind the glyphs or over them.
            "hl": bool(raw.get("hl")),
            "wash": bool(raw.get("wash")),
            "pts": cleaned,
        },
        len(cleaned),
    )


def clean_document(payload) -> dict:
    """Reduce a posted ink document to what will be stored.

    Unusable strokes are dropped rather than the whole document refused, on the
    same policy the preferences route follows: one malformed stroke should cost
    that stroke and not a page of someone's handwriting. A document that is not an
    object at all is the exception, since there is nothing in it to keep.
    """
    if not isinstance(payload, dict):
        raise InkError("That is not an ink document.")

    raw = payload.get("strokes")
    if not isinstance(raw, list):
        raw = []

    strokes = []
    budget = _MAX_POINTS_TOTAL
    dropped = 0
    for item in raw[:_MAX_STROKES]:
        if budget <= 0:
            break
        stroke, used = _clean_stroke(item, budget)
        if stroke is None:
            dropped += 1
            continue
        strokes.append(stroke)
        budget -= used

    if dropped:
        log.info("dropped %d unusable stroke(s) of %d", dropped, len(raw))

    document = {"v": _SCHEMA_VERSION, "strokes": strokes}

    # The size of the surface the strokes were drawn on, when the page knows it.
    # Ink drawn on a page of paper is glued to the paper rather than to the text, so
    # it needs the size to scale by; ink on a note has neither and stores neither.
    for key in ("pw", "ph"):
        size = _number(payload.get(key), _MAX_COORD)
        if size is not None and size > 0:
            document[key] = size

    return document


def read_ink(data_root: Path, doc: str, scope: str) -> dict | None:
    """The ink drawn on one surface of one note, or None if there is none."""
    path = ink_path(data_root, doc, scope)
    if path is None:
        return None
    if not path.is_file():
        return None

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.exception("corrupt ink file: %s", path)
        return None

    return payload if isinstance(payload, dict) else None


def write_ink(data_root: Path, doc: str, scope: str, payload) -> Path | None:
    """Store the ink for one surface of one note, and return where it landed.

    A document with no strokes left in it deletes the file rather than writing an
    empty one, so a note whose ink was all erased leaves nothing behind. Returns
    None when doc does not name a note.
    """
    path = ink_path(data_root, doc, scope)
    if path is None:
        return None

    document = clean_document(payload)

    if not document["strokes"]:
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                log.exception("could not remove emptied ink file: %s", path)
        return path

    _write_json(path, document)
    return path


def delete_ink(data_root: Path, doc: str, scope: str) -> bool:
    """Remove one surface's ink, and say whether there was any to remove."""
    path = ink_path(data_root, doc, scope)
    if path is None or not path.is_file():
        return False
    try:
        path.unlink()
    except OSError:
        log.exception("could not remove ink file: %s", path)
        return False
    return True


def _write_json(path: Path, payload) -> None:
    """Persist atomically so a crash cannot leave a half-written page of ink."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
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
