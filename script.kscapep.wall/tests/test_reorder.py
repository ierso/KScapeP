"""Reorder Collections: moving the user's collections along the tab bar. Run: python3 -m unittest discover -s tests"""
import importlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from resources.lib import collectionmodel as C  # noqa: E402


class StoreMoveTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'c.json')
        self.st = C.Store(self.path)
        self.a = self.st.create('4K UHD')
        self.b = self.st.create_smart('International', 'special://videoplaylists/World.xsp')
        self.c = self.st.create('Family')

    def tearDown(self):
        self.dir.cleanup()

    def names(self, st=None):
        return [c['name'] for c in (st or self.st).items]

    def test_move_down_and_up(self):
        self.assertTrue(self.st.move(self.a, +1))
        self.assertEqual(self.names(), ['International', '4K UHD', 'Family'])
        self.assertTrue(self.st.move(self.c, -1))
        self.assertEqual(self.names(), ['International', 'Family', '4K UHD'])

    def test_edges_have_nowhere_to_go(self):
        self.assertFalse(self.st.move(self.a, -1))          # top
        self.assertFalse(self.st.move(self.c, +1))          # bottom
        self.assertFalse(self.st.move('nope', +1))
        self.assertEqual(self.names(), ['4K UHD', 'International', 'Family'])

    def test_several_places_by_repeating(self):
        self.st.move(self.a, +1)
        self.st.move(self.a, +1)
        self.assertEqual(self.names(), ['International', 'Family', '4K UHD'])

    def test_the_order_survives_a_reload_and_keeps_smart_collections(self):
        self.st.move(self.c, -1)
        self.st.move(self.c, -1)
        again = C.Store(self.path)
        self.assertEqual(self.names(again), ['Family', '4K UHD', 'International'])
        self.assertEqual(again.smart(self.b), 'special://videoplaylists/World.xsp')
        self.assertEqual(again.smart(self.a), '')
        newer = again.create('Kids')                          # new collections still go last
        self.assertEqual(self.names(again)[-1], 'Kids')
        self.assertEqual(newer, 'c4')

    def test_moving_does_not_touch_members(self):
        self.st.add(self.a, '/m/1.mkv')
        self.st.move(self.a, +1)
        self.assertEqual(self.st.get(self.a)['members'], ['/m/1.mkv'])


class UiTest(unittest.TestCase):
    def setUp(self):
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        mods['xbmcaddon'].Addon.return_value.getLocalizedString.side_effect = lambda i: f'#{i}'
        mods['xbmcvfs'].translatePath.return_value = tempfile.gettempdir() + '/'
        self.patch = mock.patch.dict(sys.modules, mods)
        self.patch.start()
        sys.modules.pop('resources.lib.collectionui', None)
        self.ui = importlib.import_module('resources.lib.collectionui')
        self.select = mods['xbmcgui'].Dialog.return_value.select
        self.dir = tempfile.TemporaryDirectory()
        self.st = C.Store(os.path.join(self.dir.name, 'c.json'))
        self.a, self.b, self.c = (self.st.create(n) for n in ('4K UHD', 'International', 'Family'))

    def tearDown(self):
        self.patch.stop()
        sys.modules.pop('resources.lib.collectionui', None)
        self.dir.cleanup()

    def names(self):
        return [c['name'] for c in self.st.items]

    def test_offered_with_two_or_more_collections(self):
        self.assertTrue(self.ui.can_reorder(self.st))
        self.st.delete(self.a)
        self.st.delete(self.b)
        self.assertFalse(self.ui.can_reorder(self.st))
        self.st.delete(self.c)
        self.assertFalse(self.ui.can_reorder(self.st))

    def test_edge_moves_are_left_out(self):
        self.assertEqual(self.ui.move_options(self.st, self.a), ['down'])
        self.assertEqual(self.ui.move_options(self.st, self.b), ['up', 'down'])
        self.assertEqual(self.ui.move_options(self.st, self.c), ['up'])

    def test_move_one_collection_two_places_then_done(self):
        # pick Family (row 2); Move up, Move up (now at the top: only Move down is left), Back; Done
        self.select.side_effect = [2, 0, 0, -1, 3]
        self.assertTrue(self.ui.reorder_menu(self.st))
        self.assertEqual(self.names(), ['Family', '4K UHD', 'International'])

    def test_the_action_stays_selected_between_steps(self):
        self.select.side_effect = [0, 0, 0, -1, 3]            # 4K UHD: down, down, back, done
        self.ui.reorder_menu(self.st)
        preselects = [c.kwargs.get('preselect') for c in self.select.call_args_list]
        self.assertEqual(preselects[1:3], [0, 1])             # Move down again: it is now the second entry

    def test_the_list_returns_to_the_moved_collection(self):
        self.select.side_effect = [0, 0, -1, 3]              # 4K UHD down once, back, done
        self.ui.reorder_menu(self.st)
        self.assertEqual(self.select.call_args_list[-1].kwargs.get('preselect'), 1)    # now second

    def test_back_leaves_without_changes(self):
        self.select.side_effect = [-1]
        self.assertFalse(self.ui.reorder_menu(self.st))
        self.assertEqual(self.names(), ['4K UHD', 'International', 'Family'])

    def test_picking_and_backing_out_changes_nothing(self):
        self.select.side_effect = [1, -1, -1]
        self.assertFalse(self.ui.reorder_menu(self.st))

    def test_the_new_order_is_saved(self):
        self.select.side_effect = [0, 0, -1, 3]
        self.ui.reorder_menu(self.st)
        self.assertEqual([c['name'] for c in C.Store(self.st.path).items], ['International', '4K UHD', 'Family'])


class FocusRulesTest(unittest.TestCase):
    """The row dialog's focus rules (collectionmodel.reorder_focus / moved_focus), five rows."""
    N = 5

    def test_up_and_down_walk_the_rows_then_done(self):
        f = C.reorder_focus
        self.assertEqual(f(('down', 1), 'down', self.N), ('down', 2))
        self.assertEqual(f(('up', 2), 'down', self.N), ('up', 3))
        self.assertEqual(f(('down', 3), 'down', self.N), ('up', 4))          # last row: [down] is off
        self.assertEqual(f(('up', 4), 'down', self.N), ('done', 5))
        self.assertEqual(f(('done', 5), 'down', self.N), ('done', 5))        # clamped: no wrap to the top
        self.assertEqual(f(('down', 2), 'up', self.N), ('down', 1))
        self.assertEqual(f(('down', 0), 'up', self.N), ('down', 0))          # clamped: no wrap to the bottom

    def test_leaving_a_row_for_one_whose_button_is_off_takes_the_other(self):
        f = C.reorder_focus
        self.assertEqual(f(('up', 1), 'up', self.N), ('down', 0))            # row 0 has no [up]
        self.assertEqual(f(('up', 3), 'down', self.N), ('up', 4))            # last row has no [down]: stays [up]

    def test_left_and_right_switch_between_a_rows_buttons(self):
        f = C.reorder_focus
        self.assertEqual(f(('down', 2), 'left', self.N), ('up', 2))
        self.assertEqual(f(('up', 2), 'right', self.N), ('down', 2))
        self.assertEqual(f(('up', 2), 'left', self.N), ('up', 2))
        self.assertEqual(f(('down', 2), 'right', self.N), ('down', 2))
        self.assertEqual(f(('down', 0), 'left', self.N), ('down', 0))        # first row: [up] is off
        self.assertEqual(f(('up', 4), 'right', self.N), ('up', 4))           # last row: [down] is off

    def test_up_from_done_lands_on_the_last_row(self):
        self.assertEqual(C.reorder_focus(('done', 5), 'up', self.N, 'down'), ('up', 4))
        self.assertEqual(C.reorder_focus(('done', 5), 'up', self.N, 'up'), ('up', 4))

    def test_the_moved_collection_keeps_its_button_or_hands_focus_over_at_the_ends(self):
        self.assertEqual(C.moved_focus('up', 3, -1, self.N), ('up', 2))
        self.assertEqual(C.moved_focus('down', 1, +1, self.N), ('down', 2))
        self.assertEqual(C.moved_focus('up', 1, -1, self.N), ('down', 0))    # reached the top: [down]
        self.assertEqual(C.moved_focus('down', 3, +1, self.N), ('up', 4))    # reached the bottom: [up]

    def test_two_rows(self):
        self.assertEqual(C.moved_focus('up', 1, -1, 2), ('down', 0))
        self.assertEqual(C.moved_focus('down', 0, +1, 2), ('up', 1))


class DialogTest(unittest.TestCase):
    """reorderdialog against a fake Kodi window."""

    def setUp(self):
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        mods['xbmcaddon'].Addon.return_value.getLocalizedString.side_effect = lambda i: f'#{i}'

        class Window:
            def __init__(self, *args):
                self.props, self.controls, self.focus, self.closed = {}, {}, None, False

            def setProperty(self, k, v):
                self.props[k] = v

            def getControl(self, cid):
                return self.controls.setdefault(cid, mock.MagicMock())

            def setFocusId(self, cid):
                self.focus = cid

            def getFocusId(self):
                return self.focus

            def close(self):
                self.closed = True

        self.gui = mods['xbmcgui']
        self.gui.WindowXMLDialog = Window
        self.patch = mock.patch.dict(sys.modules, mods)
        self.patch.start()
        sys.modules.pop('resources.lib.reorderdialog', None)
        self.mod = importlib.import_module('resources.lib.reorderdialog')
        self.dir = tempfile.TemporaryDirectory()
        self.st = C.Store(os.path.join(self.dir.name, 'c.json'))
        for name in ('International', '4K UHD', 'Family'):
            self.st.create(name)
        self.dlg = self.mod.ReorderDialog('x.xml', '', 'Default', '1080i', store=self.st)
        self.dlg.onInit()

    def tearDown(self):
        self.patch.stop()
        sys.modules.pop('resources.lib.reorderdialog', None)
        self.dir.cleanup()

    def names(self):
        return [c['name'] for c in self.st.items]

    def key(self, name):
        action = mock.MagicMock()
        action.getId.return_value = getattr(self.gui, name)
        self.dlg.onAction(action)

    def test_rows_show_position_and_name_and_hide_the_unused(self):
        p = self.dlg.props
        self.assertEqual([p[f'r{i}.name'] for i in range(3)], ['1.  International', '2.  4K UHD', '3.  Family'])
        self.assertEqual(p['r3.name'], '')
        self.assertEqual((p['r0.top'], p['r1.top']), ('1', ''))           # first row: [up] off
        self.assertEqual((p['r2.bottom'], p['r1.bottom']), ('1', ''))     # last row: [down] off

    def test_opens_on_the_first_rows_down_button(self):
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 0)

    def test_down_moves_the_collection_at_once_and_focus_follows_it(self):
        self.dlg.onClick(self.mod.DOWN + 0)                               # International down
        self.assertEqual(self.names(), ['4K UHD', 'International', 'Family'])
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 1)               # its [down], on its new row
        self.assertEqual(self.dlg.props['r1.name'], '2.  International')
        self.dlg.onClick(self.mod.DOWN + 1)                               # again: the bottom row
        self.assertEqual(self.names(), ['4K UHD', 'Family', 'International'])
        self.assertEqual(self.dlg.focus, self.mod.UP + 2)                 # [down] is off there: [up]
        self.assertEqual((self.dlg.props['r2.bottom'], self.dlg.props['r1.bottom']), ('1', ''))

    def test_up_to_the_top_hands_focus_to_down(self):
        self.dlg.onClick(self.mod.UP + 2)                                 # Family up
        self.assertEqual(self.dlg.focus, self.mod.UP + 1)
        self.dlg.onClick(self.mod.UP + 1)
        self.assertEqual(self.names(), ['Family', 'International', '4K UHD'])
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 0)               # [up] is off in row 1

    def test_keys_move_focus_and_never_wrap(self):
        self.key('ACTION_MOVE_DOWN')
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 1)
        self.key('ACTION_MOVE_LEFT')
        self.assertEqual(self.dlg.focus, self.mod.UP + 1)
        self.key('ACTION_MOVE_UP')                                        # row 0 has no [up]: its [down]
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 0)
        self.key('ACTION_MOVE_UP')
        self.assertEqual(self.dlg.focus, self.mod.DOWN + 0)               # clamped at the top
        for _ in range(5):
            self.key('ACTION_MOVE_DOWN')
        self.assertEqual(self.dlg.focus, self.mod.DONE)
        self.key('ACTION_MOVE_DOWN')
        self.assertEqual(self.dlg.focus, self.mod.DONE)                   # clamped at the bottom

    def test_the_panel_is_sized_and_done_sits_under_the_last_row(self):
        self.dlg.getControl(self.mod.DONE).setPosition.assert_called_with(self.mod.MARGIN, self.mod.LIST_TOP + 3 * self.mod.ROW_H + self.mod.DONE_GAP)
        self.assertTrue(self.dlg.getControl(110).setHeight.called)

    def test_done_and_back_close_and_report_the_change(self):
        self.assertFalse(self.dlg.changed)
        self.dlg.onClick(self.mod.DOWN + 0)
        self.assertTrue(self.dlg.changed)
        self.dlg.onClick(self.mod.DONE)
        self.assertTrue(self.dlg.closed)
        self.dlg.closed = False
        self.key('ACTION_NAV_BACK')
        self.assertTrue(self.dlg.closed)

    def test_every_step_is_saved(self):
        self.dlg.onClick(self.mod.DOWN + 0)
        self.dlg.onClick(self.mod.DOWN + 1)
        self.assertEqual([c['name'] for c in C.Store(self.st.path).items], ['4K UHD', 'Family', 'International'])

    def test_clicks_elsewhere_do_nothing(self):
        self.dlg.onClick(12345)
        self.assertEqual(self.names(), ['International', '4K UHD', 'Family'])


class XmlTest(unittest.TestCase):
    PATH = os.path.join(HERE, '..', 'resources', 'skins', 'Default', '1080i', 'script-kscape-reorder.xml')

    def test_shipped_xml_is_the_generators(self):
        sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
        import gen_reorder_xml
        with open(self.PATH, encoding='utf-8') as f:
            self.assertEqual(f.read(), gen_reorder_xml.build())

    def test_layout_constants_match_the_dialog(self):
        sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
        import gen_reorder_xml as G
        with mock.patch.dict(sys.modules, {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}):
            sys.modules.pop('resources.lib.reorderdialog', None)
            mod = importlib.import_module('resources.lib.reorderdialog')
            sys.modules.pop('resources.lib.reorderdialog', None)
        self.assertEqual((mod.LIST_TOP, mod.ROW_H), (G.LIST_TOP, G.ROW_H))
        self.assertEqual((mod.MARGIN, mod.DONE_GAP, mod.DONE_H, mod.BOTTOM_PAD), (G.MARGIN, G.DONE_GAP, G.DONE_H, G.BOTTOM_PAD))
        self.assertEqual((mod.NAME, mod.UP, mod.DOWN, mod.DONE), (G.NAME, G.UP, G.DOWN, G.DONE))

    def test_no_logo_in_the_header(self):
        with open(self.PATH, encoding='utf-8') as f:
            xml = f.read()
        self.assertNotIn('kscape-logo.png', xml)
        self.assertIn('Window.Property(title)', xml)
        self.assertIn('Window.Property(hint)', xml)

    def test_edges_and_margins_line_up(self):
        import gen_reorder_xml as G
        self.assertEqual(G.DOWN_X + G.BTN_W, G.PANEL_W - G.MARGIN)            # arrows end at the right margin
        self.assertEqual(G.UP_X + G.BTN_W + G.BTN_GAP, G.DOWN_X)               # even gap between the two
        self.assertGreater(G.BTN_H, 0)
        self.assertLessEqual(G.BTN_H, G.ROW_H)

    def test_ids_match_the_dialog(self):
        import xml.etree.ElementTree as ET
        ids = {c.get('id') for c in ET.parse(self.PATH).getroot().iter('control')}
        self.assertEqual(C.REORDER_ROWS, 12)
        for i in range(C.REORDER_ROWS):
            for base in (400, 500, 600):
                self.assertIn(str(base + i), ids)
        self.assertIn('700', ids)

    def test_nav_points_at_itself_so_python_owns_focus(self):
        import xml.etree.ElementTree as ET
        for c in ET.parse(self.PATH).getroot().iter('control'):
            if c.get('type') == 'button':
                for edge in ('onup', 'ondown', 'onleft', 'onright'):
                    self.assertEqual(c.findtext(edge), c.get('id'), (c.get('id'), edge))


class MenuAndStringsTest(unittest.TestCase):
    def test_strings_in_both_languages(self):
        for lang in ('en_gb', 'fr_fr'):
            with open(os.path.join(HERE, '..', 'resources', 'language', f'resource.language.{lang}', 'strings.po')) as f:
                po = f.read()
            for i in range(32601, 32609):
                self.assertIn(f'msgctxt "#{i}"', po, (lang, i))

    def test_menu_entry_is_wired(self):
        with open(os.path.join(HERE, '..', 'resources', 'lib', 'collectionwindow.py')) as f:
            src = f.read()
        self.assertIn("collectionui.can_reorder(self.store)", src)
        self.assertIn("choice == 'reorder'", src)
        after = src.split("choice == 'reorder'", 1)[1].split('elif', 1)[0]
        self.assertIn('self._refresh()', after)            # the tab bar in its new order at once


if __name__ == '__main__':
    unittest.main()
