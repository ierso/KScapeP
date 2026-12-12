"""Unit tests for focusing Covers when Home's bar lands on Movies or TV Shows (barfocus.py).
Run: python3 -m unittest discover -s tests"""
import importlib.util
import os
import sys
import unittest
from unittest import mock

SRC = os.path.join(os.path.dirname(__file__), '..', 'resources', 'lib', 'barfocus.py')


def load():
    xbmc = mock.MagicMock()
    spec = importlib.util.spec_from_file_location(f'barfocus_{id(xbmc)}', SRC)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'xbmc': xbmc}):
        spec.loader.exec_module(module)
    return module


class TargetTest(unittest.TestCase):
    def setUp(self):
        self.target = load().target

    def test_arriving_on_movies_or_tv_focuses_their_covers(self):
        self.assertEqual(self.target('system', 'movies', True, True), 'SetFocus(9021,1,absolute)')
        self.assertEqual(self.target('system', 'tv', True, True), 'SetFocus(9023,1,absolute)')
        self.assertEqual(self.target('movies', 'tv', True, True), 'SetFocus(9023,1,absolute)')

    def test_system_and_power_have_no_cards(self):
        self.assertIsNone(self.target('tv', 'system', True, True))
        self.assertIsNone(self.target('system', 'power', True, True))

    def test_staying_on_a_tab_does_nothing(self):
        # Back from a column returns to the bar on the same tab: focus stays on the bar
        self.assertIsNone(self.target('movies', 'movies', True, True))

    def test_the_first_look_at_the_bar_does_nothing(self):
        self.assertIsNone(self.target(None, 'movies', True, True))

    def test_only_while_the_bar_has_focus(self):
        # a column's Left/Right moves the bar itself and focuses the next column
        self.assertIsNone(self.target('movies', 'tv', False, True))

    def test_only_with_the_cards_on(self):
        self.assertIsNone(self.target('system', 'movies', True, False))


class OnArrivalTest(unittest.TestCase):
    def setUp(self):
        self.arrive = load().on_arrival

    def test_home_opens_on_the_covers_of_its_tab(self):
        self.assertEqual(self.arrive('movies', False, True), 'SetFocus(9021,1,absolute)')
        self.assertEqual(self.arrive('tv', False, True), 'SetFocus(9023,1,absolute)')

    def test_nothing_when_focus_is_in_the_cards_already(self):
        self.assertIsNone(self.arrive('movies', True, True))

    def test_nothing_for_system_power_or_without_the_cards(self):
        self.assertIsNone(self.arrive('system', False, True))
        self.assertIsNone(self.arrive('movies', False, False))


if __name__ == '__main__':
    unittest.main()
