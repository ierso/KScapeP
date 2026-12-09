"""Private "-local" badges (badges.py, tools/gen_local_badges.py): used when present, else the stock badge.
Run: python3 -m unittest discover -s tests"""
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from resources.lib import badges  # noqa: E402


def png(path, w, h):
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', w, h) + b'\x08\x06\x00\x00\x00')


class LocalBadgeTest(unittest.TestCase):
    def test_stock_badge_without_a_local_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(badges, 'MEDIA', d):
            self.assertEqual(badges.image('atmos'), 'kscape-badge-atmos.png')
            self.assertEqual(badges.width('atmos'), 151)

    def test_local_badge_wins_and_sets_the_width(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(badges, 'MEDIA', d):
            png(os.path.join(d, 'kscape-badge-atmos-local.png'), 408, 90)
            self.assertEqual(badges.image('atmos'), 'kscape-badge-atmos-local.png')
            self.assertEqual(badges.width('atmos'), 136)               # 408 / 3 at 30 px tall
            self.assertEqual(badges.width('atmos', 60), 272)
            self.assertEqual(badges.image('dts'), 'kscape-badge-dts.png')   # others untouched

    def test_a_broken_local_file_falls_back(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(badges, 'MEDIA', d):
            with open(os.path.join(d, 'kscape-badge-sdr-local.png'), 'wb') as f:
                f.write(b'not a png')
            self.assertEqual(badges.image('sdr'), 'kscape-badge-sdr.png')

    def test_unknown_keys_and_non_badges(self):
        self.assertEqual(badges.image('nope'), '')
        self.assertEqual(badges.width('nope'), 0)
        self.assertEqual(badges.image('tmdb'), 'kscape-tmdb.png')

    def test_every_stock_badge_file_exists(self):
        for key, (name, _w) in badges.IMAGES.items():
            self.assertTrue(os.path.exists(os.path.join(badges.MEDIA, name)), key)


class TintTest(unittest.TestCase):
    def test_local_resolution_badges_keep_their_own_colours(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(badges, 'MEDIA', d), \
                mock.patch.object(badges, 'theme_amber', return_value='FFF5A01A'):
            self.assertEqual(badges.res_tint('4K'), 'FFF5A01A')              # stock: the theme's amber
            png(os.path.join(d, 'kscape-badge-sd-local.png'), 100, 90)
            self.assertEqual(badges.res_tint('SD'), 'FFFFFFFF')
            self.assertEqual(badges.res_tint('1080p'), 'FFF5A01A')

    def test_local_4k_is_tinted_amber_like_the_hdr_tag(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(badges, 'MEDIA', d), \
                mock.patch.object(badges, 'theme_amber', return_value='FFF5A01A'):
            png(os.path.join(d, 'kscape-badge-4k-local.png'), 151, 90)
            self.assertEqual(badges.image('4K'), 'kscape-badge-4k-local.png')
            self.assertEqual(badges.res_tint('4K'), 'FFF5A01A')

    def test_amber_is_read_from_the_theme_file(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'Teal - Lime.xml'), 'w') as f:
                f.write('<colors><color name="kscape_amber">ffa6e22e</color></colors>')
            xbmc, xbmcvfs = mock.MagicMock(), mock.MagicMock()
            xbmc.getInfoLabel.return_value = 'Teal - Lime'
            xbmcvfs.translatePath.side_effect = lambda p: os.path.join(d, p.rsplit('/', 1)[1])
            with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcvfs': xbmcvfs}), mock.patch.dict(badges._amber, clear=True):
                self.assertEqual(badges.theme_amber(), 'FFA6E22E')
                xbmc.getInfoLabel.return_value = 'Missing'
                self.assertEqual(badges.theme_amber(), badges.AMBER_FALLBACK)


class QuietSdrTest(unittest.TestCase):
    def test_sdr_hidden_on_hd_only(self):
        with mock.patch.dict(sys.modules, {n: mock.MagicMock() for n in ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs')}):
            from resources.lib import details
        self.assertEqual(details.quiet_sdr('1080p', 'sdr'), '')
        self.assertEqual(details.quiet_sdr('720p', 'sdr'), '')
        self.assertEqual(details.quiet_sdr('4K', 'sdr'), 'sdr')
        self.assertEqual(details.quiet_sdr('1080p', 'hdr10'), 'hdr10')     # HD can be HDR: that still shows
        self.assertEqual(details.quiet_sdr('1080p', 'dolbyvision'), 'dolbyvision')


if __name__ == '__main__':
    unittest.main()
