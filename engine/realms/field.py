"""The field of a fight drawn, and the fight led on it: by keys over the drawn field, or by numbers in the text."""
from __future__ import annotations

from .base import TONES, number


def field_rows(realm, b, w, h, unicode=True, ink=(255, 176, 40), plan=None):
    """A fight's field as ``h`` rows of ``w`` cells ``(char, fg, bg)``: who is come and how it looks
    this round at the top; a column for each lane - what comes down it, the ground between, the line
    there with its captains, and how the lane went last round; under them the reserve and the art.
    ``plan``: this round as the enemy means it (``Realm.battle_plan``); without it the last round is
    shown as it was fought."""
    spec = realm.battle()
    rows = [[(" ", None, None)] * w for _ in range(h)]
    dim = tuple(int(c * 0.5) for c in ink)
    faint = tuple(int(c * 0.28) for c in ink)
    hot, good, cool = TONES["hot"], TONES["good"], TONES["cool"]
    foe, own, hero, rule = ("▲", "█", "◆", "─") if unicode else ("^", "#", "*", "-")

    def put(x, y, text, fg):
        for i, ch in enumerate(str(text)):
            if 0 <= y < h and 0 <= x + i < w:
                rows[y][x + i] = (ch, fg, None)

    t = realm.threats.get(b["id"], {})
    last = b.get("last") or {}
    shown = plan or last.get("plan") or {}
    title = realm.label(b["id"]).upper()
    put(1, 0, title, hot)
    put(len(title) + 3, 0, "strength %s" % number(b["enemy"]), dim)
    side = ("Round %d of %d" % (min(b["round"] + (1 if plan else 0), spec["rounds"]), spec["rounds"])).upper()
    put(w - len(side) - 1, 0, side, ink)
    if plan:
        move = spec["moves"][plan["move"]]["name"]
        at = plan["seen"] and max(plan["seen"], key=lambda k: plan["seen"][k])
        line = "It %s." % move if plan["move"] == "brace" else "It %s: at %s." % (move if plan["move"] == "charge"
                                                                                  else spec["moves"]["charge"]["name"],
                                                                                  b["names"][at])
        if plan.get("blind"):
            line = str(t.get("blind_text") or "It cannot be seen. Where it comes, nobody on the line can say.")
        if plan.get("tell"):
            line += " But there is movement before %s." % b["names"][plan["tell"]]
        put(1, 1, line[:w - 2], ink)
    elif t.get("habit"):
        put(1, 1, realm.fill(str(t["habit"]))[:w - 2], dim)
    lanes = b["lanes"]
    col = max(12, (w - 2) // len(lanes))
    most = max([b["defence"], b["enemy"] * float(spec["mass"]) * 1.2, 1.0])
    bar = max(4, col - 9)
    top = 3
    mid = max(top + 3, min(h - 5, top + 7))             # (the ground between is what gives when the field is short)
    for n, lane in enumerate(lanes):
        x = 1 + n * col
        name = b["names"][lane].upper()[:col - 2]
        put(x, top, name, ink)
        theirs = (plan["seen"][lane] if plan else last.get("lanes", {}).get(lane, (0, 0, 0))[1]) if (plan or last) else 0.0
        ours = realm.battle_stand(b, lane) if plan or not last else last["lanes"][lane][0]
        cells = max(1, int(round(bar * theirs / most))) if theirs > 0 else 0
        if plan and plan.get("blind"):
            put(x, top + 1, "? ? ?", hot)
        else:
            put(x, top + 1, foe * min(bar, cells), hot)
            put(x + min(bar, cells) + 1, top + 1, number(theirs), hot)
        if plan and plan.get("tell") == lane:
            put(x, top + 2, "? movement", TONES["warn"])
        for y in range(top + 2 + (1 if plan and plan.get("tell") == lane else 0), mid):
            put(x, y, ("·" if unicode else ".") * min(bar, 6), faint)
        cells = max(1, int(round(bar * ours / most))) if ours > 0 else 0
        put(x, mid, own * min(bar, cells), good)
        put(x + min(bar, cells) + 1, mid, number(ours), good)
        y = mid + 1
        did = {hid: wid for hid, wid, _at in (last.get("works") or [])} if not plan else {}
        here = [realm.hero_name(hid) + (": " + realm.label(did[hid]).lower() if hid in did else "")
                for hid, at in b["captains"].items() if at == lane]
        if here:
            put(x, y, ("%s %s" % (hero, ", ".join(here)))[:col - 1], cool)
            y += 1
        if not plan and lane in last.get("lanes", {}):
            got = last["lanes"][lane][2]
            word = ("WON" if got > 0 else "LOST" if got < 0 else "held")
            extra = (" +reserve" if last.get("reserve") == lane else "") + (" +art" if last.get("art") == lane else "")
            put(x, min(h - 3, y), (word + extra)[:col - 1], good if got > 0 else hot if got < 0 else dim)
    put(1, h - 2, rule * (w - 2), faint)
    foot = "%s %s" % ((spec["reserve_name"] or "Reserve").upper(), number(b["reserve"]))
    put(1, h - 1, foot, good)
    x = len(foot) + 4
    if spec["art"]:
        art = "%s: %s" % (str(spec["art"].get("name") or "The art"), "ready" if b["art"] else "spent")
        put(x, h - 1, art, cool if b["art"] else faint)
        x += len(art) + 3
    tally = "lanes won less lost: %+d" % b["score"]
    put(max(x, w - len(tally) - 1), h - 1, tally, good if b["score"] > 0 else hot if b["score"] < 0 else dim)
    return rows


def field_lines(realm, b, plan=None, width=78, unicode=True):
    """The field as plain lines, for where no screen is drawn."""
    return ["".join(ch for ch, _f, _b in row).rstrip() for row in field_rows(realm, b, width, 14, unicode, plan=plan)]


def round_words(realm, b, short=False):
    """What the last round came to, in a line for the telling (``short``: the lanes only)."""
    spec, last = realm.battle(), b["last"]
    bits = []
    for lane, (_o, _t, got) in last["lanes"].items():
        bits.append("%s %s" % (b["names"][lane], "{success}won{/}" if got > 0 else "{combat}lost{/}" if got < 0 else "held"))
    plan = last["plan"]
    tail = ""
    if plan["move"] == "feint":
        tail = " It was a feint: the weight came at %s." % b["names"][plan["at"]]
    for hid, wid, lane in last.get("works") or []:      # what the captains worked, each in its own words
        does = realm.field_working(wid, hid)
        realm._band, was = [hid], realm._band
        try:
            tail += " " + realm.fill(does["say"] or "{Who}: %s, at {lane}." % realm.label(wid).lower()).replace(
                "{lane}", b["names"][lane])
        finally:
            realm._band = was
    if short:
        text = ", ".join(bits) + "."
        return text[:1].upper() + text[1:]
    return "Round %d: %s.%s" % (b["round"], ", ".join(bits), tail)


def lead(ui, realm, b, say, ask):
    """A fight led on the field, round by round: where each captain stands, whether the art is used and
    where, and which lane the reserve goes to. Over the drawn field where keys are read; in lines and
    numbers elsewhere. Returns the fight's worth (``Realm.battle_worth``)."""
    from .. import menu as menus
    spec = realm.battle()
    names = b["names"]
    lanes = b["lanes"]
    art_name = str((spec["art"] or {}).get("name") or "The art")
    screen = None
    pinned = False
    if menus.able(ui):
        from ..frame import Screen
        from ..keys import KeyReader
        term = ui.term
        pinned = bool(term.pinned)
        if pinned:
            term.unpin()
        screen = Screen(term, KeyReader(), {}, False)
        screen.start()
    layout = realm.spec.get("panels") if isinstance(realm.spec.get("panels"), dict) else {}
    from ..vector import COLOURS
    ink = COLOURS.get(layout.get("colour") or "green", COLOURS["green"])
    try:
        while not realm.battle_over(b):
            plan = realm.battle_plan(b)
            can = {hid: realm.field_workings(b, hid) for hid in b["captains"]}
            can = {hid: wids for hid, wids in can.items() if wids}

            def about(hid, wid=None):                    # what a captain's workings do, or the one chosen
                return "  ".join("%s: %s" % (realm.label(k), realm.fill(realm.field_working(k, hid)["text"]))
                                 for k in ([wid] if wid else can[hid]))
            if screen is not None:
                state = {"art": None, "works": {}}

                def moved(item, b=b, state=state):
                    if item.id.startswith("cap:"):
                        b["captains"][item.id[4:]] = item.value
                    elif item.id == "art":
                        state["art"] = item.value or None
                    elif item.id.startswith("work:"):
                        hid = item.id[5:]
                        state["works"][hid] = item.value or None
                        item.hint = about(hid, item.value or None)
                items = [{"id": "cap:" + hid, "kind": "cycle", "label": "%s stands at" % realm.hero_name(hid),
                          "choices": [[k, names[k]] for k in lanes], "value": at,
                          "hint": "Adds %d%% to the line there." % round(100 * b["boost"][hid])}
                         for hid, at in b["captains"].items()]
                if b["art"]:
                    items.append({"id": "art", "kind": "cycle", "label": art_name, "value": "",
                                  "choices": [["", "kept back"]] + [[k, "on " + names[k]] for k in lanes],
                                  "hint": realm.fill(str(spec["art"].get("text") or "Once a fight: it thins what comes down one lane."))})
                items += [{"id": "work:" + hid, "kind": "cycle", "label": "%s works" % realm.hero_name(hid), "value": "",
                           "choices": [["", "nothing"]] + [[k, realm.label(k).lower()] for k in wids],
                           "hint": about(hid)} for hid, wids in can.items()]
                items += [{"id": "to:" + k, "label": "%s to %s" % (spec["reserve_name"] or "The reserve", names[k]),
                           "hint": "Fights the round."} for k in lanes]
                m = menus.Menu(title="Round %d" % (b["round"] + 1), items=items, cancel=False, on_change=moved)
                m.to(len(items) - len(lanes))
                got = menus.over(screen, m, lambda: field_rows(realm, b, *_room(screen, len(items)), ui.term.unicode, ink, plan=plan),
                                 ui, dim=None, low=True, roomy=False)
                to = got.id[3:] if got is not None and got.id.startswith("to:") else lanes[0]
                realm.battle_round(b, to, state["art"], {h: k for h, k in state["works"].items() if k})
                feint = b["last"]["plan"]["move"] == "feint"
                done = menus.Menu(title="Round %d: %s" % (b["round"], "it was a feint" if feint else "fought"), cancel=False,
                                  items=[{"id": "on", "label": "Go on" if not realm.battle_over(b) else "It is over",
                                          "hint": ui.term.strip_markup(round_words(realm, b, short=True))}])
                menus.over(screen, done, lambda: field_rows(realm, b, *_room(screen, 1), ui.term.unicode, ink), ui,
                           dim=None, low=True, roomy=False)
            else:
                for line in field_lines(realm, b, plan, min(78, max(40, ui.width - 2)), ui.term.unicode):
                    say(line, "default")
                if b["round"] == 0:
                    for hid in list(b["captains"]):
                        say("Where does %s stand?" % realm.hero_name(hid), "default")
                        b["captains"][hid] = lanes[ask([names[k] for k in lanes])]
                art = None
                options = ["%s to %s" % (spec["reserve_name"] or "The reserve", names[k]) for k in lanes]
                if b["art"]:
                    options += ["%s, and %s on it" % (o, art_name) for o in options]
                got = ask(options)
                if got >= len(lanes):
                    art = lanes[got - len(lanes)]
                works = {}
                for hid, wids in can.items():            # each captain's working, done where he stands: once a fight
                    say("%s, at %s: %s" % (realm.Hero(hid), names[b["captains"][hid]], about(hid)), "hint")
                    pick = ask(["Nothing this round"] + [realm.label(k) for k in wids])
                    if pick:
                        works[hid] = wids[pick - 1]
                realm.battle_round(b, lanes[got % len(lanes)], art, works)
            say(round_words(realm, b), "default")
    finally:
        if screen is not None:
            screen.stop()
    if pinned:
        from .screen import keep_screen
        keep_screen(ui, realm, clear=False)
    return realm.battle_worth(b)


def _room(screen, items):
    """The field's size on a screen: its width, and its height less the menu's at the foot."""
    W, H = screen.size()
    return W, max(10, H - 2 - (items + 6))
