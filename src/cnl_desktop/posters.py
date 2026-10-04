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

A summary snapshot lives in Snapshots as one file per note. The phone app's
single JSON pack can be imported there and is also the format returned by the
share endpoint. A row is matched on the note's file name plus its scope key and
never on documentKey, because the two apps hash different extracts of the same
DOCX and would otherwise each think the other's row was a stranger's. Flashcards
and quiz results live in their own folders; activity logs, layout and preferences
remain under study-data.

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
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from . import study_packs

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
# ---- the snapshot pack -------------------------------------------------------

# Re-entrant because a write reads the rows it is about to replace, and both ends
# hold the same lock: two requests arriving together must not each read the old
# pack and write back over the other's row.
_PACK_LOCK = threading.RLock()
_PACK_CACHE: dict = {}
_PACK_REPLACE_TRIES = 4

# A note's snapshots are a few kilobytes each and a long chapter has a few dozen.
# Past this the file is not one of ours, and parsing it would stall the listing the
# home screen waits on. The legacy pack held the whole library at once, so it is
# allowed to be far larger than any single note's file.
_MAX_PACK_BYTES = 8 * 1024 * 1024
_MAX_LEGACY_PACK_BYTES = 64 * 1024 * 1024


def _data_root(study_root: Path) -> Path:
    """The data root, reached from the study-data root.

    study_root is always <data>/study-data, so its parent is the data root the
    snapshot resolver wants. Derived rather than threaded through as a second
    parameter, because every function that touches a snapshot already takes
    study_root and the five public ones would each grow an argument.
    """
    return Path(study_root).resolve().parent


def _note_file(study_root: Path, doc: str) -> Path | None:
    """The one file holding every snapshot of the note `doc` names, or None.

    A file per note rather than one pack for the whole library, which is the shape
    the phone writes now. A pack has no append - it is one array, and the array is
    what the phone reads back - so every save rewrote the entire library's
    snapshots, and two headings summarised at once raced for the same file. Split
    per note, a save rewrites only the note it belongs to.
    """
    name, folder = _doc_parts(doc)
    if not name:
        return None
    return paths.snapshot_file(folder, name, _data_root(study_root))


def _is_snapshot_scope(scope: str) -> bool:
    """Whether a scope names a summary rather than another kind of study record.

    The app posts four unrelated records to one route and tells them apart by
    scope alone, so the way in has to apply the same test the listing does: a
    deck, a score sheet and an activity log stay records outside the snapshot
    pack, and only a summary is a row in it.
    """
    scope = str(scope or "").strip()
    if not scope:
        return False
    return not (
        scope == ACTIVITY_SCOPE
        or scope == QUIZ_SCOPE
        or scope.startswith(FLASHCARD_SCOPE_PREFIX)
        or scope.startswith(SLIDES_SCOPE_PREFIX)
    )


def _doc_parts(doc: str) -> tuple[str, str]:
    """A note's file name and subject folder, out of a doc reference.

    The reader sends "Cardiology/09_Cardiomyopathy.docx" and the phone stores the
    same fact as two fields, so the split happens here rather than being asked of
    the client - which could not supply the folder name the phone used anyway.
    """
    parts = [p for p in re.split(r"[\\/]+", str(doc or "")) if p not in ("", ".", "..")]
    if not parts:
        return "", ""
    return parts[-1], (parts[-2] if len(parts) > 1 else "")


def _row_identity(payload) -> tuple[str, str] | None:
    """The (file name, scope key) pair a row is found by again, or None.

    The file name is case-folded because the two apps read it off the same DOCX
    through different APIs and neither is authoritative on its case.
    """
    if not isinstance(payload, dict):
        return None

    source = payload.get("source")
    scope = payload.get("scope")
    name = str(source.get("fileName") or "").strip() if isinstance(source, dict) else ""
    key = str(scope.get("scopeKey") or "").strip() if isinstance(scope, dict) else ""
    return (name.casefold(), key) if name and key else None


def _rows_of(path: Path, label: str, limit: int) -> list:
    """Every usable row in one snapshot file, parsed once per change to it.

    Cached on mtime and size because the server is threaded and the reader fires
    a burst of one request per heading at it; without the cache each of those
    would re-parse the same file. An absent or unreadable file is an empty list,
    which is what a note with no snapshots looks like.
    """
    try:
        info = path.stat()
    except OSError:
        with _PACK_LOCK:
            _PACK_CACHE.pop(str(path), None)
        return []

    stamp = (info.st_mtime_ns, info.st_size)
    with _PACK_LOCK:
        cached = _PACK_CACHE.get(str(path))
        if cached is not None and cached[0] == stamp:
            return cached[1]

    if info.st_size > limit:
        log.warning("skipping oversized %s: %s (%d bytes)", label, path, info.st_size)
        return []

    payload = _read_json(path, label)
    stored = payload.get("posters") if isinstance(payload, dict) else None
    if isinstance(stored, list):
        rows = [
            r for r in stored if isinstance(r, dict) and isinstance(r.get("payload"), dict)
        ]
    elif isinstance(payload, dict) and isinstance(payload.get("payload"), dict):
        rows = [payload]
    elif isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        key = str(payload.get("key") or "").strip()
        if not key:
            document_key = str(payload.get("documentKey") or "").strip()
            scope = str((payload.get("scope") or {}).get("scopeKey") or "").strip()
            if document_key and scope:
                key = f"{document_key}::{scope}"
        rows = [{"key": key, "payload": payload}] if key else []
    else:
        rows = []

    with _PACK_LOCK:
        _PACK_CACHE[str(path)] = (stamp, rows)
    return rows


def _wanted_identity(doc: str, scope: str) -> tuple[str, str] | None:
    """The identity a row for this heading of this note would carry, or None.

    Built exactly the way _row_identity() builds a stored row's, strip included.
    The two halves reach this module by different routes - one off the doc
    reference the page sent, one out of the record the phone wrote - so a name
    whose edges are spaces is only found again if both sides trim it.
    """
    name, _ = _doc_parts(doc)
    name = name.strip()
    key = str(scope or "").strip()
    return (name.casefold(), key) if name and key else None


def _pack_rows(study_root: Path, doc: str) -> list:
    """Every snapshot saved against one note."""
    path = _note_file(study_root, doc)
    if path is None:
        return []
    return _rows_of(path, "snapshot file", _MAX_PACK_BYTES)


def _pack_find(study_root: Path, doc: str, scope: str):
    """The row for one heading of one note, or None.

    The row and not its payload, because a write has to keep the key the phone
    chose and that key sits beside the payload rather than inside it.
    """
    wanted = _wanted_identity(doc, scope)
    if wanted is None:
        return None
    for row in _pack_rows(study_root, doc):
        if _row_identity(row.get("payload")) == wanted:
            return row
    return None


def _write_pack(study_root: Path, doc: str, rows: list) -> Path:
    """Replace one note's snapshot file atomically, and return its path.

    Whole-file because JSON has no append: the snapshots are one array, and the
    array is what the phone reads back. Retried because the file normally sits
    inside OneDrive, which holds it open while it uploads and so makes the first
    replace fail on a share violation rather than on anything wrong here.

    An emptied file is deleted rather than left holding a bare header, so a note
    whose last snapshot was deleted leaves nothing behind in Explorer.
    """
    path = _note_file(study_root, doc)
    if path is None:
        raise PosterError("Could not tell which note that snapshot belongs to.")

    name, folder = _doc_parts(doc)
    stem = re.sub(r"\.docx$", "", name, flags=re.I)
    pack = {
        "folder": paths.folder_key(folder),
        "document": stem,
        "fileName": name,
        "path": str(doc),
        "posters": rows,
    }

    with _PACK_LOCK:
        for attempt in range(_PACK_REPLACE_TRIES):
            try:
                if rows:
                    _write_json(path, pack)
                elif path.is_file():
                    path.unlink()
                break
            except PermissionError:
                if attempt == _PACK_REPLACE_TRIES - 1:
                    raise PosterError(
                        "The snapshots file is in use. Give it a moment to sync and try again."
                    ) from None
                time.sleep(0.25 * (attempt + 1))
        _PACK_CACHE.pop(str(path), None)
    return path


def _library_index(files_root: Path | None) -> dict:
    """Every note in the library by file name, for the names that name only one.

    The phone files a note under one subject and stores that subject's name beside
    the snapshot, but the desktop finds a note's snapshots from the note's own path,
    whose folder is the directory the DOCX actually sits in. Those are the same
    string for a note filed directly under its subject and different for one inside
    a subfolder - "Respiratory system" on the phone against "Other" on disk - and a
    snapshot written to the phone's answer is one the listing then never looks for.

    A name appearing twice is left out rather than guessed at. Two notes called the
    same thing in different subjects are two notes, and filing one's snapshots
    against the other would be worse than leaving them where the phone said.
    """
    if not files_root:
        return {}

    root = Path(files_root)
    if not root.is_dir():
        return {}

    found: dict[str, str | None] = {}
    for path in root.rglob("*.docx"):
        if path.name.startswith("~$") or not path.is_file():
            continue
        try:
            doc = path.relative_to(root).as_posix()
        except ValueError:
            continue
        key = path.name.casefold()
        # None marks a name that turned out to be ambiguous, so a later sighting
        # cannot quietly reinstate the first one.
        found[key] = None if key in found else doc

    return {k: v for k, v in found.items() if v}


def import_legacy_pack(study_root: Path, files_root: Path | None = None) -> int:
    """Split the phone's one-file export into a file per note, and return how many moved.

    The phone used to hand its whole library over as a single pack and now writes a
    file per note, so a library that predates the change holds snapshots the listing
    would otherwise stop finding. A row already on disk is left alone, so running
    this again on an unchanged pack adds nothing the second time.

    Where the note can be found in the library, the note's own path decides where its
    snapshots go and the folder the phone recorded is ignored. See _library_index for
    why the two disagree. Without a library to check against, the phone's answer is
    all there is and is used as before.

    The pack itself is left where it is rather than deleted or moved aside. It is
    the user's own file, dropped into the folder by hand, and a program that
    silently removes something a person put somewhere is a program they stop
    trusting with the rest of the folder.

    Do not call this on every launch. Re-reading the pack after the user deleted
    the per-note files writes those snapshots back into the data folder.
    """
    path = paths.snapshots_pack(_data_root(study_root))
    if not path.is_file():
        return 0
    try:
        info = path.stat()
        token = f"{info.st_size}:{info.st_mtime_ns}"
    except OSError:
        return 0
    stamp = path.with_name(".phone_snapshots.imported")
    try:
        if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == token:
            return 0
    except OSError:
        pass

    rows = _rows_of(path, "snapshot pack", _MAX_LEGACY_PACK_BYTES)
    if not rows:
        return 0

    known_notes = _library_index(files_root)
    relocated = 0

    # Grouped before anything is written, so a pack holding twenty snapshots of one
    # note costs that note one rewrite rather than twenty.
    grouped: dict[str, list] = {}
    for row in rows:
        payload = row.get("payload")
        if not isinstance(payload.get("data"), dict) or _row_identity(payload) is None:
            continue

        source = payload.get("source")
        source = source if isinstance(source, dict) else {}
        name = str(source.get("fileName") or "").strip()
        folder = str(source.get("folderName") or "").strip()
        if not name.lower().endswith(".docx"):
            name = f"{name}.docx"

        claimed = f"{folder}/{name}" if folder else name
        doc = known_notes.get(name.casefold(), claimed)
        if doc != claimed and _doc_parts(doc)[1] != folder:
            relocated += 1
        grouped.setdefault(doc, []).append(row)

    if relocated:
        log.info("filed %d snapshot(s) against where the note actually is", relocated)

    moved = 0
    for doc, incoming in grouped.items():
        with _PACK_LOCK:
            existing = list(_pack_rows(study_root, doc))
            known = {_row_identity(r.get("payload")) for r in existing}
            added = []
            for row in incoming:
                identity = _row_identity(row.get("payload"))
                if identity in known:
                    continue
                known.add(identity)
                added.append(row)
            if not added:
                continue
            try:
                _write_pack(study_root, doc, existing + added)
            except (PosterError, OSError):
                log.exception("could not import snapshots for %s", doc)
                continue
            moved += len(added)

    try:
        stamp.write_text(token, encoding="utf-8")
    except OSError:
        pass
    if moved:
        log.info("imported %d snapshot(s) from %s into one file per note", moved, path.name)
    return moved


def export_phone_pack(study_root: Path) -> dict:
    """Every snapshot as the one JSON file Master shares from Storage.

    Walks the per-note files under Snapshots, the leftover phone pack, and any
    summary still sitting as a ``.poster.json`` in study-data. Decks, scores and
    the activity log stay out: they are not snapshots.
    """
    posters_out: list[dict] = []
    seen: set[str] = set()

    def add(row) -> None:
        if not isinstance(row, dict):
            return
        payload = row.get("payload")
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            return
        scope = str((payload.get("scope") or {}).get("scopeKey") or "")
        if scope and not _is_snapshot_scope(scope):
            return
        key = str(row.get("key") or "").strip()
        if not key:
            document_key = str(payload.get("documentKey") or "").strip()
            if document_key and scope:
                key = f"{document_key}::{scope}"
        if not key or key in seen:
            return
        seen.add(key)
        posters_out.append({"key": key, "payload": payload})

    snap_root = paths.snapshots_dir(_data_root(study_root))
    if snap_root.is_dir():
        for path in sorted(snap_root.rglob("*.json")):
            if not path.is_file():
                continue
            limit = (
                _MAX_LEGACY_PACK_BYTES
                if path.name.casefold() == paths.SNAPSHOTS_PACK_NAME.casefold()
                else _MAX_PACK_BYTES
            )
            for row in _rows_of(path, "snapshot file", limit):
                add(row)

    root = Path(study_root).resolve()
    if root.is_dir():
        for path in sorted(root.rglob(f"*{POSTER_SUFFIX}")):
            parts = _split_poster_name(path.name)
            if parts is None:
                continue
            key, scope = parts
            if not _is_snapshot_scope(scope):
                continue
            payload = _read_json(path, "snapshot")
            if not isinstance(payload, dict):
                continue
            add({"key": f"{key}::{scope}", "payload": payload})

    return {"posters": posters_out}


def read_pack_poster(study_root: Path, doc: str, scope: str):
    """The snapshot this note's file holds for one heading, or None."""
    row = _pack_find(study_root, doc, scope)
    return row.get("payload") if row else None


def write_pack_poster(study_root: Path, doc: str, document_key: str, scope: str, payload) -> Path:
    """Add or replace one snapshot in the pack, and return the pack's path.

    The record is completed here rather than stored exactly as sent, because the
    phone finds a row by the note's file name and folder and the reader sends
    neither: it sends the doc reference, which is the same fact in a different
    shape. A row that is already there keeps the key the phone gave it, so a
    snapshot edited on the desktop is still the snapshot the phone will find.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise PosterError("A snapshot needs its content.")

    name, folder = _doc_parts(doc)
    if not name:
        raise PosterError("Could not tell which note that snapshot belongs to.")

    scope_key = str(scope or "").strip()
    stored = dict(payload)
    stored["source"] = {"fileName": name, "folderName": folder}

    block = stored.get("scope")
    block = dict(block) if isinstance(block, dict) else {}
    block["scopeKey"] = scope_key or str(block.get("scopeKey") or "")
    stored["scope"] = block

    meta = stored.get("meta")
    meta = dict(meta) if isinstance(meta, dict) else {}
    meta.setdefault("docName", re.sub(r"\.docx$", "", name, flags=re.I))
    meta.setdefault("scopeLabel", str(block.get("scopeLabel") or ""))
    stored["meta"] = meta

    stored.setdefault("documentKey", str(document_key or ""))
    stored.setdefault("version", 1)
    if not stored.get("savedAt"):
        stored["savedAt"] = _saved_now()

    with _PACK_LOCK:
        rows = list(_pack_rows(study_root, doc))
        key = f"{_safe(document_key, 'document')[:48]}::{_safe(scope_key, 'scope')}"
        wanted = _wanted_identity(doc, block["scopeKey"])
        for index, row in enumerate(rows):
            if _row_identity(row.get("payload")) == wanted:
                key = str(row.get("key") or key)
                rows[index] = {"key": key, "payload": stored}
                break
        else:
            rows.append({"key": key, "payload": stored})
        path = _write_pack(study_root, doc, rows)

    log.info("saved snapshot: %s (%s)", name, block["scopeKey"])
    return path


def rename_pack_poster(study_root: Path, doc: str, scope: str, title: str) -> Path | None:
    """Change the name one packed snapshot is listed under, and return the pack.

    Returns None when the pack holds no row for that heading, which leaves the
    caller to try study-data; the title itself is validated by the caller so both
    stores refuse the same names with the same wording.
    """
    with _PACK_LOCK:
        rows = list(_pack_rows(study_root, doc))
        name, _ = _doc_parts(doc)
        wanted = _wanted_identity(doc, scope)
        for index, row in enumerate(rows):
            if wanted is None or _row_identity(row.get("payload")) != wanted:
                continue
            payload = dict(row.get("payload"))
            stored = payload.get("data")
            data = dict(stored) if isinstance(stored, dict) else {}
            data["title"] = title
            payload["data"] = data
            rows[index] = {"key": row.get("key"), "payload": payload}
            path = _write_pack(study_root, doc, rows)
            log.info("renamed snapshot: %s (%s)", name, wanted[1])
            return path
    return None


def delete_pack_poster(
    study_root: Path, trash_root: Path, doc: str, document_key: str, scope: str
) -> Path | None:
    """Take one snapshot out of its note's file and leave it in the trash folder.

    Written out rather than dropped, on the same policy as a study-data poster:
    removing a row from a file that holds several is invisible in Explorer, so
    without a copy in the trash a mis-click would be unrecoverable. What lands
    there is the whole row, key and payload, which is the shape the note's file
    itself takes and so can be pasted back in by hand. Returns None when the note
    has no snapshot for that heading.
    """
    name, _ = _doc_parts(doc)
    wanted = _wanted_identity(doc, scope)
    if wanted is None:
        return None

    with _PACK_LOCK:
        rows = list(_pack_rows(study_root, doc))
        for index, row in enumerate(rows):
            if _row_identity(row.get("payload")) == wanted:
                removed = rows.pop(index)
                break
        else:
            return None
        _write_pack(study_root, doc, rows)

    key = _safe(document_key, "document")[:48]
    filename = f"{key}__{_safe(scope, 'scope')}{POSTER_SUFFIX}"
    trash_root = Path(trash_root).resolve()
    trash_root.mkdir(parents=True, exist_ok=True)
    dest = _trash_path(trash_root, filename)
    _write_json(dest, removed)

    log.info("moved snapshot to trash: %s (%s) -> %s", name, wanted[1], dest.name)
    return dest


def poster_path(study_root: Path, doc: str, document_key: str, scope: str) -> Path | None:
    """Map a study record onto its type-specific folder.

    Old per-note records remain readable from study-data through
    ``_legacy_poster_path``.
    """
    key = _safe(document_key, "document")[:48]
    filename = f"{key}__{_safe(scope, 'scope')}.poster.json"
    root = Path(study_root)
    if scope.startswith(FLASHCARD_SCOPE_PREFIX):
        root = paths.flashcards_dir(_data_root(root))
    elif scope == QUIZ_SCOPE:
        root = paths.quizzes_dir(_data_root(root))
    return _study_path(root, doc, filename)


def _legacy_poster_path(
    study_root: Path, doc: str, document_key: str, scope: str
) -> Path | None:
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
    """Return the saved payload, or None if absent or unreadable.

    A snapshot is looked for in the pack first: that is where every save goes
    now, so a copy still sitting in study-data is the older of the two and only
    worth reading when the pack has no row for that heading.
    """
    if _is_snapshot_scope(scope):
        packed = read_pack_poster(study_root, doc, scope)
        if packed is not None:
            return packed

    path = poster_path(study_root, doc, document_key, scope)
    if path is not None:
        packed = _read_json(path, "study record")
        if packed is not None:
            if scope.startswith(FLASHCARD_SCOPE_PREFIX) and isinstance(packed, dict):
                packed = study_packs.apply_flash_progress(
                    study_root, doc, document_key, scope, packed
                )
            return packed

    legacy_path = _legacy_poster_path(study_root, doc, document_key, scope)
    if legacy_path is not None and legacy_path != path:
        packed = _read_json(legacy_path, "legacy study-data")
        if packed is not None:
            if scope.startswith(FLASHCARD_SCOPE_PREFIX) and isinstance(packed, dict):
                packed = study_packs.apply_flash_progress(
                    study_root, doc, document_key, scope, packed
                )
            return packed

    if scope.startswith(FLASHCARD_SCOPE_PREFIX):
        packed = study_packs.find_flash_payload(study_root, doc, document_key, scope)
    elif scope == ACTIVITY_SCOPE:
        packed = study_packs.find_activity(study_root, doc, document_key)
    if packed is not None and path is not None:
        stored = (
            study_packs.strip_flash_progress(packed)
            if scope.startswith(FLASHCARD_SCOPE_PREFIX) and isinstance(packed, dict)
            else packed
        )
        _write_json(path, stored)
    return packed


def write_poster(study_root: Path, doc: str, document_key: str, scope: str, payload) -> Path | None:
    """Persist a payload atomically so a crash cannot leave a half-written file.

    A snapshot goes into Snapshots and the other records into type-specific folders,
    which means the returned path is not always inside study_root - the caller
    must not assume it is.
    """
    if _is_snapshot_scope(scope):
        return write_pack_poster(study_root, doc, document_key, scope, payload)

    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None
    if isinstance(payload, dict) and scope.startswith(FLASHCARD_SCOPE_PREFIX):
        study_packs.upsert_flash_deck(study_root, doc, document_key, scope, payload)
        payload = study_packs.strip_flash_progress(payload)
    elif isinstance(payload, dict) and scope == ACTIVITY_SCOPE:
        study_packs.upsert_activity(study_root, doc, document_key, payload)
    _write_json(path, payload)
    return path


def rename_poster(study_root: Path, doc: str, document_key: str, scope: str, title: str) -> Path | None:
    """Change the name one saved snapshot is listed under, and return where it lives.

    The title is a field inside the record rather than part of its name: a packed
    row is found by the note and its scope key and a study-data file by
    documentKey and scope, so renaming either would orphan it. Returns None when
    neither store resolves that document, and raises when the record is gone or
    the new name is unusable.
    """
    clean = str(title or "").strip()
    if not clean:
        raise PosterError("A snapshot needs a name.")
    if len(clean) > _MAX_TITLE:
        raise PosterError(f"Keep the name under {_MAX_TITLE} characters.")

    if _is_snapshot_scope(scope):
        renamed = rename_pack_poster(study_root, doc, scope, clean)
        if renamed is not None:
            return renamed

    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None

    legacy_path = _legacy_poster_path(study_root, doc, document_key, scope)
    source = path if path.is_file() or legacy_path is None else legacy_path
    payload = _read_json(source, "study record")
    if not isinstance(payload, dict):
        raise PosterError("That snapshot is no longer saved.")

    # Rewritten whole rather than patched in place, so a record whose data block is
    # missing or corrupt still gains a title instead of failing the rename.
    stored = payload.get("data")
    data = dict(stored) if isinstance(stored, dict) else {}
    data["title"] = clean
    payload["data"] = data
    _write_json(path, payload)
    if scope.startswith(FLASHCARD_SCOPE_PREFIX):
        study_packs.upsert_flash_deck(study_root, doc, document_key, scope, payload)
    if source != path:
        try:
            source.unlink()
        except OSError:
            log.warning("could not remove migrated study record: %s", source, exc_info=True)

    log.info("renamed snapshot: %s", path.name)
    return path


def _trash_path(trash_root: Path, filename: str) -> Path:
    """Timestamp-prefixed so the same snapshot deleted twice keeps both copies."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = trash_root / f"{stamp}__{filename}"
    for index in range(2, 1000):
        if not candidate.exists():
            return candidate
        candidate = trash_root / f"{stamp}__{index}_{filename}"
    raise PosterError("Too many snapshots share that name. Empty the trash folder first.")


def delete_poster(
    study_root: Path, trash_root: Path, doc: str, document_key: str, scope: str
) -> Path | None:
    """Move one saved snapshot out of its store and into the trash folder.

    Moved rather than unlinked, on the same policy as an AI note: a mis-click is
    recoverable from Explorer without the app needing an undo. A packed row is
    written out to the trash as a file of its own, since removing a row leaves
    nothing in Explorer to recover from. Returns the path it landed at, or None
    when neither store resolves that document.
    """
    if _is_snapshot_scope(scope):
        moved = delete_pack_poster(study_root, trash_root, doc, document_key, scope)
        if moved is not None:
            return moved

    path = poster_path(study_root, doc, document_key, scope)
    if path is None:
        return None
    legacy_path = _legacy_poster_path(study_root, doc, document_key, scope)
    if not path.is_file() and legacy_path is not None:
        path = legacy_path
    if not path.is_file():
        raise PosterError("That snapshot is no longer saved.")

    trash_root = Path(trash_root).resolve()
    trash_root.mkdir(parents=True, exist_ok=True)
    dest = _trash_path(trash_root, path.name)

    # Same volume as the data root, so os.replace is an atomic move, not a copy.
    os.replace(path, dest)
    if scope.startswith(FLASHCARD_SCOPE_PREFIX):
        study_packs.drop_flash_deck(study_root, document_key, scope)
    elif scope == ACTIVITY_SCOPE:
        study_packs.drop_activity(study_root, doc, document_key)
    log.info("moved snapshot to trash: %s -> %s", path.name, dest.name)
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
    legacy_path = _legacy_poster_path(study_root, doc, document_key, QUIZ_SCOPE)
    if not isinstance(payload, dict) and legacy_path is not None:
        payload = _read_json(legacy_path, "legacy quiz-results")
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
    if legacy_path is not None and legacy_path != path:
        try:
            legacy_path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("could not remove migrated quiz result: %s", legacy_path, exc_info=True)

    label = str(entry.get("scopeLabel") or "").strip()
    if not label:
        _, name = _doc_parts(doc)
        label = name
    study_packs.append_run(study_root, entry["at"], score, total, label)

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

# A slide deck is generated from a note the same way a snapshot is, and saved
# beside it, but it is not a snapshot: it has its own player and would otherwise
# appear in the Snapshots list as a second copy of the note the deck was made
# from. The prefix is what keeps it out, the way a deck's already does.
SLIDES_SCOPE_PREFIX = "slides-"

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


def _activity_counts(payload, today: str) -> tuple[int, int]:
    """Count the headings read and reviewed today in one activity payload."""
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


def _activity_today(path: Path | None, today: str, study_root: Path | None = None, doc: str = "") -> tuple[int, int]:
    """Count today's activity from the note's file, or from the shared pack."""
    payload = _read_json(path, "heading-activity-log") if path is not None else None
    if not isinstance(payload, dict) and study_root is not None and doc:
        payload = study_packs.find_activity(study_root, doc, "")
    return _activity_counts(payload, today)


def _entry_from_payload(payload: dict, doc: str, key: str, scope: str) -> dict:
    """Describe one saved snapshot for the listing, from its record.

    The reference carries everything needed to reopen it: doc and documentKey
    locate it again, and the stored scope is passed through verbatim so the app
    writes any later save back to this record rather than to a key it rebuilt
    from the open document.

    Takes a payload rather than a path because the two stores hold the same
    record in different shapes - a file each under Snapshots, one row among many
    in the phone pack - and the listing must not be able to tell them apart.
    """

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


def _poster_entry(path: Path, doc: str, key: str, scope: str):
    """Describe one study-data snapshot, or None when the file is not usable."""
    try:
        if path.stat().st_size > _MAX_SCAN_BYTES:
            log.warning("skipping oversized study-data file: %s", path)
            return None
    except OSError:
        return None

    payload = _read_json(path, "study-data")
    if not isinstance(payload, dict):
        return None
    return _entry_from_payload(payload, doc, key, scope)


def scan_posters(study_root: Path, documents: list) -> dict:
    """Group every saved snapshot under the note it belongs to, with today's counts.

    documents is the /api/library list. Walking the library rather than
    study_root is what makes the result usable: each snapshot then carries the
    exact doc string it was saved under, so the app can open it again, whereas a
    directory walk would only have sanitised folder names to rebuild a path from.
    It is also what lets the pack take part: a row in it names its note by file
    name, which only a library scan can turn back into something openable.

    A chapter's snapshots come back in heading order because headingIndex is the
    heading's position in the document. A whole-document snapshot has no heading
    and sorts ahead of them as the chapter's overview.

    Documents with activity but no snapshots are left out of the tree and still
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

        file_name = str(record.get("fileName") or "") or _doc_parts(doc)[0]

        # Keyed on scope so the two stores cannot list one heading twice. A note
        # whose snapshots were all made on the phone has no folder here at all, so
        # an absent folder is the normal case rather than a reason to skip it.
        by_scope: dict[str, dict] = {}
        activity = None

        base, dirs = resolved
        folder = base.joinpath(*dirs)
        if folder.is_relative_to(root) and folder.is_dir():
            for path in sorted(folder.glob(f"*{POSTER_SUFFIX}"), key=lambda p: p.name.lower()):
                parts = _split_poster_name(path.name)
                if parts is None:
                    continue
                key, scope = parts
                if scope == ACTIVITY_SCOPE:
                    activity = path
                elif (
                    scope.startswith(FLASHCARD_SCOPE_PREFIX)
                    or scope.startswith(SLIDES_SCOPE_PREFIX)
                    or scope == QUIZ_SCOPE
                ):
                    # A deck, a slide deck and a score sheet are study records rather
                    # than summaries, so none is anything the Snapshots list could open.
                    continue
                else:
                    entry = _poster_entry(path, doc, key, scope)
                    if entry is not None:
                        by_scope[scope] = entry

        for row in _pack_rows(study_root, doc):
            payload = row.get("payload")
            scope = str((payload.get("scope") or {}).get("scopeKey") or "")
            if not scope:
                continue
            by_scope[scope] = _entry_from_payload(
                payload, doc, str(payload.get("documentKey") or ""), scope
            )

        read_now, reviewed_now = _activity_today(activity, today, study_root, doc)
        read_today += read_now
        reviewed_today += reviewed_now

        entries = list(by_scope.values())
        entries.sort(
            key=lambda e: (-1 if e["headingIndex"] is None else e["headingIndex"], e["scopeKey"])
        )
        subjects.setdefault(str(record.get("subject") or "Unfiled"), []).append(
            {
                "doc": doc,
                "displayName": str(record.get("displayName") or record.get("fileName") or doc),
                "fileName": file_name,
                "readToday": read_now,
                "reviewedToday": reviewed_now,
                "posters": entries,
            }
        )

    seen = {
        (str(chapter.get("doc") or "").casefold(), str(entry.get("scopeKey") or ""))
        for chapters in subjects.values()
        for chapter in chapters
        for entry in chapter.get("posters") or []
    }
    snap_root = paths.snapshots_dir(_data_root(root))
    if snap_root.is_dir():
        for path in sorted(snap_root.rglob("*.json")):
            if path.name.casefold() == paths.SNAPSHOTS_PACK_NAME.casefold():
                continue
            for row in _rows_of(path, "snapshot file", _MAX_PACK_BYTES):
                payload = row.get("payload")
                if not isinstance(payload, dict):
                    continue
                scope = str((payload.get("scope") or {}).get("scopeKey") or "")
                if not scope or not _is_snapshot_scope(scope):
                    continue
                source = payload.get("source") if isinstance(payload.get("source"), dict) else {}
                file_name = str(source.get("fileName") or path.stem)
                folder = str(source.get("folderName") or path.parent.name or "Unfiled")
                doc = str((payload.get("source") or {}).get("path") or f"{folder}/{file_name}")
                if (doc.casefold(), scope) in seen:
                    continue
                seen.add((doc.casefold(), scope))
                entry = _entry_from_payload(
                    payload, doc, str(payload.get("documentKey") or ""), scope
                )
                if entry is None:
                    continue
                chapters = subjects.setdefault(folder or "Unfiled", [])
                chapter = next(
                    (item for item in chapters if str(item.get("doc") or "").casefold() == doc.casefold()),
                    None,
                )
                if chapter is None:
                    chapter = {
                        "doc": doc,
                        "displayName": file_name.replace(".docx", "").replace(".DOCX", ""),
                        "fileName": file_name,
                        "readToday": 0,
                        "reviewedToday": 0,
                        "posters": [],
                    }
                    chapters.append(chapter)
                chapter["posters"].append(entry)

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
    seen_runs: set[str] = set()
    seen_flash: set[str] = set()

    for record in documents:
        doc = str((record or {}).get("path") or "")
        where = {
            "doc": doc,
            "subject": str(record.get("subject") or "Unfiled"),
            "displayName": str(record.get("displayName") or record.get("fileName") or doc),
        }

        for store_root in (
            root,
            paths.flashcards_dir(_data_root(root)),
            paths.quizzes_dir(_data_root(root)),
        ):
            resolved = _study_dirs(store_root, doc)
            if resolved is None:
                continue
            base, dirs = resolved
            folder = base.joinpath(*dirs)
            if not folder.is_relative_to(base) or not folder.is_dir():
                continue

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
                        label = str(entry.get("scopeLabel") or "")
                        seen_runs.add(f"{at}|{score}|{total}|{label}")
                        attempts.append(
                            {
                                **where,
                                "at": at,
                                "day": str(entry.get("day") or "") or _day_of_ms(at),
                                "score": score,
                                "total": total,
                                "scopeLabel": label,
                                "accuracy": _ratio(score, total),
                            }
                        )

                elif scope.startswith(FLASHCARD_SCOPE_PREFIX):
                    # A deck is the one record here that can be large, and the home
                    # screen waits on this route, so it gets the poster scan's size gate.
                    try:
                        if path.stat().st_size > _MAX_SCAN_BYTES:
                            log.warning("skipping oversized flashcard file: %s", path)
                            continue
                    except OSError:
                        continue

                    payload = _read_json(path, "flashcards")
                    if not isinstance(payload, dict):
                        continue
                    payload = study_packs.apply_flash_progress(
                        root, doc, parts[0], scope, payload
                    )
                    counts = _deck_counts(payload, now_ms, today)
                    if counts is None:
                        continue

                    stored = payload.get("scope")
                    label = stored.get("scopeLabel") if isinstance(stored, dict) else None
                    key = str(payload.get("documentKey") or parts[0])
                    seen_flash.add(study_packs.flash_key(key, scope))
                    decks.append({**where, **counts, "scopeLabel": str(label or scope)})

    by_doc = {
        str((record or {}).get("path") or ""): {
            "doc": str((record or {}).get("path") or ""),
            "subject": str((record or {}).get("subject") or "Unfiled"),
            "displayName": str(
                (record or {}).get("displayName") or (record or {}).get("fileName") or ""
            ),
        }
        for record in documents
    }

    for run in study_packs.read_runs(study_root):
        ident = f"{run['ranAt']}|{run['correct']}|{run['total']}|{run['label']}"
        if ident in seen_runs:
            continue
        seen_runs.add(ident)
        attempts.append(
            {
                "doc": "",
                "subject": "",
                "displayName": run["label"] or "Quiz",
                "at": run["ranAt"],
                "day": _day_of_ms(run["ranAt"]),
                "score": run["correct"],
                "total": run["total"],
                "scopeLabel": run["label"],
                "accuracy": _ratio(run["correct"], run["total"]),
            }
        )

    for deck in study_packs.read_flash_decks(study_root):
        key = str(deck.get("key") or "")
        if key and key in seen_flash:
            continue
        payload = {
            "kind": "flashcards",
            "data": deck.get("data") if isinstance(deck.get("data"), dict) else {},
        }
        counts = _deck_counts(payload, now_ms, today)
        if counts is None:
            continue
        if key:
            seen_flash.add(key)
        doc = str(deck.get("doc") or "")
        where = by_doc.get(doc) or {
            "doc": doc,
            "subject": str(deck.get("folderName") or "Unfiled"),
            "displayName": str(deck.get("documentName") or deck.get("scopeLabel") or "Deck"),
        }
        decks.append(
            {
                **where,
                **counts,
                "scopeLabel": str(deck.get("scopeLabel") or ""),
            }
        )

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
