"""Make KScapeP's local (private, git-ignored) badge images from SVG files.

Usage: python3 tools/gen_local_badges.py [folder]     (default ~/Desktop/badges; macOS only)

Writes script.kscapep.wall/resources/skins/Default/media/kscape-badge-<key>-local.png, 90 px tall
(3 x the 1080p badge height, like tools/gen_badges.py), white-based where the SVG is, so the views
tint them with the theme's colours. resources/lib/badges.py uses a "-local" image when the file is
there and the stock badge otherwise, so a clone without them looks as before (*-local.png is in
.gitignore: these are for personal, non-commercial use and are never committed).

SVG -> PNG goes through macOS Quick Look (no extra packages): each file is drawn on black and on
white, and the transparency is recovered from the two.
"""
import os
import re
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
MEDIA = os.path.join(ROOT, 'script.kscapep.wall', 'resources', 'skins', 'Default', 'media')
SRC = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else '~/Desktop/badges')
HEIGHT = 90
CANVAS = 1600                                   # Quick Look draws into a square this big
# file stem -> badges.py keys it serves (hd is the one HD badge for both 1080p and 720p)
FILES = {'4k': ['4K'], 'hd': ['1080p', '720p'], 'sd': ['SD'], 'hdr10': ['hdr10'], 'sdr': ['sdr'],
         'dolbyvision': ['dolbyvision'], 'atmos': ['atmos']}
# Colours in the art that the views should tint instead (none needed so far; a baked amber gradient
# would be {'file': ('url(#linear-gradient)', '#FFFFFF')}).
TINTABLE = {}
# Art whose baked colour (the 4K badge's gold gradient) is turned white, its black lettering kept, so the
# views tint it with the theme's amber like the HDR tag and the stock 4K (badges.TINTED_LOCAL).
WHITEN = {'4k'}
WHITEN_AT = 140                                 # luminance from which a pixel counts as fully the art's colour


def whiten(img):
    """`img` with every colour pixel white and the dark lettering black, in between smoothly (edges stay soft)."""
    px = img.load()
    for yy in range(img.size[1]):
        for xx in range(img.size[0]):
            r, g, b, a = px[xx, yy]
            if a:
                v = min(255, round((0.299 * r + 0.587 * g + 0.114 * b) * 255 / WHITEN_AT))
                px[xx, yy] = (v, v, v, a)
    return img


def with_background(svg, colour):
    m = re.search(r'viewBox="([\d.\s-]+)"', svg)
    x, y, w, h = (float(v) for v in m.group(1).split())
    tag = re.search(r'<svg\b[^>]*>', svg)
    rect = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{colour}"/>'
    return svg[:tag.end()] + rect + svg[tag.end():], (w, h)


def draw(svg, workdir, name):
    path = os.path.join(workdir, name + '.svg')
    with open(path, 'w') as f:
        f.write(svg)
    subprocess.run(['qlmanage', '-t', '-s', str(CANVAS), '-o', workdir, path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return Image.open(path + '.png').convert('RGB')


def render(stem, svg, workdir):
    for old, new in [TINTABLE[stem]] if stem in TINTABLE else []:
        svg = svg.replace(old, new)
    on_black, (w, h) = with_background(svg, '#000000')
    on_white, _ = with_background(svg, '#FFFFFF')
    black, white = draw(on_black, workdir, stem + '-b'), draw(on_white, workdir, stem + '-w')
    ph = round(CANVAS * h / w)                  # the art fills the width, centred vertically
    box = (0, (CANVAS - ph) // 2, CANVAS, (CANVAS - ph) // 2 + ph)
    black, white = black.crop(box), white.crop(box)
    out = Image.new('RGBA', black.size)
    bp, wp, op = black.load(), white.load(), out.load()
    for yy in range(black.size[1]):
        for xx in range(black.size[0]):
            b, wh = bp[xx, yy], wp[xx, yy]
            alpha = 255 - max(wh[i] - b[i] for i in range(3))      # white - black = 255 * (1 - alpha)
            alpha = max(0, min(255, alpha))
            if alpha:
                op[xx, yy] = tuple(min(255, round(b[i] * 255 / alpha)) for i in range(3)) + (alpha,)
    out = out.resize((round(out.size[0] * HEIGHT / out.size[1]), HEIGHT), Image.LANCZOS)
    return whiten(out) if stem in WHITEN else out


def main():
    done = 0
    with tempfile.TemporaryDirectory() as tmp:
        for stem, keys in FILES.items():
            path = os.path.join(SRC, stem + '.svg')
            if not os.path.exists(path):
                print(f'skipped {stem}: not in {SRC}')
                continue
            with open(path) as f:
                img = render(stem, f.read(), tmp)
            for key in keys:
                out = os.path.join(MEDIA, f'kscape-badge-{key.lower()}-local.png')
                img.save(out)
                print(f'wrote {out} ({img.size[0]}x{img.size[1]})')
                done += 1
    print(f'{done} local badge(s)')


if __name__ == '__main__':
    main()
