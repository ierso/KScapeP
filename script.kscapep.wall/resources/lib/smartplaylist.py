"""Smart Playlist collections (KScapeP): a collection whose members are whatever one of Kodi's video
smart playlists (.xsp) lists. Kodi's own rule engine evaluates the playlist - rules, limit, order - so
the collection follows the library as it is scanned, with no bookkeeping here.

Playlists are found in Kodi's video playlist folder (special://videoplaylists/), never by a name or
path written in the add-on. A collection stores the playlist's path; the playlist file is never
changed or deleted from here.

The functions that talk to Kodi take `rpc` (library.rpc) and `read` (the text of a file, or '') so
they can be tested without it; the defaults are Kodi's.
"""
import re
import time
import xml.etree.ElementTree as ET

DIRECTORIES = ('special://videoplaylists/', 'special://profile/playlists/video/')
PLAYLIST_TYPE = {'movies': 'movies', 'tv': 'tvshows'}       # library kind -> smart playlist type
ITEM_TYPE = {'movies': 'movie', 'tv': 'tvshow'}
TTL = 5.0                                                   # seconds an evaluated playlist is kept

_cache = {}


def supports(kind_name):
    """Only movies and TV shows have video smart playlists to link."""
    return kind_name in PLAYLIST_TYPE


def _default_rpc(method, params):
    from .library import rpc
    return rpc(method, params)


def _default_read(path):
    import xbmcvfs
    try:
        f = xbmcvfs.File(path)
        try:
            return f.read()
        finally:
            f.close()
    except Exception:
        return ''


def parse(text):
    """(type, name) of a smart playlist's XML; ('', '') when it is not one."""
    try:
        root = ET.fromstring((text or '').strip().encode('utf-8') if isinstance(text, str) else text)
    except ET.ParseError:
        return '', ''
    if root.tag != 'smartplaylist':
        return '', ''
    return (root.get('type') or '').strip(), (root.findtext('name') or '').strip()


TITLE_FIELDS = ('', 'title', 'sorttitle')       # a playlist with no order, or ordered by title


def parse_order(text):
    """(field, direction) a smart playlist sorts by: ('', 'ascending') when it names no order."""
    try:
        root = ET.fromstring((text or '').strip().encode('utf-8') if isinstance(text, str) else text)
    except ET.ParseError:
        return '', 'ascending'
    order = root.find('order')
    if order is None:
        return '', 'ascending'
    return (order.text or '').strip().lower(), (order.get('direction') or 'ascending').strip().lower()


def title_direction(text):
    """'ascending' / 'descending' when the playlist is in title order (or names none, so the library's
    own title order), None when it sorts by anything else (year, rating, date added, random...): that
    order is the playlist's own and stays."""
    field, direction = parse_order(text)
    if field not in TITLE_FIELDS:
        return None
    return 'descending' if direction == 'descending' else 'ascending'


def stem(path):
    return re.sub(r'\.xsp$', '', path.rstrip('/').rsplit('/', 1)[-1], flags=re.I)


def _default_listdir(directory):
    """The file names in `directory` (empty when there is no such folder)."""
    import xbmcvfs
    try:
        return list(xbmcvfs.listdir(directory)[1])
    except Exception:
        return []


def candidates(directory, rpc, listdir):
    """Paths of the .xsp files in `directory`: from the folder itself and from Kodi's own listing
    (which treats a playlist as a folder, so either may be the one that names it)."""
    out = [directory.rstrip('/') + '/' + name for name in listdir(directory) if name.lower().endswith('.xsp')]
    for f in rpc('Files.GetDirectory', {'directory': directory, 'media': 'video'}).get('files') or []:
        path = (f.get('file') or '').rstrip('/')
        if path.lower().endswith('.xsp'):
            out.append(path)
    return out


def discover(kind_name, rpc=None, read=None, listdir=None):
    """[(name, path)] of the video smart playlists that suit `kind_name` (movies or tv), by name.
    Unreadable files and other playlist types are left out; no folder, or none found, gives []."""
    if not supports(kind_name):
        return []
    rpc, read, listdir = rpc or _default_rpc, read or _default_read, listdir or _default_listdir
    found, seen = [], set()
    for directory in DIRECTORIES:
        for path in candidates(directory, rpc, listdir):
            name_key = stem(path).lower()
            if name_key in seen:
                continue
            kind, name = parse(read(path))
            if kind != PLAYLIST_TYPE[kind_name]:
                continue
            seen.add(name_key)
            found.append((name or stem(path), path))
        if found:
            break                       # the first folder that holds any is the playlist folder
    return sorted(found, key=lambda p: p[0].casefold())


def exists(path, read=None):
    return bool(path) and bool((read or _default_read)(path))


def item_ids(path, kind_name, rpc=None, read=None, now=None):
    """Library ids (movie or show ids) the playlist at `path` lists now, in the playlist's own order;
    [] when the file is gone or not a playlist of this kind. Kept for TTL seconds; invalidate() drops
    the memory when the library changes."""
    if not path or kind_name not in ITEM_TYPE:
        return []
    return list(_evaluate(path, kind_name, rpc, read, now)[0])


def title_order(path, kind_name, rpc=None, read=None, now=None):
    """'ascending' / 'descending' when the playlist at `path` is in title order, else None (see
    title_direction)."""
    if not path or kind_name not in ITEM_TYPE:
        return None
    return _evaluate(path, kind_name, rpc, read, now)[1]


def _evaluate(path, kind_name, rpc, read, now):
    now = time.monotonic() if now is None else now
    hit = _cache.get((path, kind_name))
    if hit and now - hit[0] < TTL:
        return hit[1], hit[2]
    rpc, read = rpc or _default_rpc, read or _default_read
    ids, order = [], None
    text = read(path)
    if parse(text)[0] == PLAYLIST_TYPE[kind_name]:               # also false when the file is gone
        order = title_direction(text)
        listing = rpc('Files.GetDirectory', {'directory': path, 'media': 'video'}).get('files') or []
        for f in listing:
            if f.get('type') == ITEM_TYPE[kind_name] and str(f.get('id') or '').isdigit() and int(f['id']) > 0:
                ids.append(int(f['id']))
    _cache[(path, kind_name)] = (now, ids, order)
    return ids, order


def invalidate():
    _cache.clear()
