"""Collections of movies, albums or TV shows (pure Python): the built-in ones and the user's own.

Built-in collections are worked out from Kodi's library data every time they are shown, so they
follow Kodi without any bookkeeping of their own:

  New     added in the last `days` days (default 30), newest first; for a show, when its
          latest episode was added
  Paused  movies: a saved resume point and not watched; shows: an episode with a resume point
          (Kodi's in-progress shows). Most recently played first. Albums have none: Kodi keeps
          no resume point for music.
  Played  movies: watched (playcount > 0); albums: any song played (Kodi's last-played date;
          its album play count waits for every song); shows: any episode watched. Most
          recently played first.

Custom collections are named, ordered lists kept in a small JSON file per library in the
add-on's profile folder. Each item is stored by a key that survives a library rebuild that
renumbers ids (member_key): a movie or show by its file or folder, as Kodi's favourites store
movies; an album by artist and title. With duplicate movie copies shown once, any copy counts.
"""
import json
import os
import re
from datetime import datetime, timedelta

from . import regional as R

BUILTIN = ('new', 'paused', 'played')
SPECIAL = ('scenes', 'demos')        # built in too, but listing scenes and Demo Scripts (scenes.py)
BUILTINS = {'movies': BUILTIN + SPECIAL, 'music': ('new', 'played'), 'tv': BUILTIN + SPECIAL}


# Skin settings (Skin Settings > Collections) that hide each built-in tab; all off by default, so
# every tab shows unless the user switches one off.
HIDE_SETTINGS = {'new': 'HideTabNew', 'paused': 'HideTabPaused', 'played': 'HideTabPlayed',
                 'scenes': 'HideTabScenes', 'demos': 'HideTabDemos'}


def visible_builtins(kind_name, shown, pinned=()):
    """The built-in tabs of a library the user has not hidden, in their order. `shown(cid)` says whether
    a tab's setting is on; `pinned` tabs stay (one opened on purpose, e.g. View Scenes). Hiding only
    takes the tab out of the Collections view: the features behind it (scenes, resume, watched) are
    not touched."""
    return tuple(c for c in BUILTINS.get(kind_name, BUILTIN) if c in pinned or shown(c))


def is_builtin(cid):
    """Built-in collections cannot be renamed, deleted or filled by hand."""
    return cid in BUILTIN or cid in SPECIAL
DEFAULT_NEW_DAYS = 30
NEW_DAYS_CHOICES = (7, 14, 30, 60, 90, 180)
DATE_RE = re.compile(r'(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?')


def parse_date(text):
    """Kodi's 'YYYY-MM-DD HH:MM:SS' (or just the date) as a datetime, or None.

    Parsed by hand: datetime.strptime fails on background threads in Kodi's embedded Python
    (its lazy import of _strptime), which is where library changes are handled."""
    m = DATE_RE.match((text or '').strip())
    if not m:
        return None
    try:
        return datetime(*(int(g) for g in m.groups(default='0')))
    except ValueError:
        return None


def new_movies(movies, days=DEFAULT_NEW_DAYS, now=None):
    now = now or datetime.now()
    since = now - timedelta(days=days)
    dated = [(parse_date(m.dateadded), m) for m in movies]
    recent = [(d, m) for d, m in dated if d is not None and d >= since]
    recent.sort(key=lambda t: (t[0], t[1].key), reverse=True)
    return [m for _, m in recent]


def _by_last_played(movies):
    return sorted(movies, key=lambda m: (parse_date(m.lastplayed) or datetime.min, m.key), reverse=True)


def _paused(item):
    if hasattr(item, 'inprogress'):                    # TV show
        return item.inprogress
    return getattr(item, 'resume_position', 0) > 0 and item.playcount == 0


def _played(item):
    if hasattr(item, 'watched'):                       # TV show: any episode watched
        return item.watched > 0 or item.playcount > 0
    if hasattr(item, 'albumid'):                       # album: any song played (Kodi counts the
        return item.playcount > 0 or bool(item.lastplayed)   # album only once every song is)
    return item.playcount > 0


def paused_movies(movies):
    return _by_last_played(m for m in movies if _paused(m))


def played_movies(movies):
    return _by_last_played(m for m in movies if _played(m))


def builtin_movies(cid, movies, days=DEFAULT_NEW_DAYS, now=None):
    """The built-in collection `cid` of `movies` (movies, albums or shows)."""
    if cid == 'new':
        return new_movies(movies, days, now)
    if cid == 'paused':
        return paused_movies(movies)
    return played_movies(movies)


def _clock(d):
    return R.clock(d)                 # KScapeP: 24-hour when Kodi is set so ('2:05 pm' otherwise)


def _day(d, now):
    return R.day(d, now)              # KScapeP: '6 novembre' in French ('November 6' otherwise)


def describe(cid, movie, tr=None, now=None):
    """The line under an item's title in the collections view: when it was added, paused or
    played, from Kodi's dates; for custom collections the artist and year (albums) or the
    year. `tr` maps the format ids below to their (localised) text; English by default."""
    now = now or datetime.now()
    text = tr or {32161: 'Added on {}', 32162: 'Paused on {} at {}', 32163: 'Played on {}'}.get
    if cid == 'new':
        d = parse_date(movie.dateadded)
        return text(32161).format(_day(d, now)) if d else ''
    if cid == 'paused':
        d = parse_date(movie.lastplayed)
        return text(32162).format(_day(d, now), _clock(d)) if d else ''
    if cid == 'played':
        d = parse_date(movie.lastplayed)
        return text(32163).format(_day(d, now)) if d else ''
    parts = [getattr(movie, 'artist', ''), str(movie.year) if movie.year else '']
    return '  ·  '.join(p for p in parts if p)


def member_key(item):
    """What a custom collection stores for `item`: a movie's file, a show's folder (or title and
    year), an album's artist and title."""
    if hasattr(item, 'albumid'):
        return f'album://{item.artist}/{item.title}'
    if getattr(item, 'file', ''):
        return item.file
    return f'title://{item.title}/{item.year}'


def title_key(movie):
    """Duplicate copies of one film share this (model.merge_duplicates): the same TMDB / IMDb id,
    title, year and edition."""
    from .model import _title_key
    return _title_key(movie)


def resolve(keys, library, shown):
    """The items a custom collection holds, in its order, as (item, stored key) pairs: stored
    keys looked up in `library` (every copy), each mapped to the copy `shown` on screen (merged
    duplicate movies), once each."""
    by_file = {member_key(m): m for m in library}
    by_title = {}
    for m in shown:
        by_title.setdefault(title_key(m), m)
    shown_keys = {m.key for m in shown}
    out, seen = [], set()
    for f in keys:
        m = by_file.get(f)
        if m is None:
            continue
        rep = m if m.key in shown_keys else by_title.get(title_key(m))
        if rep is not None and rep.key not in seen:
            seen.add(rep.key)
            out.append((rep, f))
    return out


def resolve_ids(ids, library, shown):
    """The items a smart playlist collection lists, in the playlist's order, as (item, None) pairs:
    `ids` (library ids of movies or shows) looked up in `library` (every copy), each mapped to the copy
    `shown` on screen (merged duplicate movies), once each."""
    by_id = {m.key: m for m in library}
    by_title = {}
    for m in shown:
        by_title.setdefault(title_key(m), m)
    shown_keys = {m.key for m in shown}
    out, seen = [], set()
    for i in ids:
        m = by_id.get(i)
        if m is None:
            continue
        rep = m if m.key in shown_keys else by_title.get(title_key(m))
        if rep is not None and rep.key not in seen:
            seen.add(rep.key)
            out.append((rep, None))
    return out


# ---- the Reorder collections dialog's focus rules (pure; reorderdialog.py applies them) -------------
REORDER_ROWS = 12                    # rows script-kscape-reorder.xml has (tools/gen_reorder_xml.py)


def arrow_enabled(col, i, n):
    """Whether row `i` of `n` has its [up] ('up') or [down] ('down') button: none above the first row
    or below the last (clamped, not wrapped)."""
    return i > 0 if col == 'up' else i < n - 1


def settle(col, i, n):
    """`col` on row `i`, or the other button when that one is off: focus never rests on a disabled one."""
    if arrow_enabled(col, i, n):
        return col, i
    other = 'down' if col == 'up' else 'up'
    return (other, i) if arrow_enabled(other, i, n) else (col, i)


def reorder_focus(focus, key, n, last='down'):
    """Where focus goes from `focus` = (col, row) on `key` (up, down, left, right); col is 'up', 'down'
    or 'done' (row ignored). Up and Down walk the rows, then Done, keeping to the same button where
    there is one; Left and Right switch between a row's two (`last` is the one Up from Done lands
    on). Edges clamp."""
    col, i = focus
    if key == 'left':
        return ('up', i) if col == 'down' and arrow_enabled('up', i, n) else focus
    if key == 'right':
        return ('down', i) if col == 'up' and arrow_enabled('down', i, n) else focus
    if key == 'up':
        if col == 'done':
            return settle(last, n - 1, n)
        return settle(col, i - 1, n) if i > 0 else focus
    if key == 'down':
        if col == 'done':
            return focus
        return settle(col, i + 1, n) if i < n - 1 else ('done', n)
    return focus


def moved_focus(col, i, step, n):
    """Where focus is after `col`'s button on row `i` swapped the collection `step` places: the same
    collection's same button on its new row, or its other button if that one is off there."""
    return settle(col, i + step, n)


class Store:
    """The user's collections, saved to `path` after every change.

    {'version': 1, 'next': 3, 'collections': [{'id': 'c1', 'name': 'Watch Soon', 'members': [...]},
                                              {'id': 'c2', 'name': 'Global', 'members': [], 'smart': '<.xsp path>',
                                               'exclude_from_main': true}]}

    A collection with a 'smart' path is a Smart Playlist collection: Kodi's playlist says what is in it
    (smartplaylist.py), so its members are never stored or edited. Files saved before there were any
    have no 'smart' and load as the manual collections they are.

    'exclude_from_main' (only ever written when true) keeps a collection's titles off the Main Movies
    wall and list (window._base); they still show in the collection itself, Search and Explore.

    'sorts' ({collection id: key}, built-in ids too) is how each swimlane is ordered (lanes.SORTS);
    absent when every lane is in its own order.
    """

    def __init__(self, path):
        self.path = path
        self.items = []
        self.sorts = {}
        self.next = 1
        self.stamp = None
        self.load()

    def _stamp(self):
        try:
            st = os.stat(self.path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def load(self):
        self.stamp = self._stamp()
        try:
            with open(self.path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        self.items = [{'id': str(c['id']), 'name': str(c.get('name') or ''),
                       'members': list(c.get('members') or c.get('files') or [])}
                      for c in data.get('collections') or [] if c.get('id')]
        for item, c in zip(self.items, [c for c in data.get('collections') or [] if c.get('id')]):
            if c.get('smart'):
                item['smart'] = str(c['smart'])
            if c.get('exclude_from_main') is True:
                item['exclude_from_main'] = True
        sorts = data.get('sorts')
        self.sorts = {str(k): str(v) for k, v in sorts.items()} if isinstance(sorts, dict) else {}
        self.next = max([int(data.get('next') or 1)] + [int(c['id'][1:]) + 1 for c in self.items
                                                         if c['id'][1:].isdigit()])

    def poll(self):
        """Re-read if another view saved changes. Returns True when it did."""
        if self._stamp() != self.stamp:
            self.load()
            return True
        return False

    def save(self):
        data = {'version': 1, 'next': self.next, 'collections': self.items}
        if self.sorts:
            data['sorts'] = self.sorts
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(data, f, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass
        self.stamp = self._stamp()

    def get(self, cid):
        return next((c for c in self.items if c['id'] == cid), None)

    def create(self, name):
        cid = f'c{self.next}'
        self.next += 1
        self.items.append({'id': cid, 'name': name, 'members': []})
        self.save()
        return cid

    def create_smart(self, name, playlist):
        """A collection backed by the smart playlist file `playlist` (never changed from here)."""
        cid = self.create(name)
        self.set_smart(cid, playlist)
        return cid

    def set_smart(self, cid, playlist):
        c = self.get(cid)
        if c is not None and playlist:
            c['smart'] = playlist
            c['members'] = []
            self.save()

    def smart(self, cid):
        """The smart playlist path of collection `cid`, or '' for a manual collection."""
        c = self.get(cid)
        return (c or {}).get('smart', '')

    def is_smart(self, cid):
        return bool(self.smart(cid))

    def excluded(self, cid):
        """Whether collection `cid` is kept off the main wall (False for an unknown one)."""
        return bool((self.get(cid) or {}).get('exclude_from_main'))

    def set_excluded(self, cid, excluded):
        """Keep collection `cid` off the main wall, or let it back on. The key is stored only while on."""
        c = self.get(cid)
        if c is None or bool(c.get('exclude_from_main')) == bool(excluded):
            return
        if excluded:
            c['exclude_from_main'] = True
        else:
            c.pop('exclude_from_main', None)
        self.save()

    def excluded_ids(self):
        """Ids of the collections kept off the main wall, in tab order."""
        return [c['id'] for c in self.items if c.get('exclude_from_main')]

    def manual(self):
        """The collections whose members are picked by hand."""
        return [c for c in self.items if not c.get('smart')]

    def rename(self, cid, name):
        c = self.get(cid)
        if c is not None:
            c['name'] = name
            self.save()

    def index(self, cid):
        return next((i for i, c in enumerate(self.items) if c['id'] == cid), -1)

    def move(self, cid, step):
        """Move collection `cid` `step` places along the tab bar (-1 left / up, +1 right / down).
        False at either end, where there is nowhere to go. The order is the list's order, saved."""
        i = self.index(cid)
        j = i + step
        if i < 0 or not 0 <= j < len(self.items):
            return False
        self.items[i], self.items[j] = self.items[j], self.items[i]
        self.save()
        return True

    def delete(self, cid):
        self.items = [c for c in self.items if c['id'] != cid]
        self.sorts.pop(cid, None)
        self.save()

    def sort_of(self, cid):
        """How collection `cid` (built in or the user's) is ordered along its swimlane: a key of
        lanes.SORTS, 'collection' (its own order) unless chosen otherwise."""
        return self.sorts.get(cid, 'collection')

    def set_sort(self, cid, key):
        """Order a swimlane by `key`; stored only while it differs from the collection's own order."""
        if key == 'collection':
            changed = self.sorts.pop(cid, None) is not None
        else:
            changed = self.sorts.get(cid) != key
            self.sorts[cid] = key
        if changed:
            self.save()

    def contains(self, cid, keys):
        """Whether the collection holds any of `keys` (member_key of each copy of one item)."""
        c = self.get(cid)
        return c is not None and not c.get('smart') and any(k in c['members'] for k in keys)

    def add(self, cid, key):
        c = self.get(cid)
        if c is not None and not c.get('smart') and key and key not in c['members']:
            c['members'].append(key)
            self.save()

    def remove(self, cid, keys):
        c = self.get(cid)
        if c is not None and not c.get('smart'):
            c['members'] = [k for k in c['members'] if k not in keys]
            self.save()

    def reorder(self, cid, keys):
        """Put the collection in the order of `keys` (what is on screen); stored keys that are
        not on screen (an item missing from the library just now) keep their place at the end."""
        c = self.get(cid)
        if c is None or c.get('smart'):
            return
        shown = [k for k in keys if k in c['members']]
        c['members'] = shown + [k for k in c['members'] if k not in shown]
        self.save()
