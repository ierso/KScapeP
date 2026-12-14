"""Collections as swimlanes (pure Python): one horizontal strip of covers per collection, stacked
vertically. The window is lanewindow.py, its XML lanexml.py.

It is the Covers wall with its rows made lanes: a grid of cells (col, lane) on the wall's cover size
and pitch, one camera over it (the wall's own: lanewindow.py glides it and the focus frame with the
wall's Glide), and each lane's name above its covers. Moving is deterministic:

  Left / Right   along the lane and wrapping: Right on the last cover goes to the first, Left on the
                 first goes to the last (the camera runs back to the start)
  Up / Down      the lane above / below (no wrap past the first or last lane), always on its first
                 cover, never the same column; the lane comes to the top of the view

Cells are in wall pixels: cover (col, lane) has its top-left at cell_xy(). The camera is the wall
pixel at the view's top-left; the wall draws everything at minus the camera.
"""
import math

from . import collectionmodel as C

HEAD_H = 62                    # a lane's name
HEAD_GAP = 4                   # name to the focus frame's top bar
LANE_GAP = 26                  # below a lane
SIDE = 84                      # the first cover's distance from the view's left edge (16:9)
TOP_PAD = 24                   # above the lane at the top of the view

SORTS = ('collection', 'alpha', 'added', 'year')
DEFAULT_SORT = SORTS[0]
SORT_LABELS = {'collection': 32710, 'alpha': 32711, 'added': 32712, 'year': 32713}


# ---- geometry (L: a wall Layout, geometry.py; lane_layout() for the grid) ---------------------

def lane_h(L):
    """Height of one lane: its name, the covers with the frame round them, and the gap below."""
    return HEAD_H + HEAD_GAP + L.cover_h + 2 * L.frame + LANE_GAP


def cover_top(L):
    """A cover's distance below its lane's top."""
    return HEAD_H + HEAD_GAP + L.frame


def side(L, sx=1.0):
    """The first cover's left edge in the view; a width, so it follows the screen's stretch."""
    return max(16, int(round(SIDE / sx)))


def pool_rows(L):
    """Lanes the recycled slots cover: those in view and a spare either side."""
    return int(math.ceil(L.view[3] / float(lane_h(L)))) + 2


def lane_layout(L):
    """`L` as the grid the wall machinery runs on: a lane is a row of the grid (pitch_y one lane)."""
    return L._replace(pitch_y=lane_h(L), pool_rows=pool_rows(L))


def cell_xy(L, col, lane):
    """Top-left of a cover in wall pixels."""
    return col * L.pitch_x, lane * lane_h(L) + cover_top(L)


def _x_range(L, sx, count):
    """The camera's leftmost and rightmost x for a lane of `count` covers: the first cover sits at
    the side margin, the last one clears the right edge by as much."""
    vw = L.view[2]
    lo = -side(L, sx)
    hi = (count - 1) * L.pitch_x + L.cover_w + side(L, sx) - vw
    return lo, max(lo, hi)


def camera_x(L, sx, count, col):
    """Camera x for cover `col` of a lane of `count`: the cover centred, clamped to the lane."""
    lo, hi = _x_range(L, sx, count)
    x = col * L.pitch_x + L.cover_w / 2.0 - L.view[2] / 2.0
    return int(round(max(lo, min(hi, x))))


def _y_range(L, lanes):
    vh = L.view[3]
    lo = -TOP_PAD
    total = lanes * lane_h(L) - LANE_GAP
    return lo, max(lo, total - vh)


def camera_y(L, lanes, lane):
    """Camera y with `lane` at the top of the view (its name under TOP_PAD), clamped so the last lanes
    do not leave an empty view below them."""
    lo, hi = _y_range(L, lanes)
    return int(round(max(lo, min(hi, lane * lane_h(L) - TOP_PAD))))


def camera(L, sx, counts, cell):
    """The camera that frames `cell` = (col, lane): across, the cover centred (the wall's rule); down,
    the lane at the top. `counts` is how many covers each lane has."""
    col, lane = cell
    return camera_x(L, sx, counts[lane], col), camera_y(L, len(counts), lane)


def reveal(L, sx, counts, cell, current):
    """The camera showing `cell` whole (with its frame) moving the wall as little as possible: `current`
    itself when it is on screen already (the mouse: centring would carry the cover from under the
    pointer; the wall's camera_reveal)."""
    col, lane = cell
    vw, vh = L.view[2], L.view[3]
    x, y = cell_xy(L, col, lane)
    fx, fy = L.frame_x if L.frame_x is not None else L.frame, L.frame
    cx, cy = current
    lo, hi = _x_range(L, sx, counts[lane])
    gap = L.pitch_x - L.cover_w
    if cx > x - fx:
        cx = x - fx - gap
    elif cx < x + L.cover_w + fx - vw:
        cx = x + L.cover_w + fx - vw + gap
    cx = max(lo, min(hi, cx))
    if y - fy - HEAD_H < cy or y + L.cover_h + fy > cy + vh:
        cy = camera_y(L, len(counts), lane)
    return int(round(cx)), int(round(cy))


def cell_at(L, camera, x, y, counts):
    """The cover under view point (x, y) with the camera at `camera`: (col, lane), or None over a
    gutter, a name, or past the end of a lane."""
    wx, wy = x + camera[0], y + camera[1]
    if wx < 0 or wy < 0:
        return None
    lane, col = int(wy // lane_h(L)), int(wx // L.pitch_x)
    if lane >= len(counts) or col >= max(1, counts[lane]):
        return None
    if not 0 <= wx - col * L.pitch_x <= L.cover_w:
        return None
    if not 0 <= wy - lane * lane_h(L) - cover_top(L) <= L.cover_h:
        return None
    return col, lane


def item_at(rows, empty, col, lane):
    """The item of cell (col, lane): a cover, an empty lane's one card (`empty[lane]`), or None past a
    lane's ends. A negative column is None: indexing it would give the lane's last cover, drawn
    left of the first."""
    if not 0 <= lane < len(rows) or col < 0:
        return None
    if col < len(rows[lane]):
        return rows[lane][col][0]
    return empty[lane] if not rows[lane] and col == 0 else None


# ---- moves ----------------------------------------------------------------------------------

def step(cell, key, counts):
    """The cell Left / Right / Up / Down ('left', 'right', 'up', 'down') leads to from `cell`."""
    col, lane = cell
    if key in ('left', 'right'):
        n = counts[lane]
        return (((col + (1 if key == 'right' else -1)) % n if n else 0), lane)
    target = max(0, min(len(counts) - 1, lane + (1 if key == 'down' else -1)))
    return (0, target) if target != lane else cell


def wraps(before, after):
    """Whether a move from `before` to `after` ran from one end of a lane to the other (Left on the
    first cover, Right on the last): shown as a snap, not a glide across the whole lane."""
    return before[1] == after[1] and abs(after[0] - before[0]) > 1


# ---- order ----------------------------------------------------------------------------------

def sort_name(key):
    return key if key in SORTS else DEFAULT_SORT


def _alpha(item):
    from .moviesets import title_sort_key
    return title_sort_key(item)


def _added(item):
    d = C.parse_date(getattr(item, 'dateadded', ''))
    return d.timestamp() if d else 0


def ordered(rows, key):
    """(item, stored key) rows of a lane in the order `key` names: 'collection' is the
    collection's own order (as given); Alphabetical is A-Z (as the Movies list); Date Added
    newest first; Year newest first. Ties keep the collection's order."""
    key = sort_name(key)
    if key == 'alpha':
        return sorted(rows, key=lambda r: _alpha(r[0]))
    if key == 'added':
        return sorted(rows, key=lambda r: -_added(r[0]))
    if key == 'year':
        return sorted(rows, key=lambda r: -(getattr(r[0], 'year', 0) or 0))
    return list(rows)


def moves(position, count):
    """['up', 'down'] for the user's collection at `position` of `count`, leaving out the one
    with nowhere to go (a lane that is first cannot move up)."""
    return [m for m, ok in (('up', position > 0), ('down', 0 <= position < count - 1)) if ok]
