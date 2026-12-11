"""Preview and file locally selected HTML documents."""
import os
import re
import tempfile
import threading
from pathlib import Path

from lxml import etree, html

from . import ai_notes

MAX_SOURCE = 10 * 1024 * 1024
IMPORTED_PEARLS_FOLDER = 'Imported HTML'
_SAVE_LOCK = threading.Lock()
_INACTIVE = 'script|style|iframe|object|template|noscript'


def _name(value: str) -> str:
    name = ai_notes.safe_name(value)
    if not name:
        raise ValueError('Enter a valid subject or document name.')
    stem = Path(name).stem
    if re.fullmatch(r'(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])', stem.split('.')[0], re.I):
        stem = '_' + stem
    return stem


def preview(source: str) -> dict:
    if not isinstance(source, str) or len(source.encode('utf-8')) > MAX_SOURCE:
        raise ValueError('Choose an HTML document up to 10 MB.')
    try:
        tree = html.fromstring(source, parser=html.HTMLParser(no_network=True))
    except (etree.ParserError, ValueError) as error:
        raise ValueError('The HTML document is empty or could not be read.') from error
    for node in tree.xpath('|'.join('.//' + tag for tag in _INACTIVE.split('|'))):
        if node.getparent() is not None:
            node.drop_tree()
    headings = [' '.join(node.text_content().split())[:220]
                for node in tree.xpath('.//h1|.//h2|.//h3|.//h4|.//h5|.//h6')]
    headings = [label for label in headings if label]
    if not tree.text_content().strip() and not tree.xpath('.//img|.//svg'):
        raise ValueError('No readable text or figures were found.')
    return {'headingCount': len(headings), 'headings': headings[:3]}


def save(data_root: Path, kind: str, subject: str, filename: str, source: str) -> dict:
    if kind not in ('notes', 'pearls') or not all(isinstance(value, str) for value in (subject, filename)):
        raise ValueError('Choose Notes or Pearls, a subject, and an HTML file.')
    if Path(filename).suffix.lower() not in ('.html', '.htm', '.xhtml'):
        raise ValueError('Choose an HTML file.')
    preview(source)
    stem = _name(Path(filename).stem)
    subject = _name(subject)
    root = data_root / ('files' if kind == 'notes' else 'Pearls')
    folder = root / subject
    word = None
    if kind == 'notes':
        from .pearls_word import to_docx
        word, stats = to_docx(source, preserve_headings=True)
        if not stats['paragraphs'] and not stats['tables']:
            raise ValueError('No content could be converted into a Word note.')
    else:
        folder /= IMPORTED_PEARLS_FOLDER

    with _SAVE_LOCK:
        if not folder.resolve().is_relative_to(root.resolve()):
            raise ValueError('Invalid import folder.')
        folder.mkdir(parents=True, exist_ok=True)
        base = stem
        version = 2
        while any((folder / (base + suffix)).exists() for suffix in ('.docx', '.html', '.htm')):
            base = f'{stem} ({version})'
            version += 1
        original = folder / (base + '.html')
        files = [(original, source.encode('utf-8'))]
        if word is not None:
            files.append((folder / (base + '.docx'), word))
        published = []
        try:
            for path, content in files:
                with tempfile.NamedTemporaryFile(dir=folder, prefix='.', suffix='.tmp', delete=False) as stream:
                    temporary = Path(stream.name)
                    try:
                        stream.write(content)
                        stream.close()
                        # Windows rename fails if a destination appeared after the name check.
                        os.rename(temporary, path)
                        published.append(path)
                    finally:
                        temporary.unlink(missing_ok=True)
        except OSError:
            for path in published:
                path.unlink(missing_ok=True)
            raise
    return {'path': files[-1][0].relative_to(data_root).as_posix(), 'subject': subject}
