"""Unit tests for ranking and wall layout. Run: python3 -m unittest discover -s tests"""
import itertools
import math
import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from resources.lib import geometry as G  # noqa: E402
from resources.lib.model import Movie, badge_for, merge_duplicates  # noqa: E402
from resources.lib.ranking import rank_related, score  # noqa: E402
from resources.lib.wallmodel import (Wall, sort_items, _segment_hits_rect, camera_reveal, camera_target, cell_at, clip_outside,  # noqa: E402
                                     in_opening_view,  # noqa: E402
                                     detour, ease_out_back, ease_out_cubic, grid_rows)


def movie(i, title, year=2000, genres=(), directors=(), cast=(), setid=0, tags=()):
    return Movie(i, title, title.lower(), year, frozenset(genres), frozenset(directors),
                 tuple(cast), setid, frozenset(tags), f'poster{i}.jpg', '', 6000, 0.0)


ANCHOR = movie(1, 'Toy Story', 1995, ['Animation', 'Family'], ['John Lasseter'],
               ['Tom Hanks', 'Tim Allen'], setid=7)
SEQUEL = movie(2, 'Toy Story 2', 1999, ['Animation', 'Family'], ['John Lasseter'],
               ['Tom Hanks', 'Tim Allen'], setid=7)
SAME_DIRECTOR = movie(3, 'A Bug\'s Life', 1998, ['Animation'], ['John Lasseter'])
SHARED_STAR = movie(4, 'Cast Away', 2000, ['Drama'], ['Robert Zemeckis'], ['Tom Hanks'])
GENRE_ONLY = movie(5, 'Shrek', 2001, ['Animation', 'Family'], ['Andrew Adamson'])
UNRELATED = movie(6, 'Heat', 1965, ['Crime'], ['Michael Mann'], ['Al Pacino'])
LIBRARY = [ANCHOR, SEQUEL, SAME_DIRECTOR, SHARED_STAR, GENRE_ONLY, UNRELATED]


class RankingTest(unittest.TestCase):
    def test_order_follows_metadata(self):
        # Franchise > director > shared lead actor (20) > two broad shared genres (16) > nothing.
        ranked = [m.title for m in rank_related(ANCHOR, LIBRARY)]
        self.assertEqual(ranked, ['Toy Story 2', 'A Bug\'s Life', 'Cast Away', 'Shrek', 'Heat'])

    def test_anchor_excluded_and_unrelated_scores_zero(self):
        self.assertNotIn(ANCHOR, rank_related(ANCHOR, LIBRARY))
        self.assertEqual(score(ANCHOR, UNRELATED), 0.0)

    def test_deterministic_ties(self):
        twins = [movie(10 + i, f'Film {c}', 1970, ['Crime']) for i, c in enumerate('dcba')]
        order1 = [m.movieid for m in rank_related(ANCHOR, twins)]
        order2 = [m.movieid for m in rank_related(ANCHOR, list(reversed(twins)))]
        self.assertEqual(order1, order2)
        self.assertEqual(order1, [13, 12, 11, 10])      # sort title a, b, c, d

    def test_billing_weights_leads_higher(self):
        lead = movie(20, 'Lead', 1980, cast=['Tom Hanks'])
        cameo = movie(21, 'Cameo', 1980, cast=['A', 'B', 'C', 'D', 'E', 'F', 'G', 'Tom Hanks'])
        self.assertGreater(score(ANCHOR, lead), score(ANCHOR, cameo))


class BadgeTest(unittest.TestCase):
    def test_badges(self):
        self.assertEqual(badge_for({'video': [{'width': 3840, 'height': 2160, 'hdrtype': 'hdr10'}]}), 'HDR')
        self.assertEqual(badge_for({'video': [{'width': 3840, 'height': 1600, 'hdrtype': ''}]}), 'UHD')
        self.assertEqual(badge_for({'video': [{'width': 1920, 'height': 1080, 'hdrtype': ''}]}), '')
        self.assertEqual(badge_for(None), '')

    def test_from_jsonrpc(self):
        m = Movie.from_jsonrpc({'movieid': 5, 'title': 'X', 'year': 2001, 'genre': ['Drama'],
                                'cast': [{'name': 'B', 'order': 1}, {'name': 'A', 'order': 0}],
                                'art': {'thumb': 't.jpg'}, 'resume': {'position': 12.5},
                                'streamdetails': {'video': [{'width': 3840, 'hdrtype': 'dolbyvision'}]}})
        self.assertEqual((m.cast, m.poster, m.resume_position, m.badge), (('A', 'B'), 't.jpg', 12.5, 'HDR'))


class DuplicatesTest(unittest.TestCase):
    def copy(self, i, title, year=2017, resume=0.0, badge='', poster=True, uid=None, file=''):
        uid = f'tmdb:{title.casefold().replace(" ", "")}{year}' if uid is None else uid
        return Movie(i, title, title.lower(), year, frozenset(), frozenset(), (), 0, frozenset(),
                     f'p{i}' if poster else '', '', 6000, resume, badge, file=file, uid=uid)

    def test_keeps_one_per_film_in_order(self):
        a, b, c = self.copy(1, 'Alien'), self.copy(2, 'Wonder Woman'), self.copy(3, 'wonder  woman', uid='tmdb:wonderwoman2017')
        d = self.copy(4, 'Wonder Woman', year=1974)
        self.assertEqual([m.movieid for m in merge_duplicates([a, b, c, d])], [1, 2, 4])

    def test_titles_alone_never_merge(self):
        """Same title and year but no stable id (or different ids): two films, two covers."""
        a, b = self.copy(1, 'The Thing', 1982, uid=''), self.copy(2, 'The Thing', 1982, uid='')
        c, d = self.copy(3, 'Heat', 1995, uid='tmdb:949'), self.copy(4, 'Heat', 1995, uid='tmdb:1')
        self.assertEqual([m.movieid for m in merge_duplicates([a, b, c, d])], [1, 2, 3, 4])

    def test_editions_stay_apart_and_copies_become_versions(self):
        cut = self.copy(1, 'Blade Runner', 1982, file='/m/Blade Runner (1982) Directors Cut.mkv')
        final = self.copy(2, 'Blade Runner', 1982, file='/m/Blade Runner (1982) The Final Cut.mkv')
        uhd = self.copy(3, 'Blade Runner', 1982, file='/m/Blade Runner (1982) Directors Cut 2160p.mkv', badge='UHD')
        out = merge_duplicates([cut, final, uhd])
        self.assertEqual([m.movieid for m in out], [3, 2])          # the two director's cuts are one film
        self.assertEqual(sorted(v.movieid for v in out[0].versions), [1, 3])
        self.assertEqual(out[1].versions, ())

    def test_imax_and_3d_copies_are_versions_of_one_cover(self):
        base = 'smb://Skynet/Medias/movies/'
        files = ('Shang-Chi-and-the-Legend-of-the-Ten-Rings.iso',
                 'Shang-Chi.and.the.Legend.of.the.Ten.Rings.202.IMAX.mkv',
                 'Shang-Chi.and.the.Legend.of.the.Ten.Rings.2021.3D.iso')
        copies = [self.copy(i, 'Shang-Chi and the Legend of the Ten Rings', 2021, uid='tmdb:566525', file=base + f)
                  for i, f in enumerate(files, 1036)]
        out = merge_duplicates(copies)
        self.assertEqual(len(out), 1)
        self.assertEqual(sorted(v.movieid for v in out[0].versions), [1036, 1037, 1038])

    def test_prefers_resume_then_quality_then_poster(self):
        plain, uhd, hdr = self.copy(1, 'X'), self.copy(2, 'X', badge='UHD'), self.copy(3, 'X', badge='HDR')
        self.assertEqual(merge_duplicates([plain, uhd, hdr])[0].movieid, 3)
        watched = self.copy(4, 'X', resume=600.0)
        self.assertEqual(merge_duplicates([hdr, watched])[0].movieid, 4)
        no_art = self.copy(5, 'Y', poster=False)
        self.assertEqual(merge_duplicates([no_art, self.copy(6, 'Y')])[0].movieid, 6)


class WallTest(unittest.TestCase):
    def make_wall(self, n=40, rows=4):
        return Wall.column_major([movie(100 + i, f'M{i:03d}') for i in range(n)], rows)

    def test_column_major_layout(self):
        w = self.make_wall(10, rows=4)
        self.assertEqual((w.rows, w.cols), (4, 3))
        self.assertEqual(w.at(0, 0).title, 'M000')
        self.assertEqual(w.at(0, 3).title, 'M003')
        self.assertEqual(w.at(1, 0).title, 'M004')
        self.assertIsNone(w.at(2, 3))                    # padding cell
        self.assertEqual(w.cell_of(104), (1, 0))

    def test_grid_rows_bounds(self):
        self.assertEqual(grid_rows(0), G.WALL_MIN_ROWS)
        self.assertEqual(grid_rows(384), 11 if G.WALL_MAX_ROWS >= 11 else G.WALL_MAX_ROWS)
        self.assertEqual(grid_rows(100000), G.WALL_MAX_ROWS)

    def test_arrangement_keeps_anchor_and_clusters_ranked(self):
        w = self.make_wall(40, rows=4)
        anchor_cell = (5, 1)
        anchor = w.at(*anchor_cell)
        ranked = [m for m in w.movies() if m is not anchor]
        new = w.arranged_around(anchor_cell, ranked)
        self.assertIs(new.at(*anchor_cell), anchor)
        self.assertCountEqual([m.movieid for m in new.movies()], [m.movieid for m in w.movies()])
        # The top-ranked movie lands in a cell adjacent to the anchor.
        c, r = new.cell_of(ranked[0].movieid)
        self.assertLessEqual(max(abs(c - 5), abs(r - 1)), 1)
        # Ranks are placed in non-decreasing distance from the anchor.
        dists = [math.hypot((new.cell_of(m.movieid)[0] - 5) * G.PITCH_X,
                            (new.cell_of(m.movieid)[1] - 1) * G.PITCH_Y) for m in ranked]
        self.assertEqual(dists, sorted(dists))

    def test_blocked_cells_receive_lower_ranks(self):
        w = self.make_wall(40, rows=4)
        anchor = w.at(5, 1)
        ranked = [m for m in w.movies() if m is not anchor]
        blocked = [(4, 1), (3, 1), (2, 1)]
        new = w.arranged_around((5, 1), ranked, blocked=blocked)
        self.assertNotIn(new.cell_of(ranked[0].movieid), blocked)

    def test_camera_centres_and_clamps(self):
        w = self.make_wall(400, rows=8)
        cx, cy = camera_target(w, (20, 4))
        self.assertAlmostEqual(cx + G.SCREEN_W / 2, 20 * G.PITCH_X + G.COVER_W / 2, delta=1)
        lx, ly = camera_target(w, (0, 0))
        self.assertEqual((lx, ly), (round(-G.PITCH_X * 0.5), -(G.PITCH_Y - G.COVER_H)))

    def test_opening_view_keeps_first_row_whole(self):
        w = self.make_wall(400, rows=8)
        _, cy = camera_target(w, (3, 2), pin_top=True)
        self.assertEqual(cy, -(G.PITCH_Y - G.COVER_H))         # first row whole, under the gutter
        self.assertTrue(in_opening_view(w, (3, 2)))
        self.assertFalse(in_opening_view(w, (3, 3)))

    def test_top_row_is_never_cut(self):
        """Down the wall the camera moves by whole rows: the top row on screen is always whole."""
        w = self.make_wall(400, rows=8)
        margin = G.PITCH_Y - G.COVER_H
        cam = camera_target(w, (0, 0), pin_top=True)
        for row in list(range(8)) + list(range(7, -1, -1)):
            cam = camera_target(w, (5, row), cam)
            self.assertEqual((cam[1] + margin) % G.PITCH_Y, 0)            # a row starts at the margin
            top = (cam[1] + margin) // G.PITCH_Y
            self.assertTrue(top <= row <= top + 2, (row, top))             # focused row is whole
        self.assertEqual(camera_target(w, (5, 7), None)[1], 5 * G.PITCH_Y - margin)   # last rows
        self.assertEqual(camera_target(w, (5, 2), None)[1], 1 * G.PITCH_Y - margin)   # centred row

    def test_row_major_reads_left_to_right(self):
        """KScapeP: the wall fills a row before the next one; only the last row is partial."""
        w = Wall.row_major([movie(100 + i, f'M{i:03d}') for i in range(10)], rows=3)
        self.assertEqual((w.rows, w.cols), (3, 4))
        self.assertEqual([w.at(c, 0).title for c in range(4)], ['M000', 'M001', 'M002', 'M003'])
        self.assertEqual(w.at(0, 1).title, 'M004')
        self.assertEqual([m.title if m else None for m in (w.at(c, 2) for c in range(4))],
                         ['M008', 'M009', None, None])
        self.assertEqual(w.cell_of(109), (1, 2))

    def test_sort_items(self):
        a = replace(movie(1, 'Alpha', 2010), dateadded='2026-01-05 10:00:00', premiered='2010-06-01')
        b = replace(movie(2, 'Bravo', 2024), dateadded='2025-12-01 09:00:00')
        c = replace(movie(3, 'Charlie', 2010), dateadded='2026-03-01 08:00:00', premiered='2010-02-01')
        d = movie(4, 'Delta', 0)                                            # no dates at all
        lib = [a, b, c, d]
        self.assertEqual([m.title for m in sort_items(lib, 'title')], ['Alpha', 'Bravo', 'Charlie', 'Delta'])
        self.assertEqual([m.title for m in sort_items(lib, 'released')], ['Bravo', 'Alpha', 'Charlie', 'Delta'])
        self.assertEqual([m.title for m in sort_items(lib, 'added')], ['Charlie', 'Alpha', 'Bravo', 'Delta'])
        same = [movie(5, 'Echo', 2000), movie(6, 'Foxtrot', 2000)]           # ties keep title order
        self.assertEqual([m.title for m in sort_items(same, 'released')], ['Echo', 'Foxtrot'])

    def test_new_row_is_centred_one_row_per_press(self):
        """KScapeP: down and up the wall, each press scrolls one row and keeps the frame on the
        middle row (clamped at the wall's first and last rows)."""
        w = self.make_wall(400, rows=8)
        margin = G.PITCH_Y - G.COVER_H
        cam = camera_target(w, (5, 0), pin_top=True)
        tops = []
        for row in list(range(1, 8)) + list(range(6, -1, -1)):
            cam = camera_target(w, (5, row), cam, centre_row=True)
            self.assertEqual((cam[1] + margin) % G.PITCH_Y, 0)
            tops.append((cam[1] + margin) // G.PITCH_Y)
        self.assertEqual(tops, [0, 1, 2, 3, 4, 5, 5, 5, 4, 3, 2, 1, 0, 0])
        steps = [abs(b - a) for a, b in itertools.pairwise(tops)]
        self.assertLessEqual(max(steps), 1)                                 # never two rows at once

    def test_moving_across_keeps_the_rows(self):
        w = self.make_wall(400, rows=8)
        cam = camera_target(w, (3, 2), pin_top=True)
        self.assertEqual(camera_target(w, (4, 2), cam)[1], cam[1])

    def test_reveal_moves_the_wall_only_as_far_as_needed(self):
        w = self.make_wall(400, rows=8)
        lay = G.POSTER
        cam = camera_target(w, (10, 1), pin_top=True)
        self.assertEqual(camera_reveal(w, (10, 1), cam), cam)               # on screen: stays put
        vis = cam[0] + 960
        col = int(vis // lay.pitch_x)
        self.assertEqual(camera_reveal(w, (col, 1), cam), cam)              # mid screen
        edge = int((cam[0] + G.SCREEN_W) // lay.pitch_x)                    # cut off at the right
        rx, ry = camera_reveal(w, (edge, 1), cam)
        self.assertGreater(rx, cam[0])
        self.assertLess(rx - cam[0], lay.pitch_x + 2 * lay.frame)          # about one cover over
        self.assertEqual(ry, cam[1])
        self.assertGreaterEqual(edge * lay.pitch_x + lay.cover_w + G.fx(lay), 0)
        self.assertLessEqual(edge * lay.pitch_x + lay.cover_w + G.fx(lay) - rx, G.SCREEN_W)   # whole now

    def test_cell_at_finds_cover_under_pointer(self):
        lay = G.POSTER
        cam = (-100, -50)
        self.assertEqual(cell_at(lay, cam, 100 + 10, 50 + 10), (0, 0))
        self.assertEqual(cell_at(lay, cam, 100 + lay.pitch_x + 5, 50 + lay.pitch_y + 5), (1, 1))
        self.assertIsNone(cell_at(lay, cam, 100 + lay.cover_w + 5, 50 + 10))    # gutter
        self.assertIsNone(cell_at(lay, cam, 10, 10))                              # before the wall

    def test_small_wall_is_centred(self):
        w = self.make_wall(3, rows=3)
        cx, _ = camera_target(w, (0, 0))
        self.assertLess(cx, 0)

    def test_clip_outside(self):
        rect = (0, 0, 1920, 1080)
        self.assertEqual(clip_outside((100, 100), (500, 500), rect, 50), (500, 500))
        x, y = clip_outside((960, 540), (9000, 540), rect, 100)
        self.assertAlmostEqual(x, 2020)
        self.assertAlmostEqual(y, 540)

    def test_detour_steers_round_the_selected_cover(self):
        keep_out, size = (400, 400, 600, 700), (100, 150)
        grown = (300, 250, 600, 700)
        self.assertEqual(detour((0, 0), (1000, 0), keep_out, size, 20), [])           # clear already
        for start, end in (((0, 500), (1000, 500)), ((450, 0), (450, 1000)), ((0, 300), (700, 800))):
            route = [start] + detour(start, end, keep_out, size, 20) + [end]
            self.assertGreater(len(route), 2)
            for a, b in zip(route, route[1:]):
                self.assertFalse(_segment_hits_rect(a, b, grown), (start, end, route))

    def test_ease(self):
        self.assertEqual(ease_out_cubic(0), 0)
        self.assertEqual(ease_out_cubic(1), 1)
        self.assertGreater(ease_out_cubic(0.5), 0.5)
        self.assertAlmostEqual(ease_out_back(0), 0)
        self.assertAlmostEqual(ease_out_back(1), 1)
        self.assertGreater(max(ease_out_back(i / 100) for i in range(101)), 1.05)   # overshoots


class MainMoviesExclusionTest(unittest.TestCase):
    """WallWindow._base: Hide from Main Movies applies to the library's own wall only."""

    def setUp(self):
        import importlib
        import tempfile
        from types import SimpleNamespace
        from unittest import mock
        from resources.lib import collectionmodel as C
        from resources.lib import smartplaylist as SP
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        mods['xbmcgui'].WindowXML = type('WindowXML', (), {})
        mods['xbmcvfs'].translatePath.return_value = tempfile.gettempdir() + '/'
        patch = mock.patch.dict(sys.modules, mods)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ('window', 'collectionui'):
            sys.modules.pop(f'resources.lib.{name}', None)
            self.addCleanup(sys.modules.pop, f'resources.lib.{name}', None)
        self.W = importlib.import_module('resources.lib.window')
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = C.Store(os.path.join(self.dir.name, 'c.json'))
        self.family = self.store.create_smart('Family', 'special://videoplaylists/Family.xsp')
        self.store.set_excluded(self.family, True)
        kind = mock.MagicMock()
        kind.name = 'movies'
        kind.visible = merge_duplicates
        self.ns = SimpleNamespace(kind=kind, store=self.store, collection=None, movie_set=None, favourites_only=False,
                                  nested=False, new_days=30, favs=mock.MagicMock())
        self.ns._is_main = lambda: self.W.WallWindow._is_main(self.ns)

        def film(i, title, file):
            return Movie(i, title, title.lower(), 2000, frozenset(), frozenset(), (), 0, frozenset(), f'p{i}', '', 6000,
                         0.0, file=file, uid=f'tmdb:{title.lower()}')
        self.items = [film(1, 'Akira', '/m/akira.mkv'), film(2, 'Bambi', '/m/kids/bambi.mkv'),
                      film(3, 'Casino', '/m/casino.mkv'), film(4, 'Casino', '/m/kids/casino.mkv')]
        self.ids = mock.patch.object(SP, 'item_ids', return_value=[2, 4])
        self.ids.start()
        self.addCleanup(self.ids.stop)

    def base(self):
        return [m.title for m in self.W.WallWindow._base(self.ns, self.items)]

    def test_main_wall_leaves_out_the_excluded_collection(self):
        self.assertEqual(self.base(), ['Akira', 'Casino'])

    def test_a_copy_elsewhere_keeps_the_film_on_the_wall(self):
        shown = self.W.WallWindow._base(self.ns, self.items)
        self.assertEqual([m.key for m in shown if m.title == 'Casino'], [3])      # the kids copy is gone, not the film

    def test_turning_it_off_brings_the_titles_back(self):
        self.store.set_excluded(self.family, False)
        self.assertEqual(self.base(), ['Akira', 'Bambi', 'Casino'])

    def test_a_collection_wall_still_lists_its_members(self):
        from unittest import mock
        from resources.lib import smartplaylist as SP
        self.ns.collection = self.family
        with mock.patch.object(SP, 'title_order', return_value=None):
            self.assertEqual(self.base(), ['Bambi', 'Casino'])

    def test_explore_wall_movie_set_and_favourites_are_not_filtered(self):
        self.ns.nested = True                                       # opened by Explore from another view
        self.assertEqual(self.base(), ['Akira', 'Bambi', 'Casino'])
        self.ns.nested, self.ns.favourites_only = False, True
        self.ns.favs.contains.return_value = True
        self.assertEqual(self.base(), ['Akira', 'Bambi', 'Casino'])

    def test_search_and_explore_read_the_whole_library(self):
        """The list view's Search library and Explore options are kind.visible(all_movies), never _base."""
        self.assertEqual(sorted(m.key for m in self.ns.kind.visible(self.items)), [1, 2, 3])

    def test_a_missing_playlist_leaves_the_wall_whole(self):
        self.ids.stop()
        from unittest import mock
        from resources.lib import smartplaylist as SP
        with mock.patch.object(SP, '_default_read', return_value=''), \
                mock.patch.object(SP, '_default_rpc', side_effect=AssertionError('not asked')):
            SP.invalidate()
            self.assertEqual(self.base(), ['Akira', 'Bambi', 'Casino'])
        self.ids.start()


if __name__ == '__main__':
    unittest.main()
