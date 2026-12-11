"""Local reader image bookmarks, stored separately from the source notes."""
from base64 import b64decode
from hashlib import sha256
from pathlib import Path
import re
import threading
import time

from .study_packs import _read_json, _write_json

_LOCK = threading.RLock()


def _folder(root):
    return Path(root) / 'media-bookmarks'


def _record(root, identity):
    if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{64}', identity):
        raise ValueError('Invalid media bookmark.')
    return _folder(root) / f'{identity}.json'


def catalog(root):
    with _LOCK:
        rows = []
        for file in _folder(root).glob('*.json'):
            entry = _read_json(file)
            if isinstance(entry, dict) and re.fullmatch('[0-9a-f]{64}', file.stem):
                rows.append({key: entry[key] for key in ('id', 'source', 'caption', 'savedAt')})
        return sorted(rows, key=lambda row: row['savedAt'], reverse=True)


def image(root, identity):
    with _LOCK:
        path = _record(root, identity)
        entry = _read_json(path) if path.is_file() else None
        return b64decode(entry['png'], validate=True) if entry else None


def update(root, payload):
    with _LOCK:
        if payload.get('op') == 'remove':
            _record(root, payload.get('id')).unlink(missing_ok=True)
            return
        source, caption, encoded = (payload.get(key) for key in ('source', 'caption', 'png'))
        if not isinstance(source, str) or not isinstance(caption, str) or not isinstance(encoded, str):
            raise ValueError('Invalid image bookmark.')
        if len(encoded) > 8_000_000:
            raise ValueError('This image is too large to bookmark.')
        png = b64decode(encoded, validate=True)
        if not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('The bookmarked image must be a PNG.')
        source, caption = source.strip()[:600], caption.strip()[:600]
        identity = sha256(source.encode() + b'\0' + png).hexdigest()
        _write_json(_record(root, identity), {'id': identity, 'source': source, 'caption': caption,
                                           'png': encoded, 'savedAt': int(time.time()*1000)})
