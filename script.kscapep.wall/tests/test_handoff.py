"""Unit tests for the wall -> list hand-off cover (window.first_view / set_handoff / open_wall,
wallxml.handoff_cover).

Chosen from Home as a list, the cover wall's window still loads and sets itself up before it opens
the list over itself; its frames showed for a blip before the list. The wall's XML now ends with a
full-screen cover shown while Window(Home).Property(kscape.handoff) is set, which the window sets
before it loads and clears as soon as the list is up. Run: python3 -m unittest discover -s tests"""
import os
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

# window.py needs Kodi's modules; import it against mocks, then put sys.modules back as it was.
_mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
_mods['xbmcgui'].WindowXML = type('WindowXML', (), {})      # a real base, so WallWindow stays a class
with mock.patch.dict(sys.modules, _mods):
    import importlib  # noqa: E402
    from resources.lib import wallxml  # noqa: E402
    sys.modules.pop('resources.lib.window', None)       # other test files may have cached it over mocks
    W = importlib.import_module('resources.lib.window')

XML = os.path.join(HERE, '..', 'resources', 'skins', 'Default', '1080i')
WALLS = ('script-kscape-wall.xml', 'script-kscape-wall-square.xml', 'script-kscape-newwall.xml')
CONDITION = '!String.IsEmpty(Window(Home).Property(kscape.handoff))'


class FirstViewTest(unittest.TestCase):
    def test_chosen_from_home_wins(self):
        self.assertEqual(W.first_view('list', False, 'wall'), 'list')
        self.assertEqual(W.first_view('wall', False, 'list'), 'wall')       # Covers, with the list last used

    def test_otherwise_the_view_last_used(self):
        self.assertEqual(W.first_view(None, False, 'list'), 'list')         # Movies / TV Shows tab
        self.assertIsNone(W.first_view(None, False, None))

    def test_a_filtered_wall_ignores_the_last_view(self):
        self.assertIsNone(W.first_view(None, True, 'list'))
        self.assertEqual(W.first_view('list', True, 'wall'), 'list')        # Favourites in the list


class HandoffPropertyTest(unittest.TestCase):
    def test_property_name_is_the_xmls(self):
        self.assertEqual(W.PROP_HANDOFF, wallxml.HANDOFF)

    def test_set_and_clear(self):
        with mock.patch.object(W, 'HOME') as home:
            W.set_handoff(True)
            W.set_handoff(False)
        self.assertEqual(home.setProperty.call_args_list, [mock.call('kscape.handoff', '1'), mock.call('kscape.handoff', '')])

    def test_open_wall_never_leaves_the_cover_on(self):
        kind = mock.MagicMock()
        kind.layout.name = 'poster'
        with mock.patch.object(W, 'HOME') as home, mock.patch.object(W, 'wall_xml', return_value=('r', 'n', mock.MagicMock(), mock.MagicMock())), \
                mock.patch.object(W, 'saved_style', return_value='classic'), mock.patch.object(W, 'WallWindow'), \
                mock.patch.object(W.modal, 'run', side_effect=RuntimeError('window failed')):
            home.setProperty('kscape.handoff', '1')                # as WallWindow.__init__ would
            with self.assertRaises(RuntimeError):
                W.open_wall(kind, view='list')
        self.assertEqual(home.setProperty.call_args_list[-1], mock.call('kscape.handoff', ''))


class PanelFactsTest(unittest.TestCase):
    def test_the_focus_panel_carries_no_badges_or_scores(self):
        self.assertFalse(W.PANEL_FACTS)

    def test_the_facts_are_only_set_by_panel_facts(self):
        import inspect
        src = inspect.getsource(W)
        self.assertEqual(src.count("'p.res'"), 1)                 # in _panel_facts alone, behind PANEL_FACTS
        self.assertIn('self.kind.explores and PANEL_FACTS', src)


class TitleOrderTest(unittest.TestCase):
    def test_burbs_files_under_b_without_a_collection(self):
        kind = mock.MagicMock()
        kind.name = 'movies'
        titles = ["The 'Burbs", 'Akira', 'The Accountant', 'Heat', '2 Fast', '10 Things', 'Brazil']
        items = [mock.MagicMock(sorttitle=t.lower(), title=t) for t in titles]
        out = [m.title for m in W.in_title_order(kind, items)]
        self.assertEqual(out, ['2 Fast', '10 Things', 'The Accountant', 'Akira', 'Brazil', "The 'Burbs", 'Heat'])

    def test_albums_keep_their_order(self):
        kind = mock.MagicMock()
        kind.name = 'music'
        items = ['b', 'a']
        self.assertEqual(W.in_title_order(kind, items), items)


class LeavesToHomeTest(unittest.TestCase):
    def test_only_back_from_home_keeps_the_cover(self):
        self.assertTrue(W.leaves_to_home('exit'))
        self.assertFalse(W.leaves_to_home('wall'))
        self.assertFalse(W.leaves_to_home('favourites'))


class ListOnceCoverTest(unittest.TestCase):
    """Back from a list opened from Home closes the wall under it: the cover must still be up while
    it does; going List -> Cover wall (or favourites) drops it at once."""

    def run_list(self, result, back_home):
        events = []
        me = mock.MagicMock()
        me.filtered = True                       # no state.save
        me.wall.cell_of.return_value = None
        me._covered = lambda fn: fn()
        me._close.side_effect = lambda: events.append('close')
        with mock.patch.object(W, 'HOME') as home, mock.patch.object(W, 'show_list', return_value=(result, None)), \
                mock.patch.object(W, 'ExploreLink'), mock.patch.object(W, 'ListHost'), mock.patch.object(W, 'MS'), \
                mock.patch.object(W, 'state'), mock.patch.object(W, 'menu'), mock.patch.object(W, 'ADDON'):
            home.setProperty.side_effect = lambda k, v: events.append((k, v))
            self.assertEqual(W.WallWindow._list_once(me, back_home), result)
        return events

    def test_back_to_home_closes_before_the_cover_drops(self):
        events = self.run_list('exit', True)
        self.assertEqual(events, ['close'])      # open_wall's finally clears it, after the close

    def test_switching_to_the_cover_wall_drops_it_without_closing(self):
        self.assertEqual(self.run_list('wall', False), [('kscape.handoff', '')])

    def test_favourites_drops_it_without_closing(self):
        self.assertEqual(self.run_list('favourites', True), [('kscape.handoff', '')])


class CoverXmlTest(unittest.TestCase):
    def controls(self, name):
        return list(ET.parse(os.path.join(XML, name)).getroot().find('controls'))

    def test_every_wall_ends_with_the_cover(self):
        for name in WALLS:
            last = self.controls(name)[-1]
            self.assertEqual(last.get('type'), 'image', name)
            self.assertEqual((last.findtext('width'), last.findtext('height')), ('1920', '1080'), name)
            self.assertEqual(last.findtext('visible'), CONDITION, name)    # last: above everything

    def test_only_the_last_control_is_gated_by_it(self):
        for name in WALLS:
            gated = [c for c in self.controls(name) if CONDITION in (c.findtext('visible') or '')]
            self.assertEqual(len(gated), 1, name)

    def test_the_cover_matches_the_wall_background(self):
        first = self.controls(WALLS[0])[0].findtext('texture')
        self.assertEqual(first, 'kscape-white.png')
        for name in WALLS:
            cs = self.controls(name)
            self.assertEqual(cs[0].find('texture').get('colordiffuse'), cs[-1].find('texture').get('colordiffuse'), name)


if __name__ == '__main__':
    unittest.main()
