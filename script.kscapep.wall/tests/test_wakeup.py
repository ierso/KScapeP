"""Unit tests for waking from the screensaver to Movies > Covers (wakeup.py).
Run: python3 -m unittest discover -s tests"""
import importlib.util
import os
import sys
import unittest
from unittest import mock

SRC = os.path.join(os.path.dirname(__file__), '..', 'resources', 'lib', 'wakeup.py')


def load():
    xbmc = mock.MagicMock()
    xbmc.Monitor = type('Monitor', (), {'__init__': lambda self: None})
    spec = importlib.util.spec_from_file_location(f'wakeup_{id(xbmc)}', SRC)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'xbmc': xbmc}):
        spec.loader.exec_module(module)
    return module


class ShouldOpenTest(unittest.TestCase):
    def setUp(self):
        self.open = load().should_open

    def test_first_wake_opens(self):
        self.assertTrue(self.open(True, False, 100.0, None))

    def test_other_skin_never_opens(self):
        self.assertFalse(self.open(False, False, 100.0, None))

    def test_playback_never_opens(self):
        self.assertFalse(self.open(True, True, 100.0, None))

    def test_debounce(self):
        self.assertFalse(self.open(True, False, 102.0, 100.0))
        self.assertTrue(self.open(True, False, 105.0, 100.0))


if __name__ == '__main__':
    unittest.main()
