"""Everything that can be ordered, as menus: the works, the hands, each hero."""
from __future__ import annotations

from .base import number
from .telling import hero_lines, hero_state, strip_marks
from .screen import view_of


def works_rows(realm):
    """Each work that takes hands: its name, its hands of its places, what one more hand would bring."""
    s = realm.state
    rows = []
    for wid, w in realm.works.items():
        if realm.slots(wid):
            rows.append([realm.label(wid), "%d/%d" % (s["hands"].get(wid, 0), realm.slots(wid)), hand_brings(realm, wid)])
    return rows


def hand_brings(realm, wid):
    """What one hand at a work brings a season, in words: the stocks it yields, the shown values it raises."""
    s = realm.state
    have = s["hands"].get(wid, 0)
    one = have + 1 if have < realm.slots(wid) else have       # the next hand - or, at a full work, the last one
    if one < 1:
        return ""
    def at(n):
        s["hands"][wid] = n
        e = realm.env()
        return realm.flows(e), {k: e[k] for k, v in realm.values.items() if v.get("show")}
    try:
        (f1, v1), (f0, v0) = at(one), at(one - 1)
    finally:
        s["hands"][wid] = have
    bits = ["%s %s%s" % (realm.label(k), "+" if f1[k] - f0.get(k, 0) > 0 else "", number(f1[k] - f0.get(k, 0)))
            for k in f1 if abs(f1[k] - f0.get(k, 0)) > 1e-9 and realm.stocks.get(k, {}).get("show", True)]
    bits += ["%s %s%s" % (realm.label(k), "+" if v1[k] - v0[k] > 0 else "", number(v1[k] - v0[k]))
             for k in v1 if abs(v1[k] - v0[k]) > 1e-9]
    return ", ".join(bits)


def hands_menu(realm):
    """The hands as one menu: a slider for each work (left and right move a household), what a hand
    brings beside it, the season's gains under them as they change, and three ways to set them all."""
    from .. import menu as menus
    s = realm.state

    def moved(item, m):
        realm.put(item.id[4:], int(item.value))
        item.value = s["hands"].get(item.id[4:], 0)       # (no more than the places and the idle hands allow)
        for other in m.holder().items:
            if other.id.startswith("put "):
                other.hint = hand_brings(realm, other.id[4:])
        m.said = realm.hands_word()
    items = [{"id": "put " + wid, "kind": "slide", "label": realm.label(wid), "value": s["hands"].get(wid, 0),
              "low": 0, "high": realm.slots(wid), "hint": hand_brings(realm, wid), "on": moved}
             for wid in realm.works if realm.slots(wid)]
    items.append({"kind": "head"})
    items += [{"id": "hands feed", "label": "Feed first", "hint": "Every hand where it feeds the most."},
              {"id": "hands guard", "label": "Man the wall", "hint": "Every hand where it guards the most."},
              {"id": "hands even", "label": "Evenly", "hint": "A hand at a time, wherever it is worth most."}]
    m = menus.Menu(title="Hands", items=items, hint=realm.hands_word())
    return m


def work_items(realm, kind):
    """What can be built (or found) as the items of a menu: each one's id is the order that does it."""
    out = []
    for wid, why in realm.open_works(kind, orders=True):
        cost = ", ".join("%s %s" % (number(n), realm.label(k).lower()) for k, n in realm.cost(wid).items()) or "free"
        out.append({"id": "%s %s" % (kind, wid), "label": realm.label(wid), "note": cost,
                    "hint": realm.fill(realm.works[wid].get("text") or ""), "locked": why or None})
    return out or [{"id": "back", "label": "Nothing to %s now" % kind}]
GROUP = 3                 # more workings than this in a hero's menu go under one heading


def hero_place(realm, hid):
    """Where a hero is, in a word for beside his name: the place, or where he is bound."""
    h = realm.state["heroes"][hid]
    name = realm.label(h["path"][-1] if h["path"] else h["at"])
    name = name[4:] if name.lower().startswith("the ") else name
    return ("to %s" % name) if h["path"] else name


def orders_menu(realm, arts=(), game_menu=True, digits=True, open_at=None):
    """Everything that can be ordered, as one menu of menus. Each thing to do has as its id the order as
    it would be typed (``send ilka fen clear``), and the prompt does it as if it were. Each hero has his
    place beside his name and, where keys are read (``digits``), his number before it: that digit opens
    his orders. ``open_at``: a hero whose orders the menu opens at."""
    s, e = realm.state, realm.env()
    items = [{"id": "end", "label": "End the season", "hint": realm.date()}]
    for kind, label in (("build", "Build"), ("find", "Learn")):
        if any((w.get("finding") and kind == "find") or (not w.get("finding") and kind == "build") for w in realm.works.values()):
            items.append({"label": label, "items": work_items(realm, kind)})
    if any(realm.slots(wid) for wid in realm.works):
        items.append({"id": "hands", "label": "Hands to the works", "hint": realm.hands_word()})
    for hid, h in s.get("heroes", {}).items():
        mine = []
        seen = [sid for sid in realm.sites if e.get("seen_" + sid)]
        for sid in seen:
            trip = realm.trip(hid, sid)
            if trip is None:
                continue
            far = "here" if not trip else "%d season%s" % (trip, "" if trip == 1 else "s")
            there = [{"id": "send %s %s" % (hid, sid), "label": "Stand at %s" % realm.label(sid), "hint": far}] \
                if sid != h["at"] or h["path"] else []
            for tid, task in realm.tasks(sid).items():
                why = realm.task_why_not(hid, sid, tid)
                if why == "That is done.":
                    continue
                kept = h.get("keep") == tid and sid == (h["path"][-1] if h["path"] else h["at"])
                there.append({"id": "send %s %s %s" % (hid, sid, tid), "label": str(task.get("name") or tid),
                              "hint": realm.fill(task.get("text") or "") + (" Kept at, season after season, till told otherwise."
                                                                           if realm.keeps(sid, tid) else ""),
                              "note": "KEEPS AT IT" if kept else "", "tone": "good" if kept else None,
                              "locked": why or None})
            if there:
                here = sid == h["at"] and not h["path"]                    # where he stands; where he is bound
                bound = bool(h["path"]) and sid == h["path"][-1]
                mine.append({"label": "%s (%s)" % (realm.label(sid), far), "items": there,
                             "note": "HERE" if here else "BOUND THERE" if bound else "",
                             "state": "here" if here else "bound" if bound else "",
                             "tone": "good" if here else "warn" if bound else None})
        mine.insert(0, {"id": "hero %s" % hid, "label": "Who %s is" % realm.hero_name(hid), "hint": realm.strengths(hid)})
        arts_ = []
        for wid, w in realm.workings.items():
            if w.get("learned") and wid not in realm.knows(hid):         # (what he has not learned is not his to try)
                continue
            if realm.field_only(wid) and "if" in w and not realm._of(w["if"], [hid]):
                continue                                                 # (nor a working of the fight he is not fit for)
            why = realm.working_why_not(hid, wid)
            arts_.append({"id": "%s %s %s" % (str(w.get("verb") or "use"), hid, wid), "label": realm.label(wid),
                          "hint": realm.fill(w.get("text") or ""), "note": str(w.get("kind") or ""), "locked": why or None})
        if len(arts_) > GROUP:                                           # many: a menu of their own, saying how many are open
            ready = sum(1 for a in arts_ if not a["locked"])
            mine.append({"label": str(realm.spec.get("workings_name") or "Workings"), "items": arts_,
                         "note": "%d OPEN" % ready if ready else "", "tone": "good" if ready else None,
                         "hint": "What %s can do, one working a season." % realm.hero_name(hid)
                         if "workings_text" not in realm.spec else realm.fill(realm.spec["workings_text"])})
        else:
            mine += arts_
        taught = [{"id": "teach %s %s %s" % (hid, wid, other), "label": "%s, to %s" % (realm.label(wid), realm.hero_name(other)),
                   "hint": "A season of both of them.", "locked": realm.teach_why_not(hid, wid, other) or None}
                  for wid in realm.knows(hid) if realm.workings[wid].get("taught") is not False
                  for other, o in s["heroes"].items()
                  if other != hid and wid not in realm.knows(other) and o["at"] == h["at"] and not o["path"]]
        if taught:
            mine.append({"label": "Teach", "items": taught})
        home = realm.label(realm.hold) if realm.hold else ""             # where the store and the stable are
        there = ("AT %s" % (home[4:] if home.lower().startswith("the ") else home)).upper() if home else ""
        for gid, n in s.get("store", {}).items():
            if n > 0:
                done, why = realm.clone().give(gid, hid)
                mine.append({"id": "give %s %s" % (gid, hid), "label": "Take the %s" % realm.label(gid).lower(),
                             "hint": realm.fill(realm.gear[gid].get("text") or ""), "ink": "good", "note": there,
                             "tone": "good", "locked": None if done else why})
        for mid, n in s.get("stable", {}).items():
            if n > 0 and mid in realm.mounts and h.get("mount") != mid:
                done, why = realm.clone().give(mid, hid)
                mine.append({"id": "give %s %s" % (mid, hid), "label": "Ride the %s" % realm.label(mid).lower(),
                             "hint": realm.fill(realm.mounts[mid].get("text") or ""), "ink": "good", "note": there,
                             "tone": "good", "locked": None if done else why})
        if (h["task"] or h.get("keep")) and not h["path"]:
            mine.append({"id": "rest %s" % hid, "label": "Leave off", "hint": "Stops what %s is at, and stands at %s."
                         % (realm.hero_name(hid), realm.label(h["at"]))})
        most = realm.follow_most(hid)
        if realm.following() and (most or h.get("hands")):
            f, had = realm.following(), int(h.get("hands", 0))
            mine.append({"label": "Who follows", "note": realm.follow_word(had).upper() if had else "",
                         "hint": realm.fill(f.get("text") or ""),
                         "items": [{"id": "follow %s %d" % (hid, n), "label": "Go alone" if not n else realm.follow_word(n),
                                    "note": "NOW" if n == had else "",
                                    "locked": None if n == had or realm.clone().follow(hid, n)[0]
                                    else realm.clone().follow(hid, n)[1]}
                                   for n in range(0, max(most, had) + 1)]})
        if mine:
            state, tone = hero_state(realm, hid)
            n = list(s["heroes"]).index(hid) + 1
            items.append({"label": "%s%s [%s]" % ("%d " % n if digits and n <= 9 else "", realm.Hero(hid),
                                                   hero_place(realm, hid)),
                          "key": str(n) if digits and n <= 9 else "", "title": realm.Hero(hid),
                          "note": state.upper(), "state": state, "tone": tone,
                          "hint": "%s %s" % (strip_marks(hero_lines(realm)[list(s["heroes"]).index(hid)]),
                                             realm.strengths(hid)), "items": mine})
    look = [{"id": "look", "label": "How it stands"}, {"id": "works", "label": "The works"}, {"id": "sky", "label": "The sky"},
            {"id": "news", "label": "The news again"}]
    if realm.sites:
        look.append({"id": "map", "label": "The land"})
    if realm.heroes:
        look.append({"id": "heroes", "label": "The heroes"})
    if realm.workings:
        look.append({"id": "workings", "label": "Workings"})
    if realm.gear:
        look.append({"id": "gear", "label": "The store"})
    items.append({"label": "Look", "items": look})
    if isinstance(realm.spec.get("panels"), dict):
        items.append({"id": "view", "label": "View: %s" % ("words" if view_of(realm) == "screen" else "the screen"),
                      "hint": "The screen keeps the map and the stores at the top; words tell it all as text."})
    if game_menu:
        items.append({"id": "menu", "label": "Save, load, options, leave"})
    from .. import menu as menus
    m = menus.Menu(title=str(realm.spec.get("name") or "Orders"), items=items, hint=realm.date())
    if open_at is not None:                              # straight to one hero's orders
        for n, it in enumerate(m.rows()):
            if it.kind == "go" and open_at in s.get("heroes", {}) and it.title == realm.Hero(open_at):
                m.to(n)
                m.act()
                break
    return m
