"""Collections as swimlanes (lanes.py, lanexml.py). Run: python3 -m unittest discover -s tests"""
import os
import re
import sys
import tempfile
import unittest
import xml.dom.minidom
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from resources.lib import collectionmodel as C  # noqa: E402
from resources.lib import display as D  # noqa: E402
from resources.lib import geometry as G  # noqa: E402
from resources.lib import lanes as K  # noqa: E402
from resources.lib import lanexml, wallxml  # noqa: E402


def film(title, year=0, added=''):
    return SimpleNamespace(title=title, sorttitle='', year=year, dateadded=added, key=title)


LAY = K.lane_layout(G.POSTER)


class StepTest(unittest.TestCase):
    COUNTS = [5, 3, 8]

    def test_right_on_the_last_cover_wraps_to_the_first(self):
        self.assertEqual(K.step((4, 0), 'right', self.COUNTS), (0, 0))

    def test_left_on_the_first_cover_wraps_to_the_last(self):
        self.assertEqual(K.step((0, 2), 'left', self.COUNTS), (7, 2))

    def test_along_the_lane(self):
        self.assertEqual(K.step((2, 0), 'right', self.COUNTS), (3, 0))
        self.assertEqual(K.step((2, 0), 'left', self.COUNTS), (1, 0))

    def test_a_single_cover_stays_put(self):
        self.assertEqual(K.step((0, 0), 'right', [1]), (0, 0))
        self.assertEqual(K.step((0, 0), 'left', [1]), (0, 0))

    def test_down_lands_on_the_first_cover_of_a_lane_not_yet_browsed(self):
        self.assertEqual(K.step((4, 0), 'down', self.COUNTS), (0, 1))
        self.assertEqual(K.step((2, 2), 'up', self.COUNTS), (0, 1))

    def test_up_and_down_return_to_the_cover_a_lane_was_left_on(self):
        memory = {0: 2, 1: 0}                     # lane 0 left on its third cover
        self.assertEqual(K.step((0, 1), 'up', self.COUNTS, memory), (2, 0))
        self.assertEqual(K.step((1, 2), 'up', self.COUNTS, {1: 2}), (2, 1))

    def test_a_remembered_cover_is_kept_in_range(self):
        self.assertEqual(K.step((0, 0), 'down', self.COUNTS, {1: 9}), (2, 1))

    def test_vertical_stops_at_the_first_and_last_lane(self):
        self.assertEqual(K.step((3, 0), 'up', self.COUNTS), (3, 0))
        self.assertEqual(K.step((3, 2), 'down', self.COUNTS), (3, 2))


class WrapTest(unittest.TestCase):
    def test_end_to_end_is_a_wrap(self):
        counts = [5, 5]
        self.assertTrue(K.wraps((4, 0), K.step((4, 0), 'right', counts)))
        self.assertTrue(K.wraps((0, 1), K.step((0, 1), 'left', counts)))

    def test_ordinary_moves_are_not(self):
        counts = [5, 5]
        self.assertFalse(K.wraps((2, 0), K.step((2, 0), 'right', counts)))
        self.assertFalse(K.wraps((0, 0), K.step((0, 0), 'down', counts)))
        self.assertFalse(K.wraps((1, 0), K.step((1, 0), 'left', counts)))

    def test_a_two_cover_lane_just_steps(self):
        self.assertFalse(K.wraps((1, 0), K.step((1, 0), 'right', [2])))


class CameraTest(unittest.TestCase):
    def test_first_cover_sits_at_the_side_margin(self):
        self.assertEqual(K.camera_x(LAY, 1.0, 30, 0), -K.side(LAY))
        self.assertEqual(K.camera_y(LAY, 2, 0), -K.TOP_PAD)

    def test_the_focused_cover_always_rests_at_the_first_position(self):
        for col in (0, 1, 5, 20, 39):
            x = K.cell_xy(LAY, col, 0)[0] - K.camera_x(LAY, 1.0, 40, col)
            self.assertEqual(x, K.side(LAY))                    # where cover 0 sits at the start

    def test_one_press_slides_the_lane_one_cover(self):
        self.assertEqual(K.camera_x(LAY, 1.0, 40, 6) - K.camera_x(LAY, 1.0, 40, 5), LAY.pitch_x)

    def test_covers_of_every_lane_line_up(self):
        # cover 1 of a lane, scrolled one press, lies where cover 0 of an unscrolled lane does
        scrolled = K.cell_xy(LAY, 1, 0)[0] - K.camera_x(LAY, 1.0, 30, 1)
        rest = K.cell_xy(LAY, 0, 1)[0] - K.camera_x(LAY, 1.0, 12, 0)
        self.assertEqual(scrolled, rest)

    def test_a_lane_camera_depends_on_its_own_cover_only(self):
        self.assertNotEqual(K.camera_x(LAY, 1.0, 30, 12), K.camera_x(LAY, 1.0, 30, 0))
        self.assertEqual(K.camera_x(LAY, 1.0, 30, 12), K.camera_x(LAY, 1.0, 30, 12))

    def test_the_lane_comes_to_the_top_and_the_last_ones_leave_no_gap(self):
        self.assertEqual(K.camera_y(LAY, 6, 1), K.lane_h(LAY) - K.TOP_PAD)
        last = K.camera_y(LAY, 6, 5)
        self.assertEqual(6 * K.lane_h(LAY) - K.LANE_GAP - last, LAY.view[3])

    def test_few_lanes_do_not_scroll(self):
        self.assertEqual(K.camera_y(LAY, 2, 1), -K.TOP_PAD)             # both lanes fit the view
        self.assertEqual(K.camera_y(LAY, 1, 0), -K.TOP_PAD)
        self.assertGreater(K.camera_y(LAY, 3, 1), -K.TOP_PAD)           # three do not: it scrolls

    def test_reveal_leaves_a_visible_cover_alone(self):
        x, y = K.camera_x(LAY, 1.0, 30, 0), K.camera_y(LAY, 2, 0)
        self.assertEqual(K.reveal(LAY, 1.0, [30, 30], (3, 0), x, y), (x, y))

    def test_reveal_shows_a_cut_off_cover_whole(self):
        x, y = K.camera_x(LAY, 1.0, 30, 0), K.camera_y(LAY, 2, 0)
        cx, _ = K.reveal(LAY, 1.0, [30, 30], (9, 0), x, y)
        self.assertLessEqual(K.cell_xy(LAY, 9, 0)[0] + LAY.cover_w + G.fx(LAY) - cx, LAY.view[2])


class CellAtTest(unittest.TestCase):
    COUNTS = [12, 4]
    XS = [0, 0]

    def test_finds_the_cover_under_a_point(self):
        x, y = K.cell_xy(LAY, 3, 1)
        self.assertEqual(K.cell_at(LAY, self.XS, 0, x + 5, y + 5, self.COUNTS), (3, 1))

    def test_gutters_names_and_past_the_end_are_nothing(self):
        x, y = K.cell_xy(LAY, 3, 0)
        self.assertIsNone(K.cell_at(LAY, self.XS, 0, x + LAY.cover_w + 5, y + 5, self.COUNTS))   # gutter
        self.assertIsNone(K.cell_at(LAY, self.XS, 0, x + 5, 10, self.COUNTS))                    # the name
        x, y = K.cell_xy(LAY, 6, 1)
        self.assertIsNone(K.cell_at(LAY, self.XS, 0, x + 5, y + 5, self.COUNTS))                 # lane 1 has 4

    def test_each_lane_has_its_own_camera(self):
        x0, y0 = K.cell_xy(LAY, 8, 0)
        x1, y1 = K.cell_xy(LAY, 2, 1)
        xs = [x0 - 100, 0]                              # lane 0 scrolled, lane 1 not
        self.assertEqual(K.cell_at(LAY, xs, 0, 105, y0 + 5, self.COUNTS), (8, 0))
        self.assertEqual(K.cell_at(LAY, xs, 0, x1 + 5, y1 + 5, self.COUNTS), (2, 1))

    def test_follows_the_stack_camera(self):
        x, y = K.cell_xy(LAY, 1, 1)
        self.assertEqual(K.cell_at(LAY, self.XS, 300, x + 5, y - 300 + 5, self.COUNTS), (1, 1))


class ItemAtTest(unittest.TestCase):
    ROWS = [[(film('A'), None), (film('B'), None)], []]
    EMPTY = [None, SimpleNamespace(key='empty')]

    def test_a_negative_column_is_nothing_not_the_last_cover(self):
        self.assertIsNone(K.item_at(self.ROWS, self.EMPTY, -1, 0))
        self.assertIsNone(K.item_at(self.ROWS, self.EMPTY, -1, 1))

    def test_covers_and_the_end_of_the_lane(self):
        self.assertEqual(K.item_at(self.ROWS, self.EMPTY, 1, 0).title, 'B')
        self.assertIsNone(K.item_at(self.ROWS, self.EMPTY, 2, 0))

    def test_an_empty_lane_has_its_one_card(self):
        self.assertIs(K.item_at(self.ROWS, self.EMPTY, 0, 1), self.EMPTY[1])
        self.assertIsNone(K.item_at(self.ROWS, self.EMPTY, 1, 1))


class LayoutTest(unittest.TestCase):
    def test_lane_layout_is_the_walls_cover_on_a_lane_pitch(self):
        self.assertEqual((LAY.cover_w, LAY.cover_h, LAY.pitch_x, LAY.frame),
                         (G.POSTER.cover_w, G.POSTER.cover_h, G.POSTER.pitch_x, G.POSTER.frame))
        self.assertEqual(LAY.pitch_y, K.lane_h(G.POSTER))

    def test_pool_covers_the_view_with_a_spare_lane_each_side(self):
        self.assertGreaterEqual(LAY.pool_rows, LAY.view[3] / K.lane_h(LAY) + 2 - 1)

    def test_names_sit_above_the_cover_and_its_frame(self):
        self.assertEqual(K.cover_top(LAY), K.HEAD_H + K.HEAD_GAP + LAY.frame)


class LaneGlideTest(unittest.TestCase):
    def test_glides_are_told_apart_by_name_in_one_property(self):
        with mock.patch.dict(sys.modules, {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}):
            from resources.lib.lanewindow import LaneGlide
        c0, c1, v = (LaneGlide(mock.MagicMock(), 'p', n).cond(7) for n in ('c0', 'c1', 'v'))
        self.assertEqual(c0, 'String.Contains(Window(Home).Property(p),.c0-7.)')
        self.assertNotEqual(c0, c1)
        self.assertIn('.v-7.', v)
        self.assertNotIn('|', c0)                    # '|' would be an OR in a condition


class SortTest(unittest.TestCase):
    ROWS = [(film('The Zebra', 1999, '2026-03-01 10:00:00'), 'z'), (film('Alpha', 2020, '2026-01-01 10:00:00'), 'a'),
            (film('Mid', 2010, '2026-02-01 10:00:00'), 'm')]

    def titles(self, key):
        return [r[0].title for r in K.ordered(self.ROWS, key)]

    def test_collection_order_is_as_given(self):
        self.assertEqual(self.titles('collection'), ['The Zebra', 'Alpha', 'Mid'])

    def test_alphabetical_ignores_the(self):
        self.assertEqual(self.titles('alpha'), ['Alpha', 'Mid', 'The Zebra'])

    def test_date_added_newest_first(self):
        self.assertEqual(self.titles('added'), ['The Zebra', 'Mid', 'Alpha'])

    def test_year_newest_first(self):
        self.assertEqual(self.titles('year'), ['Alpha', 'Mid', 'The Zebra'])

    def test_unknown_key_is_collection_order(self):
        self.assertEqual(self.titles('nonsense'), ['The Zebra', 'Alpha', 'Mid'])

    def test_every_sort_has_a_label(self):
        self.assertEqual(set(K.SORT_LABELS), set(K.SORTS))


class MovesTest(unittest.TestCase):
    def test_first_cannot_move_up_and_last_cannot_move_down(self):
        self.assertEqual(K.moves(0, 3), ['down'])
        self.assertEqual(K.moves(1, 3), ['up', 'down'])
        self.assertEqual(K.moves(2, 3), ['up'])
        self.assertEqual(K.moves(0, 1), [])


class StoreSortTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'c.json')
        self.store = C.Store(self.path)

    def tearDown(self):
        self.dir.cleanup()

    def test_default_is_collection_order(self):
        cid = self.store.create('Family')
        self.assertEqual(self.store.sort_of(cid), 'collection')

    def test_a_sort_survives_a_reload(self):
        cid = self.store.create('Family')
        self.store.set_sort(cid, 'year')
        self.store.set_sort('new', 'alpha')                     # built-in lanes sort too
        again = C.Store(self.path)
        self.assertEqual((again.sort_of(cid), again.sort_of('new')), ('year', 'alpha'))

    def test_back_to_collection_order_is_not_stored(self):
        cid = self.store.create('Family')
        self.store.set_sort(cid, 'year')
        self.store.set_sort(cid, 'collection')
        with open(self.path) as f:
            self.assertNotIn('sorts', f.read())

    def test_delete_forgets_the_sort(self):
        cid = self.store.create('Family')
        self.store.set_sort(cid, 'alpha')
        self.store.delete(cid)
        self.assertEqual(self.store.sorts, {})

    def test_old_files_load(self):
        with open(self.path, 'w') as f:
            f.write('{"version": 1, "next": 2, "collections": [{"id": "c1", "name": "A", "members": []}]}')
        self.assertEqual(C.Store(self.path).sort_of('c1'), 'collection')

    def test_move_swaps_places(self):
        a, b = self.store.create('A'), self.store.create('B')
        self.assertTrue(self.store.move(b, -1))
        self.assertEqual([c['id'] for c in self.store.items], [b, a])
        self.assertFalse(self.store.move(b, -1))                # already first


STAGES = {'16:9': (1920, 1080, 'auto'), 'ultrawide': (2560, 1080, 'auto'), 'cinemascope': (1920, 1080, '2.40')}


STAGES = {'16:9': (1920, 1080, 'auto'), 'ultrawide': (2560, 1080, 'auto'), 'cinemascope': (1920, 1080, '2.40')}


class XmlTest(unittest.TestCase):
    def build(self, base, stage_name):
        w, h, aspect = STAGES[stage_name]
        stage = D.stage(w, h, aspect, 'auto', 0, 0, 0, base.pitch_y)
        layout = G.adapt(base, stage)
        return layout, stage, lanexml.build(layout, stage.sx)

    def test_well_formed_with_unique_ids_on_every_screen(self):
        for base in (G.POSTER, G.SQUARE):
            for name in STAGES:
                layout, stage, text = self.build(base, name)
                xml.dom.minidom.parseString(text.encode())
                ids = re.findall(r'<control type="\w+" id="(\d+)"', text)
                self.assertEqual(len(ids), len(set(ids)), (base.name, name))
                lay = K.lane_layout(layout)
                for k in range(lay.pool_cols * lay.pool_rows):
                    self.assertIn(str(10000 + k), ids)
                for j in range(lay.pool_rows):
                    for first in (lanexml.HEAD_BASE, lanexml.CAM_BASE, lanexml.FRAME_BASE, lanexml.ROW_BASE):
                        self.assertIn(str(first + j), ids)
                for cid in ('900', '998', '1000', '1006', '1990'):
                    self.assertIn(cid, ids)
                # slot k of the pool reads item k of the data list, in whichever lane row it sits
                for k in (0, lay.pool_cols, lay.pool_cols * lay.pool_rows - 1):
                    self.assertIn(f'ListItemAbsolute({k})', text)

    def test_slots_are_the_walls(self):
        layout, _, text = self.build(G.POSTER, '16:9')
        lay = K.lane_layout(layout)
        one = wallxml.slot(10000, lay._replace(pool_rows=1))
        self.assertIn(one.split('\n', 2)[2][:400].split('\n', 1)[1], text)     # the first lane row's slots, as the wall draws them

    def test_every_lane_row_has_a_frame_shown_by_one_property(self):
        layout, _, text = self.build(G.POSTER, '16:9')
        lay = K.lane_layout(layout)
        for j in range(lay.pool_rows):
            self.assertIn(f'String.IsEqual(Window.Property(kscape.frame),{j})', text)

    def test_no_kodi_lists_to_scroll(self):
        _, _, text = self.build(G.POSTER, '16:9')
        self.assertEqual(text.count('<control type="list"'), 1)          # the slots' hidden data only

    def test_ultrawide_keeps_the_cover_shape(self):
        layout, stage, _ = self.build(G.POSTER, 'ultrawide')
        self.assertAlmostEqual(layout.cover_w * stage.sx / layout.cover_h, G.POSTER.cover_w / G.POSTER.cover_h, delta=0.01)

    def test_cinemascope_draws_inside_the_band(self):
        layout, stage, text = self.build(G.POSTER, 'cinemascope')
        vx, vy, vw, vh = layout.view
        self.assertEqual(layout.view, stage.view)
        self.assertLess(vh, G.SCREEN_H)
        self.assertIn(f'<top>{vy}</top>', text)
        self.assertIn(f'<height>{vh}</height>', text)
        self.assertGreaterEqual(text.count('Mask outside the band'), 2)

    def test_a_lane_fits_the_band(self):
        for name in STAGES:
            layout, stage, _ = self.build(G.POSTER, name)
            self.assertLessEqual(K.lane_h(layout), stage.view[3], name)


if __name__ == '__main__':
    unittest.main()


class VignetteTest(unittest.TestCase):
    def test_right_edge_vignette_until_last_cover_in_view(self):
        L = K.lane_layout(G.POSTER._replace(view=(0, 0, 1920, 1080)))
        far = (30 - 1) * L.pitch_x + L.cover_w - L.view[2]
        self.assertTrue(K.more_right(L, 30, K.camera_x(L, 1.0, 30, 0)))
        self.assertFalse(K.more_right(L, 30, K.camera_x(L, 1.0, 30, 29)))
        self.assertFalse(K.more_right(L, 3, K.camera_x(L, 1.0, 3, 0)))
        self.assertFalse(K.more_right(L, 0, 0))
        self.assertFalse(K.more_right(L, 30, far))
