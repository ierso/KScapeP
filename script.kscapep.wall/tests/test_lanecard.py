import unittest
from types import SimpleNamespace as NS

from resources.lib import lanecard as LC


def movie(n):
    return NS(poster=f'p{n}.jpg')


class CardsTest(unittest.TestCase):
    def test_names_and_covers_of_the_first_lanes(self):
        lanes = [('new', 'New', True), ('c1', '4K UHD', False), ('c2', 'International', False), ('c3', 'Family', False)]
        rows = [[(movie(1), None), (movie(2), None)], [(movie(3), 'k')], [], []]
        out = LC.cards('movies', lanes, rows)
        self.assertEqual(out['kscapep.card.movies.lane0.name'], 'New')
        self.assertEqual(out['kscapep.card.movies.lane1.name'], '4K UHD')
        self.assertEqual(out['kscapep.card.movies.lane2.name'], 'International')
        self.assertNotIn('kscapep.card.movies.lane3.name', out)          # the card shows three lanes
        self.assertEqual(out['kscapep.card.movies.lane0.1'], 'p2.jpg')
        self.assertEqual(out['kscapep.card.movies.lane0.2'], '')
        self.assertEqual(out['kscapep.card.movies.lane1.0'], 'p3.jpg')
        self.assertEqual(out['kscapep.card.movies.lane2.0'], '')         # an empty lane keeps its name only

    def test_every_property_is_set_so_stale_ones_clear(self):
        out = LC.cards('tv', [('new', 'New', True)], [[(movie(1), None)]])
        self.assertEqual(len(out), LC.LANES * (LC.COVERS + 1))
        self.assertEqual(out['kscapep.card.tv.lane1.name'], '')

    def test_covers_are_capped(self):
        rows = [[(movie(i), None) for i in range(40)]]
        out = LC.cards('movies', [('new', 'New', True)], rows)
        self.assertEqual(out[LC.prop('movies', 0, LC.COVERS - 1)], f'p{LC.COVERS - 1}.jpg')
        self.assertNotIn(LC.prop('movies', 0, LC.COVERS), out)


class WallTest(unittest.TestCase):
    def test_a_short_library_repeats_to_fill_the_wall(self):
        out = LC.wall('tv', [movie(1), movie(2), movie(3)])
        self.assertEqual(len(out), LC.WALL)
        self.assertEqual({v for v in out.values()}, {'p1.jpg', 'p2.jpg', 'p3.jpg'})
        self.assertEqual(out[LC.wall_prop('tv', 0)], out[LC.wall_prop('tv', 3)])

    def test_an_empty_library_sets_nothing_to_draw(self):
        self.assertEqual(set(LC.wall('tv', []).values()), {''})


if __name__ == '__main__':
    unittest.main()
