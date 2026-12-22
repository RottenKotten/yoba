"""Load the editable application text catalog."""

import json
import sys
from pathlib import Path

from .paths import application_directory


_catalog = None


def text(key, **values):
    global _catalog
    if _catalog is None:
        path = application_directory() / 'locales' / 'ru.json'
        if not path.is_file() and getattr(sys, 'frozen', False):
            path = Path(sys._MEIPASS) / 'locales' / 'ru.json'
        _catalog = json.loads(path.read_text(encoding='utf-8'))
    value = _catalog[key]
    return value.format(**values) if values else value
