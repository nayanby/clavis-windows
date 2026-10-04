"""Scan the data/files folder into the JSON shape the app expects.

Ported from the reference server.py shipped with Clinical_Notes_AutoScan_Package,
keeping its natural_name() and subject/URL derivation. The scan runs on every
/api/library request, so notes added in Explorer appear on "Refresh Files"
without a restart.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.parse
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

log = logging.getLogger("cnl_desktop.library")

DOCX_SUFFIX = ".docx"

# Word writes "~$Name.docx" owner files while a document is open. They are not
# readable as OOXML and would surface as a corrupt entry in the library.
LOCK_FILE_PREFIX = "~$"

# Folders the app or the OS owns; never treat their contents as notes.
SKIP_DIR_PREFIXES = ("_", ".")


def natural_name(name: str) -> str:
    """Turn "03_Heart_Failure.docx" into "Heart Failure"."""
    stem = re.sub(r"\.docx$", "", name, flags=re.I)
    stem = re.sub(r"^\d+[\s._-]*", "", stem)
    return stem.replace("_", " ").strip() or re.sub(r"\.docx$", "", name, flags=re.I)


def _is_skipped_dir(part: str) -> bool:
    return part.startswith(SKIP_DIR_PREFIXES)


def _docx_url(parts: tuple[str, ...]) -> str:
    return "/files/" + "/".join(urllib.parse.quote(part) for part in parts)


def read_library_catalog(force: bool = False) -> list[dict]:
    """Notes + headings from the local ``study-data/library_catalog.json``."""
    from . import paths

    dest = paths.study_dir() / "library_catalog.json"
    if not dest.is_file():
        return []
    try:
        payload = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    documents = []
    for raw in payload.get("notes") or []:
        if not isinstance(raw, dict):
            continue
        file_name = str(raw.get("fileName") or "").strip()
        if not file_name or file_name.startswith(LOCK_FILE_PREFIX):
            continue
        if not file_name.lower().endswith(DOCX_SUFFIX):
            continue
        subject = str(raw.get("subject") or "Unfiled").strip() or "Unfiled"
        path = str(raw.get("path") or f"{subject}/{file_name}").replace("\\", "/").lstrip("/")
        if path.lower().startswith("files/"):
            path = path[6:]
        parts = tuple(p for p in path.split("/") if p)
        if not parts or any(_is_skipped_dir(part) for part in parts[:-1]):
            continue
        headings = raw.get("headings") if isinstance(raw.get("headings"), list) else []
        documents.append(
            {
                "subject": subject if len(parts) >= 2 else parts[0] if parts else subject,
                "fileName": file_name,
                "displayName": str(raw.get("displayName") or natural_name(file_name)),
                "path": "/".join(parts),
                "url": _docx_url(parts),
                "headings": headings,
                "sizeBytes": int(raw.get("sizeBytes") or 0),
            }
        )
    documents.sort(key=lambda row: str(row["path"]).lower())
    if documents:
        log.info("library from local catalog: %d note(s)", len(documents))
    return documents


def _headings_from_catalog(
    documents: list[dict] | None = None,
    levels: set[int] | None = None,
) -> list[dict]:
    want = levels or {1}
    rows = []
    seen: set[str] = set()
    for record in documents or read_library_catalog():
        folder = str(record.get("subject") or "Unfiled")
        document = str(record.get("fileName") or "")
        for heading in record.get("headings") or []:
            if not isinstance(heading, dict):
                continue
            try:
                level = int(heading.get("level") or 0)
            except (TypeError, ValueError):
                level = 0
            if level not in want:
                continue
            text = str(heading.get("text") or "").strip()
            if not text:
                continue
            keys = heading_match_keys(folder, document, text)
            ident = next(iter(sorted(k for k in keys if k.count("|") == 2)), "")
            if not ident or ident in seen:
                continue
            seen.add(ident)
            rows.append(
                {
                    "folder": folder,
                    "document": document,
                    "headingText": text,
                    "keys": keys,
                    "level": level,
                }
            )
    return rows


def _h1s_from_catalog(documents: list[dict] | None = None) -> list[dict]:
    return _headings_from_catalog(documents, {1})


def scan_library(files_root: Path, master_name: str = "Clinical Notes") -> dict:
    files_root = Path(files_root)
    files_root.mkdir(parents=True, exist_ok=True)

    catalog = read_library_catalog()
    by_path = {str(row.get("path") or "").replace("\\", "/").lower(): row for row in catalog}
    documents = []
    seen: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(files_root):
        dirnames[:] = [name for name in dirnames if not _is_skipped_dir(name)]
        for name in filenames:
            if name.startswith(LOCK_FILE_PREFIX) or not name.lower().endswith(DOCX_SUFFIX):
                continue
            full = Path(dirpath) / name
            try:
                rel = full.relative_to(files_root).as_posix()
            except ValueError:
                continue
            parts = tuple(p for p in rel.split("/") if p)
            if not parts or any(_is_skipped_dir(part) for part in parts[:-1]):
                continue
            fold = rel.lower()
            if fold in seen:
                continue
            seen.add(fold)
            row = by_path.get(fold) or {}
            documents.append(
                {
                    "subject": row.get("subject") or (parts[0] if len(parts) >= 2 else "Unfiled"),
                    "fileName": name,
                    "displayName": row.get("displayName") or natural_name(name),
                    "path": rel,
                    "url": _docx_url(parts),
                    "headings": row.get("headings") or [],
                }
            )
    if not documents:
        documents = [
            {
                "subject": row["subject"],
                "fileName": row["fileName"],
                "displayName": row["displayName"],
                "path": row["path"],
                "url": row["url"],
                "headings": row.get("headings") or [],
            }
            for row in catalog
        ]
    documents.sort(key=lambda row: str(row["path"]).lower())
    log.info("library from local data: %d note(s)", len(documents))
    return {"masterName": master_name, "documents": documents}


def resolve_docx(files_root: Path, relative: str) -> Path | None:
    """Map a "/files/..." style relative path to a real file, safely.

    Returns None if the path escapes files_root or does not exist. The URL is
    built from user-controlled folder and file names, so containment is checked
    after resolution rather than by string inspection.
    """
    files_root = Path(files_root).resolve()
    relative = (relative or "").strip().lstrip("/")
    if not relative:
        return None

    decoded = urllib.parse.unquote(relative).replace("\\", "/")
    candidate = (files_root / decoded).resolve()

    if not candidate.is_relative_to(files_root):
        return None
    return candidate if candidate.is_file() else None


# Word's paragraph styles. The home coverage count uses the same names the
# reader does: Heading 1 / h1, never BoldSide. Cached per file so the landing
# can paint without unzipping every note on every visit.
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_STYLE_FOLD = re.compile(r"[^a-z0-9]+")
_H1_CACHE: dict[str, tuple[tuple[int, int], list[str]]] = {}


def fold_heading(value: str) -> str:
    """Letters and digits only, so a stray comma is not a new heading."""
    return _STYLE_FOLD.sub("", str(value or "").casefold())


def heading_match_keys(folder: str, document: str, label: str) -> set[str]:
    """Identities Master uses to pair a heading with its flash / quiz / snapshot."""
    stem = re.sub(r"\.docx$", "", str(document or ""), flags=re.I)
    natural = natural_name(stem + DOCX_SUFFIX)
    keys: set[str] = set()
    text = str(label or "").strip()
    if not text:
        return keys
    for name in {stem, natural}:
        keys.add("|".join(fold_heading(part) for part in (folder, name, text)))
        keys.add("|".join(fold_heading(part) for part in (name, text)))
    return keys


def _w_attr(el: ET.Element, name: str) -> str:
    return str(el.get(f"{_W}{name}") or el.get(name) or "")


def _para_text(paragraph: ET.Element) -> str:
    parts = []
    for node in paragraph.iter(f"{_W}t"):
        if node.text:
            parts.append(node.text)
    return "".join(parts).replace("\xa0", " ").strip()


def _style_heading_level(style_id: str, names: dict[str, str]) -> int:
    folded_id = fold_heading(style_id)
    folded_name = fold_heading(names.get(style_id, ""))
    for level in range(1, 5):
        words = f"heading{level}"
        short = f"h{level}"
        if folded_id in (words, short) or folded_name in (words, short):
            return level
    return 0


def _style_names(zip_file: zipfile.ZipFile) -> dict[str, str]:
    try:
        raw = zip_file.read("word/styles.xml")
    except KeyError:
        return {}
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return {}
    names: dict[str, str] = {}
    for style in root.iter(f"{_W}style"):
        kind = _w_attr(style, "type")
        if kind and kind != "paragraph":
            continue
        style_id = _w_attr(style, "styleId")
        if not style_id:
            continue
        name_el = style.find(f"{_W}name")
        names[style_id] = _w_attr(name_el, "val") if name_el is not None else ""
    return names


def docx_h1_texts(path: Path) -> list[str]:
    """Heading 1 paragraph texts of one note, in document order."""
    try:
        info = path.stat()
        stamp = (info.st_mtime_ns, info.st_size)
    except OSError:
        return []
    key = str(path.resolve())
    cached = _H1_CACHE.get(key)
    if cached is not None and cached[0] == stamp:
        return cached[1]

    texts: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            names = _style_names(archive)
            try:
                document = archive.read("word/document.xml")
            except KeyError:
                document = b""
        if document:
            root = ET.fromstring(document)
            for paragraph in root.iter(f"{_W}p"):
                props = paragraph.find(f"{_W}pPr")
                style = props.find(f"{_W}pStyle") if props is not None else None
                style_id = _w_attr(style, "val") if style is not None else ""
                if _style_heading_level(style_id, names) != 1:
                    continue
                text = _para_text(paragraph)
                if text:
                    texts.append(text)
    except (OSError, zipfile.BadZipFile, ET.ParseError) as err:
        log.warning("could not read H1s from %s: %s", path, err)
        texts = []

    _H1_CACHE[key] = (stamp, texts)
    return texts


def library_h1_headings(files_root: Path) -> list[dict]:
    """One row per Heading 1 in the library, for coverage matching."""
    rows = _h1s_from_catalog()
    if rows:
        return rows
    cached = _read_h1_index(files_root)
    if cached:
        return cached
    return []


def _write_h1_index(files_root: Path, rows: list[dict]) -> None:
    from . import paths

    if not rows:
        cached = _read_h1_index(files_root)
        if cached:
            return
    payload = {
        "headings": [
            {
                "folder": row["folder"],
                "document": row["document"],
                "headingText": row["headingText"],
            }
            for row in rows
        ]
    }
    dest = paths.study_dir() / "h1-index.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _read_h1_index(files_root: Path) -> list[dict]:
    from . import paths

    dest = paths.study_dir() / "h1-index.json"
    if not dest.is_file():
        return []
    try:
        payload = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = []
    seen: set[str] = set()
    for raw in payload.get("headings") or []:
        if not isinstance(raw, dict):
            continue
        try:
            level = int(raw.get("level") or 1)
        except (TypeError, ValueError):
            level = 1
        if level != 1:
            continue
        folder = str(raw.get("folder") or "Unfiled")
        document = str(raw.get("document") or "")
        text = str(raw.get("headingText") or raw.get("text") or "").strip()
        if not document or not text:
            continue
        keys = heading_match_keys(folder, document, text)
        ident = next(iter(sorted(k for k in keys if k.count("|") == 2)), "")
        if not ident or ident in seen:
            continue
        seen.add(ident)
        rows.append(
            {
                "folder": folder,
                "document": document,
                "headingText": text,
                "keys": keys,
            }
        )
    return rows


def _heading_flag(heading: dict, key: str) -> bool:
    value = heading.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def coverage_from_catalog_notes(notes) -> dict | None:
    """Count H1/H2 from each note's headings. The coverage block on older
    catalogs only has a combined `headings` total, so H2 painted as 0 / 0."""
    if not isinstance(notes, list) or not notes:
        return None
    h1 = h2 = 0
    flash_h1 = flash_h2 = quiz_h1 = quiz_h2 = snap_h1 = snap_h2 = 0
    saw = False
    for note in notes:
        if not isinstance(note, dict):
            continue
        for heading in note.get("headings") or []:
            if not isinstance(heading, dict):
                continue
            try:
                level = int(heading.get("level") or 0)
            except (TypeError, ValueError):
                continue
            if level not in (1, 2):
                continue
            saw = True
            flash = _heading_flag(heading, "flash")
            quiz = _heading_flag(heading, "quiz")
            snapshot = _heading_flag(heading, "snapshot")
            if level == 1:
                h1 += 1
                flash_h1 += 1 if flash else 0
                quiz_h1 += 1 if quiz else 0
                snap_h1 += 1 if snapshot else 0
            else:
                h2 += 1
                flash_h2 += 1 if flash else 0
                quiz_h2 += 1 if quiz else 0
                snap_h2 += 1 if snapshot else 0
    if not saw:
        return None
    return {
        "total": h1,
        "h1": h1,
        "h2": h2,
        "flash": flash_h1 + flash_h2,
        "flashH1": flash_h1,
        "flashH2": flash_h2,
        "quiz": quiz_h1 + quiz_h2,
        "quizH1": quiz_h1,
        "quizH2": quiz_h2,
        "snapshot": snap_h1 + snap_h2,
        "snapshotH1": snap_h1,
        "snapshotH2": snap_h2,
    }


def read_catalog_coverage() -> dict | None:
    """Home-screen fractions. Headings on each note win over a stale coverage block."""
    from . import paths

    dest = paths.study_dir() / "library_catalog.json"
    if not dest.is_file():
        return None
    try:
        payload = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    from_notes = coverage_from_catalog_notes(payload.get("notes"))
    if from_notes is not None:
        return from_notes
    coverage = payload.get("coverage")
    if not isinstance(coverage, dict) or ("headings" not in coverage and "h1" not in coverage):
        return None
    try:
        h1 = int(coverage["h1"]) if "h1" in coverage else int(coverage.get("headings") or 0)
        h2 = int(coverage.get("h2") or 0)
        flash = int(coverage.get("flash") or 0)
        quiz = int(coverage.get("quiz") or 0)
        snapshot = int(coverage.get("snapshot") or 0)
        flash_h1 = int(coverage["flashH1"]) if "flashH1" in coverage else flash
        quiz_h1 = int(coverage["quizH1"]) if "quizH1" in coverage else quiz
        snapshot_h1 = int(coverage["snapshotH1"]) if "snapshotH1" in coverage else snapshot
        flash_h2 = (
            int(coverage["flashH2"]) if "flashH2" in coverage
            else max(0, flash - flash_h1)
        )
        quiz_h2 = (
            int(coverage["quizH2"]) if "quizH2" in coverage
            else max(0, quiz - quiz_h1)
        )
        snapshot_h2 = (
            int(coverage["snapshotH2"]) if "snapshotH2" in coverage
            else max(0, snapshot - snapshot_h1)
        )
        return {
            "total": h1,
            "h1": h1,
            "h2": h2,
            "flash": flash_h1 + flash_h2,
            "flashH1": flash_h1,
            "flashH2": flash_h2,
            "quiz": quiz_h1 + quiz_h2,
            "quizH1": quiz_h1,
            "quizH2": quiz_h2,
            "snapshot": snapshot_h1 + snapshot_h2,
            "snapshotH1": snapshot_h1,
            "snapshotH2": snapshot_h2,
        }
    except (TypeError, ValueError):
        return None


def scan_h1_coverage(files_root: Path, study_root: Path) -> dict:
    """How many Heading 1s already have flashcards, quizzes and snapshots."""
    from . import posters
    from . import study_packs

    catalog_counts = read_catalog_coverage()
    headings = library_h1_headings(files_root) or _read_h1_index(files_root)
    h2s = _headings_from_catalog(levels={2})
    total = len(headings)

    flash_keys: set[str] = set()
    for deck in study_packs.read_flash_decks(study_root):
        cards = deck.get("data")
        cards = cards.get("cards") if isinstance(cards, dict) else None
        if not isinstance(cards, list) or not cards:
            continue
        flash_keys.update(
            heading_match_keys(
                str(deck.get("folderName") or ""),
                str(deck.get("documentName") or ""),
                str(deck.get("scopeLabel") or ""),
            )
        )

    quiz_keys: set[str] = set()
    for row in study_packs.read_quizzes(study_root):
        questions = row.get("questions")
        if not isinstance(questions, list) or not questions:
            continue
        quiz_keys.update(
            heading_match_keys(
                str(row.get("folder") or ""),
                str(row.get("document") or ""),
                str(row.get("headingText") or ""),
            )
        )

    snap_keys: set[str] = set()
    documents = scan_library(files_root)["documents"]
    listing = posters.scan_posters(study_root, documents)
    for group in listing.get("subjects") or []:
        for chapter in group.get("documents") or []:
            folder = str(group.get("subject") or "")
            document = str(chapter.get("fileName") or chapter.get("doc") or "")
            for entry in chapter.get("posters") or []:
                heading_index = entry.get("headingIndex")
                scope_value = str(entry.get("scopeValue") or "")
                if heading_index is None and scope_value in ("", "full"):
                    continue
                label = str(entry.get("scopeLabel") or entry.get("title") or "")
                snap_keys.update(heading_match_keys(folder, document, label))

    def covered(rows: list[dict], have: set[str]) -> int:
        return sum(1 for row in rows if row["keys"] & have)

    flash_h1 = covered(headings, flash_keys)
    flash_h2 = covered(h2s, flash_keys)
    quiz_h1 = covered(headings, quiz_keys)
    quiz_h2 = covered(h2s, quiz_keys)
    snap_h1 = covered(headings, snap_keys)
    snap_h2 = covered(h2s, snap_keys)
    packs = {
        "total": total,
        "h1": total,
        "h2": len(h2s),
        "flash": flash_h1 + flash_h2,
        "flashH1": flash_h1,
        "flashH2": flash_h2,
        "quiz": quiz_h1 + quiz_h2,
        "quizH1": quiz_h1,
        "quizH2": quiz_h2,
        "snapshot": snap_h1 + snap_h2,
        "snapshotH1": snap_h1,
        "snapshotH2": snap_h2,
    }
    if catalog_counts is not None:
        if packs["snapshot"]:
            catalog_counts = dict(catalog_counts)
            catalog_counts["snapshot"] = packs["snapshot"]
            catalog_counts["snapshotH1"] = packs["snapshotH1"]
            catalog_counts["snapshotH2"] = packs["snapshotH2"]
        log.info("H1 coverage catalog + snapshot files: %s", catalog_counts)
        return catalog_counts
    return packs
