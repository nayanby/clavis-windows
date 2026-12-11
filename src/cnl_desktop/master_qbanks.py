"""Browse the Master chapter-bank files without copying them into saved Qbanks."""
from functools import lru_cache
from pathlib import Path
import re

from . import study_packs


def _resolve(root: Path, identity: str) -> Path | None:
    if not identity or "\\" in identity or any(part.startswith(('.', '_')) for part in identity.split('/')):
        return None
    path = (root / identity).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != '.json' or not path.is_file():
        return None
    return path


def _rows(path: Path) -> list[dict]:
    payload = study_packs._read_json(path)
    if not isinstance(payload, dict):
        return []
    rows = payload.get('quizzes')
    rows = rows if isinstance(rows, list) else [payload]
    return [row for row in rows if isinstance(row, dict) and isinstance(row.get('questions'), list)
            and row['questions'] and all(isinstance(q, dict) and isinstance(q.get('options'), list)
                                        for q in row['questions'])]


@lru_cache(maxsize=1024)
def _summarize(path: Path, size: int, modified: int) -> tuple:
    return tuple((row.get('headingText') or row.get('title') or row.get('document') or path.stem,
                  len(row['questions'])) for row in _rows(path))


def catalog(data_root: Path, subject: str = '') -> dict:
    root = (data_root / 'XQBANK').resolve()
    if not root.is_dir():
        return {'subjects': [], 'banks': []}
    def order(path: Path):
        number = re.match(r'^(\d+)', path.stem)
        return (int(number[1]) if number else float('inf'), str(path).casefold())
    entries = {}
    for folder in sorted(root.iterdir(), key=lambda path: path.name.casefold()):
        if not folder.is_dir() or folder.name.casefold() in {'figures', 'backups', 'pyq'} or not folder.resolve().is_relative_to(root):
            continue
        files = [path for path in folder.rglob('*.json') if _resolve(root, path.relative_to(root).as_posix())]
        if files:
            entries[folder.name] = files
    if not subject:
        return {'subjects': [{'name': name, 'files': len(files)} for name, files in entries.items()]}
    banks = []
    for path in sorted(entries.get(subject, []), key=order):
        try:
            metadata = path.stat()
        except OSError:
            continue
        for index, (label, count) in enumerate(_summarize(path, metadata.st_size, metadata.st_mtime_ns)):
            banks.append({'id': path.relative_to(root).as_posix(), 'index': index, 'label': label,
                          'chapter': path.stem, 'count': count})
    return {'banks': banks}


def bank(data_root: Path, identity: str, index: int) -> dict | None:
    root = (data_root / 'XQBANK').resolve()
    path = _resolve(root, identity)
    rows = _rows(path) if path else []
    if not 0 <= index < len(rows):
        return None
    row = rows[index]
    return {**row, 'folder': row.get('folder') or identity.split('/')[0],
            'document': row.get('document') or path.stem,
            'headingText': row.get('headingText') or row.get('title') or path.stem,
            'sourceLibrary': 'master', 'sourceBankId': f'{identity}#{index}', 'readOnly': True}
