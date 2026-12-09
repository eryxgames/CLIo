"""The steward: plays a realm by looking ahead, for --check, for tests, and when the player asks."""
from __future__ import annotations

from .base import whole


LUCKS = 2                                            # how many kinds of luck the steward tries a thing against
MEANS = 0.5                                          # what a measure in store towards a work is worth to it


def ahead(realm, seasons, lucks=None):
    """What a realm is worth some seasons on, left as it is - with luck that is not the luck to come
    (the mean over a few kinds of it) - less what the threats would cost it as it then stands, and
    with a little for what it has in store towards the works it could build."""
    total = 0.0
    lucks = lucks or LUCKS
    for i in range(lucks):
        c = realm.clone(blind=i + 1)
        for _ in range(seasons):
            if c.state["result"]:
                break
            c.end_season()
        total += c.worth() - c.exposure() + MEANS * c.means()
    return total / lucks


def shift(realm, src, dst):
    """Move one hand from a work (None: an idle one) to another (None: to rest)."""
    h = realm.state["hands"]
    if src is not None:
        h[src] -= 1
    if dst is not None:
        h[dst] += 1


def set_hands(realm, seasons=3, only=None, rounds=None):
    """Move hands one at a time for as long as it makes the seasons ahead better. Returns how many moved."""
    s = realm.state
    best = ahead(realm, seasons)
    moved = 0
    for _ in range(rounds if rounds is not None else s["people"] + 2):
        pick = None
        sources = ([None] if realm.idle() > 0 else []) + [k for k in realm.works if s["hands"].get(k, 0) > 0]
        targets = [k for k in realm.works if s["hands"].get(k, 0) < realm.slots(k) and (only is None or k == only)]
        for src in sources:
            for dst in targets:
                if src == dst:
                    continue
                c = realm.clone()
                shift(c, src, dst)
                v = ahead(c, seasons)
                if v > best + 1e-9:
                    best, pick = v, (src, dst)
        if not pick:
            break
        shift(realm, *pick)
        moved += 1
    return moved


def tend(realm, seasons=None):
    """The steward's season: hands, then the orders. Returns what it did, as a player would type it.
    It looks a year ahead (``seasons``), and a little further before it builds."""
    did = []
    seasons = seasons or max(3, len(realm.seasons))
    set_hands(realm, seasons)
    for kind in ("find", "build"):
        while realm.orders_left(kind) > 0 and not realm.state["result"]:
            best, pick = ahead(realm, seasons + 3), None
            for wid, why in realm.open_works(kind):
                if why:
                    continue
                c = realm.clone()
                c.build(wid)
                set_hands(c, 2, only=wid, rounds=realm.works[wid].get("hands", 0) and 3)
                v = ahead(c, seasons + 3)
                if v > best + 1e-9:
                    best, pick = v, wid
            if not pick:
                break
            realm.build(pick)
            did.append("%s %s" % (kind, pick))
            set_hands(realm, seasons)
    for k in realm.works:
        did.append("put %d %s" % (realm.state["hands"].get(k, 0), k))
    for gid, n in list(realm.state.get("store", {}).items()):    # gear in store goes to whoever is at hand without any
        for hid, h in realm.state.get("heroes", {}).items():
            if n > 0 and not h.get("gear") and realm.give(gid, hid)[0]:
                did.append("give %s %s" % (gid, hid))
                n -= 1
    for hid, h in list(realm.state.get("heroes", {}).items()):   # a working, if one is worth more than none
        options = realm.open_workings(hid) if not realm.state["result"] else []
        if options:
            best, pick = ahead(realm, 3), None
            for wid in options:
                c = realm.clone()
                if c.work(hid, wid)[0]:
                    v = ahead(c, 3)
                    if v > best + 1e-9:
                        best, pick = v, wid
            if pick:
                realm.work(hid, pick)
                did.append("%s %s %s" % (str(realm.workings[pick].get("verb") or "use"), hid, pick))
    for hid, h in realm.state.get("heroes", {}).items():     # a hero with nothing to do: is there something worth the road?
        if h["path"] or h["task"] or h["hurt"] or realm.state["result"]:
            continue
        options = realm.open_tasks(hid) + ([(realm.hold, None)] if h["at"] != realm.hold else [])
        if not options:
            continue
        far = min(8, 3 + max(realm.trip(hid, sid) + whole(realm.tasks(sid).get(tid, {}).get("seasons"), 0)
                             for sid, tid in options))
        best, pick = ahead(realm, far), None
        for sid, tid in options:
            c = realm.clone()
            if c.send(hid, sid, tid)[0]:
                v = ahead(c, far)
                if v > best + 1e-9:
                    best, pick = v, (sid, tid)
        if pick:
            realm.send(hid, *pick)
            did.append("send %s %s%s" % (hid, pick[0], " " + pick[1] if pick[1] else ""))
    return did


def answer(realm, event, options, news=None):
    """The steward's answer to an event: the choice that leaves the realm best some seasons on."""
    best, pick = None, 0
    for i, opt in enumerate(options):
        c = realm.clone()
        c._band = realm._band                            # (a choice that falls to one hero is his in the clone too)
        c.do(opt.get("do"), [])
        v = ahead(c, 4)
        if best is None or v > best + 1e-9:
            best, pick = v, i
    return pick


def steward(realm, seasons=None, journal=None):
    """Play a realm to its end (or for some seasons). Returns the realm."""
    n = 0
    while not realm.state["result"] and (seasons is None or n < seasons):
        did = tend(realm)
        if journal is not None:
            journal.append((realm.turn, did))
        realm.end_season(answer)
        n += 1
        if not realm.length and seasons is None and n >= 400:
            break
    return realm
