"""Unit tests for KScapeP's Home view cards (List, Covers, Collections above Movies and TV Shows).

The cards are generated (tools/gen_home_xml.py -> skin.kscapep/1080i/Includes_Home.xml) and
shown only while the skin setting HomeViewCards is on (Skin Settings > Home Screen). These tests
check the shipped XML is what the generator writes, that nothing of the cards is reachable
without the setting, that the setting is where it should be, and that every card action is one
default.py can run. Run: python3 -m unittest discover -s tests"""
import importlib.util
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
WALL = os.path.normpath(os.path.join(HERE, '..'))
ROOT = os.path.normpath(os.path.join(WALL, '..'))
SKIN = os.path.join(ROOT, 'skin.kscapep')
GATE = 'Skin.HasSetting(HomeViewCards)'
CARD_LISTS = {'movies': '9021', 'tv': '9023'}


def read(*parts):
    with open(os.path.join(*parts), encoding='utf-8') as f:
        return f.read()


def generator():
    """tools/gen_home_xml.py loaded as a module, leaving sys.path and sys.modules as found."""
    path = os.path.join(ROOT, 'tools', 'gen_home_xml.py')
    spec = importlib.util.spec_from_file_location('gen_home_xml_p', path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules), \
            mock.patch.object(sys, 'path', list(sys.path)):
        spec.loader.exec_module(module)
    return module


class GeneratedCardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = generator()
        cls.shipped = read(SKIN, '1080i', 'Includes_Home.xml')
        cls.tree = ET.fromstring(cls.shipped)

    def test_shipped_includes_are_what_the_generator_writes(self):
        self.assertEqual(self.gen.build(), self.shipped)

    def test_kscapep_uses_its_own_wall_addon_only(self):
        self.assertNotIn('kscapex', self.shipped)
        self.assertIn('script.kscapep.wall', self.shipped)

    def test_cards_for_movies_and_tv_shows_only(self):
        ids = set(re.findall(r'<control type="list" id="(\d+)"', self.shipped))
        self.assertLessEqual(set(CARD_LISTS.values()), ids)
        self.assertNotIn('9022', ids)                                  # no Music in KScapeP
        self.assertEqual(self.gen.CARD_KINDS, ('movies', 'tv'))

    def test_each_card_list_has_list_covers_collections(self):
        for kind, lid in CARD_LISTS.items():
            lst = next(c for c in self.tree.iter('control') if c.get('id') == lid)
            labels = [i.findtext('label') for i in lst.find('content').iter('item')]
            self.assertEqual(labels, ['$LOCALIZE[31050]', '$LOCALIZE[31051]', '$LOCALIZE[31057]'], kind)

    def test_every_card_action_is_one_default_py_runs(self):
        actions = sorted(set(re.findall(r'<onclick>RunScript\(script\.kscapep\.wall,(\w+),(\w+)\)</onclick>', self.shipped)))
        self.assertEqual(actions, sorted((k, v) for k in CARD_LISTS for v in ('list', 'covers', 'collections')))
        with mock.patch.dict(sys.modules, {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}), \
                mock.patch.object(sys, 'path', [WALL] + sys.path):
            spec = importlib.util.spec_from_file_location('kscape_default', os.path.join(WALL, 'default.py'))
            default = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(default)
            for kind, view in actions:
                self.assertIn(kind, default.KINDS)
                self.assertIn(view, default.VIEWS)

    def test_nothing_of_the_cards_shows_or_routes_without_the_setting(self):
        """Every condition that shows a card column, darkens Home for them or sends focus to them
        names the setting; so with it off Home is what it is without cards."""
        gated = 0
        for el in self.tree.iter():
            text = el.text or '' if el.tag == 'visible' else el.get('condition', '')
            if re.search(r'Property\(hasstack\)|Property\(id\),(movies|tv)\)', text) and 'SetFocus(9000)' not in (el.text or ''):
                self.assertIn(GATE, text, text)
                gated += 1
        self.assertEqual(gated, 3)         # the darkening and the two columns

    def test_columns_hand_left_right_straight_to_the_neighbour(self):
        """No off-screen router: Left/Right move the bar and focus the neighbour's Covers (or the bar)."""
        self.assertNotIn('9030', self.shipped)
        want = {('9021', 'onleft'): None, ('9021', 'onright'): 'SetFocus(9023,1,absolute)',
                ('9023', 'onleft'): 'SetFocus(9021,1,absolute)', ('9023', 'onright'): 'SetFocus(9000)'}  # None: the bar's ends do nothing
        for (lid, tag), target in want.items():
            lst = next(c for c in self.tree.iter('control') if c.get('id') == lid)
            self.assertEqual([o.text for o in lst.findall(tag)],
                             [] if target is None else
                             [f'Control.Move(9000,{-1 if tag == "onleft" else 1})', target], (lid, tag))


class HomeAndSettingsTest(unittest.TestCase):
    def test_up_enters_the_cards_only_with_the_setting(self):
        bar = next(c for c in ET.fromstring(read(SKIN, '1080i', 'Home.xml')).iter('control') if c.get('id') == '9000')
        ups = {o.text.strip(): o.get('condition', '') for o in bar.findall('onup')}
        for kind, lid in CARD_LISTS.items():
            cond = ups[f'SetFocus({lid},1,absolute)']                  # Covers, the middle card
            self.assertIn(GATE, cond)
            self.assertIn(f'Property(id),{kind})', cond)
        self.assertEqual(len(ups), 2)                                  # only Movies and TV Shows go up

    def test_only_movies_and_tv_shows_have_cards(self):
        bar = next(c for c in ET.fromstring(read(SKIN, '1080i', 'Home.xml')).iter('control') if c.get('id') == '9000')
        stacked = [i.findtext("property[@name='id']") for i in bar.iter('item')
                   if i.findtext("property[@name='hasstack']") == 'true']
        self.assertEqual(stacked, ['movies', 'tv'])

    def test_toggle_is_in_skin_settings_home_screen(self):
        tree = ET.fromstring(read(SKIN, '1080i', 'SkinSettings.xml'))
        home = next(c for c in tree.iter('control') if c.get('id') == '9203')       # the Home Screen section
        self.assertIn('Property(id),home)', home.findtext('visible'))
        toggle = next(c for c in home.iter('control') if c.get('id') == '105')
        self.assertEqual(toggle.get('type'), 'radiobutton')
        self.assertEqual(toggle.findtext('selected'), GATE)
        self.assertEqual(toggle.findtext('onclick'), 'Skin.ToggleSetting(HomeViewCards)')
        self.assertEqual(toggle.findtext('label'), '$LOCALIZE[31091]')
        ids = [c.get('id') for c in home.findall('control')]
        self.assertEqual(len(ids), len(set(ids)))

    def test_toggle_label_is_translated(self):
        for lang, fr in (('en_gb', False), ('fr_fr', True)):
            po = read(SKIN, 'language', f'resource.language.{lang}', 'strings.po')
            m = re.search(r'msgctxt "#31091"\nmsgid "([^"]+)"\nmsgstr "([^"]*)"', po)
            self.assertTrue(m, lang)
            self.assertEqual(bool(m.group(2)), fr, lang)

    def test_caption_makes_room_for_the_tv_cards(self):
        text = read(SKIN, '1080i', 'Home.xml')
        self.assertIn(f'![String.IsEqual(Container(9000).ListItem.Property(id),tv) + System.AddonIsEnabled(script.kscapep.wall) + {GATE}]', text)


if __name__ == '__main__':
    unittest.main()
