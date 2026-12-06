"""Unit tests for the active-skin guard (activeskin.py).
Run: python3 -m unittest discover -s tests"""
import importlib.util
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, '..', 'resources', 'lib', 'activeskin.py')


def load(skin_dir):
    """Load activeskin.py fresh against a fake xbmc reporting `skin_dir` as the active skin.

    A fresh module each time, not an import: the package would cache the attribute, and other
    tests import resources.lib against their own Kodi mocks."""
    xbmc = mock.MagicMock()
    xbmc.getSkinDir.return_value = skin_dir
    spec = importlib.util.spec_from_file_location(f'activeskin_{id(xbmc)}', SRC)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'xbmc': xbmc}):
        spec.loader.exec_module(module)
    return module


class ActiveSkinTest(unittest.TestCase):
    def test_yes_under_kscapep(self):
        self.assertTrue(load('skin.kscapep').yes())

    def test_no_under_other_skins(self):
        for skin in ('skin.kscapex', 'skin.kscape', 'skin.estuary', ''):
            self.assertFalse(load(skin).yes(), skin)

    def test_skin_id_matches_addon_id(self):
        self.assertEqual(load('skin.kscapep').SKIN, 'skin.kscapep')


if __name__ == '__main__':
    unittest.main()
