"""Built-in collection tabs switched off in Settings > Collections. Run: python3 -m unittest discover -s tests"""
import importlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from resources.lib import collectionmodel as C  # noqa: E402

ALL = {'movies': ('new', 'paused', 'played', 'scenes', 'demos'), 'tv': ('new', 'paused', 'played', 'scenes', 'demos'),
       'music': ('new', 'played')}


def showing(**off):
    return lambda cid: not off.get(cid, False)


class VisibleBuiltinsTest(unittest.TestCase):
    def test_everything_shows_by_default(self):
        for kind, tabs in ALL.items():
            self.assertEqual(C.visible_builtins(kind, lambda cid: True), tabs)

    def test_each_tab_hides_on_its_own(self):
        for cid in ALL['movies']:
            out = C.visible_builtins('movies', showing(**{cid: True}))
            self.assertEqual(out, tuple(t for t in ALL['movies'] if t != cid), cid)

    def test_music_ignores_tabs_it_never_had(self):
        self.assertEqual(C.visible_builtins('music', showing(scenes=True, demos=True)), ('new', 'played'))
        self.assertEqual(C.visible_builtins('music', showing(new=True)), ('played',))

    def test_all_hidden(self):
        self.assertEqual(C.visible_builtins('movies', lambda cid: False), ())

    def test_a_pinned_tab_stays(self):
        self.assertEqual(C.visible_builtins('movies', lambda cid: False, pinned={'scenes'}), ('scenes',))

    def test_every_tab_has_a_setting(self):
        self.assertEqual(set(C.HIDE_SETTINGS), set(C.BUILTIN) | set(C.SPECIAL))


class UiTest(unittest.TestCase):
    def setUp(self):
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        self.xbmc = mods['xbmc']
        self.addon = mods['xbmcaddon'].Addon.return_value
        self.addon.getLocalizedString.side_effect = lambda i: f'#{i}'
        mods['xbmcvfs'].translatePath.return_value = tempfile.gettempdir() + '/'
        self.patch = mock.patch.dict(sys.modules, mods)
        self.patch.start()
        sys.modules.pop('resources.lib.collectionui', None)
        self.ui = importlib.import_module('resources.lib.collectionui')
        self.dir = tempfile.TemporaryDirectory()
        self.st = C.Store(os.path.join(self.dir.name, 'c.json'))
        self.kind = mock.MagicMock()
        self.kind.name = 'movies'

    def tearDown(self):
        self.patch.stop()
        sys.modules.pop('resources.lib.collectionui', None)
        self.dir.cleanup()

    def off(self, *ids):
        """The tabs `ids` hidden in Skin Settings (their HideTab* skin settings are on)."""
        hidden = {f'Skin.HasSetting({C.HIDE_SETTINGS[i]})' for i in ids}
        self.xbmc.getCondVisibility.side_effect = lambda cond: cond in hidden

    def ids(self, **kw):
        return [c[0] for c in self.ui.all_collections(self.kind, self.st, **kw)]

    def test_default_keeps_every_tab(self):
        self.off()
        self.assertEqual(self.ids(), list(ALL['movies']))

    def test_unreadable_setting_means_shown(self):
        self.xbmc.getCondVisibility.side_effect = RuntimeError('no skin')
        self.assertEqual(self.ids(), list(ALL['movies']))

    def test_hidden_built_ins_leave_user_and_smart_collections(self):
        self.st.create('Soon')
        self.st.create_smart('Global', 'special://videoplaylists/World.xsp')
        self.off('new', 'paused', 'played', 'scenes', 'demos')
        self.assertEqual(self.ids(), ['c1', 'c2'])
        rows = self.ui.all_collections(self.kind, self.st)
        self.assertEqual([c[2] for c in rows], [False, False])          # none flagged as built in

    def test_never_an_empty_tab_bar(self):
        self.off('new', 'paused', 'played', 'scenes', 'demos')
        self.assertEqual(self.ids(), list(ALL['movies']))               # nothing else to show

    def test_a_tab_opened_on_purpose_stays_for_the_visit(self):
        self.st.create('Soon')
        self.off('scenes')
        self.assertNotIn('scenes', self.ids())
        self.assertIn('scenes', self.ids(pinned={'scenes'}))

    def test_hiding_scenes_leaves_the_movie_actions_alone(self):
        """Tabs are only listed here; the features sit elsewhere and do not read these settings."""
        import inspect
        src = ''.join(open(os.path.join(HERE, '..', 'resources', 'lib', f)).read()
                      for f in ('scenes.py', 'actions.py', 'details.py'))
        self.assertNotIn('show_scenes', src)
        self.assertNotIn('tab_shown', src)
        self.assertTrue(inspect.getsource(self.ui.members))


class SkinSettingsTest(unittest.TestCase):
    SKIN = os.path.join(HERE, '..', '..', 'skin.kscapep')

    def window(self):
        with open(os.path.join(self.SKIN, '1080i', 'SkinSettings.xml')) as f:
            return f.read()

    def test_five_toggles_in_skin_settings_off_means_shown(self):
        xml = self.window()
        for flag in C.HIDE_SETTINGS.values():
            self.assertIn(f'<selected>!Skin.HasSetting({flag})</selected>', xml)       # on = tab shown
            self.assertIn(f'<onclick>Skin.ToggleSetting({flag})</onclick>', xml)

    def test_the_collections_category_opens_its_settings(self):
        xml = self.window()
        self.assertIn('<property name="id">collections</property>', xml)
        self.assertIn('Property(id),collections)">9206</onright>', xml)
        self.assertIn('<control type="grouplist" id="9206">', xml)

    def test_nothing_left_in_the_addon_settings(self):
        with open(os.path.join(HERE, '..', 'resources', 'settings.xml')) as f:
            self.assertNotIn('show_new', f.read())

    def test_labels_exist_in_both_languages(self):
        import re
        xml = self.window()
        labels = set(re.findall(r'LOCALIZE\[(3109[4-9]|31100)\]', xml))
        self.assertEqual(len(labels), 7)           # category, description, five rows
        for lang in ('en_gb', 'fr_fr'):
            with open(os.path.join(self.SKIN, 'language', f'resource.language.{lang}', 'strings.po')) as f:
                po = f.read()
            for label in labels:
                self.assertIn(f'msgctxt "#{label}"', po, (lang, label))


if __name__ == '__main__':
    unittest.main()
