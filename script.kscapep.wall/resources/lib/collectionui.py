"""Collections in the views: where they are kept, their names, and the dialogs that change them
(shared by the collections view, the cover wall and the list view). Each library (movies, music,
TV) has its own collections."""
import os

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import collectionmodel as C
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
        return C.resolve_ids(SP.item_ids(c['smart'], kind.name if kind else 'movies'), library, shown)
    return C.resolve(c['members'], library, shown)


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
