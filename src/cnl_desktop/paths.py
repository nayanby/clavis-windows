"""Filesystem layout resolution.

The distinction that matters here: bundled read-only assets ship inside the
PyInstaller payload, while ``data/`` must live next to the .exe so the user can
see and edit their notes in Explorer.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

APP_NAME = "Clinical Notes Library"
BUNDLE_ID = "ClinicalNotesDesktop"

DATA_SUBDIRS = ("files", "study-data", "exports", "app-profile", "trash")

# The one subject folder the app may write into. The HTML app hardcodes this same
# name when it saves an AI-generated note, so the two must not drift apart.
AI_NOTES_SUBJECT = "AI Notes"

log = logging.getLogger(BUNDLE_ID)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Read-only assets bundled with the app."""
    if is_frozen():
        # PyInstaller onedir: sys._MEIPASS is the _internal folder.
        return Path(sys._MEIPASS) / "assets"
    return Path(__file__).resolve().parents[2] / "assets"


def app_root() -> Path:
    """Folder the user considers "the app" - holds the .exe and data/."""
    if is_frozen():
        # Never __file__ or _MEIPASS: both point inside _internal.
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _probe_writable(candidate: Path) -> bool:
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        token = candidate / ".write-probe"
        token.write_text("ok", encoding="utf-8")
        token.unlink()
        return True
    except OSError:
        return False


def _fallback_root() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / BUNDLE_ID / "data"


def data_dir() -> Path:
    """Where notes, study data, exports and the webview profile live.

    Normally ``<app_root>/data``. If that is not writable (the folder was copied
    into Program Files), fall back to %LOCALAPPDATA% and leave a breadcrumb next
    to the .exe so the user can find their files.
    """
    primary = app_root() / "data"
    if _probe_writable(primary):
        return primary

    fallback = _fallback_root()
    _probe_writable(fallback)
    try:
        (app_root() / "data-location.txt").write_text(
            f"{APP_NAME} could not write to {primary}.\n"
            f"Your data folder is here instead:\n\n    {fallback}\n\n"
            f"To use portable mode, move the app folder somewhere writable "
            f"(e.g. Documents or Desktop).\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    return fallback


def ensure_data_tree(root: Path | None = None) -> Path:
    root = root or data_dir()
    for name in DATA_SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def files_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "files"


def study_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "study-data"


def exports_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "exports"


def trash_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "trash"


def ai_notes_dir(root: Path | None = None) -> Path:
    """The only note folder the app writes to. Created on demand so saving an
    AI-generated note works on a fresh install."""
    path = files_dir(root) / AI_NOTES_SUBJECT
    path.mkdir(parents=True, exist_ok=True)
    return path


def profile_dir(root: Path | None = None) -> Path:
    return (root or data_dir()) / "app-profile"


def port_file(root: Path | None = None) -> Path:
    """Records the ephemeral port so the running app can be inspected."""
    return (root or data_dir()) / "runtime-port.txt"


def setup_logging(root: Path | None = None) -> Path:
    """Log to a file only.

    In a --windowed build sys.stdout and sys.stderr are None, so any handler
    that writes to a stream - including logging's default lastResort - raises
    on emit. A FileHandler is the only safe sink.
    """
    path = profile_dir(root) / "cnl-desktop.log"
    path.parent.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    root_logger.addHandler(handler)
    return path
