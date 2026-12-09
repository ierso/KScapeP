"""Smart Playlist collections: discovery, evaluation through Kodi, persistence beside manual
collections, and the UI choices. Run: python3 -m unittest discover -s tests"""
import importlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from resources.lib import collectionmodel as C  # noqa: E402
from resources.lib import smartplaylist as SP  # noqa: E402
from resources.lib.model import Movie  # noqa: E402

XSP = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?><smartplaylist type="%s"><name>%s</name><match>all</match></smartplaylist>'
DIR = 'special://videoplaylists/'
FILES = {
    DIR + 'World.xsp': XSP % ('movies', 'World'),
    DIR + 'all.xsp': XSP % ('movies', 'Everything'),
    DIR + 'Shows.xsp': XSP % ('tvshows', 'Shows'),
    DIR + 'broken.xsp': 'not xml at all',
    DIR + 'Unnamed.xsp': '<smartplaylist type="movies"><match>all</match></smartplaylist>',
}


def names(directory):
    return [p.rsplit('/', 1)[1] for p in FILES if p.startswith(directory)]


def fake_rpc(listing=None, items=None):
    calls = []

    def rpc(method, params):
        calls.append((method, params['directory']))
        if params['directory'] == DIR:
            return {'files': listing if listing is not None else [{'file': p, 'label': p.rsplit('/', 1)[1], 'filetype': 'file'} for p in FILES]}
        return {'files': (items or {}).get(params['directory'], [])}
    rpc.calls = calls
    return rpc


def read(path):
    return FILES.get(path, '')


def movie(i, title, year=2000):
    return Movie(i, title, title.lower(), year, frozenset(), frozenset(), (), 0, frozenset(), f'p{i}', '', 6000,
                 0.0, file=f'/m/{i}.mkv', uid=f'tmdb:{title.lower()}{year}')


class DiscoverTest(unittest.TestCase):
    def test_lists_the_video_playlists_of_the_kind_by_name(self):
        out = SP.discover('movies', fake_rpc(), read, names)
        self.assertEqual(out, [('Everything', DIR + 'all.xsp'), ('Unnamed', DIR + 'Unnamed.xsp'), ('World', DIR + 'World.xsp')])
        self.assertEqual(SP.discover('tv', fake_rpc(), read, names), [('Shows', DIR + 'Shows.xsp')])

    def test_music_has_none(self):
        self.assertEqual(SP.discover('music', fake_rpc(), read, names), [])
        self.assertFalse(SP.supports('music'))

    def test_no_folder_or_no_playlists_is_an_empty_list(self):
        self.assertEqual(SP.discover('movies', fake_rpc(listing=[]), read, lambda d: []), [])

    def test_ignores_files_that_are_not_playlists(self):
        listing = [{'file': DIR + 'notes.txt', 'filetype': 'file'}]
        self.assertEqual(SP.discover('movies', fake_rpc(listing=listing), read, lambda d: ['notes.txt']), [])

    def test_kodi_may_list_a_playlist_as_a_folder(self):
        """Kodi treats a smart playlist as a folder: filetype 'directory' and a trailing slash."""
        listing = [{'file': DIR + 'World.xsp/', 'filetype': 'directory', 'label': 'World'}]
        out = SP.discover('movies', fake_rpc(listing=listing), read, lambda d: [])
        self.assertEqual(out, [('World', DIR + 'World.xsp')])

    def test_the_folder_alone_is_enough(self):
        out = SP.discover('movies', fake_rpc(listing=[]), read, names)       # Kodi lists nothing
        self.assertEqual([n for n, _ in out], ['Everything', 'Unnamed', 'World'])

    def test_a_playlist_found_both_ways_is_listed_once(self):
        listing = [{'file': DIR + 'World.xsp/', 'filetype': 'directory'}]
        out = SP.discover('movies', fake_rpc(listing=listing), read, names)
        self.assertEqual([n for n, _ in out].count('World'), 1)

    def test_parse(self):
        self.assertEqual(SP.parse(XSP % ('movies', 'World')), ('movies', 'World'))
        self.assertEqual(SP.parse(''), ('', ''))
        self.assertEqual(SP.parse('<other/>'), ('', ''))


class ItemIdsTest(unittest.TestCase):
    def setUp(self):
        SP.invalidate()
        self.path = DIR + 'World.xsp'
        self.items = {self.path: [{'id': 7, 'type': 'movie'}, {'id': 3, 'type': 'movie'}, {'id': -1, 'type': 'movie'},
                                  {'id': 9, 'type': 'episode'}]}

    def test_ids_in_the_playlists_order(self):
        self.assertEqual(SP.item_ids(self.path, 'movies', fake_rpc(items=self.items), read), [7, 3])

    def test_missing_file_or_wrong_type_is_empty_without_asking_kodi(self):
        rpc = fake_rpc(items=self.items)
        self.assertEqual(SP.item_ids(DIR + 'gone.xsp', 'movies', rpc, read), [])
        self.assertEqual(SP.item_ids(DIR + 'Shows.xsp', 'movies', rpc, read), [])
        self.assertEqual(SP.item_ids('', 'movies', rpc, read), [])
        self.assertEqual(rpc.calls, [])

    def test_kept_briefly_and_dropped_when_the_library_changes(self):
        rpc = fake_rpc(items=self.items)
        SP.item_ids(self.path, 'movies', rpc, read, now=100.0)
        SP.item_ids(self.path, 'movies', rpc, read, now=101.0)
        self.assertEqual(len(rpc.calls), 1)
        SP.invalidate()
        SP.item_ids(self.path, 'movies', rpc, read, now=101.5)
        self.assertEqual(len(rpc.calls), 2)
        SP.item_ids(self.path, 'movies', rpc, read, now=101.5 + SP.TTL + 1)
        self.assertEqual(len(rpc.calls), 3)

    def test_new_media_shows_up_after_a_rescan(self):
        rpc = fake_rpc(items=self.items)
        self.assertEqual(SP.item_ids(self.path, 'movies', rpc, read, now=1.0), [7, 3])
        self.items[self.path].append({'id': 12, 'type': 'movie'})
        SP.invalidate()
        self.assertEqual(SP.item_ids(self.path, 'movies', rpc, read, now=2.0), [7, 3, 12])


def xsp_ordered(field, direction='ascending'):
    order = f'<order direction="{direction}">{field}</order>' if field else ''
    return f'<smartplaylist type="movies"><name>X</name><match>all</match>{order}</smartplaylist>'


class TitleOrderTest(unittest.TestCase):
    def test_which_playlists_are_in_title_order(self):
        self.assertEqual(SP.title_direction(xsp_ordered('sorttitle')), 'ascending')
        self.assertEqual(SP.title_direction(xsp_ordered('title', 'descending')), 'descending')
        self.assertEqual(SP.title_direction(xsp_ordered('')), 'ascending')           # none: the library's title order
        for field in ('year', 'rating', 'dateadded', 'random', 'playcount', 'lastplayed', 'originaltitle'):
            self.assertIsNone(SP.title_direction(xsp_ordered(field)), field)

    def test_parse_order(self):
        self.assertEqual(SP.parse_order(xsp_ordered('Year', 'Descending')), ('year', 'descending'))
        self.assertEqual(SP.parse_order('not xml'), ('', 'ascending'))

    def test_title_order_comes_with_the_evaluation(self):
        SP.invalidate()
        path = DIR + 'X.xsp'
        files = {path: xsp_ordered('year')}
        self.assertIsNone(SP.title_order(path, 'movies', fake_rpc(items={path: []}), files.get))
        SP.invalidate()
        files[path] = xsp_ordered('sorttitle')
        self.assertEqual(SP.title_order(path, 'movies', fake_rpc(items={path: []}), files.get), 'ascending')
        self.assertIsNone(SP.title_order('', 'movies'))
        SP.invalidate()


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'collections.json')

    def tearDown(self):
        self.dir.cleanup()

    def test_old_files_load_as_manual_collections(self):
        with open(self.path, 'w') as f:
            json.dump({'version': 1, 'next': 3, 'collections': [{'id': 'c1', 'name': 'Soon', 'members': ['/m/1.mkv']},
                                                                {'id': 'c2', 'name': 'Old', 'files': ['/m/2.mkv']}]}, f)
        st = C.Store(self.path)
        self.assertEqual([c['members'] for c in st.items], [['/m/1.mkv'], ['/m/2.mkv']])
        self.assertEqual(st.manual(), st.items)
        self.assertFalse(st.is_smart('c1'))

    def test_smart_collection_persists_beside_manual_ones(self):
        st = C.Store(self.path)
        manual = st.create('Soon')
        smart = st.create_smart('Global', DIR + 'World.xsp')
        st.add(manual, '/m/1.mkv')
        again = C.Store(self.path)
        self.assertEqual(again.smart(smart), DIR + 'World.xsp')
        self.assertTrue(again.is_smart(smart))
        self.assertEqual(again.smart(manual), '')
        self.assertEqual([c['id'] for c in again.manual()], [manual])
        self.assertEqual(again.get(smart)['name'], 'Global')

    def test_manual_edits_do_nothing_to_a_smart_collection(self):
        st = C.Store(self.path)
        smart = st.create_smart('Global', DIR + 'World.xsp')
        st.add(smart, '/m/1.mkv')
        st.reorder(smart, ['/m/1.mkv'])
        self.assertEqual(st.get(smart)['members'], [])
        self.assertFalse(st.contains(smart, ['/m/1.mkv']))
        st.remove(smart, ['/m/1.mkv'])
        self.assertEqual(st.get(smart)['members'], [])

    def test_rename_change_and_delete_keep_the_playlist_file_out_of_it(self):
        st = C.Store(self.path)
        smart = st.create_smart('World', DIR + 'World.xsp')
        st.rename(smart, 'Global')
        st.set_smart(smart, DIR + 'all.xsp')
        self.assertEqual((st.get(smart)['name'], st.smart(smart)), ('Global', DIR + 'all.xsp'))
        st.delete(smart)
        self.assertIsNone(st.get(smart))                     # only the collection entry; no file is touched here


class ResolveIdsTest(unittest.TestCase):
    def test_playlist_order_missing_ids_and_duplicates(self):
        a, b, c = movie(1, 'Akira'), movie(2, 'Brazil'), movie(3, 'Casino')
        dup = movie(4, 'Akira')                              # a second copy of Akira, merged on screen
        out = C.resolve_ids([3, 99, 4, 2, 1], [a, b, c, dup], [a, b, c])
        self.assertEqual([m.title for m, _ in out], ['Casino', 'Akira', 'Brazil'])
        self.assertTrue(all(k is None for _, k in out))      # nothing stored to reorder or remove

    def test_empty_playlist_is_an_empty_collection(self):
        self.assertEqual(C.resolve_ids([], [movie(1, 'Akira')], [movie(1, 'Akira')]), [])


class UiTest(unittest.TestCase):
    """collectionui against a fake Kodi: the New collection choices and what members() returns."""

    def setUp(self):
        SP.invalidate()
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        mods['xbmcaddon'].Addon.return_value.getLocalizedString.side_effect = lambda i: f'#{i}'
        mods['xbmcvfs'].translatePath.return_value = tempfile.gettempdir() + '/'
        self.patch = mock.patch.dict(sys.modules, mods)
        self.patch.start()
        sys.modules.pop('resources.lib.collectionui', None)
        self.ui = importlib.import_module('resources.lib.collectionui')
        self.dialog = mods['xbmcgui'].Dialog.return_value
        self.dir = tempfile.TemporaryDirectory()
        self.st = C.Store(os.path.join(self.dir.name, 'c.json'))
        self.kind = mock.MagicMock()
        self.kind.name = 'movies'
        self.playlists = mock.patch.object(SP, 'discover', return_value=[('World', DIR + 'World.xsp'), ('Kids', DIR + 'kids.xsp')])
        self.playlists.start()

    def tearDown(self):
        self.playlists.stop()
        self.patch.stop()
        sys.modules.pop('resources.lib.collectionui', None)
        self.dir.cleanup()

    def test_manual_choice_asks_for_a_name_as_before(self):
        self.dialog.select.return_value = 0
        self.dialog.input.return_value = 'Soon'
        cid = self.ui.create_collection(self.kind, self.st)
        self.assertEqual(self.st.get(cid)['name'], 'Soon')
        self.assertFalse(self.st.is_smart(cid))

    def test_smart_choice_prefills_the_playlists_name(self):
        self.dialog.select.side_effect = [1, 0]                # Smart Playlist, then World
        self.dialog.input.side_effect = lambda heading, default='', **kw: default
        cid = self.ui.create_collection(self.kind, self.st)
        self.assertEqual((self.st.get(cid)['name'], self.st.smart(cid)), ('World', DIR + 'World.xsp'))

    def test_smart_choice_can_be_renamed(self):
        self.dialog.select.side_effect = [1, 0]
        self.dialog.input.return_value = 'Global'
        cid = self.ui.create_collection(self.kind, self.st)
        self.assertEqual((self.st.get(cid)['name'], self.st.smart(cid)), ('Global', DIR + 'World.xsp'))

    def test_cancelling_anywhere_creates_nothing(self):
        for selects, name in (([-1], 'x'), ([1, -1], 'x'), ([1, 0], '')):
            self.dialog.select.side_effect = selects
            self.dialog.input.return_value = name
            self.assertIsNone(self.ui.create_collection(self.kind, self.st))
        self.assertEqual(self.st.items, [])

    def test_no_playlists_says_so(self):
        self.playlists.stop()
        with mock.patch.object(SP, 'discover', return_value=[]):
            self.dialog.select.return_value = 1
            self.assertIsNone(self.ui.create_collection(self.kind, self.st))
        self.dialog.ok.assert_called_once()
        self.playlists.start()

    def test_music_has_manual_collections_only(self):
        self.kind.name = 'music'
        self.dialog.input.return_value = 'Mix'
        self.assertEqual(self.st.get(self.ui.create_collection(self.kind, self.st))['name'], 'Mix')
        self.dialog.select.assert_not_called()

    def test_change_playlist(self):
        cid = self.st.create_smart('Global', DIR + 'World.xsp')
        self.dialog.select.return_value = 1                    # Kids
        self.assertTrue(self.ui.change_playlist(self.kind, self.st, cid))
        self.assertEqual(self.st.smart(cid), DIR + 'kids.xsp')
        self.dialog.select.return_value = 1
        self.assertFalse(self.ui.change_playlist(self.kind, self.st, cid))      # same one again

    def test_members_come_from_the_playlist(self):
        cid = self.st.create_smart('Global', DIR + 'World.xsp')
        lib = [movie(1, 'Akira'), movie(2, 'Brazil'), movie(3, 'Casino')]
        with mock.patch.object(SP, 'item_ids', return_value=[3, 1]), mock.patch.object(SP, 'title_order', return_value=None):
            out = self.ui.members(cid, self.st, lib, lib, None, self.kind)
        self.assertEqual([m.title for m, _ in out], ['Casino', 'Akira'])        # the playlist's own order

    def members_in(self, order, ids):
        cid = self.st.create_smart('Global', DIR + 'World.xsp')
        lib = [movie(1, 'Akira'), movie(2, 'Brazil'), movie(3, "The 'Burbs"), movie(4, 'The Accountant'),
               movie(5, 'An Education'), movie(6, 'Casino')]
        with mock.patch.object(SP, 'item_ids', return_value=ids), mock.patch.object(SP, 'title_order', return_value=order):
            return [m.title for m, _ in self.ui.members(cid, self.st, lib, lib, None, self.kind)]

    def test_a_title_ordered_playlist_files_burbs_under_b(self):
        """Kodi puts The 'Burbs first; the Movies list files it under B, and so does the collection."""
        out = self.members_in('ascending', [3, 4, 1, 2, 5, 6])
        self.assertEqual(out, ['The Accountant', 'Akira', 'Brazil', "The 'Burbs", 'Casino', 'An Education'])
        self.assertLess(out.index('Akira'), out.index("The 'Burbs"))
        self.assertLess(out.index("The 'Burbs"), out.index('Casino'))

    def test_a_descending_title_playlist_reverses_it(self):
        out = self.members_in('descending', [1, 2, 3])
        self.assertEqual(out, ["The 'Burbs", 'Brazil', 'Akira'])

    def test_a_playlist_with_another_order_keeps_it(self):
        out = self.members_in(None, [3, 6, 1, 5])                    # e.g. by year, rating or random
        self.assertEqual(out, ["The 'Burbs", 'Casino', 'Akira', 'An Education'])

    def test_same_sort_as_the_movies_list(self):
        import importlib
        mods = {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}
        mods['xbmcgui'].WindowXML = type('WindowXML', (), {})
        lib = [movie(1, 'Akira'), movie(2, 'Brazil'), movie(3, "The 'Burbs"), movie(4, 'The Accountant'), movie(6, 'Casino')]
        with mock.patch.dict(sys.modules, mods):
            sys.modules.pop('resources.lib.window', None)
            W = importlib.import_module('resources.lib.window')
            sys.modules.pop('resources.lib.window', None)
            kind = mock.MagicMock()
            kind.name = 'movies'
            listing = [m.title for m in W.in_title_order(kind, lib)]
        collection = self.members_in('ascending', [3, 6, 1, 2, 4])
        self.assertEqual(collection, listing)

    def test_a_missing_playlist_gives_an_empty_collection(self):
        cid = self.st.create_smart('Gone', DIR + 'gone.xsp')
        lib = [movie(1, 'Akira')]
        with mock.patch.object(SP, '_default_read', return_value=''), \
                mock.patch.object(SP, '_default_rpc', side_effect=AssertionError('not asked')):
            self.assertEqual(self.ui.members(cid, self.st, lib, lib, None, self.kind), [])

    def test_excluded_keys_cover_every_copy_the_playlist_lists(self):
        kids = self.st.create_smart('Family', DIR + 'kids.xsp')
        self.st.create_smart('Global', DIR + 'World.xsp')              # not excluded: adds nothing
        self.st.set_excluded(kids, True)
        lib = [movie(1, 'Akira'), movie(2, 'Brazil'), movie(3, 'Casino'), movie(4, 'Brazil')]
        with mock.patch.object(SP, 'item_ids', return_value=[2, 4, 99]) as ids:
            self.assertEqual(self.ui.excluded_keys(self.kind, self.st, lib), {2, 4})
        ids.assert_called_once_with(DIR + 'kids.xsp', 'movies')

    def test_excluded_keys_with_nothing_excluded_asks_nothing(self):
        self.st.create_smart('Global', DIR + 'World.xsp')
        with mock.patch.object(SP, 'item_ids', side_effect=AssertionError('not asked')):
            self.assertEqual(self.ui.excluded_keys(self.kind, self.st, [movie(1, 'Akira')]), set())

    def test_excluded_keys_with_a_missing_or_empty_playlist_exclude_nothing(self):
        gone = self.st.create_smart('Gone', DIR + 'gone.xsp')
        empty = self.st.create_smart('Empty', DIR + 'empty.xsp')
        self.st.set_excluded(gone, True)
        self.st.set_excluded(empty, True)
        lib = [movie(1, 'Akira')]
        with mock.patch.object(SP, '_default_read', return_value=''), \
                mock.patch.object(SP, '_default_rpc', side_effect=AssertionError('not asked')):
            self.assertEqual(self.ui.excluded_keys(self.kind, self.st, lib), set())
        with mock.patch.object(SP, 'item_ids', return_value=[]):
            self.assertEqual(self.ui.excluded_keys(self.kind, self.st, lib), set())

    def test_excluded_manual_collection_uses_its_members(self):
        soon = self.st.create('Soon')
        a, b = movie(1, 'Akira'), movie(2, 'Brazil')
        self.st.add(soon, C.member_key(b))
        self.st.set_excluded(soon, True)
        self.assertEqual(self.ui.excluded_keys(self.kind, self.st, [a, b]), {2})

    def test_excluded_keys_use_the_kind_for_the_playlist(self):
        self.kind.name = 'tv'
        cid = self.st.create_smart('Kids shows', DIR + 'Shows.xsp')
        self.st.set_excluded(cid, True)
        with mock.patch.object(SP, 'item_ids', return_value=[]) as ids:
            self.ui.excluded_keys(self.kind, self.st, [])
        ids.assert_called_once_with(DIR + 'Shows.xsp', 'tv')

    def test_add_to_collection_lists_manual_ones_only(self):
        manual = self.st.create('Soon')
        self.st.create_smart('Global', DIR + 'World.xsp')
        self.dialog.multiselect.return_value = [0]
        m = movie(1, 'Akira')
        self.assertTrue(self.ui.choose(m, [C.member_key(m)], self.st))
        options = self.dialog.multiselect.call_args[0][1]
        self.assertEqual(len(options), 2)                      # Soon + New collection, not Global
        self.assertEqual(self.st.get(manual)['members'], [C.member_key(m)])


if __name__ == '__main__':
    unittest.main()
