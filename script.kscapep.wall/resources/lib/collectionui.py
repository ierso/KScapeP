"""Collections in the views: where they are kept, their names, and the dialogs that change them
(shared by the collections view, the cover wall and the list view). Each library (movies, music,
TV) has its own collections."""
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import collectionmodel as C
from . import moviesets as MS
from . import smartplaylist as SP

ADDON = xbmcaddon.Addon('script.kscapep.wall')
FOLDER = xbmcvfs.translatePath('special://profile/addon_data/script.kscapep.wall/')
NAMES = {'new': 32151, 'paused': 32152, 'played': 32153, 'scenes': 32210, 'demos': 32211}
S_NEW_COLLECTION = 32158
S_COLLECT = 32164
S_NAME = 32169
S_ADD_HEADING = 32172
S_COLLECTIONS = 32150
S_SYSTEM, S_YOURS, S_CREATE = 32593, 32594, 32595
S_MANUAL, S_SMART, S_PICK_SMART, S_NO_SMART, S_CHANGE_SMART = 32596, 32597, 32598, 32599, 32600
S_HIDE_MAIN, S_HIDE_MAIN_TV, S_PLAYLIST_MISSING = 32609, 32610, 32611
S_REORDER, S_MOVE_UP, S_MOVE_DOWN, S_DONE, S_MOVE_HEADING, S_REORDER_HEADING = 32601, 32602, 32603, 32604, 32605, 32606


def tr(string_id):
    return ADDON.getLocalizedString(string_id)


def store(kind):
    """The user's collections of `kind`: collections.json (movies), collections-music.json,
    collections-tv.json."""
    name = 'collections.json' if kind.name == 'movies' else f'collections-{kind.name}.json'
    return C.Store(os.path.join(FOLDER, name))


def tab_shown(cid):
    """Whether built-in tab `cid` shows: unless Skin Settings > Collections has hidden it."""
    try:
        return not xbmc.getCondVisibility(f'Skin.HasSetting({C.HIDE_SETTINGS[cid]})')
    except Exception:
        return True


def builtins(kind, pinned=()):
    return C.visible_builtins(kind.name, tab_shown, pinned)


def new_days():
    try:
        days = ADDON.getSettingInt('new_days')
    except Exception:
        days = 0
    return days if days > 0 else C.DEFAULT_NEW_DAYS


def all_collections(kind, st, pinned=()):
    """[(id, name, built in)] in display order: New, Paused, Played (no Paused for music), then
    the user's own. Built-in tabs switched off in Settings are left out (`pinned` ones stay); with
    no collections at all they all come back, so the view is never empty."""
    out = [(cid, tr(NAMES[cid]), True) for cid in builtins(kind, pinned)] + [(c['id'], c['name'], False) for c in st.items]
    return out or [(cid, tr(NAMES[cid]), True) for cid in C.BUILTINS.get(kind.name, C.BUILTIN)]


def name_of(cid, st):
    if cid in NAMES:
        return tr(NAMES[cid])
    c = st.get(cid)
    return c['name'] if c else ''


def members(cid, st, library, shown, days=None, kind=None):
    """(item, stored key or None) pairs of collection `cid`, in its order. `library` is every
    library entry, `shown` what the views show (duplicates merged or not). A smart playlist
    collection is whatever its playlist lists now (`kind`, movies unless given, says which library)."""
    if cid in C.BUILTIN:
        return [(m, None) for m in C.builtin_movies(cid, shown, days or new_days())]
    c = st.get(cid)
    if c is None:
        return []
    if c.get('smart'):
        name = kind.name if kind else 'movies'
        found = C.resolve_ids(SP.item_ids(c['smart'], name), library, shown)
        order = SP.title_order(c['smart'], name)
        if order:           # in title order: the same A-Z as the Movies list (The 'Burbs under B)
            found.sort(key=lambda p: MS.title_sort_key(p[0]), reverse=order == 'descending')
        return found                # any other order the playlist names (year, rating, random...) is kept
    return C.resolve(c['members'], library, shown)


def excluded_keys(kind, st, library):
    """Keys of the library items in the collections kept off the main wall (Hide from Main Movies): every
    copy of a title the collection lists, so it is taken out before duplicate copies are merged. A
    smart playlist that is gone, or lists nothing, adds none (it is simply not excluding anything)."""
    out = set()
    for cid in st.excluded_ids():
        c = st.get(cid)
        if c is None:
            continue
        if c.get('smart'):
            pairs = C.resolve_ids(SP.item_ids(c['smart'], kind.name), library, library)
        else:
            pairs = C.resolve(c['members'], library, library)
        out.update(m.key for m, _ in pairs)
    return out


def ask_name(previous=''):
    """A collection name from Kodi's keyboard, or '' if cancelled."""
    return (xbmcgui.Dialog().input(tr(S_NAME), previous, type=xbmcgui.INPUT_ALPHANUM) or '').strip()


def create(st):
    name = ask_name()
    return st.create(name) if name else None


def pick_playlist(kind, current=''):
    """A smart playlist chosen from Kodi's video playlists that suit `kind`: (name, path), or None when
    cancelled or there are none (said so)."""
    found = SP.discover(kind.name)
    if not found:
        xbmcgui.Dialog().ok(tr(S_SMART), tr(S_NO_SMART))
        return None
    pre = next((i for i, (_, path) in enumerate(found) if path == current), -1)
    i = xbmcgui.Dialog().select(tr(S_PICK_SMART), [name for name, _ in found], preselect=pre)
    return found[i] if i >= 0 else None


def create_collection(kind, st):
    """New collection (Collections, C): manual (a name) or backed by a smart playlist (chosen, then a
    name that starts as the playlist's own). Returns the new id, or None."""
    if not SP.supports(kind.name):
        return create(st)
    i = xbmcgui.Dialog().select(tr(S_NEW_COLLECTION), [tr(S_MANUAL), tr(S_SMART)])
    if i == 0:
        return create(st)
    if i != 1:
        return None
    chosen = pick_playlist(kind)
    if chosen is None:
        return None
    name = ask_name(chosen[0])
    return st.create_smart(name, chosen[1]) if name else None


def change_playlist(kind, st, cid):
    """Link smart playlist collection `cid` to another playlist. True when it changed."""
    chosen = pick_playlist(kind, st.smart(cid))
    if chosen is None or chosen[1] == st.smart(cid):
        return False
    st.set_smart(cid, chosen[1])
    SP.invalidate()
    return True


def can_reorder(st):
    """Reordering needs two or more of the user's collections (manual or smart)."""
    return len(st.items) >= 2


def move_options(st, cid):
    """['up', 'down'] for collection `cid`, leaving out the one that has nowhere to go."""
    i, n = st.index(cid), len(st.items)
    return [o for o, ok in (('up', i > 0), ('down', 0 <= i < n - 1)) if ok]


def reorder(st):
    """Reorder Collections…: the row dialog (reorderdialog.py) for up to REORDER_ROWS collections, the
    pick-and-move menus (reorder_menu) beyond that. True when the order changed."""
    if len(st.items) > C.REORDER_ROWS:
        return reorder_menu(st)
    from . import reorderdialog
    return reorderdialog.show(st)


def reorder_menu(st):
    """Reorder Collections… as menus: the user's collections top (leftmost tab) to bottom (rightmost). Pick one,
    then Move up / Move down for as many places as wanted (the choice stays on the same action, so
    repeating it is one key press each), Back to return; Done or Back leaves. Saved at every step.
    Returns True when the order changed."""
    changed = False
    at = 0
    while True:
        st.poll()
        n = len(st.items)
        labels = [f'{i + 1}.  {c["name"]}' for i, c in enumerate(st.items)] + [tr(S_DONE)]
        i = xbmcgui.Dialog().select(tr(S_REORDER_HEADING), labels, preselect=min(at, n))
        if i < 0 or i >= n:
            return changed
        cid = st.items[i]['id']
        action = None
        while True:
            options = move_options(st, cid)
            names = {'up': tr(S_MOVE_UP), 'down': tr(S_MOVE_DOWN)}
            heading = tr(S_MOVE_HEADING).format(st.get(cid)['name'], st.index(cid) + 1, n)
            j = xbmcgui.Dialog().select(heading, [names[o] for o in options],
                                        preselect=options.index(action) if action in options else 0)
            if j < 0:
                break
            action = options[j]
            changed = st.move(cid, -1 if action == 'up' else 1) or changed
        at = st.index(cid)


def keys_of(copies):
    """Member keys of an item's copies (one cover may stand for duplicate movies)."""
    return [C.member_key(c) for c in copies]


def choose(movie, keys, st):
    """Add `movie` (a movie, album or show) to, or take it out of, any of the user's collections
    (a multi-select of them, ticked where it already is, plus New collection…). `keys` are the
    member keys of every copy of it. Returns True when anything changed."""
    st.poll()
    manual = st.manual()                          # a smart playlist collection fills itself
    if not manual:
        cid = create(st)
        if cid:
            st.add(cid, C.member_key(movie))
        return bool(cid)
    options = [c['name'] for c in manual] + [tr(S_NEW_COLLECTION)]
    before = [i for i, c in enumerate(manual) if st.contains(c['id'], keys)]
    chosen = xbmcgui.Dialog().multiselect(tr(S_ADD_HEADING).format(movie.title), options, preselect=before)
    if chosen is None:
        return False
    items = list(manual)
    changed = False
    for i, c in enumerate(items):
        if i in chosen and i not in before:
            st.add(c['id'], C.member_key(movie))
            changed = True
        elif i not in chosen and i in before:
            st.remove(c['id'], keys)
            changed = True
    if len(items) in chosen:
        cid = create(st)
        if cid:
            st.add(cid, C.member_key(movie))
            changed = True
    return changed
