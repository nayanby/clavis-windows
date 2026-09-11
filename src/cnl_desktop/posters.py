"""Study-data store: AI posters, flashcards, quiz results, heading activity logs,
reader layout and app-wide preferences.

The app sends client-controlled strings (doc, documentKey, scope) that together
become a filesystem path, so this module is a security boundary: every component
is reduced to a safe charset and the final path is checked for containment before
it is opened. Both stores share that boundary rather than each having one. A quiz
result is the one record whose scope is fixed here rather than supplied, so it
carries two client-controlled components instead of three.

The layout record holds a note's reader overrides - table column widths and image
order. Like everything else here it lives outside data/files, so customising how
a note reads never writes to the note.

The preferences record is the exception to both rules above: it is app-wide rather
than per note, and its filename is fixed, so it carries no client-controlled path
component at all. It exists because the server binds an ephemeral port, which
makes every launch a fresh localStorage origin - without a file on disk no setting
could survive a restart.

A missing record is not an error. The app treats HTTP 404 as "nothing saved yet"
and anything else as a failure, so absence must stay distinguishable from a bug.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("cnl_desktop.posters")


class PosterError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# A poster's name is display text on one row of the Rapid Revision list, so the cap
# is about the row and not about the filesystem. Unlike a path component it is never
# reduced to a safe charset: it is written into the record, not into a filename.
_MAX_TITLE = 120

_UNSAFE = re.compile(r"[^A-Za-z0-9 ._\-]+")
_MAX_COMPONENT = 80


def _safe(value: str, fallback: str) -> str:
    """Reduce one path component to something safe on NTFS.

    Backslashes, slashes and colon alternate data-stream markers all collapse to
    underscores, so "a/b" and "a:b" cannot escape or hijack a sibling file.
    """
    cleaned = _UNSAFE.sub("_", str(value or "")).strip(" .")
    cleaned = cleaned[:_MAX_COMPONENT]
    return cleaned or fallback


def _study_dirs(study_root: Path, doc: str) -> tuple[Path, list[str]] | None:
    """Split a doc reference into the resolved root and its safe folder parts.

    doc is a relative path like "Cardiology/09_Cardiomyopathy.docx"; its folder
    shape is kept so study data stays grouped the way the notes are. Returns None
    when doc is missing or has no usable parts.
    """
    if not doc or not str(doc).strip():
        return None

    parts = [p for p in re.split(r"[\\/]+", str(doc)) if p not in ("", ".", "..")]
    if not parts:
        return None

    dirs = [_safe(p, "folder") for p in parts[:-1]]
    stem = re.sub(r"\.docx$", "", parts[-1], flags=re.I)
    dirs.append(_safe(stem, "document"))
    return Path(study_root).resolve(), dirs


def _study_path(study_root: Path, doc: str, filename: str) -> Path | None:
    """Map a doc reference plus a safe filename onto a file inside study_root.

    Returns None when doc is unusable or the result would escape study_root.
    """
    resolved = _study_dirs(study_root, doc)
    if resolved is None:
        return None

    root, dirs = resolved
    candidate = (root.joinpath(*dirs) / filename).resolve()
    if not candidate.is_relative_to(root):
        log.warning("rejected study-data path escaping root: doc=%r", doc)
        return None
    return candidate


def _read_json(path: Path, label: str):
    """Return the parsed file, or None if absent or unreadable."""
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.exception("corrupt %s file: %s", label, path)
        return None


def _write_json(path: Path, payload) -> None:
    """Persist a payload atomically so a crash cannot leave a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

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


def poster_path(study_root: Path, doc: str, document_key: str, scope: str) -> Path | None:
    """Map a (doc, documentKey, scope) triple onto a file inside study_root.

    Returns None when doc is missing or the result would escape study_root.
    """
    key = _safe(document_key, "document")[:48]
    filename = f"{key}__{_safe(scope, 'scope')}.poster.json"
    return _study_path(study_root, doc, filename)


def layout_path(study_root: Path, doc: str, document_key: str) -> Path | None:
    """Where one note's reader layout overrides live: column widths and image order.

    Keyed on the note alone. There is one layout per note and it belongs to the
    reader rather than to a study feature, so there is no scope component.
    """
    key = _safe(document_key, "document")[:48]
    return _study_path(study_root, doc, f"{key}__layout.json")


def read_poster(study_root: Path, doc: str, document_key: str, scope: str):
    """Return the saved payload, or None if absent or unreadable."""
    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None
    return _read_json(path, "study-data")


def write_poster(study_root: Path, doc: str, document_key: str, scope: str, payload) -> Path | None:
    """Persist a payload atomically so a crash cannot leave a half-written file."""
    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None
    _write_json(path, payload)
    return path


def rename_poster(study_root: Path, doc: str, document_key: str, scope: str, title: str) -> Path | None:
    """Change the name one saved poster is listed under, and return its path.

    The title is a field inside the record rather than part of its filename: the
    name is built from documentKey and scope, which is how the poster is found
    again, so renaming the file would orphan it. Returns None when the triple does
    not resolve inside study_root, and raises when the record is gone or the new
    name is unusable.
    """
    clean = str(title or "").strip()
    if not clean:
        raise PosterError("A poster needs a name.")
    if len(clean) > _MAX_TITLE:
        raise PosterError(f"Keep the name under {_MAX_TITLE} characters.")

    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None

    payload = _read_json(path, "study-data")
    if not isinstance(payload, dict):
        raise PosterError("That poster is no longer saved.")

    # Rewritten whole rather than patched in place, so a record whose data block is
    # missing or corrupt still gains a title instead of failing the rename.
    stored = payload.get("data")
    data = dict(stored) if isinstance(stored, dict) else {}
    data["title"] = clean
    payload["data"] = data
    _write_json(path, payload)

    log.info("renamed poster: %s", path.name)
    return path


def _trash_path(trash_root: Path, filename: str) -> Path:
    """Timestamp-prefixed so the same poster deleted twice keeps both copies."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = trash_root / f"{stamp}__{filename}"
    for index in range(2, 1000):
        if not candidate.exists():
            return candidate
        candidate = trash_root / f"{stamp}__{index}_{filename}"
    raise PosterError("Too many posters share that name. Empty the trash folder first.")


def delete_poster(
    study_root: Path, trash_root: Path, doc: str, document_key: str, scope: str
) -> Path | None:
    """Move one saved poster out of study-data and into the trash folder.

    Moved rather than unlinked, on the same policy as an AI note: a mis-click is
    recoverable from Explorer without the app needing an undo. Returns the path it
    landed at, or None when the triple does not resolve inside study_root.
    """
    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None
    if not path.is_file():
        raise PosterError("That poster is no longer saved.")

    trash_root = Path(trash_root).resolve()
    trash_root.mkdir(parents=True, exist_ok=True)
    dest = _trash_path(trash_root, path.name)

    # Same volume as study-data, so os.replace is an atomic move, not a copy.
    os.replace(path, dest)
    log.info("moved poster to trash: %s -> %s", path.name, dest.name)
    return dest


def _saved_now() -> str:
    """The timestamp format the app writes, so both sides of a record agree."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def record_quiz_result(study_root: Path, doc: str, document_key: str, attempt) -> Path | None:
    """Append one finished quiz to the note's result record and return its path.

    Appended here rather than by the client, so two quizzes finished close together
    cannot each read the record, add their own attempt and write back over the
    other's. The score and the total are the only numbers taken from the request and
    both are checked: a score above its total, or a total past what a generated quiz
    holds, is a malformed request rather than a result to store.

    The timestamp is stamped here and not accepted from the caller, which is what
    keeps the Performance view's daily series filed under the day a quiz was
    actually finished. Returns None when the pair does not resolve inside study_root.
    """
    if not isinstance(attempt, dict):
        raise PosterError("A quiz result needs a score and a total.")

    try:
        total = int(attempt.get("total"))
        score = int(attempt.get("score"))
    except (TypeError, ValueError):
        raise PosterError("A quiz result needs a score and a total.") from None

    if total < 1 or total > _MAX_QUIZ_TOTAL:
        raise PosterError(f"A quiz has between 1 and {_MAX_QUIZ_TOTAL} questions.")
    if score < 0 or score > total:
        raise PosterError("A score cannot be below zero or above the number of questions.")

    path = poster_path(study_root, doc, document_key, QUIZ_SCOPE)
    if path is None:
        return None

    now = datetime.now()
    entry: dict = {
        "at": int(now.timestamp() * 1000),
        "day": now.strftime("%Y-%m-%d"),
        "score": score,
        "total": total,
    }

    # Where in the note the quiz was made, so a run of low scores points at a
    # heading rather than at the whole chapter. Display text, never a path.
    label = str(attempt.get("scopeLabel") or "").strip()
    if label:
        entry["scopeLabel"] = label[:_MAX_TITLE]
    heading = attempt.get("headingIndex")
    if isinstance(heading, int) and not isinstance(heading, bool) and heading >= 0:
        entry["headingIndex"] = heading

    payload = _read_json(path, "quiz-results")
    stored = payload.get("data") if isinstance(payload, dict) else None
    attempts = stored.get("attempts") if isinstance(stored, dict) else None
    attempts = [a for a in attempts if isinstance(a, dict)] if isinstance(attempts, list) else []

    # Rewritten whole, on the same policy as a rename: a record whose data block is
    # missing or corrupt still gains this attempt instead of failing the save.
    attempts.append(entry)
    attempts = attempts[-_MAX_QUIZ_ATTEMPTS:]

    key = _safe(document_key, "document")[:48]
    _write_json(
        path,
        {
            "kind": QUIZ_SCOPE,
            "documentKey": str(payload.get("documentKey") or key) if isinstance(payload, dict) else key,
            "scope": {
                "scopeKey": QUIZ_SCOPE,
                "scopeValue": QUIZ_SCOPE,
                "scopeLabel": "Quiz results",
            },
            "data": {"attempts": attempts},
            "savedAt": _saved_now(),
        },
    )

    log.info("recorded quiz result: %s (%d/%d)", path.name, score, total)
    return path


def read_layout(study_root: Path, doc: str, document_key: str):
    """Return the saved layout overrides, or None if absent or unreadable."""
    path = layout_path(study_root, doc, document_key)
    if path is None:
        return None
    return _read_json(path, "layout")


def write_layout(study_root: Path, doc: str, document_key: str, payload) -> Path | None:
    """Persist layout overrides atomically, returning the path or None."""
    path = layout_path(study_root, doc, document_key)
    if path is None:
        return None
    _write_json(path, payload)
    return path


PREFS_FILENAME = "reader-prefs.json"


def prefs_path(study_root: Path) -> Path:
    """Where the last-chosen reader and poster settings live.

    App-wide rather than per note, and it takes no client-supplied component, so
    there is nothing to contain: the filename is fixed and only study_root moves.
    """
    return (Path(study_root).resolve() / PREFS_FILENAME)


def read_prefs(study_root: Path):
    """Return the saved preferences, or None if absent or unreadable."""
    return _read_json(prefs_path(study_root), "preferences")


def write_prefs(study_root: Path, payload) -> Path:
    """Persist preferences atomically, returning the path written."""
    path = prefs_path(study_root)
    _write_json(path, payload)
    return path


POSTER_SUFFIX = ".poster.json"

# The same suffix carries four unrelated records, so a listing has to say which
# of them it wants rather than take everything in the folder.
ACTIVITY_SCOPE = "heading-activity-log"
FLASHCARD_SCOPE_PREFIX = "flashcards-"

# One quiz record per note, holding every attempt at it. Attempts accumulate in a
# single file rather than one file each because the Performance view reads them as
# a series and a note quizzed daily would otherwise grow a file a day forever.
QUIZ_SCOPE = "quiz-results"

# The oldest attempts are the ones dropped. 200 is a term of daily quizzes on one
# note, and the record is rewritten whole on every attempt, so the cap is what
# keeps that rewrite from growing without bound.
_MAX_QUIZ_ATTEMPTS = 200

# A generated quiz is a handful of questions. Past this the number is not a score
# and is refused rather than stored, since it is client-supplied.
_MAX_QUIZ_TOTAL = 500

_REVIEW_METHODS = ("poster", "quiz", "flashcards")

# A poster payload is a text summary and runs to a few kilobytes. Anything past
# this is not one, and parsing it would stall a route the home screen waits on.
_MAX_SCAN_BYTES = 8 * 1024 * 1024


def _local_day_key() -> str:
    """Today as YYYY-MM-DD in local time, matching the app's cnlLocalDayKey()."""
    return datetime.now().strftime("%Y-%m-%d")


def _split_poster_name(name: str) -> tuple[str, str] | None:
    """Split "{documentKey}__{scopeKey}.poster.json" back into its two parts.

    Only the first "__" separates them: documentKey is a hex digest so it cannot
    contain one, while a heading slug can.
    """
    if not name.endswith(POSTER_SUFFIX):
        return None
    key, sep, scope = name[: -len(POSTER_SUFFIX)].partition("__")
    return (key, scope) if sep and key and scope else None


def _happened_today(history, today: str) -> bool:
    return isinstance(history, list) and any(
        isinstance(event, dict) and event.get("day") == today for event in history
    )


def _activity_today(path: Path | None, today: str) -> tuple[int, int]:
    """Count the headings read and reviewed today in one document's activity log.

    The log is recorded per heading, so these are heading counts and not document
    counts - the same granularity the app's own activity panels use. A heading
    reviewed by two methods still counts once.
    """
    if path is None:
        return 0, 0

    payload = _read_json(path, "heading-activity-log")
    headings = payload.get("headings") if isinstance(payload, dict) else None
    if not isinstance(headings, dict):
        return 0, 0

    read = reviewed = 0
    for entry in headings.values():
        if not isinstance(entry, dict):
            continue
        if _happened_today(entry.get("readHistory"), today):
            read += 1
        history = entry.get("reviewHistory")
        history = history if isinstance(history, dict) else {}
        if any(_happened_today(history.get(method), today) for method in _REVIEW_METHODS):
            reviewed += 1
    return read, reviewed


def _poster_entry(path: Path, doc: str, key: str, scope: str):
    """Describe one saved poster, or None when the file is not usable.

    The reference carries everything needed to reopen it: doc and documentKey
    locate the file again, and the stored scope is passed through verbatim so the
    app writes any later save back to this file rather than to a key it rebuilt
    from the open document.
    """
    try:
        if path.stat().st_size > _MAX_SCAN_BYTES:
            log.warning("skipping oversized study-data file: %s", path)
            return None
    except OSError:
        return None

    payload = _read_json(path, "study-data")
    if not isinstance(payload, dict):
        return None

    def part(name: str) -> dict:
        value = payload.get(name)
        return value if isinstance(value, dict) else {}

    stored, meta, data = part("scope"), part("meta"), part("data")

    heading_index = stored.get("headingIndex")
    heading_index = heading_index if isinstance(heading_index, int) else None

    scope_value = stored.get("scopeValue")
    if scope_value is None:
        scope_value = "full" if heading_index is None else heading_index

    title = data.get("title")
    return {
        "doc": doc,
        "documentKey": str(payload.get("documentKey") or key),
        "scopeKey": scope,
        "scopeValue": str(scope_value),
        "scopeLabel": str(stored.get("scopeLabel") or meta.get("scopeLabel") or scope),
        "title": str(title) if title else "",
        "headingIndex": heading_index,
        "savedAt": payload.get("savedAt"),
        "provider": payload.get("provider"),
    }


def scan_posters(study_root: Path, documents: list) -> dict:
    """Group every saved poster under the note it belongs to, with today's counts.

    documents is the /api/library list. Walking the library rather than
    study_root is what makes the result usable: each poster then carries the
    exact doc string it was saved under, so the app can open it again, whereas a
    directory walk would only have sanitised folder names to rebuild a path from.

    A chapter's posters come back in heading order because headingIndex is the
    heading's position in the document. A whole-document poster has no heading
    and sorts ahead of them as the chapter's overview.

    Documents with activity but no posters are left out of the tree and still
    counted, since reading a long-form note is today's activity too.
    """
    today = _local_day_key()
    root = Path(study_root).resolve()
    read_today = reviewed_today = 0
    subjects: dict[str, list] = {}

    for record in documents:
        doc = str((record or {}).get("path") or "")
        resolved = _study_dirs(root, doc)
        if resolved is None:
            continue

        base, dirs = resolved
        folder = base.joinpath(*dirs)
        if not folder.is_relative_to(root) or not folder.is_dir():
            continue

        entries = []
        activity = None
        for path in sorted(folder.glob(f"*{POSTER_SUFFIX}"), key=lambda p: p.name.lower()):
            parts = _split_poster_name(path.name)
            if parts is None:
                continue
            key, scope = parts
            if scope == ACTIVITY_SCOPE:
                activity = path
            elif scope.startswith(FLASHCARD_SCOPE_PREFIX) or scope == QUIZ_SCOPE:
                # A deck and a score sheet are study records rather than summaries,
                # so neither is anything Rapid Revision could open as a poster.
                continue
            else:
                entry = _poster_entry(path, doc, key, scope)
                if entry is not None:
                    entries.append(entry)

        read_now, reviewed_now = _activity_today(activity, today)
        read_today += read_now
        reviewed_today += reviewed_now

        if not entries:
            continue

        entries.sort(
            key=lambda e: (-1 if e["headingIndex"] is None else e["headingIndex"], e["scopeKey"])
        )
        subjects.setdefault(str(record.get("subject") or "Unfiled"), []).append(
            {
                "doc": doc,
                "displayName": str(record.get("displayName") or record.get("fileName") or doc),
                "fileName": str(record.get("fileName") or ""),
                "readToday": read_now,
                "reviewedToday": reviewed_now,
                "posters": entries,
            }
        )

    return {
        "today": {"read": read_today, "reviewed": reviewed_today},
        "subjects": [
            {
                "subject": name,
                "documents": chapters,
                "posters": sum(len(chapter["posters"]) for chapter in chapters),
            }
            for name, chapters in subjects.items()
        ],
    }


# The Performance view's own limits, and they are about the size of one response the
# home screen waits on rather than about the data: the records keep every attempt and
# every deck, so a library that outgrows these still has its history on disk.
_MAX_DECK_ROWS = 20
_MAX_RECENT_QUIZZES = 12
_MAX_QUIZ_DAYS = 14


def _as_int(value) -> int:
    """A number out of a record a browser wrote, so it may be anything at all."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    return int(number) if math.isfinite(number) else 0


def _day_of_ms(ms: int) -> str:
    """The local YYYY-MM-DD a millisecond timestamp falls on, or "" if it has none."""
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        return ""


def _ratio(numerator: int, denominator: int):
    """A proportion to three places, or None when there is nothing to divide by.

    None rather than 0 because "no quizzes taken yet" and "every quiz failed" are
    different statements and the view has to be able to tell them apart.
    """
    return round(numerator / denominator, 3) if denominator else None


def _deck_counts(payload, now_ms: int, today: str) -> dict | None:
    """Reduce one saved flashcard deck to the counts the Performance view shows.

    due is worked out the way the app's own aiFlashcardStats works it out - a new
    card is due, and so is any other card whose due time has passed - so this is the
    number the deck screen already shows rather than a second opinion of it.

    Returns None for a record with no cards in it, which is what an abandoned deck
    looks like, so that it is not counted as a deck the user is working through.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    cards = data.get("cards") if isinstance(data, dict) else None
    if not isinstance(cards, list) or not cards:
        return None

    counts = {
        "cards": 0,
        "new": 0,
        "learning": 0,
        "mature": 0,
        "due": 0,
        "reps": 0,
        "lapses": 0,
        "reviewedToday": 0,
        "intervalTotal": 0,
        "intervalCount": 0,
    }
    longest = last_reviewed = 0

    for card in cards:
        if not isinstance(card, dict):
            continue
        review = card.get("review")
        review = review if isinstance(review, dict) else {}

        counts["cards"] += 1
        state = str(review.get("state") or "new")
        if state == "new":
            counts["new"] += 1
            counts["due"] += 1
        elif state == "learning":
            counts["learning"] += 1
        else:
            counts["mature"] += 1

        if state != "new" and _as_int(review.get("due")) <= now_ms:
            counts["due"] += 1

        reps = max(0, _as_int(review.get("reps")))
        counts["reps"] += reps
        # Clamped to the reviews the card has actually had. A lapse always comes with
        # a review, so this only ever bites on a record edited by hand, and without
        # it one such card could push a deck's retention below zero.
        counts["lapses"] += min(max(0, _as_int(review.get("lapses"))), reps)

        interval = max(0, _as_int(review.get("intervalDays")))
        if interval > 0:
            counts["intervalTotal"] += interval
            counts["intervalCount"] += 1
            longest = max(longest, interval)

        reviewed = _as_int(review.get("lastReviewed"))
        if reviewed > 0:
            last_reviewed = max(last_reviewed, reviewed)
            if _day_of_ms(reviewed) == today:
                counts["reviewedToday"] += 1

    counts["longestIntervalDays"] = longest
    counts["lastReviewed"] = last_reviewed or None
    counts["averageIntervalDays"] = (
        round(counts["intervalTotal"] / counts["intervalCount"], 1)
        if counts["intervalCount"]
        else None
    )
    counts["retention"] = _ratio(counts["reps"] - counts["lapses"], counts["reps"])
    return counts


def scan_performance(study_root: Path, documents: list) -> dict:
    """Summarise how the quizzes and the flashcards in the library are going.

    Walks the /api/library list for the same reason scan_posters does: study data is
    filed under sanitised folder names, so only the library knows which note a record
    belongs to and what that note is called.

    The two halves are not symmetric, and the shape of the result says so rather than
    papering over it. A quiz attempt is a dated event, so the quiz side has a real
    series. A flashcard record holds each card's current state and the one time it
    was last reviewed, so the flashcard side has accurate lifetime totals and an
    accurate count for today but no history at all: a card reviewed on nine earlier
    days and again today reports today alone. Nothing here reconstructs the days that
    were never stored.
    """
    today = _local_day_key()
    now_ms = int(datetime.now().timestamp() * 1000)
    root = Path(study_root).resolve()

    attempts: list[dict] = []
    decks: list[dict] = []

    for record in documents:
        doc = str((record or {}).get("path") or "")
        resolved = _study_dirs(root, doc)
        if resolved is None:
            continue

        base, dirs = resolved
        folder = base.joinpath(*dirs)
        if not folder.is_relative_to(root) or not folder.is_dir():
            continue

        where = {
            "doc": doc,
            "subject": str(record.get("subject") or "Unfiled"),
            "displayName": str(record.get("displayName") or record.get("fileName") or doc),
        }

        for path in sorted(folder.glob(f"*{POSTER_SUFFIX}"), key=lambda p: p.name.lower()):
            parts = _split_poster_name(path.name)
            if parts is None:
                continue
            scope = parts[1]

            if scope == QUIZ_SCOPE:
                payload = _read_json(path, "quiz-results")
                data = payload.get("data") if isinstance(payload, dict) else None
                stored = data.get("attempts") if isinstance(data, dict) else None
                if not isinstance(stored, list):
                    continue

                for entry in stored:
                    if not isinstance(entry, dict):
                        continue
                    total = _as_int(entry.get("total"))
                    score = _as_int(entry.get("score"))
                    # Re-checked on the way out as well as on the way in: the record
                    # is a file on disk, and one corrupt attempt should cost its own
                    # row rather than the whole summary.
                    if total < 1 or total > _MAX_QUIZ_TOTAL or score < 0 or score > total:
                        continue
                    at = _as_int(entry.get("at"))
                    attempts.append(
                        {
                            **where,
                            "at": at,
                            "day": str(entry.get("day") or "") or _day_of_ms(at),
                            "score": score,
                            "total": total,
                            "scopeLabel": str(entry.get("scopeLabel") or ""),
                            "accuracy": _ratio(score, total),
                        }
                    )

            elif scope.startswith(FLASHCARD_SCOPE_PREFIX):
                # A deck is the one record here that can be large, and the home
                # screen waits on this route, so it gets the poster scan's size gate.
                try:
                    if path.stat().st_size > _MAX_SCAN_BYTES:
                        log.warning("skipping oversized study-data file: %s", path)
                        continue
                except OSError:
                    continue

                payload = _read_json(path, "flashcards")
                counts = _deck_counts(payload, now_ms, today)
                if counts is None:
                    continue

                stored = payload.get("scope") if isinstance(payload, dict) else None
                label = stored.get("scopeLabel") if isinstance(stored, dict) else None
                decks.append({**where, **counts, "scopeLabel": str(label or scope)})

    attempts.sort(key=lambda a: (-a["at"], a["displayName"].lower()))

    questions = sum(a["total"] for a in attempts)
    correct = sum(a["score"] for a in attempts)

    by_day: dict[str, dict] = {}
    for attempt in attempts:
        if not attempt["day"]:
            continue
        row = by_day.setdefault(
            attempt["day"], {"day": attempt["day"], "attempts": 0, "correct": 0, "questions": 0}
        )
        row["attempts"] += 1
        row["correct"] += attempt["score"]
        row["questions"] += attempt["total"]

    days = sorted(by_day.values(), key=lambda d: d["day"])[-_MAX_QUIZ_DAYS:]
    for row in days:
        row["accuracy"] = _ratio(row["correct"], row["questions"])

    totals = dict.fromkeys(
        ("cards", "new", "learning", "mature", "due", "reps", "lapses",
         "reviewedToday", "intervalTotal", "intervalCount"),
        0,
    )
    for deck in decks:
        for key in totals:
            totals[key] += deck[key]

    # What needs a sitting first, then the biggest decks, then by name so the list
    # does not reorder itself between two reads of an unchanged library.
    decks.sort(key=lambda d: (-d["due"], -d["cards"], d["displayName"].lower()))

    return {
        "generatedAt": _saved_now(),
        "today": today,
        "quiz": {
            "attempts": len(attempts),
            "notes": len({a["doc"] for a in attempts}),
            "questions": questions,
            "correct": correct,
            "accuracy": _ratio(correct, questions),
            # Best by proportion, so 5/5 beats 8/10, and then by recency so two
            # attempts at the same proportion do not swap places between reads.
            "best": max(attempts, key=lambda a: (a["score"] / a["total"], a["at"])) if attempts else None,
            "last": attempts[0] if attempts else None,
            "recent": attempts[:_MAX_RECENT_QUIZZES],
            "days": days,
        },
        "flashcards": {
            "deckCount": len(decks),
            **totals,
            "retention": _ratio(totals["reps"] - totals["lapses"], totals["reps"]),
            # From the sums rather than from the per-deck averages: a mean of means
            # would weight a five-card deck the same as a five-hundred-card one.
            "averageIntervalDays": (
                round(totals["intervalTotal"] / totals["intervalCount"], 1)
                if totals["intervalCount"]
                else None
            ),
            "longestIntervalDays": max((d["longestIntervalDays"] for d in decks), default=0),
            "decks": decks[:_MAX_DECK_ROWS],
        },
    }
