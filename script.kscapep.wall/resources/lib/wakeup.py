"""Wake from the screensaver straight to Movies > Covers.

Any remote or keyboard press that ends the screensaver would otherwise return to whatever was on
screen. While KScapeP is the skin, ending it instead closes what was open, goes Home and opens
the Movies cover wall (the same request as Home > Movies with the view set to Covers).

It never redirects while something plays (the viewer is watching, or the screensaver started
over playback), and ignores a second wake within DEBOUNCE_S, since Kodi can report one wake more
than once and the first request is still opening its view.

The service (service.py) runs follow(); should_open() is the whole decision, kept apart from
Kodi so tests cover it.
"""
import threading
import time

import xbmc

DEBOUNCE_S = 5.0                    # a wake closer than this to the last handled one is ignored
HOME_WAIT_S = 3.0                   # how long to wait for Home before opening the wall anyway
COVERS = 'RunScript(script.kscapep.wall,movies,covers)'
MOVIES_TAB = 'SetFocus(9000,0,absolute)'   # Home's bar (skin.kscapep Home.xml): Movies is its first item


def should_open(skin_active, playing, now, last, debounce=DEBOUNCE_S):
    """True if this wake should open the cover wall. `last` is when one was last handled (None:
    never), on the same clock as `now`."""
    if not skin_active or playing:
        return False
    return last is None or now - last >= debounce


class WakeMonitor(xbmc.Monitor):
    def __init__(self, clock=time.monotonic):
        super().__init__()
        self.clock = clock
        self.last = None
        self.lock = threading.Lock()

    def onScreensaverDeactivated(self):
        from resources.lib import activeskin
        now = self.clock()
        with self.lock:
            if not should_open(activeskin.yes(), xbmc.Player().isPlaying(), now, self.last):
                return
            self.last = now
        # The callback runs on Kodi's notification thread: open the wall from a worker.
        threading.Thread(target=self.open_covers, daemon=True).start()

    def open_covers(self):
        """Close dialogs and views, go Home, focus Movies, then open Movies > Covers. modal.claim() closes any
        wall left open under Home, so wait for Home to be the active window first."""
        xbmc.executebuiltin('Dialog.Close(all,true)')
        xbmc.executebuiltin('ActivateWindow(home)')
        waited = 0.0
        while waited < HOME_WAIT_S and not xbmc.getCondVisibility('Window.IsActive(home)'):
            if self.waitForAbort(0.1):
                return
            waited += 0.1
        if xbmc.Player().isPlaying():                # playback began meanwhile: leave it alone
            return
        xbmc.executebuiltin(MOVIES_TAB)              # so Back from the wall lands on Movies, not where Home was left
        xbmc.executebuiltin(COVERS)


def follow():
    """Service thread: keep a WakeMonitor alive until Kodi exits."""
    mon = WakeMonitor()
    while not mon.abortRequested():
        if mon.waitForAbort(60):
            break
