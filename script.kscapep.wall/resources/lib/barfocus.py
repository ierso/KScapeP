"""Arrowing onto Movies or TV Shows on Home's bar puts focus on that category's Covers card.

A horizontal Kodi list moves its own selection on Left/Right and only runs its onleft/onright
at the two ends, so the skin cannot react to the move. The service watches which tab the bar is
on instead: when it changes while the bar has focus, and the tab has view cards, focus goes to
its card column (Home.xml's lists 9021 Movies, 9023 TV Shows; Covers is their second card).
Home itself opens on its tab's Covers too (on_arrival), for Movies and TV Shows.
Coming back to the bar with Back leaves the tab as it was, so focus stays on the bar.

The service (service.py) runs follow(); target() is the whole decision, kept apart from Kodi so
tests cover it.
"""
import xbmc

POLL_S = 0.1
ARRIVAL_POLLS = 20                                 # 2 s of tries to focus Covers once Home opens
BAR_TAB = 'Container(9000).ListItem.Property(id)'          # Home.xml: movies, tv, system, power
COVERS = {'movies': 'SetFocus(9021,1,absolute)', 'tv': 'SetFocus(9023,1,absolute)'}
CARDS_ON = 'Skin.HasSetting(HomeViewCards) + System.AddonIsEnabled(script.kscapep.wall)'


def target(previous, tab, bar_focused, cards_on):
    """The builtin to run for this poll, or None, for a tab the bar has just landed on. `previous`
    is the tab seen last poll (None: none yet), `tab` the one now."""
    if previous is None or tab == previous or not (bar_focused and cards_on):
        return None
    return COVERS.get(tab)


def on_arrival(tab, in_cards, cards_on):
    """The builtin to run while Home has just opened (first polls): focus its tab's Covers, unless
    focus is in the cards already. Home opens with the bar focused (Home.xml's defaultcontrol)."""
    if in_cards or not cards_on:
        return None
    return COVERS.get(tab)


def follow():
    """Service thread: watch Home's bar until Kodi exits."""
    from resources.lib import activeskin
    mon = xbmc.Monitor()
    previous = None
    arriving = 0                                     # polls left to land focus after Home opens
    while not mon.abortRequested():
        try:
            if activeskin.yes() and xbmc.getCondVisibility('Window.IsActive(home)'):
                tab = xbmc.getInfoLabel(BAR_TAB)
                cards_on = xbmc.getCondVisibility(CARDS_ON)
                if previous is None:
                    arriving = ARRIVAL_POLLS
                action = target(previous, tab, xbmc.getCondVisibility('Control.HasFocus(9000)'), cards_on)
                if arriving and tab:
                    # the cards may not be showing for a moment after Home opens: try until focus is in them
                    in_cards = xbmc.getCondVisibility('Control.HasFocus(9021) | Control.HasFocus(9023)')
                    action = action or on_arrival(tab, in_cards, cards_on)
                    arriving = 0 if in_cards or action is None else arriving - 1
                previous = tab or previous
                if action:
                    xbmc.executebuiltin(action)
            else:
                previous = None
                arriving = 0
        except Exception as e:                       # never take the service down with it
            xbmc.log(f'kscape: bar focus: {e}', xbmc.LOGWARNING)
        if mon.waitForAbort(POLL_S):
            break
