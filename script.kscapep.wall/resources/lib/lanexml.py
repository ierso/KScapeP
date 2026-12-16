"""The Collections view's window XML: the Covers wall's pieces, one lane per row (lanes.py).

Built from the wall's layout (geometry.py) with the wall's own pieces (wallxml.py): the recycled
cover slots with their poster, fallback title, format badge and heart, the amber focus frame bars, and
the black masks. Nothing here is a Kodi list to scroll: like the wall, the window (lanewindow.py) binds
the slots and moves cameras and the frame with runtime slide animations, so the frame glides and the
lanes pan exactly as they do on Covers.

Unlike the wall, every lane has a camera of its own: a lane scrolls by itself and keeps its place while
another is browsed. So the window holds a few lane rows (lanes.pool_rows), each reused for whichever lane
comes into view, and each with its own slots, x camera and focus frame.

tools/gen_collections_xml.py writes the shipped files for a 16:9 screen: script-kscape-lanes.xml
(2:3 posters: movies, TV shows) and script-kscape-lanes-square.xml (album covers). On an ultrawide
screen or in a CinemaScope band (display.py) the window builds the XML for its adapted layout
(G.adapt) here and opens it from the add-on's profile folder (wallxml.prepare).

Control ids (j = 0..R-1 the lane rows, R = lanes.pool_rows; k = j * pool_cols + i the slots):
  900          focus sink (keeps Kodi delivering actions to the window)
  998          viewport group, at the view (the screen, or a CinemaScope band)
  1000         the stack: placed at minus the camera's y by a runtime slide animation (window.Glide)
  1400+j       lane row j, placed at its lane's y by Python: its name (1100+j, Window.Property(lane<j>))
               and 1200+j, the lane's x camera (a runtime slide animation), which holds 10000+k, the
               slots (drawn from Container(1990)'s item k), and 1300+j, the amber focus frame, shown
               while Window.Property(kscape.frame) is j
  1006         empty group the window's Pool expects
  1950         message when there are no collections
  1971-1974    black masks outside a band
"""
import re

from . import geometry as G
from . import lanes as K
from . import wallxml as W

HEAD_FONT = 'kscape_title'
HEAD_BASE, CAM_BASE, FRAME_BASE, ROW_BASE = 1100, 1200, 1300, 1400
PROP_FRAME = 'kscape.frame'
BG = 'FF060607'                # the cover wall's black


def slots(j, L):
    """The wall's slot XML for lane row j: ids and data-list indexes moved to its own block."""
    text = W.slot(10000, L._replace(pool_rows=1))
    off = j * L.pool_cols
    text = text.replace('<control type="group" id="1006">', '<control type="group">')
    text = re.sub(r'ListItemAbsolute\((\d+)\)', lambda m: f'ListItemAbsolute({int(m.group(1)) + off})', text)
    return re.sub(r'id="(1\d{4})"', lambda m: f'id="{int(m.group(1)) + off}"', text)


def frame(j, L):
    """The wall's focus frame (wallxml.focus_frame), one per lane row so it moves with its lane's camera."""
    t, tx = L.frame, G.fx(L)
    w, h = L.cover_w + 2 * tx, L.cover_h + 2 * t
    bars = [(0, 0, w, t), (0, h - t, w, t), (0, t, tx, h - 2 * t), (w - tx, t, tx, h - 2 * t)]
    out = [f'''					<control type="group">
						<description>Focus frame of lane row {j}: shown while Window.Property(kscape.frame) is {j}</description>
						<visible>String.IsEqual(Window.Property({PROP_FRAME}),{j})</visible>
						<animation effect="fade" start="0" end="100" time="{W.FRAME_FADE_MS}">Visible</animation>
						<animation effect="fade" start="100" end="0" time="120">Hidden</animation>
						<control type="group" id="{FRAME_BASE + j}">
							<width>{w}</width>
							<height>{h}</height>''']
    for x0, y0, bw, bh in bars:
        out.append(f'''							<control type="image">
								<left>{x0}</left>
								<top>{y0}</top>
								<width>{bw}</width>
								<height>{bh}</height>
								<texture colordiffuse="{W.AMBER}">kscape-white.png</texture>
							</control>''')
    out.append('						</control>\n					</control>')
    return '\n'.join(out)


def row(j, L, sx):
    return f'''				<control type="group" id="{ROW_BASE + j}">
					<description>Lane row {j}: placed at its lane's y by the window</description>
					<control type="label" id="{HEAD_BASE + j}">
						<left>{K.side(L, sx)}</left>
						<width>{L.view[2] - K.side(L, sx) - 40}</width>
						<height>{K.HEAD_H}</height>
						<aligny>bottom</aligny>
						<font>{HEAD_FONT}</font>
						<textcolor>FFFFFFFF</textcolor>
						<label>$INFO[Window.Property(lane{j})]</label>
					</control>
					<control type="group" id="{CAM_BASE + j}">
						<description>Lane row {j}'s camera: slid sideways by the window</description>
						<control type="group">
							<top>{K.cover_top(L)}</top>
{slots(j, L)}
						</control>
{frame(j, L)}
					</control>
					<control type="image">
						<description>Lane row {j}'s vignette at its right edge while covers remain beyond it (the info screen's side shadow); the window sets lanemore{j}</description>
						<left>{L.view[2] - K.VIGNETTE_W}</left>
						<top>{K.HEAD_H + K.HEAD_GAP}</top>
						<width>{K.VIGNETTE_W}</width>
						<height>{L.cover_h + 2 * L.frame}</height>
						<texture colordiffuse="{BG}" flipx="true">kscape-hfade.png</texture>
						<visible>!String.IsEmpty(Window.Property(lanemore{j}))</visible>
						<animation effect="fade" start="0" end="100" time="250">Visible</animation>
						<animation effect="fade" start="100" end="0" time="250">Hidden</animation>
					</control>
				</control>'''


def masks(L):
    """Black outside the band (a CinemaScope band or the safe area), over anything that reaches past it."""
    vx, vy, vw, vh = L.view
    boxes = ((0, 0, G.SCREEN_W, vy), (0, vy + vh, G.SCREEN_W, G.SCREEN_H - vy - vh),
             (0, vy, vx, vh), (vx + vw, vy, G.SCREEN_W - vx - vw, vh))
    out = []
    for n, (x, y, w, h) in enumerate(boxes):
        if w > 0 and h > 0:
            out.append(f'''		<control type="image" id="{1971 + n}">
			<description>Mask outside the band</description>
			<left>{x}</left>
			<top>{y}</top>
			<width>{w}</width>
			<height>{h}</height>
			<texture colordiffuse="FF000000">kscape-white.png</texture>
		</control>
''')
    return ''.join(out)


def build(L, sx=1.0):
    """The window XML for layout `L` on a screen stretched by `sx` (display.stage)."""
    W.SX = sx
    try:
        return _build(K.lane_layout(L), sx)
    finally:
        W.SX = 1.0


def _build(L, sx):
    vx, vy, vw, vh = L.view
    rows = '\n'.join(row(j, L, sx) for j in range(L.pool_rows))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- GENERATED by tools/gen_collections_xml.py from resources/lib/lanexml.py ({L.name} covers). Do not edit by hand. -->
<window>
	<defaultcontrol always="true">900</defaultcontrol>
	<controls>
		<control type="image">
			<width>{G.SCREEN_W}</width>
			<height>{G.SCREEN_H}</height>
			<texture colordiffuse="{BG}">kscape-white.png</texture>
		</control>
		<control type="button" id="900">
			<pulseonselect>false</pulseonselect>
			<description>Focus sink: the window handles all navigation itself</description>
			<left>-200</left>
			<top>-200</top>
			<width>1</width>
			<height>1</height>
			<texturefocus/>
			<texturenofocus/>
		</control>
		<control type="list" id="1990">
			<description>Data for the slots (window.Pool)</description>
			<left>-4000</left>
			<top>-4000</top>
			<width>10</width>
			<height>10</height>
			<itemlayout width="10" height="10"/>
			<focusedlayout width="10" height="10"/>
		</control>
		<control type="group" id="998">
			<description>Viewport: the screen, or a CinemaScope band</description>
			<left>{vx}</left>
			<top>{vy}</top>
			<width>{vw}</width>
			<height>{vh}</height>
			<control type="group" id="1000">
				<description>The stack: slides up and down</description>
				<control type="group" id="1006"/>
{rows}
			</control>
		</control>
		<control type="label" id="1950">
			<description>No collections</description>
			<left>{vx + (vw - 1400) // 2}</left>
			<top>{vy + (vh - 200) // 2}</top>
			<width>1400</width>
			<height>200</height>
			<align>center</align>
			<aligny>center</aligny>
			<font>kscape_title</font>
			<textcolor>FFE6E6EA</textcolor>
			<wrapmultiline>true</wrapmultiline>
		</control>
{masks(L)}	</controls>
</window>
'''
