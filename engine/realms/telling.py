"""A realm told in lines of text: how it stands, what moves, the heroes, the works, the land."""
from __future__ import annotations

import math
import re

from .base import ODDS, TRAIN, number, whole


def delta(x):
    if abs(x) < 0.05:
        return ""
    return " {%s}(%s%s){/}" % ("success" if x > 0 else "warning", "+" if x > 0 else "-", number(abs(x)))


def status_lines(realm, brief=False):
    """The season's page as ``[(kind, content)]``: rule, text (markup, role), table (rows). ``brief``: what
    a screen of panels does not show already - the date, the season's notes, the heroes, what is coming."""
    s, e = realm.state, realm.env()
    out = [("rule", "%s  %s" % (realm.spec["name"], realm.date()) if realm.spec.get("name") else realm.date(),
            realm.date())]
    if brief:
        sky = realm.forecast()
        for note in ((realm.calendar.get("notes") or {}).get(realm.season()),
                     (realm.tides.get("notes") or {}).get(sky[0]) if sky else None):
            if note:
                out.append(("text", str(note), "hint"))
        return out + moving_lines(realm, e)
    sky = realm.forecast()
    if sky:
        text = "%s: {key}%s{/}" % (realm.tides.get("name", "Tide"), sky[0])
        if len(sky) > 1:
            text += " {hint}then %s{/}" % ", ".join(sky[1:])
        out.append(("text", text, "default"))
    notes = [(realm.calendar.get("notes") or {}).get(realm.season()),
             (realm.tides.get("notes") or {}).get(sky[0]) if sky else None]
    for note in notes:
        if note:
            out.append(("text", str(note), "hint"))
    if realm.length:
        left = realm.length - s["turn"]
        out.append(("text", "%d season%s to go." % (left, "" if left == 1 else "s"), "hint"))
    flows = realm.flows(e)
    bits = []
    for k, sp in realm.stocks.items():
        if sp.get("show", True):
            lo, hi = realm.bounds(k, e)
            cap = "" if hi is None or not sp.get("show_max", True) else "{hint}/%s{/}" % number(hi)
            warn = "warn" in sp and s["stocks"][k] <= realm.f(sp["warn"])(e)
            bits.append("%s {%s}%d{/}%s%s" % (realm.label(k), "warning" if warn else "key",
                                              math.floor(s["stocks"][k] + 1e-9), cap, delta(flows[k])))
    for k, v in realm.values.items():
        if v.get("show"):
            bits.append("%s {key}%s{/}" % (realm.label(k), number(e[k])))
    if bits:
        out.append(("text", ", ".join(bits), "default"))
    room = realm.room(e)
    folk = "%s {key}%d{/}" % (realm.folk_name().capitalize(), s["people"])
    if room is not None:
        folk += "{hint}/%d{/}" % room
    folk += ", idle {%s}%d{/}" % ("warning" if realm.idle() > 0 else "key", realm.idle())
    out.append(("text", folk, "default"))
    rows = []
    for k, w in realm.works.items():
        n = s["works"].get(k, 0)
        if not n or w.get("finding"):
            continue
        hands = "%d/%d" % (s["hands"].get(k, 0), realm.slots(k)) if w.get("hands") else ""
        rows.append(["{item}%s{/}" % realm.label(k), "x%d" % n if n > 1 else "", hands])
    if rows:
        out.append(("table", rows, ["Work", "", "Hands"]))
    known = [realm.label(k) for k, w in realm.works.items() if w.get("finding") and s["works"].get(k, 0)]
    if known:
        out.append(("text", "Known: %s." % ", ".join(known), "hint"))
    return out + moving_lines(realm, e)


def moving_lines(realm, e):
    """The heroes, and what is on its way: the part of the page a screen of panels leaves to words."""
    s = realm.state
    out = []
    for line in hero_lines(realm):
        out.append(("text", line, "default"))
    for c in s["coming"]:
        n = c["at"] - s["turn"] + 1
        when = "this season" if n <= 1 else "in %d seasons" % n
        way = ""
        if c.get("path") is not None:                    # it walks: where it is, where it is bound, who is in its way
            way = " From %s" % realm.label(c["site"])
            for sid in c["path"]:
                band = realm.standing(sid) if sid != realm.hold or c["to"] != realm.hold else []
                if band:
                    way += "; %s at %s: %s" % (realm.band_name(band), realm.label(sid),
                                               next(word for p, word in ODDS if realm.field_odds(c, band) >= p))
            way += "."
            if c["to"] != realm.hold:
                out.append(("text", "%s: strength %d, bound for %s, %s.%s" % (
                    realm.label(c["id"]), c["strength"], realm.label(c["to"]), when, way), "combat"))
                continue
        against = realm.threats[c["id"]].get("against", "watch")
        guard = realm.label(against) if against in realm.values or against in realm.stocks else "Defence"
        wants = str(realm.threats[c["id"]].get("wants") or "")
        out.append(("text", "%s: strength %d, %s%s. %s %s - %s.%s" % (
            realm.label(c["id"]), c["strength"], when, ", " + wants if wants else "", guard,
            number(realm.defence(c["id"], e)), next(word for p, word in ODDS if realm.odds(c, e) >= p), way), "combat"))
    for sid in realm.sites:
        held = s.get("sites", {}).get(sid, {}).get("held")
        if held and e.get("seen_" + sid):
            work = realm.sites[sid].get("work")
            out.append(("text", "%s is held by %s, strength %d%s." % (
                realm.label(sid)[:1].upper() + realm.label(sid)[1:], realm.label(held["id"]).lower(), held["strength"],
                ": %s brings nothing" % realm.label(work).lower() if work in realm.works else ""), "combat"))
    return out


def hero_lines(realm):
    """Each hero in a line: who, what, where, and what he is about."""
    out = []
    for hid, h in realm.state.get("heroes", {}).items():
        title = realm.title(hid)
        who = "{character}%s{/} {hint}(%s%d){/}" % (realm.Hero(hid), title + " " if title else "", realm.level(hid))
        task = str(realm.tasks(h["path"][-1] if h["path"] else h["at"]).get(h["task"], {}).get("name") or h["task"] or "")
        if h["hurt"]:
            where = "{warning}mending{/} at %s, %d season%s" % (realm.label(h["at"]), h["hurt"], "" if h["hurt"] == 1 else "s")
        elif h["path"]:
            n = realm.trip(hid, h["path"][-1])
            where = "on the road to %s, %d season%s" % (realm.label(h["path"][-1]), n, "" if n == 1 else "s")
        else:
            where = "at %s" % realm.label(h["at"]) if h["at"] else "at hand"
        if task and not h["hurt"]:
            where += ": {key}%s{/}%s" % (task.lower(), " {hint}(keeps at it){/}" if h.get("keep") == h["task"] else "")
        mount = realm.label(h["mount"]).lower() if h.get("mount") else ""
        gear = realm.label(h["gear"]).lower() if h.get("gear") else ""
        out.append("%s %s%s%s%s" % (who, where, " {hint}- rides a %s{/}" % mount if mount else "",
                                    " {hint}- carries a %s{/}" % gear if gear else "",
                                    " {hint}- leads %s{/}" % realm.follow_word(h["hands"]) if h.get("hands") else ""))
    return out


def sheet_lines(realm, hid):
    """A hero's own page: who and what, how far the next level is, each strength - what it was at
    first, what it is, how near the next point - what he rides and carries, and what he has done."""
    s = realm.state
    h, spec = s["heroes"][hid], realm.heroes[hid]
    every = max(1, whole(realm.spec.get("train"), TRAIN))
    title, n = realm.title(hid), realm.to_next(hid)
    full, part = ("■", "□") if True else ("#", "-")
    out = [("{character}%s{/}%s  {hint}level %d %s%s{/}" % (
        realm.Hero(hid), ", " + title if title else "", realm.level(hid),
        full * (2 - n) + part * n if n else full * 2,
        "  %d deed%s to the next" % (n, "" if n == 1 else "s") if n else "  the highest"), "default", " ")]
    if spec.get("text"):
        out.append((str(spec["text"]), "hint", " "))
    for name in realm.stat_names:
        now = realm.stat(hid, name)
        base = spec.get(name, 0) if isinstance(spec.get(name, 0), (int, float)) and not isinstance(spec.get(name), bool) else 0
        used = h.get("trained", {}).get(name, 0)
        if not now and not used:
            continue
        carried = realm.gear.get(h.get("gear"), {}).get(name, 0) or 0
        bits = ["%s at first" % number(base)] if now != base else []
        if h.get("grown", {}).get(name):
            bits.append("+%d by use" % h["grown"][name])
        if carried:
            bits.append("+%s carried" % number(carried))
        if realm.led_worth(hid, name):
            bits.append("+%s from %s" % (number(realm.led_worth(hid, name)), realm.follow_word(h["hands"])))
        bits.append("%d of %d toward the next" % (used % every, every))
        out.append(("{key}%-6s{/} {item}%s{/}  {hint}%s{/}" % (name, number(now), ", ".join(bits)), "default", "   "))
    where = strip_marks(hero_lines(realm)[list(s["heroes"]).index(hid)]).split(") ", 1)[-1]
    out.append((where[:1].upper() + where[1:] + ".", "default", " "))
    if realm.knows(hid):
        out.append(("{key}Knows{/} %s." % ", ".join("{item}%s{/}" % realm.label(w) for w in realm.knows(hid)), "default", " "))
    for wid, n in (h.get("lessons") or {}).items():
        if wid in realm.workings and wid not in realm.knows(hid):
            out.append(("Learning %s: %d of %d seasons." % (realm.label(wid).lower(), n,
                                                           max(1, whole(realm.workings[wid].get("lessons"), 1))), "hint", "   "))
    if realm.following() and (h.get("hands") or realm.follow_most(hid)):
        out.append(("Leads %s {hint}(could lead %d){/}." % (realm.follow_word(int(h.get("hands", 0))),
                                                            realm.follow_most(hid)), "default", " "))
    for when, what in (h.get("done") or [])[-6:]:
        out.append(("%s: %s" % (when, what), "hint", "   "))
    if not h.get("done"):
        out.append(("Nothing is sung of %s yet." % realm.hero_name(hid), "hint", "   "))
    return out


def working_lines(realm):
    """The workings, by their kind: what each is, what it costs, and who can do it now."""
    s, e = realm.state, realm.env()
    out = []
    for wid, w in realm.workings.items():
        can = [realm.hero_name(h) for h in s.get("heroes", {}) if not realm.working_why_not(h, wid)]
        cost = ", ".join("%s %s" % (number(realm.f(n)(e)), realm.label(k).lower()) for k, n in (w.get("cost") or {}).items())
        kind = str(w.get("kind") or "")
        out.append(("{key}%s %s{/} {item}%s{/}%s%s %s" % (
            str(w.get("verb") or "use"), wid, realm.label(wid), " {hint}(%s){/}" % kind if kind else "",
            " {hint}- %s{/}" % cost if cost else "", str(w.get("text") or "")), "default", " "))
        if w.get("learned"):
            known = [realm.hero_name(h) for h in s.get("heroes", {}) if wid in realm.knows(h)]
            out.append(("It is learned, not come by: %s." % (", ".join(known) + " know%s it" % ("s" if len(known) == 1 else "")
                                                            if known else "nobody knows it yet"), "hint", "   "))
        out.append(("%s" % (", ".join(can) + " can, now." if can else "Nobody can, now."), "hint", "   "))
    return out


def map_lines(realm):
    """The land as a list: each site that is seen, its roads, who and what is there, what can be done."""
    s, e = realm.state, realm.env()
    out = []
    for sid, site in realm.sites.items():
        if not e.get("seen_" + sid):
            continue
        roads = ", ".join("%s %d" % (realm.label(b), leg[0]) for b, leg in realm.roads[sid].items() if e.get("seen_" + b))
        kind = str(site.get("kind") or ("hold" if sid == realm.hold else ""))
        here = [realm.hero_name(h) for h in realm.standing(sid)]
        here += ["{combat}%s %d{/}" % (realm.label(c["id"]), c["strength"]) for c in s["coming"] if c.get("site") == sid]
        out.append(("{item}%s{/}%s%s%s" % (realm.label(sid), " {hint}(%s){/}" % kind if kind else "",
                                           " {hint}- roads: %s{/}" % roads if roads else "",
                                           " - " + ", ".join(here) if here else ""), "default", " "))
        done = s.get("sites", {}).get(sid, {}).get("done", [])
        for tid, task in realm.tasks(sid).items():
            if task.get("once", True) and tid in done:
                continue
            out.append(("{key}%s{/} %s" % (tid, str(task.get("text") or task.get("name") or "")), "hint", "   "))
    return out


def works_lines(realm, kind=None, orders=True):
    """What can be built (or found), each with its number, cost and why not now."""
    rows = []
    for i, (wid, why) in enumerate(realm.open_works(kind, orders=orders)):
        w = realm.works[wid]
        cost = ", ".join("%s %s" % (number(n), realm.label(k).lower()) for k, n in realm.cost(wid).items()) or "free"
        rows.append((i + 1, wid, "{item}%s{/} {hint}(%s)%s{/}" % (realm.label(wid), cost, " " + why if why else ""),
                     str(w.get("text") or "")))
    return rows


def strip_marks(text):
    """A marked-up line without its marks, for a menu's plain label."""
    return re.sub(r"\{[^{}]*\}", "", str(text))


def hero_state(realm, hid):
    """How a hero stands this season, as a word and a tone for a menu: mending, on the road, at a task,
    done with a working - or idle, with nothing ordered yet."""
    h = realm.state["heroes"][hid]
    if h["hurt"]:
        return "mending", "dim"
    if h["path"]:
        return "on the road", "good"
    if h["task"]:
        return ("keeps at it" if h.get("keep") == h["task"] else "at work"), "good"
    if h.get("spent") == realm.state["turn"]:
        return "done", "good"
    return "idle", "warn"


def song_lines(realm):
    """The songs of a realm that has ended, as lines to say: a heading (the realm's ``songs_name``), then
    a line for each hero who has one."""
    got = realm.songs()
    if not got:
        return []
    out = [(realm.fill(str(realm.spec.get("songs_name") or "What is sung of them")), "title", " ")]
    for name, title, text, fell in got:
        who = "{item}%s{/}%s%s" % (name, " the %s" % title if title and title.lower() not in name.lower() else "",
                                   " {hint}(%s){/}" % realm.fill(str(realm.spec.get("fallen_word") or "fallen")) if fell else "")
        out.append(("%s. %s" % (who, text), "story", " "))
    return out
