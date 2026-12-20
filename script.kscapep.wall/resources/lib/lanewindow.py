"""Collections view: a vertical stack of swimlanes (WindowXML, script-kscape-lanes.xml; -square.xml
for albums, or XML built for the screen's layout, lanexml.py).

One per library: movies, music (albums) and TV shows. Each collection is one lane: its name above a
single strip of covers. It is the Covers wall with its rows made lanes, and runs on the wall's
machinery (window.py): the same recycled cover slots (Pool), the same camera and amber focus frame
moved by the same runtime slide animations (Glide), the same tweens and timings, the same mouse
handling - so it looks and feels like Covers on 16:9, ultrawide and CinemaScope screens. Lanes are
New, Paused and Played (built in, worked out from Kodi's library each time; music has no Paused) and
then the user's own.

  Left / Right  along the lane, wrapping: Right on the last cover goes to the first, Left on the
                first goes to the last
  Up / Down     the lane above / below, always on its first cover; the lane comes to the top
  Mouse         hovering a cover selects it, a click opens it
  Select        the title (movie info, album, show);  Play plays it;  Back leaves
  C             the collection's menu: Collection Options (open as cover wall, Sort by, Hide from
                Main), Manage Collections (New, Move up / down, Rename, Change smart playlist,
                Delete), System Actions (Search, Exit to Home Page)

Built-in collections follow Kodi: the window listens for the same library notifications as the
wall (a movie or episode watched, a song played, a resume point saved, a scan or clean) and
recomputes them. The Scenes and Demo Scripts screens are still collectionwindow.py's.
"""
import itertools
import math
import threading
import time
from types import SimpleNamespace

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import cache, collectionui, menu, modal, perf, state
from . import collectionmodel as C
from . import displayui
from . import geometry as G
from . import lanes as K
from .favourites import Favourites
from .library import rpc
from .listwindow import show_list
from .search import search
from .wallmodel import ease_out_back, ease_out_cubic
from . import window as WM
from .window import (CLICK_ECHO_S, MOUSE_CLICK, MOUSE_MOVE, MOUSE_STEP_PX, MOUSE_WHEEL, SELECT,
                     Glide, LibraryMonitor, Pool, collection_empty, in_title_order, load_library)

ADDON = xbmcaddon.Addon('script.kscapep.wall')
HOME = xbmcgui.Window(10000)
POLL_S = 0.5
FAVOURITES_FILE = xbmcvfs.translatePath('special://profile/favourites.xml')
BACK = (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU)
MENU = (xbmcgui.ACTION_CONTEXT_MENU, xbmcgui.ACTION_SHOW_INFO)
PLAY = (xbmcgui.ACTION_PLAYER_PLAY,)
KEYS = {xbmcgui.ACTION_MOVE_LEFT: 'left', xbmcgui.ACTION_MOVE_RIGHT: 'right',
        xbmcgui.ACTION_MOVE_UP: 'up', xbmcgui.ACTION_MOVE_DOWN: 'down'}
STATE_KEY = 'collection'
PROP_MOTION = 'kscape.lanes.motion.{}'  # per window: '<frame token>.<camera token>.<names token>'
S_SECTIONS = (32714, 32715, 32716)
S_SORT, S_MOVE_UP, S_MOVE_DOWN = 32717, 32718, 32719
_windows = itertools.count(1)


def tr(string_id):
    return ADDON.getLocalizedString(string_id)


def lanes_xml(kind):
    """(script path, XML file, layout, stage) of the view for the screen Kodi draws on now: the shipped
    XML on a 16:9 screen, else XML built for the adapted layout (the wall's, G.adapt), opened from
    the add-on's profile folder (wallxml.prepare)."""
    base = displayui.base_layout(kind)
    stage = displayui.current(base.pitch_y)
    layout = G.adapt(base, stage)
    path = ADDON.getAddonInfo('path')
    if layout is base and G.shipped(layout):
        return path, kind.lanes_xml, layout, stage
    from . import lanexml, wallxml
    try:
        root, name = wallxml.prepare(layout, stage.sx, path, xbmcvfs.translatePath(ADDON.getAddonInfo('profile')),
                                     builder=lanexml.build, prefix='script-kscape-lanes')
    except OSError as e:
        xbmc.log(f'kscape: could not write the adapted collections view ({e}); using the 16:9 one', xbmc.LOGWARNING)
        return path, kind.lanes_xml, kind.layout, stage._replace(sx=1.0, view=(0, 0, G.SCREEN_W, G.SCREEN_H))
    return root, name, layout, stage


class LaneGlide(Glide):
    """The wall's Glide for a lane window: the stack's camera, every lane row's camera and every
    frame share one property, '.v-3.c0-1.f0-2....', so one write starts the glides together. A glide
    is told apart by its name (`part`): v, c<j> (lane row j's x camera), f<j> (its frame)."""

    def cond(self, token):
        return f'String.Contains(Window(Home).Property({self.prop}),.{self.part}-{token}.)'


class LanesWindow(xbmcgui.WindowXML):
    ready = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args)
        self.kind = kwargs['kind']
        self.start_cid = kwargs.get('cid')
        self.start_key = kwargs.get('focus')
        self.layout = kwargs.get('layout') or self.kind.layout
        self.stage = kwargs.get('stage') or displayui.current(self.kind.layout.pitch_y)

    # ---- lifecycle -------------------------------------------------------------------------

    def onInit(self):
        if self.ready:
            return
        perf.init(self)
        self.lock = threading.RLock()
        self.closing = False
        self.window_id = xbmcgui.getCurrentWindowId()
        self.sx = self.stage.sx
        self.lay = K.lane_layout(self.layout)         # a lane is a row of the wall's grid
        self.nrows = self.lay.pool_rows               # lane rows: reused for whichever lanes are in view
        self.cols = self.lay.pool_cols
        self.pool_size = self.nrows * self.cols
        self.stack = self.getControl(1000)
        self.rows_ctl = [self.getControl(1400 + j) for j in range(self.nrows)]
        self.cam_ctl = [self.getControl(1200 + j) for j in range(self.nrows)]
        self.frame_ctl = [self.getControl(1300 + j) for j in range(self.nrows)]
        self.pool = Pool(self, 10000, self.pool_size, self.lay, self.sx)
        n = next(_windows)
        self.prop_motion = PROP_MOTION.format(n)
        HOME.setProperty(self.prop_motion, '.')
        self.v_glide = LaneGlide(self.stack, self.prop_motion, 'v')
        self.cam_glide = [LaneGlide(c, self.prop_motion, f'c{j}') for j, c in enumerate(self.cam_ctl)]
        self.frame_glide = [LaneGlide(c, self.prop_motion, f'f{j}') for j, c in enumerate(self.frame_ctl)]
        self.row_lane = [None] * self.nrows           # the lane each lane row holds
        self.row_col = [None] * self.nrows            # its lane's camera x as placed
        self.head_text = [None] * self.nrows
        self.more_text = [''] * self.nrows            # each lane row's right-edge vignette (lanemore<j>)
        self.setProperty(WM.PROP_FRAME, '')
        self.frame_timer = None
        self.frame_ready = False                      # the frame is shown once covers have had a moment to load
        self.reduced = menu.reduced_motion()
        self.show_badges = not xbmc.getCondVisibility('Skin.HasSetting(KScapeHideFormatBadges)')
        self.store = collectionui.store(self.kind)
        self.favs = Favourites(rpc, FAVOURITES_FILE)
        self.favs_seen = self.favs.version
        self.days = collectionui.new_days()
        self.loading = False
        self.reload_again = False
        self.screen_px = WM._screen_size()
        self.mouse_at = None
        self.clicked_at = 0.0
        self.last_input = time.time()
        self.place_event = threading.Event()
        self.heal_at = time.time() + WM.HEAL_EVERY_S
        self.retries = {}                             # poster url -> (attempts, next attempt time)
        self.all_movies, _, cached, _ = load_library(self.kind)
        if cached:
            threading.Thread(target=self._refresh_status, daemon=True).start()
        self.monitor = LibraryMonitor(self.kind, self._start_reload, self._item_changed)
        self.state_key = STATE_KEY if self.kind.name == 'movies' else f'{STATE_KEY}_{self.kind.name}'
        self.cid = self.start_cid or state.load().get(self.state_key) or 'new'
        self.memory = {}                              # lane id -> the cover it was left on
        self.cam_of = {}                              # lane index -> its camera x as placed (else K.camera_x)
        self.cam_y = 0                                # the stack's camera
        self.focus = (0, 0)
        self._load()
        self.focus = self._start_cell(self.cid, self.start_key)
        self._place()
        threading.Timer(0.5, self._replace_lanes).start()    # lanes partly in view as it opens
        self.ready = True
        perf.ready(self, f'collections:{self.kind.name}', source='cache' if cached else 'library')
        threading.Thread(target=self._placer_loop, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()
        if cached and cached['stale']:
            self._start_reload()

    def abandon(self):
        """Closed because Home asked for another view (modal.py)."""
        self._close()

    def _close(self):
        self.closing = True
        if self.lanes:
            self.cid = self.lanes[self.focus[1]][0]
        state.save(**{self.state_key: self.cid})
        self.close()

    def _placer_loop(self):
        """Places the slots a move recycled (Pool.flush), outside the key press (as the wall does)."""
        mon = xbmc.Monitor()
        while not self.closing and not mon.abortRequested():
            if not self.place_event.wait(0.5):
                continue
            self.place_event.clear()
            self.pool.flush()

    def _loop(self):
        """Settle finished glides; follow changes made elsewhere: another view's collections, Kodi's favourites."""
        mon = xbmc.Monitor()
        polled = 0.0
        while not self.closing and not mon.waitForAbort(0.05):
            with self.lock:
                now = time.time()
                if self.closing or xbmcgui.getCurrentWindowId() != self.window_id:
                    self.last_input = now
                    continue
                if now - self.last_input >= WM.SETTLE_S:
                    for glide in [self.v_glide] + self.cam_glide + self.frame_glide:
                        glide.settle(now)
                if now - self.last_input >= 2.0 and now >= self.heal_at:
                    self.heal_at = now + WM.HEAL_EVERY_S
                    threading.Thread(target=self._heal_posters, daemon=True).start()
                if now - polled < POLL_S:
                    continue
                polled = now
                if self.store.poll():
                    self._refresh()
                elif self.favs.poll() != self.favs_seen:
                    self.favs_seen = self.favs.version
                    self._refresh()

    # ---- what is shown ---------------------------------------------------------------------

    def _shown(self):
        return self.kind.visible(self.all_movies)

    def _members(self, cid, shown=None):
        shown = self._shown() if shown is None else shown
        rows = collectionui.members(cid, self.store, self.all_movies, shown, self.days, self.kind)
        return K.ordered(rows, self.store.sort_of(cid))

    def _load(self):
        """The lanes, top to bottom: names and covers. Scenes and Demo Scripts list scenes, not covers:
        they keep their own screen (collectionwindow.py)."""
        shown = self._shown()
        found = collectionui.all_collections(self.kind, self.store)
        self.lanes = [c for c in found if c[0] not in C.SPECIAL]
        self.rows = [self._members(cid, shown) for cid, _, _ in self.lanes]
        self.counts = [max(1, len(r)) for r in self.rows]      # an empty lane has one card, saying so
        self.empty = [SimpleNamespace(key=f'empty:{cid}', poster='', badge='', title='')
                      for cid, _, _ in self.lanes]
        self.setProperty('empty', '' if self.lanes else tr(32175))

    def _lane_index(self, cid):
        return next((i for i, c in enumerate(self.lanes) if c[0] == cid), 0)

    def _start_cell(self, cid, key=None, col=0):
        """The cell of cover `key` in lane `cid` (else the lane's cover `col`, kept in range)."""
        if not self.lanes:
            return (0, 0)
        lane = self._lane_index(cid)
        rows = self.rows[lane]
        if key is not None:
            col = next((j for j, (m, _) in enumerate(rows) if m.key == key), col)
        return (max(0, min(col, self.counts[lane] - 1)), lane)

    def _at(self, col, lane):
        """The item of cell (col, lane): a cover, an empty lane's card, or None past a lane's end."""
        return K.item_at(self.rows, self.empty, col, lane)

    def _current(self):
        """The (item, stored key) under the focus frame (None on an empty lane's card)."""
        col, lane = self.focus
        if 0 <= lane < len(self.rows) and col < len(self.rows[lane]):
            return self.rows[lane][col]
        return None

    def _col_of(self, lane):
        """The cover lane `lane` is on: the focus's for the lane in focus, else where it was left."""
        if lane == self.focus[1]:
            return self.focus[0]
        return min(self.memory.get(self.lanes[lane][0], 0), self.counts[lane] - 1)

    def _cam_x(self, lane):
        """Lane `lane`'s camera as last placed (else on its cover, K.camera_x)."""
        if lane in self.cam_of:
            return self.cam_of[lane]
        return K.camera_x(self.lay, self.sx, self.counts[lane], self._col_of(lane))

    def _heal_posters(self):
        """Reload covers whose poster never arrived (the wall's: window.WallWindow._heal_posters). Kodi
        loads a cover's artwork once; if the download failed the slot stays an empty card for the rest of
        the session. While the view is idle the posters on show for a while are checked against Kodi's
        texture cache (one query) and any still missing is asked for again, a few times, further apart
        each time."""
        now = time.time()
        with self.lock:
            pool = self.pool
            slots = []
            for k in range(self.pool_size):
                if not pool.visible[k] or pool.shown[k] is None or not pool.cell[k]:
                    continue
                if now - pool.bound_at[k] < WM.HEAL_AFTER_S:
                    continue
                lane = self.row_lane[k // self.cols]
                item = self._at(pool.cell[k][0], lane) if lane is not None else None
                if item is not None and getattr(item, 'poster', '').startswith('image://'):
                    slots.append((k, item.poster))
        urls = list(dict.fromkeys(url for _, url in slots))
        due = [u for u in urls if self.retries.get(u, (0, 0.0))[1] <= now
               and self.retries.get(u, (0, 0.0))[0] < WM.HEAL_RETRIES]
        if not due:
            return
        cached = {t.get('url') for t in rpc('Textures.GetTextures', {
            'properties': ['url'],
            'filter': {'or': [{'field': 'url', 'operator': 'is', 'value': u} for u in due]}}).get('textures', [])}
        missing = [u for u in due if u not in cached]
        for u in urls:
            if u in cached:
                self.retries.pop(u, None)
        if not missing:
            return
        again = [(k, url) for k, url in slots if url in missing]
        with self.lock:
            if self.closing:
                return
            for k, url in again:
                pool.reload_poster(k, url, 0)
        time.sleep(0.2)                              # a few frames: Kodi drops the old texture
        with self.lock:
            if self.closing:
                return
            for k, url in again:
                pool.reload_poster(k, url, 1)
            for u in missing:
                n = self.retries.get(u, (0, 0.0))[0]
                self.retries[u] = (n + 1, now + WM.HEAL_EVERY_S * 2 ** n)

    # ---- placing: slots, names, cameras, frame (the wall's: window.py) -----------------------

    def _top_lane(self):
        """The first lane of the lane rows around the stack's camera."""
        lay = self.lay
        return int((self.cam_y + lay.view[3] / 2.0) // lay.pitch_y) - self.nrows // 2

    def _lane_of_row(self):
        """{lane row j: lane r} for the lanes around the camera: lane r is held by row r % nrows."""
        r0 = self._top_lane()
        return {r % self.nrows: r for r in range(r0, r0 + self.nrows)}

    def _bind(self, k, cell, item, lane, defer=False):
        if item is None:
            self.pool.bind(k, cell, None)
        elif any(item is e for e in self.empty):      # (not ==: a Movie compares its own fields)
            self.pool.bind(k, cell, item, collection_empty(self.lanes[lane][0], self.days), False, '', defer=defer)
        else:
            self.pool.bind(k, cell, item, self.kind.fallback(item), self.favs.contains(item),
                           self.kind.cover_badge(item, self.show_badges), defer=defer)

    def _rebind(self, defer=False):
        """Hand each lane row to its lane (placing it, naming it, its camera) and bind its slots: slot i
        serves the columns congruent to i around the lane's camera."""
        lay, cols = self.lay, self.cols
        for j, r in self._lane_of_row().items():
            live = 0 <= r < len(self.lanes)
            if self.row_lane[j] != r:
                self.rows_ctl[j].setPosition(0, r * lay.pitch_y)
                self.row_lane[j] = r
                self.row_col[j] = None
            text = self.lanes[r][1] if live else ''
            if self.head_text[j] != text:
                self.setProperty(f'lane{j}', text)
                self.head_text[j] = text
            if live and self.row_col[j] != self._cam_x(r):
                self._set_lane_camera(j, r)
            more = '1' if live and K.more_right(lay, self.counts[r], self._cam_x(r)) else ''
            if self.more_text[j] != more:
                self.setProperty(f'lanemore{j}', more)
                self.more_text[j] = more
            c0 = int((self._cam_x(r) + lay.view[2] / 2.0) // lay.pitch_x) - cols // 2 if live else 0
            for i in range(cols):
                col = c0 + (i - c0) % cols
                self._bind(j * cols + i, (col, 0), self._at(col, r) if live else None, r, defer=defer)

    def _set_lane_camera(self, j, r):
        """Row j's camera and frame onto lane r's cover at once (a row handed to a new lane, or a refresh)."""
        now = time.time()
        x = self._cam_x(r)
        self.camera_commit(j, self.cam_glide[j].plan((-x, 0), now, ms=0),
                           self.frame_glide[j].plan(self._frame_pos(self._col_of(r)), now, ms=0))
        self.row_col[j] = x

    def _frame_pos(self, col):
        """The frame's position in its lane row's camera: round the cover at `col`."""
        return (col * self.lay.pitch_x - G.fx(self.lay), K.cover_top(self.lay) - self.lay.frame)

    def camera_commit(self, j, cam=None, frame=None, stack=None):
        """Install planned glides (Glide.plan) and start them with one property write."""
        if stack is not None:
            self.stack.setAnimations(stack)
        if cam is not None:
            self.cam_ctl[j].setAnimations(cam)
        if frame is not None:
            self.frame_ctl[j].setAnimations(frame)
        self._write_motion()

    def _write_motion(self):
        glides = [self.v_glide] + self.cam_glide + self.frame_glide
        HOME.setProperty(self.prop_motion, '.' + ''.join(f'{g.part}-{g.token}.' for g in glides))

    def _motion(self, tween, ms):
        """(ms, tween, ease) of a glide: Reduce motion keeps a short plain ease."""
        if self.reduced:
            return WM.REDUCED_MS, 'sine', WM.ease_out_sine
        return ms, tween, ease_out_back if tween == 'back' else ease_out_cubic

    def _show_frame(self):
        """The focus frame is the one of the lane row holding the focused lane. The first time it is
        shown a moment late, once the covers have had one to load."""
        j = self.focus[1] % self.nrows
        if self.frame_ready:
            self.setProperty(WM.PROP_FRAME, str(j))
        elif self.frame_timer is None:
            self.frame_timer = threading.Timer(WM.FRAME_REVEAL_S, self._reveal_frame)
            self.frame_timer.start()

    def _reveal_frame(self):
        if not self.closing:
            self.frame_ready = True
            try:
                with self.lock:
                    self._show_frame()
            except RuntimeError:         # the window has closed
                pass

    def _place(self):
        """Everything where it belongs, at once (opening, or the lanes changed under the frame)."""
        for g in [self.v_glide] + self.cam_glide + self.frame_glide:
            g.pos = None                 # drop whatever was drawn: it is placed afresh
        self.row_lane = [None] * self.nrows
        self.row_col = [None] * self.nrows
        if not self.lanes:
            self.setProperty(WM.PROP_FRAME, '')
            self._rebind()
            return
        self.cam_y = K.camera_y(self.lay, len(self.lanes), self.focus[1])
        self.stack.setAnimations(self.v_glide.plan((0, -self.cam_y), time.time(), ms=0))
        self._write_motion()
        self._rebind()
        self._show_frame()

    def _go(self, cell, reveal=False, snap=False):
        """Focus `cell`. Along its lane the frame and the lane's camera glide there (a key centres the
        cover; the mouse, with `reveal`, moves the lane only as far as the cover needs to be whole, so the
        frame stays under the pointer); `snap` (a wrap from one end of the lane to the other) places both at
        once. Into another lane the stack glides to bring it to the top, the frame appears on the cover that
        lane was left on, and the other lanes stay exactly as they are."""
        old = self.focus
        self.memory[self.lanes[old[1]][0]] = old[0]       # the lane being left stays on this cover
        self.focus = cell
        self.memory[self.lanes[cell[1]][0]] = cell[0]
        self.last_input = now = time.time()
        lane = cell[1]
        j = lane % self.nrows
        animate = not snap
        if reveal:
            x, cam_y = K.reveal(self.lay, self.sx, self.counts, cell, self._lane_x_now(lane), self.cam_y)
        else:
            x = K.camera_x(self.lay, self.sx, self.counts[lane], cell[0])
            cam_y = K.camera_y(self.lay, len(self.lanes), lane)
        self.cam_of[lane] = x
        stack = cam = frame = None
        was_y = self.cam_y
        if cam_y != self.cam_y:
            self.cam_y = cam_y
            ms, tween, ease = self._motion('cubic', G.PAN_MS)
            stack = self.v_glide.plan((0, -cam_y), now, ms=ms if animate else 0, tween=tween, ease=ease)
        fms, ftween, fease = self._motion(G.FRAME_TWEEN, G.FRAME_MS)
        cms, ctween, cease = self._motion('cubic', G.PAN_MS)
        g = self.cam_glide[j]
        here = g.visual(now)[0] if g.pos is not None else -self.row_col[j]
        if abs(-x - here) > 0.5 or lane == old[1]:     # the lane's camera follows (not a lane merely taken up)
            dx = max(-self.lay.pitch_x * 1.3, min(self.lay.pitch_x * 1.3, -x - here))
            cam = g.plan((-x, 0), now, start=(-x - dx, 0), ms=cms if (animate and abs(dx) > 0.5) else 0,
                         tween=ctween, ease=cease)
            self.row_col[j] = x
        along = lane == old[1]                         # the frame glides along a lane, is placed on a new one
        frame = self.frame_glide[j].plan(self._frame_pos(cell[0]), now, ms=fms if (animate and along) else 0,
                                         tween=ftween, ease=fease)
        self.camera_commit(j, cam, frame, stack)       # installed before any other lane row is handed over
        self._show_frame()
        self._rebind(defer=animate)                    # the slots the move brought into range
        self.place_event.set()
        entering = self._lanes_in_view(self.cam_y) - self._lanes_in_view(was_y)
        if entering:                                   # lanes sliding in: set their slots as they arrive
            threading.Timer(0.12, self._replace_lanes, args=(entering,)).start()

    def _lanes_in_view(self, cam_y):
        """The lanes (even in part) in view with the stack's camera at `cam_y`."""
        lay = self.lay
        return {r for r in range(len(self.lanes))
                if r * lay.pitch_y - cam_y + lay.pitch_y > 0 and r * lay.pitch_y - cam_y < lay.view[3]}

    def _replace_lanes(self, lanes=None):
        """Place and bind again the slots of `lanes` (every lane in view by default). Slots placed while
        their lane was still below the screen's edge were not drawn until something moved them (only the
        cover left at its default place showed), so as a lane scrolls in its slots are set as if new."""
        with self.lock:
            if self.closing or not self.lanes:
                return
            lanes = self._lanes_in_view(self.cam_y) if lanes is None else lanes
            for j, r in enumerate(self.row_lane):
                if r not in lanes:
                    continue
                for i in range(self.cols):
                    k = j * self.cols + i
                    self.pool.cell[k] = None
                    self.pool.shown[k] = None
            self._rebind()

    def _lane_x_now(self, lane):
        """Lane `lane`'s camera x as drawn this instant (mid-glide included)."""
        j = lane % self.nrows
        g = self.cam_glide[j]
        if self.row_lane[j] == lane and g.pos is not None:
            return -g.visual(time.time())[0]
        return self._cam_x(lane)

    def _refresh(self, focus_cid=None, focus_key=None):
        """Recompute everything (library or collections changed). The focus stays on its lane and cover
        (`focus_cid` / `focus_key` move it), the view is set again without a glide."""
        keep = focus_cid is None
        if self.lanes:
            self.memory[self.lanes[self.focus[1]][0]] = self.focus[0]
        if self.lanes and keep:
            focus_cid = self.lanes[self.focus[1]][0]
            row = self._current()
            focus_key = row[0].key if row else None
        col = self.focus[0] if keep else self.memory.get(focus_cid, 0)
        before = self._layout()
        self._load()
        focus = self._start_cell(focus_cid or self.cid, focus_key, col)
        if self._layout() == before and focus == self.focus:
            # Nothing moved (the usual return from a movie's info screen): leave the placed glides alone.
            # Placing them again writes their animations in two steps, and a frame drawn between the steps
            # shows the stack and cameras at their XML place (0,0): the view jumps up and the lanes overlap.
            self._rebind()                               # favourites and badges may have changed
            return
        self.cam_of = {}
        self.focus = focus
        self._place()

    def _layout(self):
        """What the lanes show, as far as their placement goes: names, sizes and covers."""
        return (tuple((cid, name) for cid, name, *_ in self.lanes), tuple(self.counts),
                tuple(tuple(m.key for m, _ in rows) for rows in self.rows))

    def _refresh_to(self, cid, key=None):
        self.cid = cid
        self._refresh(focus_cid=cid, focus_key=key)

    # ---- input -----------------------------------------------------------------------------

    def onAction(self, action):
        if not self.ready:
            return
        aid = action.getId()
        follow = None
        with self.lock:
            empty = not self.lanes
            if aid == MOUSE_MOVE and not empty:
                self._mouse_over(action)
            elif aid == MOUSE_CLICK and not empty:
                follow = self._mouse_click(action)
            elif aid in MOUSE_WHEEL and not empty:
                self._move('down' if MOUSE_WHEEL[aid] > 0 else 'up')
            elif aid in SELECT and time.time() - self.clicked_at < CLICK_ECHO_S:
                pass                  # Kodi's own Select for the mouse click already handled above
            elif aid in KEYS and not empty:
                self._move(KEYS[aid])
            elif aid in SELECT and not empty:
                row = self._current()
                follow = ('info', row[0]) if row else None
            elif aid in PLAY and not empty:
                row = self._current()
                follow = ('play', row[0]) if row else None
            elif aid in BACK:
                self._close()
            elif aid in MENU:
                follow = self._menu(self.focus[1] if self.lanes else None)
        self._follow(follow)

    def _move(self, key):
        memory = {i: self.memory.get(cid, 0) for i, (cid, _, _) in enumerate(self.lanes)}
        cell = K.step(self.focus, key, self.counts, memory)
        if cell != self.focus:
            self._go(cell, snap=K.wraps(self.focus, cell))

    # ---- mouse (the wall's) -----------------------------------------------------------------

    def _pointer(self, action):
        """The pointer in view pixels, or None outside the view."""
        sw, sh = self.screen_px
        x = action.getAmount1() * G.SCREEN_W / sw - self.lay.view[0]
        y = action.getAmount2() * G.SCREEN_H / sh - self.lay.view[1]
        vw, vh = G.view_size(self.lay)
        return (x, y) if 0 <= x < vw and 0 <= y < vh else None

    def _cam_y_now(self):
        """The stack's camera as drawn this instant (wall pixels), mid-glide included."""
        g = self.v_glide
        return self.cam_y if g.pos is None else -g.visual(time.time())[1]

    def _pointed(self, action):
        at = self._pointer(action)
        if at is None:
            return None
        xs = [self._lane_x_now(i) for i in range(len(self.lanes))]
        return K.cell_at(self.lay, xs, self._cam_y_now(), at[0], at[1], self.counts)

    def _mouse_over(self, action):
        """Hovering a cover selects it: the frame glides under the pointer, and the view moves only when
        the cover is cut off at an edge. A moved view leaves covers under a resting pointer, so the next
        cover is taken only once the pointer has really moved."""
        at = self._pointer(action)
        cell = self._pointed(action)
        if cell is None or cell == self.focus:
            return
        if self.mouse_at and at and math.hypot(at[0] - self.mouse_at[0], at[1] - self.mouse_at[1]) < MOUSE_STEP_PX:
            return
        self.mouse_at = at
        self._go(cell, reveal=True)

    def _mouse_click(self, action):
        """Click a cover to open it like Select does."""
        cell = self._pointed(action)
        if cell is None:
            return None
        self.clicked_at = time.time()
        if cell != self.focus:
            self._go(cell, reveal=True)
        row = self._current()
        return ('info', row[0]) if row else None

    def _follow(self, follow):
        """Actions that open other windows, run outside the lock."""
        if not follow:
            return
        what, arg = follow
        if what == 'play':
            self.kind.play(arg)
        elif what == 'info':
            library = self._shown() if self.kind.explores else None
            follow = self.kind.activate(arg, self.favs, library=library)
            if follow == 'search':
                self._search()
            elif isinstance(follow, tuple) and follow[0] == 'explore':
                from .window import open_wall              # Explore: the library, filtered
                open_wall(self.kind, explore=(follow[1], arg.key))
        elif what == 'open':
            self._open(arg)
        elif what == 'search':
            self._search()
        with self.lock:
            self.last_input = time.time()
            self._refresh()

    def _open(self, cid):
        """Collection `cid` as the cover wall, as Home opens a library."""
        from .window import open_wall
        open_wall(self.kind, view='wall', collection=cid)

    def _search(self):
        query = menu.ask_search(self.kind)
        if query:
            library = self._shown()
            show_list(self.kind, search(library, query), None, self.favs, query=query, library=library,
                      store=self.store)

    # ---- the C menu ------------------------------------------------------------------------

    def _menu(self, lane):
        """C on a cover: the collection's menu, in three sections. Returns what to do once the lock
        is let go (opening another window), or None."""
        cid, builtin = None, True
        if lane is not None and lane < len(self.lanes):
            cid, _, builtin = self.lanes[lane]
        options, manage = [], [('create', tr(32158))]
        if cid is not None:
            options.append(('wall', tr(32167)))
            options.append(('sort', tr(S_SORT), tr(K.SORT_LABELS[K.sort_name(self.store.sort_of(cid))]), False))
            if not builtin:
                options += self._hide_entry(cid)
                position = self.store.index(cid)
                for move in K.moves(position, len(self.store.items)):
                    manage.append((move, tr(S_MOVE_UP if move == 'up' else S_MOVE_DOWN)))
                manage.append(('rename', tr(32159)))
                if self.store.is_smart(cid):
                    manage.append(('smart', tr(collectionui.S_CHANGE_SMART)))
                manage.append(('delete', tr(32160)))
            elif cid == 'new':
                manage.append(('days', tr(32173).format(self.days)))
        system = [('search', tr(32092)), ('exit', tr(32408))]
        choice = menu.show_sections(list(zip(S_SECTIONS, (options, manage, system))))
        return self._choose(choice, cid)

    def _hide_entry(self, cid):
        """Hide from Main Movies (or Main TV Shows): On / Off beside it, and a note when the smart playlist
        behind the collection is gone (nothing is hidden then). Only where the library has smart playlists."""
        if not collectionui.SP.supports(self.kind.name):
            return []
        on = self.store.excluded(cid)
        value = menu.on_off(on)
        if self.store.is_smart(cid) and not collectionui.SP.exists(self.store.smart(cid)):
            value = f'{value} · {tr(collectionui.S_PLAYLIST_MISSING)}'
        label = collectionui.S_HIDE_MAIN_TV if self.kind.name == 'tv' else collectionui.S_HIDE_MAIN
        return [('hide', tr(label), value, on)]

    def _choose(self, choice, cid):
        if choice == 'wall':
            return ('open', cid)
        if choice == 'search':
            return ('search', None)
        if choice == 'exit':
            self._close()
        elif choice == 'create':
            new = collectionui.create_collection(self.kind, self.store)
            if new:
                self.cid = new
                self._refresh_to(new)
        elif choice == 'sort':
            self._choose_sort(cid)
        elif choice == 'hide':
            self.store.set_excluded(cid, not self.store.excluded(cid))
            collectionui.SP.invalidate()                 # the main wall re-reads the playlist when it reopens
            self._refresh()
        elif choice in ('up', 'down'):
            if self.store.move(cid, -1 if choice == 'up' else 1):
                row = self._current()
                self._refresh_to(cid, row[0].key if row else None)
        elif choice == 'rename':
            name = collectionui.ask_name(collectionui.name_of(cid, self.store))
            if name:
                self.store.rename(cid, name)
                self._refresh()
        elif choice == 'smart':
            if collectionui.change_playlist(self.kind, self.store, cid):
                self._refresh()
        elif choice == 'delete':
            name = collectionui.name_of(cid, self.store)
            if xbmcgui.Dialog().yesno(tr(32170).format(name), tr(32171)):
                lane = self._lane_index(cid)
                self.store.delete(cid)
                self._refresh_to(self.lanes[max(0, lane - 1)][0])
        elif choice == 'days':
            self._choose_days()
        return None

    def _choose_sort(self, cid):
        keys = list(K.SORTS)
        pre = keys.index(K.sort_name(self.store.sort_of(cid)))
        i = xbmcgui.Dialog().select(tr(S_SORT), [tr(K.SORT_LABELS[k]) for k in keys], preselect=pre)
        if i >= 0:
            self.store.set_sort(cid, keys[i])
            self._refresh_to(cid)

    def _choose_days(self):
        options = [tr(32174).format(d) for d in C.NEW_DAYS_CHOICES]
        pre = C.NEW_DAYS_CHOICES.index(self.days) if self.days in C.NEW_DAYS_CHOICES else -1
        i = xbmcgui.Dialog().select(tr(32181), options, preselect=pre)
        if i >= 0:
            self.days = C.NEW_DAYS_CHOICES[i]
            ADDON.setSettingInt('new_days', self.days)
            self._refresh()

    # ---- library changes -------------------------------------------------------------------

    def _refresh_status(self):
        """The cache may predate the latest plays: bring play state and dates up to date."""
        from dataclasses import replace
        from .library import fetch_status
        status = fetch_status(self.kind.name)
        with self.lock:
            if self.closing:
                return
            self.all_movies = [replace(m, **status[m.key]) if m.key in status else m for m in self.all_movies]
            self._refresh()

    def _item_changed(self, key):
        threading.Thread(target=self._refresh_item, args=(key,), daemon=True).start()

    def _refresh_item(self, key):
        item = self.kind.fetch_one(key)
        with self.lock:
            if self.closing:
                return
            current = next((m for m in self.all_movies if m.key == key), None)
            if item is None or current is None:
                self._start_reload()
                return
            if self.kind.has_extra:
                item = self.kind.carry(item, current)
            self.all_movies = [item if m.key == key else m for m in self.all_movies]
            self._refresh()

    def _start_reload(self):
        if self.loading:
            self.reload_again = True
            return
        self.loading = True
        threading.Thread(target=self._reload_worker, daemon=True).start()

    def _reload_worker(self):
        while True:
            self.reload_again = False
            total = self.kind.total()
            items = in_title_order(self.kind, self.kind.fetch_all() if total else [])
            if not self.reload_again:
                break
        with self.lock:
            self.loading = False
            if self.closing:
                return
            old = {m.key: m for m in self.all_movies} if self.kind.has_extra else {}
            self.all_movies = [self.kind.carry(m, old.get(m.key)) for m in items] if old else items
            self._refresh()
        if items:
            cache.save(total, [m.to_cache() for m in self.all_movies], False, self.kind.name)


def show_lanes(kind, cid=None, focus=None):
    """Run the Collections view (on collection `cid` with cover `focus` under the frame, if given)."""
    menu.wait_for_dialogs()
    root, name, layout, stage = lanes_xml(kind)
    window = LanesWindow(name, root, 'Default', '1080i', kind=kind, cid=cid, focus=focus, layout=layout, stage=stage)
    modal.run(window)
    del window
