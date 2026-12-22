import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from borderless.paths import application_directory


class ApplicationDirectoryTests(unittest.TestCase):
    def test_source_uses_repository_directory(self):
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(application_directory(), Path(__file__).resolve().parent.parent)

    def test_frozen_uses_executable_directory_not_extraction_directory(self):
        executable = Path(__file__).resolve().parent / 'portable' / 'YOBA.exe'
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(executable)), \
                patch.object(sys, '_MEIPASS', 'unrelated-temporary-directory', create=True):
            self.assertEqual(application_directory(), executable.parent)
