"""The kept screen: panels at the top, a strip on a narrow one, menus over it, and the plain telling."""
from __future__ import annotations

from ..sim import formula
from .base import number, whole
from .telling import status_lines
from .chart import march_rows


def named_layout(realm, layout):
    """A realm's panels with the names its words say by id (``{name:fer}``) put in."""
    def walk(node):
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return realm.fill(node) if isinstance(node, str) and "{" in node else node
    return walk(layout)


def panel_lines(realm, ui, models=None, planets=None, height=None, cells=False):
    """The realm's own screen (its ``"panels"``: engine/panels.py) as lines to write, its widgets showing
    the realm's values by name (stocks, works, hands...) - or [] if it has none, or the screen is too
    narrow for it. ``"lines"`` in the layout is how many rows it takes (14)."""
    layout = realm.spec.get("panels")
    if not isinstance(layout, dict) or ui.width < 60:
        return []
    from .. import panels
    from ..frame import Painter
    from ..sim import formula
    layout = named_layout(realm, layout)
    view, was = realm.__dict__.get("_view") or (None, None)
    if view is None or was != layout:                    # (a name changed: the screen is made again)
        view = panels.View(layout, formula, models, planets)
        realm.__dict__["_view"] = (view, layout)
    from ..vector import COLOURS
    ink = COLOURS.get(layout.get("colour") or "green", COLOURS["green"])
    wide = ui.width - 1                                  # the text's width - or, if the layout says, the screen's
    if layout.get("width"):
        wide = max(wide, min(ui.term.cols - 1, whole(layout["width"], wide)))
    if realm.__dict__.get("_plotted") == (id(view), realm.state["turn"]):
        for kept in view.history.values():               # drawn again in the same season: what is plotted
            if kept:                                     # has one value a season, the latest
                kept.pop()
    realm.__dict__["_plotted"] = (id(view), realm.state["turn"])
    rows = view.rows(min(wide, 160), max(5, min(40, int(height or layout.get("lines", 14) or 14))), realm.env(),
                     float(realm.state.get("season", 0)), unicode=ui.term.unicode,
                     parts={"map": lambda w, h: march_rows(realm, w, h, ui.term.unicode, ink)} if realm.sites else None)
    if cells:
        return rows
    paint = Painter(ui.term.color_depth, getattr(ui.term, "subst", None) if ui.term.unicode else None)
    reset = "\x1b[0m" if ui.term.color_depth else ""
    return [paint.cells(r, ui.term.unicode) + reset for r in rows]


def strip_lines(realm, ui, most=3):
    """The realm in two or three lines, for a window too narrow for its panels (a phone held upright): the
    date and the tide, then every stock and shown value, as many to a line as fit."""
    e = realm.env()
    sky = realm.forecast()
    lines = ["{key}%s{/}%s" % (realm.date(), " {hint}%s{/}" % (" > ".join(sky)) if sky else "")]
    bits = []
    for k, st in realm.stocks.items():
        if st.get("show", True):
            bits.append("%s %s" % (realm.label(k), number(realm.state["stocks"].get(k, 0))))
    bits += ["%s %s" % (realm.label(k), number(e[k])) for k, v in realm.values.items() if v.get("show")]
    bits.append("%s %d" % (realm.folk_name().capitalize(), realm.state["people"]))
    if realm.idle():
        bits.append("Idle %d" % realm.idle())
    wide, line = max(20, ui.width - 2), ""
    for bit in bits:
        if line and len(line) + 2 + len(bit) > wide:
            lines.append(line)
            line = ""
        line = (line + "  " if line else "") + bit
    if line:
        lines.append(line)
    if len(lines) > most:                                # (no room for them all: the first lines of them)
        lines = lines[:most]
    return [" " + ui.fmt(realm.fill(l), "default") for l in lines]


def tell(ui, lines, fill=str):
    for line in lines:
        if line[0] == "rule":
            ui.gap()
            label = line[1] if len(line[1]) + 5 <= ui.width else line[2]      # a narrow screen: the date alone
            ui.rule(label[:max(1, ui.width - 5)])
        elif line[0] == "table":
            ui.table(line[1], header=line[2])
        else:
            for l in ui.wrap(fill(line[1]), line[2], indent=" "):
                ui.line(l)
VIEWS = ("screen", "text")


def view_of(realm):
    """How the realm is shown: ``screen`` (its panels kept at the top of the screen, the words under them)
    or ``text`` (words alone). The player's choice, else the realm's ``view``, else screen if it has panels."""
    got = realm.state.get("view") or realm.spec.get("view")
    if got not in VIEWS:
        got = "screen" if isinstance(realm.spec.get("panels"), dict) else "text"
    return got


def keep_screen(ui, realm, clear=True):
    """Draws the realm's panels at the top of the screen and keeps them there (``Term.pin_block``), as
    tall as the layout says or the window allows; in a window too narrow for panels, a strip of two or
    three lines instead (``strip_lines``). True if they are kept; False (and nothing is written) where
    that cannot be done, or the view is words."""
    layout = realm.spec.get("panels")
    if view_of(realm) != "screen" or not isinstance(layout, dict):
        return False
    term = ui.term
    if not (term.is_tty and term.ansi):
        return False
    if ui.width < 60:
        return term.pin_block(strip_lines(realm, ui), under=8, clear=clear)
    want = max(5, min(40, int(layout.get("lines", 14) or 14)))
    tall = min(want, term.rows - 10)                     # ten rows at the least for the words and the prompt
    if tall < min(want, 12):
        if term.pinned and term.pin_n > 1:
            term.unpin()
        return False
    lines = panel_lines(realm, ui, getattr(realm, "models", None), getattr(realm, "planets", None), height=tall)
    return bool(lines) and term.pin_block(lines, clear=clear)


def menu_over(ui, realm, m):
    """A menu shown over the realm's screen where that is kept - the panels stay, dimmed, behind it, and
    what was under them is there again after - and the usual way anywhere else. Returns what was chosen."""
    from .. import menu as menus
    term = ui.term
    m.left_closes = m.cancel                             # Left on the first page is out of it (not on a value: it changes it)
    if not (menus.able(ui) and term.pinned and term.pin_n > 1):
        return menus.show(ui, m)
    from ..frame import Screen
    from ..keys import KeyReader
    layout = realm.spec.get("panels")
    term.unpin()
    screen = Screen(term, KeyReader(), {}, False)
    screen.start()
    try:
        W, H = screen.size()
        back = []
        if ui.width >= 60 and isinstance(layout, dict):
            tall = max(5, min(int(layout.get("lines", 14) or 14), H - 2))
            back = [list(r)[:W] for r in panel_lines(realm, ui, getattr(realm, "models", None),
                                                     getattr(realm, "planets", None), height=tall, cells=True)]
        back = [r + [(" ", None, None)] * (W - len(r)) for r in back][:H - 2]
        back += [[(" ", None, None)] * W for _ in range(H - 2 - len(back))]
        got = menus.over(screen, m, back, ui)
    finally:
        screen.stop()
    keep_screen(ui, realm, clear=False)
    return got


def show(ui, realm):
    """How the realm stands. In the ``screen`` view its panels are kept at the top of the screen and only
    what they do not show is said under them (where no screen can be kept, the panels are written once
    above the words); in the ``text`` view, the whole page in words."""
    if view_of(realm) == "text":
        if ui.term.pinned and ui.term.pin_n > 1:
            ui.term.unpin()
        tell(ui, status_lines(realm), realm.fill)
        return
    if not keep_screen(ui, realm):
        lines = panel_lines(realm, ui, getattr(realm, "models", None), getattr(realm, "planets", None))
        for line in lines:
            ui.term.line(line)
        if not lines:                                    # too narrow for panels: the page in words
            tell(ui, status_lines(realm), realm.fill)
            return
    elif ui.width < 60:                                  # a strip is kept: it has no room for the works
        tell(ui, status_lines(realm), realm.fill)
        return
    tell(ui, status_lines(realm, brief=True), realm.fill)
