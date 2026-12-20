# Changelog

All notable changes to KScapeP (`skin.kscapep` and `script.kscapep.wall`, which share a version number).

## [Unreleased]

## [0.28.0] - 2026-12-19

### Added
- Skin settings > Movie versions > Wider posters (0.7:1 instead of 2:3): cover cells on the Covers wall and
  Collections lanes, and the info poster, take a 0.7:1 shape instead of 2:3. Off by
  default; applies the next time a wall opens.

### Changed
- Home's background is layered: a black base, the 16:9 fanart under a 60% black veil, and in CinemaScope an
  elliptical vignette that fades in from the edges, so the corners are darkest.
- The Home background no longer shows the movie's clear logo. The CinemaScope fanart is brighter, with a
  vignette at each side of the band.
- The Home view-card dim now matches the navigation bar's state.
- The scan progress bar sits at the top right.

### Fixed
- A 1 px speckled strip along the right edge of covers on the Covers wall and Collections lanes.
- Returning to Collections from a movie's info screen no longer re-places the lanes, so the view no longer
  jumps up and the lanes overlap for a frame.

## [0.27.0] - 2026-12-16

### Added
- A vignette at the right edge of each Collections lane while covers remain beyond it; it goes once the
  lane's last cover is in view.
- Your own collections on the Home Collections card, drawn as lanes, and a Covers card wall that repeats
  titles to fill a short library.
- Per-collection sort order in the C menu: Collection Order, Alphabetical, Date Added or Year.

### Changed
- Movies, TV Shows and Music > Collections is now a vertical stack of swimlanes: one lane per collection,
  its name above a single strip of covers drawn as the Covers wall draws them (size, gutter, amber focus
  frame gliding to the next cover, pan easing, mouse hover), laid out for 16:9, ultrawide and CinemaScope.
  The bottom tab bar and the four-poster preview are gone. The Scenes and Demo Scripts lists keep their
  earlier screen.
- Each lane scrolls on its own and remembers the cover you left it on. Left / Right slide the lane under a
  fixed amber frame, and wrapping from one end to the other snaps. Up / Down go to the lane above or below.
- C on a cover opens the collection's menu in three sections: Collection Options (Open as cover wall,
  Sort by, Hide from Main), Manage Collections (New, Move up / down, Rename, Change smart playlist,
  Delete) and System Actions (Search, Exit to Home Page).
- On Home, the Collections card is drawn as swimlanes. With a CinemaScope Aspect setting the cards are
  drawn at 2.39:1, the active tab is 25% wider with the cards scaled to it, and the card titles line up with
  "TV Shows". The card borders follow the Aspect setting without reloading.
- The Home navigation bar and the dialog dim run to the screen edges in CinemaScope.

## [0.26.0] - 2026-12-16

### Added
- Opening Movies > Covers after the screensaver ends, as Home's Movies and TV Shows already open on Covers.
- A seam shadow where the focused cover meets the info panel on the wall.
- A studio row on the movie info screen, a fade at the top of the sidebar menu when entries scroll off, and
  sidebar arrows drawn as an image.
- The list views fill the whole CinemaScope band: wider tables, a right-edge vignette while columns remain
  to scroll to, and shadows against the title column.

### Changed
- Home is a carousel: the nav bar slides with a fixed active block, one amber frame slides between the
  cards, and the tabs have a shadowed active tile and title case. The System submenu is gone, and Power
  opens the power dialog.
- Movie info and browse screens follow one layout: a 0.7:1 poster, a wider sidebar with a static synopsis,
  matching header strip, panel, dim and side vignettes, and content spacing and type reworked. Their dim and
  vignettes sit outside the display zoom group, and the C menu's dim and vignettes stretch to the full width.
- Dialog backdrops fade, the info frame sits flush with the bottom, and content dialogs keep the larger
  KScapeX scale. Info and browse panels are masked to the CinemaScope band.
- Sidebar and settings focus bars fade, and the sidebar casts a shadow. The Collections tab bar matches Home's nav.
- List column heads are larger, the list background is full-bleed, and scrolled columns are masked.

### Fixed
- A (0,0) selection frame artifact on the wall, by waiting until the window and layout are ready.
- A transition animation bug entering Collections, and a brief loading message shown before it opened.

## [0.25.1] - 2026-12-09

### Added
- An Interface item in the System submenu on Home, which opens Kodi's Interface settings.

### Changed
- This repository now holds KScapeP only. `skin.kscapex` and `script.kscapex.wall` are removed, and
  the build and generator tools (`build_zips.sh`, `gen_*.py`, `kodi_smoke_test.sh`) target
  `skin.kscapep` and `script.kscapep.wall` directly, without the old KScapeX variant option.
- `gen_badges.py` keeps the hand-written part of `badges.py` when it regenerates.
- README documents installation, building the zips and development.

## [0.25.0] - 2026-12-08

The first release of KScapeP, forked from [stefxg/KScapeX](https://github.com/stefxg/KScapeX) 0.24.1
(itself based on [Oxiadust/KScape](https://github.com/Oxiadust/KScape)).

### Added
- Smart playlist collections. A collection can now follow one of Kodi's video smart playlists (movies or
  TV shows), so it stays in step with your library. In Collections, press C and choose New collection to
  pick Manual or Smart Playlist, or Change smart playlist to point an existing one at another playlist.
- Hide from Main Movies (Main TV Shows in the TV library). Turn it on in a smart collection's tab menu to
  keep its titles off the main wall and list. They still appear in the collection itself, in Search and in
  Explore. If the playlist has gone missing, the menu says so and nothing is hidden.
- Reorder collections. In Collections, press C and choose Reorder collections to move tabs up and down in
  a dialog that shows the new order as you go.
- Skin Settings > Collections now lets you show or hide the built-in New, Paused, Played, Scenes and
  Demo Scripts tabs.
- The Home view cards (List, Covers and Collections) are back above Movies and TV Shows, restored from
  KScape. They are off by default; turn on "Show the view cards above Movies and TV Shows" in
  Skin Settings > Home screen.
- A Graphite - Amber colour theme, now that Blue is the default.
- Skin Settings > Power menu: an opt-in toggle (off by default) that makes Quit close dialogs and start the
  screensaver instead of quitting Kodi, so HDMI-CEC setups can standby and wake from the remote.

### Changed
- The default colour theme is now Blue - Amber, with a new blue and amber palette.
- Titles now sort in a single A-Z order in the wall, lists, collections and smart playlists sorted by
  title. "The", "A", "An" and leading punctuation are ignored, so "The 'Burbs" sits under B.
- The wall's focus panel shows only the title and synopsis. The resolution badge and the TMDB and
  Tomatometer scores now appear in the details view.
- Dialogs and panels are scaled the same way as in the original KScape.
- The wall add-on's background services only run while KScapeP is the active skin, so KScape, KScapeX and
  KScapeP can be installed side by side.

### Fixed
- The cover wall no longer flashes when you enter or leave the list view.
- The movie list sort order, and the A-Z sort key for titles in grouped collections.
