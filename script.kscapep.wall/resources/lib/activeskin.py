"""Is KScapeP the skin Kodi draws right now?

KScapeX's wall add-on (script.kscapex.wall) is installed beside this one and its service starts
at the same time, so both services live for the whole session whichever skin is loaded. They
share one namespace of Home window properties (kscape.display.*, kscape.perf, kscape.demo.*)
and write skin strings, which belong to the active skin alone: only the add-on whose skin is
active may write them. The wall's own windows need no check - they can only exist under
KScapeP - so this guards the service loops and the playback requests they receive.
"""
import xbmc

SKIN = 'skin.kscapep'


def yes():
    """True while skin.kscapep is the active skin (Kodi reports the skin's add-on id)."""
    return xbmc.getSkinDir() == SKIN
