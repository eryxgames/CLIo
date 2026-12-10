"""Whole-screen cards: a key fight announced before it is fought, and the reckoning when a realm ends."""
from __future__ import annotations

from .base import TONES, number
from .telling import song_lines, strip_marks

SUB_ROWS = 3                                             # rows the line under a card's title may take


def card_rows(title, lines, w, h, unicode=True, ink=(255, 176, 40), sub=""):
    """A card as ``h`` rows of ``w`` cells ``(char, fg, bg)``: the title in line letters where they fit
    (else in capitals), a line under it, and the lines - each ``(text, tone)``, tone one of head, good,
    warn, hot, dim, row (a line of a table: put as it is) or None - wrapped to the width and cut at the foot
    (:func:`card_pages` cuts them into as many cards as they need)."""
    from ..banner import line_rows
    from ..menu import wrap
    rows = [[(" ", None, None)] * w for _ in range(h)]
    soft = tuple(int(c * 0.82) for c in ink)
    dim = tuple(int(c * 0.5) for c in ink)
    tones = {"head": ink, "good": TONES["good"], "warn": TONES["warn"], "hot": TONES["hot"], "dim": dim, None: soft}

    def put(x, y, text, fg):
        for i, ch in enumerate(text):
            if 0 <= y < h and 0 <= x + i < w:
                rows[y][x + i] = (ch, fg, None)

    y = 1
    big = line_rows(title)[0] if unicode else None
    if big and len(big[0]) <= w - 4 and h >= 12:
        for i, row in enumerate(big):
            put((w - len(row)) // 2, y + i, row, ink)
        y += 4
    else:
        put(max(0, (w - len(title)) // 2), y, title.upper()[:w], ink)
        y += 2
    if sub:
        for part in wrap(sub, max(20, w - 8))[:SUB_ROWS]:
            put(max(0, (w - len(part)) // 2), y, part, dim)
            y += 1
        y += 1
    left = max(2, (w - min(w - 4, 76)) // 2)
    for text, tone in lines:
        if y >= h:
            break
        if not text:
            y += 1
            continue
        for part in line_parts(text, tone, w, left):
            if y >= h:
                break
            put(left, y, part, tones.get(tone, soft))
            y += 1
    return rows


def line_parts(text, tone, w, left):
    """A card's line as the rows it takes: wrapped to the width; a table's row as it is, while it fits."""
    from ..menu import wrap
    if tone == "row" and len(text) <= w - left:
        return [text]
    return wrap(text, max(8, min(w - 4, 76)))


def card_pages(title, lines, w, h, unicode=True, sub=""):
    """The lines cut into as many cards of that size as they need: a list of lists. A heading is not
    left at a card's foot, nor a blank line at its head."""
    from ..banner import line_rows
    from ..menu import wrap
    big = unicode and len(line_rows(title)[0][0]) <= w - 4 and h >= 12
    room = max(3, h - (5 if big else 3) - ((min(SUB_ROWS, len(wrap(sub, max(20, w - 8)))) + 1) if sub else 0))
    pages, page, used = [], [], 0
    for n, (text, tone) in enumerate(lines):
        tall = max(1, len(line_parts(text, tone, w, max(2, (w - min(w - 4, 76)) // 2)))) if text else 1
        ahead = 0
        if tone == "head" and n + 1 < len(lines):        # (a heading goes with what it heads)
            nxt = lines[n + 1]
            ahead = max(1, len(wrap(nxt[0], min(w - 4, 76)))) if nxt[0] else 1
        if page and used + tall + ahead > room:
            while page and not page[-1][0]:
                page.pop()
            pages.append(page)
            page, used = [], 0
        if not text and not page:
            continue
        page.append((text, tone))
        used += tall
    if page:
        pages.append(page)
    return pages or [[]]


def show_card(ui, realm, title, lines, sub="", button="Go on", say=None):
    """A card shown: the whole screen with one thing to press where keys are read; told in lines elsewhere."""
    from .. import menu as menus
    if not menus.able(ui):
        if say:
            say(title.upper(), "title")
            if sub:
                say(sub, "hint")
            for text, tone in lines:
                say(text, {"good": "success", "hot": "combat", "warn": "warning", "dim": "hint", "head": "title",
                           "row": "default"}.get(tone, "story"))
        return
    from ..frame import Screen
    from ..keys import KeyReader
    from ..vector import COLOURS
    term = ui.term
    pinned = bool(term.pinned)
    if pinned:
        term.unpin()
    layout = realm.spec.get("panels") if isinstance(realm.spec.get("panels"), dict) else {}
    ink = COLOURS.get(layout.get("colour") or "green", COLOURS["green"])
    screen = Screen(term, KeyReader(), {}, False)
    screen.start()
    try:
        W, H = screen.size()
        pages = card_pages(title, lines, W, max(8, H - 2 - 6), term.unicode, sub)
        for n, page in enumerate(pages):
            m = menus.Menu(title="", items=[{"id": "on", "label": button if n == len(pages) - 1 else "More"}], cancel=False)

            def back(page=page):
                W, H = screen.size()
                return card_rows(title, page, W, max(8, H - 2 - 6), term.unicode, ink, sub)
            menus.over(screen, m, back, ui, dim=None, low=True, roomy=False)
    finally:
        screen.stop()
    if pinned and not realm.state.get("result"):
        from .screen import keep_screen
        keep_screen(ui, realm, clear=False)


def herald_of(realm, tid):
    """What announces a threat's fight: None, or its ``"herald"`` as an object (``true``: one with
    nothing of its own) - ``title``, ``text``, ``stake``, ``button``, ``music``."""
    h = realm.threats.get(tid, {}).get("herald")
    if not h:
        return None
    return h if isinstance(h, dict) else {}


def herald_lines(realm, coming, sid, band, defence):
    """What the card of a key fight says: ``(title, sub, lines)``."""
    tid = coming["id"]
    t, h = realm.threats[tid], herald_of(realm, tid) or {}
    title = realm.fill(str(h.get("title") or realm.label(tid)))
    sub = realm.fill(str(t.get("wants") or ""))
    sub = ("It comes %s." % sub) if sub else ""
    who = realm.band_name(band) if band else realm.label(realm.hold) if realm.hold else str(realm.spec.get("name") or "the hold")
    lines = [(strip_marks(realm.fill(str(h.get("text") or t.get("text") or ""))), None), ("", None),
             ("Strength %s, against %s of %s." % (number(coming["strength"]), number(defence), who), "hot")]
    if t.get("habit"):
        lines.append((realm.fill(str(t["habit"])), "dim"))
    heroes = list(band) if band else [x for x in (realm.standing(realm.hold) if realm.hold else [])]
    lines.append(("With the line: %s." % ", ".join(realm.Hero(x) for x in heroes) if heroes
                  else "Nobody of name stands with the line.", "good" if heroes else "dim"))
    if h.get("stake"):
        lines += [("", None), (realm.fill(str(h["stake"])), "warn")]
    return title, sub, lines


def reckoning_lines(realm):
    """The end of a realm as a card's lines: how it stood in numbers, what it changed, who is sung."""
    lines = []
    rows = realm.tally_rows()
    wide = min(28, max([len(name) for name, _v in rows] or [0]) + 2)
    for name, value in rows:
        lines.append(("%-*s %s" % (wide, name, value), "row"))
    legacy = realm.legacy()
    if legacy:
        lines += [("", None), (realm.fill(str(realm.spec.get("legacy_name") or "What it changed")), "head")]
        lines += [(strip_marks(text), tone) for text, tone in legacy]
    return lines


def show_end(ui, realm, say):
    """A realm's end shown: the last words, the reckoning, and the songs - a card each where keys are
    read, lines elsewhere."""
    s = realm.state
    won = s.get("result") == "won"
    spec = realm.spec.get("reckoning") if isinstance(realm.spec.get("reckoning"), dict) else {}
    title = realm.fill(str(spec.get("won" if won else "lost") or ("It stood" if won else "It fell")))
    why = strip_marks(realm.fill(str(s.get("why") or "")))
    lines = reckoning_lines(realm)
    if lines:
        show_card(ui, realm, title, lines, sub=why, button=str(spec.get("button") or "Go on"), say=say)
    elif why:
        say(s["why"], "story")
    songs = song_lines(realm)
    if songs:
        from .. import menu as menus
        if menus.able(ui):
            show_card(ui, realm, strip_marks(songs[0][0]), [(strip_marks(t), None) for t, _r, _i in songs[1:]],
                      button=str(spec.get("button") or "Go on"))
        else:
            for text, role, _ in songs:
                say(text, role)
