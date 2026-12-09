"""Reorder collections (KScapeP): the user's collections as rows of a name and [up] [down] buttons, then
Done (script-kscape-reorder.xml, made by tools/gen_reorder_xml.py).

Up and Down move focus between the rows and Done, Left and Right between a row's two buttons. Select
on [up] or [down] swaps the collection one place at once - the order is saved each time - and focus
stays on that collection's same button on its new row, or on its other button where that one is off
(the first row has no [up], the last no [down]; nothing wraps). Back or Done closes. The focus rules
are collectionmodel.reorder_focus / moved_focus.
"""
import xbmcaddon
import xbmcgui

from . import collectionmodel as C

ADDON = xbmcaddon.Addon('script.kscapep.wall')
S_DONE, S_TITLE, S_HINT = 32604, 32607, 32608
NAME, UP, DOWN, DONE = 400, 500, 600, 700           # control ids (tools/gen_reorder_xml.py)
LIST_TOP, ROW_H = 128, 58                          # tools/gen_reorder_xml.py: list, row height
MARGIN, DONE_GAP, DONE_H, BOTTOM_PAD = 30, 18, 58, 30
SCREEN_H = 1080
CLOSE = (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_CONTEXT_MENU)
KEYS = {xbmcgui.ACTION_MOVE_UP: 'up', xbmcgui.ACTION_MOVE_DOWN: 'down',
        xbmcgui.ACTION_MOVE_LEFT: 'left', xbmcgui.ACTION_MOVE_RIGHT: 'right'}


def tr(string_id):
    return ADDON.getLocalizedString(string_id)


def control_id(focus):
    col, i = focus
    return DONE if col == 'done' else (UP if col == 'up' else DOWN) + i


def focus_of(cid):
    """(col, row) of control id `cid`, or None when it is not one of the dialog's buttons."""
    if cid == DONE:
        return 'done', 0
    for col, base in (('up', UP), ('down', DOWN)):
        if base <= cid < base + C.REORDER_ROWS:
            return col, cid - base
    return None


class ReorderDialog(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args)
        self.store = kwargs['store']
        self.changed = False
        self.last = 'down'                       # the button Up from Done lands on

    def onInit(self):
        self.setProperty('title', tr(S_TITLE))
        self.setProperty('hint', tr(S_HINT))
        self.setProperty('done', tr(S_DONE))
        self._fill()
        self._focus(C.settle('down', 0, len(self.store.items)))

    # ---- what is shown ------------------------------------------------------------------

    def _fill(self):
        n = len(self.store.items)
        for i in range(C.REORDER_ROWS):
            c = self.store.items[i] if i < n else None
            self.setProperty(f'r{i}.name', f'{i + 1}.  {c["name"]}' if c else '')
            self.setProperty(f'r{i}.top', '1' if i == 0 else '')              # [up] off in the first row
            self.setProperty(f'r{i}.bottom', '1' if i == n - 1 else '')       # [down] off in the last
        height = LIST_TOP + n * ROW_H + DONE_GAP + DONE_H + BOTTOM_PAD
        self.getControl(110).setHeight(height)
        self.getControl(100).setPosition(560, max(40, (SCREEN_H - height) // 2))
        self.getControl(DONE).setPosition(MARGIN, LIST_TOP + n * ROW_H + DONE_GAP)

    def _focus(self, focus):
        if focus[0] != 'done':
            self.last = focus[0]
        self.setFocusId(control_id(focus))

    # ---- keys and clicks --------------------------------------------------------------

    def onAction(self, action):
        aid = action.getId()
        if aid in CLOSE:
            self.close()
        elif aid in KEYS:
            now = focus_of(self.getFocusId())
            if now is not None:
                self._focus(C.reorder_focus(now, KEYS[aid], len(self.store.items), self.last))

    def onClick(self, control_id_):
        now = focus_of(control_id_)
        if now is None:
            return
        col, i = now
        if col == 'done':
            self.close()
            return
        step = -1 if col == 'up' else 1
        cid = self.store.items[i]['id']
        n = len(self.store.items)
        if self.store.move(cid, step):
            self.changed = True
            self._fill()
            self._focus(C.moved_focus(col, i, step, n))


def show(store):
    """Run the dialog over the Collections view. True when the order changed."""
    from . import menu
    menu.wait_for_dialogs()
    dialog = ReorderDialog('script-kscape-reorder.xml', ADDON.getAddonInfo('path'), 'Default', '1080i', store=store)
    dialog.doModal()
    changed = dialog.changed
    del dialog
    return changed
