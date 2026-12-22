"""Persistent files live beside the executable, never in its unpack directory."""

import sys
from pathlib import Path


def application_directory():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent
