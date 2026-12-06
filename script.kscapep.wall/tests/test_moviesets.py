"""Unit tests for Group by Collection (moviesets.py). Run: python3 -m unittest discover -s tests"""
import os
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from resources.lib import moviesets as MS  # noqa: E402
from resources.lib.model import Movie  # noqa: E402

COUNT = lambda n: f'{n} movies'


def movie(i, title, year, setid=0, setname='', genres=(), poster=None):
    return Movie(i, title, title.lower(), year, frozenset(genres), frozenset(), (), setid, frozenset(),
                 f'p{i}' if poster is None else poster, f'plot {i}', 6000, 0.0, setname=setname,
                 resolution='4K', file=f'/m/{i}.mkv')


class GroupTest(unittest.TestCase):
    def setUp(self):
        self.alien = movie(1, 'Alien', 1979, 7, 'Alien Collection', ['Horror'])
        self.aliens = movie(2, 'Aliens', 1986, 7, 'Alien Collection', ['Action'])
        self.brazil = movie(3, 'Brazil', 1985)
        self.empire = movie(4, 'The Empire Strikes Back', 1980, 9, 'Star Wars Collection')
        self.heat = movie(5, 'Heat', 1995)
        self.star = movie(6, 'Star Wars', 1977, 9, 'Star Wars Collection')
        self.zodiac = movie(7, 'Zodiac', 2007)
        self.lonely = movie(8, 'Only One', 2001, 12, 'Lonely Set')
        self.library = [self.alien, self.aliens, self.brazil, self.empire, self.heat, self.lonely,
                        self.star, self.zodiac]
        self.sets = {7: {'title': 'Alien Collection', 'poster': 'setposter', 'plot': ''},
                     9: {'title': 'Star Wars Collection', 'poster': '', 'plot': 'A galaxy far away.'}}

    def test_sets_become_one_cover_in_title_order(self):
        out = MS.group(self.library, self.sets, COUNT)
        self.assertEqual([m.title for m in out],
                         ['Alien Collection', 'Brazil', 'Heat', 'Only One', 'Star Wars Collection', 'Zodiac'])

    def test_set_of_one_stays_a_movie(self):
        out = MS.group(self.library, self.sets, COUNT)
        self.assertIn(self.lonely, out)
        self.assertFalse(MS.is_set(self.lonely))

    def test_cover_artwork_text_and_identity(self):
        out = {m.title: m for m in MS.group(self.library, self.sets, COUNT)}
        alien, wars = out['Alien Collection'], out['Star Wars Collection']
        self.assertTrue(MS.is_set(alien))
        self.assertEqual((MS.set_id(alien), alien.key), (7, -7))
        self.assertEqual(alien.poster, 'setposter')
        self.assertEqual(alien.plot, '2 movies · 1979–1986')
        self.assertEqual(alien.genres, {'Horror', 'Action'})
        self.assertEqual((alien.resolution, alien.file, alien.formats), ('', '', ()))
        self.assertEqual(wars.poster, 'p6')                 # no set art: its first movie's poster
        self.assertEqual(wars.plot, 'A galaxy far away.')

    def test_set_cover_dates_are_its_newest_movies(self):
        """KScapeP: the wall's date sorts place a set by its newest movie."""
        lib = [replace(self.alien, dateadded='2020-01-01 00:00:00', premiered='1979-05-25'),
               replace(self.aliens, dateadded='2026-02-01 00:00:00', premiered='1986-07-18'), self.heat]
        cover = next(m for m in MS.group(lib, self.sets, COUNT) if MS.is_set(m))
        self.assertEqual((cover.dateadded, cover.premiered, cover.year), ('2026-02-01 00:00:00', '1986-07-18', 1979))

    def test_members_oldest_first(self):
        self.assertEqual([m.movieid for m in MS.members_of(self.library, 9)], [6, 4])

    def test_nothing_to_group(self):
        plain = [self.brazil, self.heat]
        self.assertEqual(MS.group(plain, self.sets, COUNT), plain)

    def test_filtered_set_down_to_one_movie_is_not_grouped(self):
        out = MS.group([self.alien, self.brazil], self.sets, COUNT)
        self.assertEqual(out, [self.alien, self.brazil])


class ArticleOrderTest(unittest.TestCase):
    """Kodi's default sort tokens skip "The" only: its list holds every "A ..." title as one block
    under A. Grouped, the wall must still read A to Z with The, A and An ignored."""

    def kodi_order(self):
        """The library as Kodi lists it (see the cache: A Prophet, A Touch of Sin, The Accountant,
        Akira ...), with three sets of two."""
        titles = ['A Prophet', 'A Touch of Sin', 'An Education', 'The Accountant', 'Akira', 'Ali',
                  "The 'Burbs", 'Heat', 'Tenet', 'Top Gun', 'Top Gun: Maverick', 'Total Recall',
                  'Star Wars', 'The Empire Strikes Back', 'The Terminator', 'Terminator 2', 'Zodiac']
        sets = {'Top Gun': (30, 'Top Gun Collection'), 'Top Gun: Maverick': (30, 'Top Gun Collection'),
                'Star Wars': (31, 'Star Wars Collection'),
                'The Empire Strikes Back': (31, 'Star Wars Collection'),
                'The Terminator': (32, 'The Terminator Collection'),
                'Terminator 2': (32, 'The Terminator Collection')}
        return [movie(i, t, 1990 + i, *sets.get(t, (0, ''))) for i, t in enumerate(titles, 1)]

    def test_a_titles_sit_under_their_next_word(self):
        out = [m.title for m in MS.group(self.kodi_order(), {}, COUNT)]
        self.assertEqual(out, [
            "The 'Burbs", 'The Accountant', 'Akira', 'Ali', 'An Education', 'Heat', 'A Prophet',
            'Star Wars Collection', 'Tenet', 'The Terminator Collection', 'Top Gun Collection',
            'Total Recall', 'A Touch of Sin', 'Zodiac'])

    def test_the_accountant_is_ahead_of_akira_and_the_covers(self):
        out = [m.title for m in MS.group(self.kodi_order(), {}, COUNT)]
        self.assertLess(out.index('The Accountant'), out.index('Akira'))
        self.assertLess(out.index('The Accountant'), out.index('Star Wars Collection'))
        self.assertLess(out.index('Top Gun Collection'), out.index('A Touch of Sin'))
        self.assertLess(out.index('A Touch of Sin'), out.index('Zodiac'))

    def test_output_is_in_one_consistent_order(self):
        out = MS.group(self.kodi_order(), {}, COUNT)
        keys = [MS.order_key(m.sorttitle if MS.is_set(m) else MS.sort_key(m.sorttitle)) for m in out]
        self.assertEqual(keys, sorted(keys))

    def test_numbers_keep_their_value_order(self):
        lib = [movie(1, '10 Things', 1999), movie(2, '2 Fast 2 Furious', 2003), movie(3, 'Alien', 1979, 5, 'Alien Collection'),
               movie(4, 'Aliens', 1986, 5, 'Alien Collection')]
        out = [m.title for m in MS.group(lib, {}, COUNT)]
        self.assertEqual(out, ['2 Fast 2 Furious', '10 Things', 'Alien Collection'])

    def test_punctuation_leads_before_numbers_and_letters(self):
        lib = [movie(1, "The 'Burbs", 1989), movie(2, '13 Hours', 2016), movie(3, 'Akira', 1988),
               movie(4, 'Alien', 1979, 5, 'Alien Collection'), movie(5, 'Aliens', 1986, 5, 'Alien Collection')]
        out = [m.title for m in MS.group(lib, {}, COUNT)]
        self.assertEqual(out, ["The 'Burbs", '13 Hours', 'Akira', 'Alien Collection'])

    def test_equal_titles_keep_kodis_order(self):
        a, b = movie(1, 'The Thing', 1982), movie(2, 'Thing', 1951)
        lib = [a, b, movie(3, 'Alien', 1979, 5, 'Alien Collection'), movie(4, 'Aliens', 1986, 5, 'Alien Collection')]
        self.assertEqual([m.movieid for m in MS.group(lib, {}, COUNT) if not MS.is_set(m)], [1, 2])


if __name__ == '__main__':
    unittest.main()
