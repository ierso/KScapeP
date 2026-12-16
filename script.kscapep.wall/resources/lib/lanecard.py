"""The Collections card on Home (skin.kscapep, Includes_Home.xml): the first lanes of the Collections
view, as the view shows them - the user's own collections included, and the built-in ones they have
not hidden - published as Home window properties for the skin to draw.

  kscapep.card.<kind>.lane<j>.name   lane j's name
  kscapep.card.<kind>.lane<j>.<i>    cover i of lane j (its poster), for the first COVERS covers
  kscapep.card.<kind>.wall.<i>       cover i of the Covers card's wall: the library's titles in a random
                                     order, repeated to fill WALL covers (a short library still fills the wall)

The skin cannot read the collections file or run a smart playlist, so the service does it here: at
start and whenever the collections, the library, the hidden tabs or the "new" days change
(resources/lib/lanecard.py's `follow`, run by service.py). Pure functions take what they need as
arguments; `publish` and `follow` are the Kodi side.
"""
LANES = 3                      # lanes the card shows (the third is cut by the card's edge)
COVERS = 14                    # covers per lane the card can draw (covers run off its right edge)
PREFIX = 'kscapep.card'
WALL = 120                     # covers of the Covers card's wall (the card shows fewer)
CHECK_S = 4.0                  # how often the collections and settings are looked at
FIRST_S = 8.0                  # wait for the library at start


def prop(kind, lane, i=None):
    """The Home property of a lane's name (i None) or of its cover i."""
    base = f'{PREFIX}.{kind}.lane{lane}'
    return f'{base}.name' if i is None else f'{base}.{i}'


def wall_prop(kind, i):
    return f'{PREFIX}.{kind}.wall.{i}'


def wall(kind, library, rng=None):
    """{property: poster} for the Covers card's wall: the library in a random order, repeated to fill it."""
    import random
    posters = [m.poster for m in library if m.poster]
    (rng or random).shuffle(posters)
    return {wall_prop(kind, i): (posters[i % len(posters)] if posters else '') for i in range(WALL)}


def cards(kind, lanes, rows):
    """{property: value} for the first LANES lanes: `lanes` is [(id, name, built in)], `rows` their
    (item, key) pairs; every property of the card is present, empty when there is nothing to show."""
    out = {}
    for j in range(LANES):
        name = lanes[j][1] if j < len(lanes) else ''
        covers = [m.poster for m, _ in rows[j]] if j < len(rows) else []
        out[prop(kind, j)] = name
        for i in range(COVERS):
            out[prop(kind, j, i)] = covers[i] if i < len(covers) else ''
    return out


def lanes_of(kind, store, library, shown, days, collection_ui, order, special):
    """The lanes the Collections view shows, with their covers in each lane's order."""
    found = [c for c in collection_ui.all_collections(kind, store) if c[0] not in special]
    rows = [order(collection_ui.members(cid, store, library, shown, days, kind), store.sort_of(cid))
            for cid, _, _ in found[:LANES]]
    return found, rows


def publish(kind):
    """Set the card's properties for `kind` (a kinds.Kind)."""
    import xbmcgui
    from resources.lib import collectionmodel as C, collectionui, lanes as K
    from resources.lib.window import load_library
    store = collectionui.store(kind)
    library = load_library(kind)[0]
    found, rows = lanes_of(kind, store, library, kind.visible(library), collectionui.new_days(), collectionui,
                           K.ordered, C.SPECIAL)
    home = xbmcgui.Window(10000)
    for key, value in {**cards(kind.name, found, rows), **wall(kind.name, library)}.items():
        home.setProperty(key, value)


def stamp(kind):
    """Changes whenever the card would: the collections file, the library size, the hidden tabs, the
    days a title counts as new."""
    from resources.lib import collectionmodel as C, collectionui
    return (collectionui.store(kind).stamp, kind.total(), tuple(collectionui.tab_shown(c) for c in C.HIDE_SETTINGS),
            collectionui.new_days())


def follow():
    """Service thread: keep the card current while the skin is KScapeP and shows its view cards."""
    import xbmc
    from resources.lib import activeskin
    from resources.lib.kinds import KINDS
    mon = xbmc.Monitor()
    seen = {}
    if mon.waitForAbort(FIRST_S):
        return
    while not mon.abortRequested():
        try:
            if activeskin.yes() and xbmc.getCondVisibility('Skin.HasSetting(HomeViewCards)'):
                for name in ('movies', 'tv'):
                    kind = KINDS[name]
                    now = stamp(kind)
                    if now != seen.get(name):
                        seen[name] = now
                        publish(kind)
            else:
                seen = {}
        except Exception as e:                       # never take the service down with it
            xbmc.log(f'kscape: Home collections card: {e}', xbmc.LOGWARNING)
        if mon.waitForAbort(CHECK_S):
            break
