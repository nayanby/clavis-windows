"""Use the user's existing Aptos installation without bundling Office font files."""
from functools import lru_cache
import os
import struct
from pathlib import Path


def _subfamily(path: Path) -> str:
    try:
        data = path.read_bytes()
        count = struct.unpack_from('>H', data, 4)[0]
        for i in range(count):
            tag, _, offset, _ = struct.unpack_from('>4sIII', data, 12 + 16 * i)
            if tag != b'name':
                continue
            _, records, storage = struct.unpack_from('>HHH', data, offset)
            for j in range(records):
                platform, _, _, name, length, position = struct.unpack_from('>HHHHHH', data, offset + 6 + 12 * j)
                if platform == 3 and name == 2:
                    start = offset + storage + position
                    return data[start:start + length].decode('utf-16-be').lower().replace(' ', '-')
    except (OSError, ValueError, struct.error, UnicodeError):
        pass
    return ''


@lru_cache(maxsize=4)
def aptos_font(style: str) -> Path | None:
    names = {'regular': 'aptos.ttf', 'bold': 'aptos-bold.ttf',
             'italic': 'aptos-italic.ttf', 'bold-italic': 'aptos-bolditalic.ttf'}
    if style not in names:
        return None
    home_local = Path.home() / 'AppData/Local'
    locals_ = list(dict.fromkeys([Path(os.environ.get('LOCALAPPDATA', home_local)), home_local]))
    roots = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts']
    roots.extend(local / 'Microsoft/Windows/Fonts' for local in locals_)
    for root in roots:
        path = root / names[style]
        if path.is_file():
            return path
    for local in locals_:
        cache = local / 'Microsoft/FontCache/4/CloudFonts/Aptos'
        for path in sorted(cache.glob('*.ttf')):
            if _subfamily(path) == style:
                return path
    return None
