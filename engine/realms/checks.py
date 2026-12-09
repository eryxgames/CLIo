"""What --check says of a game's realms."""
from __future__ import annotations

from ..sim import FormulaError, formula
from ..ui import NAMED
from .base import MOVES, RESERVED, RISES, TONES, TOP, as_list, name_of
from .model import Realm
from .screen import named_layout
from .songs import SONG_NAMES
from .battle import BATTLE


EFFECTS = ("say", "role", "stock", "people", "work", "set", "clear", "threat", "random", "game", "win", "lose",
           "if", "then", "else", "hero", "mount", "rise", "fall", "gear", "weaken", "lair", "teach", "stable", "equip", "grow")


class Check:
    """One realm looked over: what is wrong with it, said in order, a part at a time (``PARTS``)."""
    PARTS = ("stores", "works", "events", "threats", "land", "arts", "heroes", "names", "aims", "fights", "endings",
             "songs", "battle", "meetings")

    def __init__(self, data, rid, spec):
        self.data, self.rid, self.spec, self.out = data, rid, spec, []
        self.where = "realm '%s'" % rid
        self.r = self.known = None
        self.called = set()                              # occasions of the realm's own: {"rise": "name"}

    def all(self):
        if self.start():
            for part in self.PARTS:
                getattr(self, part)()
        return self.out

    def start(self):
        """The realm made, the names its formulas can read; what is wrong with it as a whole."""
        out, where, spec, data, called = self.out, self.where, self.spec, self.data, self.called
        if not isinstance(spec, dict):
            out.append("%s should be an object" % where)
            return False
        if "like" in spec:
            out.append("%s: is like '%s', which is no other realm (or is like it in a circle)" % (where, spec["like"]))
        r = self.r = Realm(spec, self.rid)

        def gather(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "rise" and not isinstance(v, dict) and not (
                            isinstance(v, list) and any(isinstance(x, dict) for x in v)):
                        called.update(str(x) for x in as_list(v))
                    else:
                        gather(v)
            elif isinstance(node, list):
                for v in node:
                    gather(v)
        gather(spec)
        own = data.own_names() if hasattr(data, "own_names") else set()
        r.outer = lambda key: key if key in own else None
        if spec.get("panels") is not None:               # a screen of its own: its widgets show the realm's values
            from .. import panels
            try:
                names = set(r.env())
            except Exception:
                names = None
            out += panels.problems(named_layout(r, spec["panels"]), names, "%s: panels" % where, None,
                                   getattr(data, "models", None) or {}, getattr(data, "planets", None) or {})
        if not r.stocks:
            out.append("%s: it has no stocks" % where)
        cal = spec.get("calendar") or {}
        if "seasons" in cal and (not isinstance(cal["seasons"], list) or not cal["seasons"]):
            out.append("%s: calendar seasons should be a list of names" % where)
        if spec.get("tides") and not r.levels:
            out.append("%s: tides need levels (a list of names)" % where)
        names = self.known = r.names()
        taken = self.taken = {}
        for group, keys in (("a stock", r.stocks), ("a work", r.works), ("a value", r.values),
                            ("a season", [name_of(x) for x in r.seasons]), ("a tide", [name_of(x) for x in r.levels]),
                            ("a word of the engine's", RESERVED),
                            ("a work's hands", [k + "_hands" for k in r.works])):
            for k in keys:
                if k in taken and taken[k] != group:
                    out.append("%s: '%s' is both %s and %s" % (where, k, taken[k], group))
                taken[k] = group
        return True

    def read(self, what, text):
        out, where, names = self.out, self.where, self.known
        if text is None:
            return
        if isinstance(text, bool) or not isinstance(text, (str, int, float)):
            out.append("%s: %s should be a number or a formula" % (where, what))
            return
        try:
            f = formula(text)
        except FormulaError as e:
            out.append("%s: %s: %s" % (where, what, e))
            return
        unknown = sorted(getattr(f, "names", set()) - names)
        if unknown:
            out.append("%s: %s reads %s, which nothing gives" % (where, what, ", ".join(unknown)))

    def amounts(self, what, table, known, kind="stock"):
        out, where, read = self.out, self.where, self.read
        if table is None:
            return
        if not isinstance(table, dict):
            out.append("%s: %s should be an object of %ss and amounts" % (where, what, kind))
            return
        for k, v in table.items():
            if k not in known:
                out.append("%s: %s names '%s', which is not a %s" % (where, what, k, kind))
            read("%s %s" % (what, k), v)

    def effects(self, what, effs):
        out, where, r, read, amounts, effects = self.out, self.where, self.r, self.read, self.amounts, self.effects
        for eff in as_list(effs):
            if not isinstance(eff, dict):
                out.append("%s: %s: an effect should be an object" % (where, what))
                continue
            for k in eff:
                if k not in EFFECTS:
                    out.append("%s: %s: unknown effect '%s'" % (where, what, k))
            amounts(what + " stock", eff.get("stock"), r.stocks)
            amounts(what + " work", eff.get("work"), r.works, "work")
            amounts(what + " stable", eff.get("stable"), r.mounts, "mount")
            if "teach" in eff:
                val = eff["teach"]
                for hid, wids in (val.items() if isinstance(val, dict) else [("who", val)]):
                    if hid != "who" and hid not in r.heroes:
                        out.append("%s: %s teaches '%s', who is not in heroes" % (where, what, hid))
                    for wid in as_list(wids):
                        if wid not in r.workings or not r.workings[wid].get("learned"):
                            out.append("%s: %s teaches '%s', which is not a working that is learned" % (where, what, wid))
            if "people" in eff:
                read(what + " people", eff["people"])
            if "if" in eff:
                read(what + " if", eff["if"])
            for tid in as_list(eff.get("threat")):
                if tid not in r.threats:
                    out.append("%s: %s calls the threat '%s', which there is none of" % (where, what, tid))
            for hid in as_list(eff.get("hero")):
                if hid not in r.heroes:
                    out.append("%s: %s brings the hero '%s', who is not in heroes" % (where, what, hid))
            if "gear" in eff:
                if not isinstance(eff["gear"], dict):
                    out.append("%s: %s gear should be an object: gear and how many" % (where, what))
                else:
                    for gid, n in eff["gear"].items():
                        if gid not in r.gear:
                            out.append("%s: %s gives the gear '%s', which is not in gear" % (where, what, gid))
                        read("%s gear %s" % (what, gid), n)
            if "equip" in eff and eff["equip"] not in r.gear:
                out.append("%s: %s equips '%s', which is not in gear" % (where, what, eff["equip"]))
            if "grow" in eff:
                val = eff["grow"]
                for name, n in (val.items() if isinstance(val, dict) else [(str(val), 1)]):
                    if name not in r.stat_names:
                        out.append("%s: %s grows '%s', which is no strength a hero has" % (where, what, name))
                    read("%s grow %s" % (what, name), n)
            if "weaken" in eff:
                val = eff["weaken"]
                read(what + " weaken", val.get("by", 0) if isinstance(val, dict) else val)
                for tid in as_list(val.get("threat")) if isinstance(val, dict) else ():
                    if tid not in r.threats:
                        out.append("%s: %s weakens the threat '%s', which there is none of" % (where, what, tid))
            if "lair" in eff:
                if not isinstance(eff["lair"], dict):
                    out.append("%s: %s lair should be an object: a site and how much" % (where, what))
                else:
                    for sid, n in eff["lair"].items():
                        if not isinstance(r.sites.get(sid, {}).get("lair"), dict):
                            out.append("%s: %s changes the lair at '%s', where there is none" % (where, what, sid))
                        read("%s lair %s" % (what, sid), n)
            if "mount" in eff:
                if not isinstance(eff["mount"], dict):
                    out.append("%s: %s mount should be an object: a hero (or \"who\") and a mount" % (where, what))
                else:
                    for hid, mount in eff["mount"].items():
                        if hid != "who" and hid not in r.heroes:
                            out.append("%s: %s mounts '%s', who is not in heroes" % (where, what, hid))
                        if mount and mount not in r.mounts:
                            out.append("%s: %s gives the mount '%s', which is not in mounts" % (where, what, mount))
            for k in ("then", "else"):
                effects(what, eff.get(k))
            for branch in as_list(eff.get("random")):
                effects(what, branch)

    def stores(self):
        """Stocks, values, tides and the people."""
        r, read, amounts = self.r, self.read, self.amounts
        for k, sp in r.stocks.items():
            for key in ("start", "min", "max", "rate", "warn"):
                if key in sp:
                    read("stock %s %s" % (k, key), sp[key])
        for k, v in r.values.items():
            read("value %s" % k, v.get("formula"))
        if "forecast" in r.tides:
            read("tides forecast", r.tides["forecast"])
        for key in ("growth", "room"):
            if key in r.folk:
                read("people %s" % key, r.folk[key])
        amounts("people eats", r.folk.get("eats"), r.stocks)

    def works(self):
        """Works."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        read, amounts, effects = self.read, self.amounts, self.effects
        for k, w in (spec.get("works") or {}).items():
            what = "work '%s'" % k
            if not isinstance(w, dict):
                out.append("%s: %s should be an object" % (where, what))
                continue
            for key in ("cost", "yields", "makes", "upkeep"):
                amounts("%s %s" % (what, key), w.get(key), r.stocks)
            for key in ("needs", "max"):
                if key in w:
                    read("%s %s" % (what, key), w[key])
            if w.get("yields") and not w.get("hands"):
                out.append("%s: %s yields by the hand, and takes no hands" % (where, what))
            effects(what + " on_built", w.get("on_built"))

    def events(self):
        """Events."""
        out, where, spec, read, effects = self.out, self.where, self.spec, self.read, self.effects
        seen = set()
        for i, ev in enumerate(as_list(spec.get("events"))):
            what = "event '%s'" % (ev.get("id", i) if isinstance(ev, dict) else i)
            if not isinstance(ev, dict):
                out.append("%s: %s should be an object" % (where, what))
                continue
            if ev.get("id") in seen:
                out.append("%s: two events are called '%s'" % (where, ev.get("id")))
            seen.add(ev.get("id") or object())
            for key in ("if", "chance"):
                if key in ev:
                    read("%s %s" % (what, key), ev[key])
            effects(what, ev.get("do"))
            for ch in as_list(ev.get("choices")):
                if not isinstance(ch, dict) or not ch.get("text"):
                    out.append("%s: %s: a choice needs a text" % (where, what))
                    continue
                if "if" in ch:
                    read(what + " choice if", ch["if"])
                effects(what + " choice", ch.get("do"))

    def threats(self):
        """Threats."""
        out, where, r, spec, read, effects = self.out, self.where, self.r, self.spec, self.read, self.effects
        for k, t in (spec.get("threats") or {}).items():
            what = "threat '%s'" % k
            if not isinstance(t, dict):
                out.append("%s: %s should be an object" % (where, what))
                continue
            for key in ("if", "chance", "strength", "field", "deadly"):
                if key in t:
                    read("%s %s" % (what, key), t[key])
            if t.get("to") in (None, r.hold):
                read(what + " against", t.get("against", "watch"))
            for key in ("from", "to"):
                if key in t and t[key] not in r.sites:
                    out.append("%s: %s %s '%s' is not a site" % (where, what, key, t[key]))
            if t.get("from") in r.sites and r.route(t["from"], t.get("to") if t.get("to") in r.sites else r.hold) is None:
                out.append("%s: %s has no road from '%s' to where it is bound" % (where, what, t["from"]))
            if t.get("from") in r.sites and "field" not in t and "might" not in r.stat_names:
                out.append("%s: %s walks, and no hero has 'might' to meet it with: give it a field" % (where, what))
            for key in ("on_held", "on_lost", "on_met", "on_reached", "on_retaken"):
                effects("%s %s" % (what, key), t.get(key))
            if t.get("holds") and t.get("to") in (None, r.hold):
                out.append("%s: %s holds what it reaches, so it needs a site to go to (\"to\") that is not the hold"
                           % (where, what))

    def land(self):
        """Sites, roads, lairs and tasks."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        read, effects, taken = self.read, self.effects, self.taken
        if spec.get("sites") is not None and not isinstance(spec["sites"], dict):
            out.append("%s: sites should be an object of sites" % where)
        if r.sites and sum(1 for v in r.sites.values() if v.get("hold")) != 1:
            out.append("%s: one site should be the hold (\"hold\": true)" % where)
        for group, table in (("a site", r.sites), ("a hero", r.heroes), ("a hero's strength", r.stat_names)):
            for k in table:
                if k in taken:
                    out.append("%s: '%s' is both %s and %s" % (where, k, taken[k], group))
        for sid, site in r.sites.items():
            what = "site '%s'" % sid
            if "if" in site:
                read(what + " if", site["if"])
            roads = site.get("roads")
            if roads is not None and not isinstance(roads, dict):
                out.append("%s: %s roads should be an object: a site and the seasons to it" % (where, what))
                roads = None
            for b, road in (roads or {}).items():
                n = road.get("seasons", 1) if isinstance(road, dict) else road
                if b not in r.sites or b == sid:
                    out.append("%s: %s has a road to '%s', which is not another site" % (where, what, b))
                elif isinstance(n, bool) or not isinstance(n, int) or n < 1:
                    out.append("%s: %s road to '%s' should take a whole number of seasons, 1 or more" % (where, what, b))
            if "work" in site and site["work"] not in r.works:
                out.append("%s: %s work '%s' is not a work" % (where, what, site["work"]))
            lair = site.get("lair")
            if lair is not None and not isinstance(lair, dict):
                out.append("%s: %s lair should be an object: start, grows, max" % (where, what))
            elif lair:
                read(what + " lair grows", lair.get("grows", 0))
                for key in ("start", "max"):
                    if key in lair and (isinstance(lair[key], bool) or not isinstance(lair[key], (int, float))):
                        out.append("%s: %s lair %s should be a number" % (where, what, key))
            at = site.get("at")
            if at is not None and not (isinstance(at, list) and len(at) == 2 and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100 for v in at)):
                out.append("%s: %s at should be [across, down], each from 0 to 100" % (where, what))
            if site.get("tone") is not None and site["tone"] not in TONES:
                out.append("%s: %s tone should be one of %s" % (where, what, ", ".join(sorted(TONES))))
            if sid != r.hold and r.hold and r.route(r.hold, sid) is None:
                out.append("%s: %s cannot be reached from the hold by any road" % (where, what))
            if site.get("tasks") is not None and not isinstance(site["tasks"], dict):
                out.append("%s: %s tasks should be an object of tasks" % (where, what))
            for tid, task in r.tasks(sid).items():
                for key in ("if", "chance", "deadly"):
                    if key in task:
                        read("%s task '%s' %s" % (what, tid, key), task[key])
                effects("%s task '%s'" % (what, tid), task.get("do"))
                effects("%s task '%s' fail" % (what, tid), task.get("fail"))
                if task.get("keeps") and task.get("once", True) is not False:
                    out.append("%s: %s task '%s' keeps, but is done once: give it \"once\": false" % (where, what, tid))

    def arts(self):
        """Gear, mounts, a following, workings."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        read, effects, taken = self.read, self.effects, self.taken
        for group, table in (("gear", r.gear), ("a working", r.workings)):
            for k in table:
                if k in taken or k in r.sites or k in r.heroes or (table is r.workings and k in r.gear):
                    out.append("%s: '%s' is %s and something else too" % (where, k, group))
        for gid, g in r.gear.items():
            if "wear" in g:
                read("gear '%s' wear" % gid, g["wear"])
        for mid in r.mounts:
            if mid in r.gear or mid in r.workings or mid in r.heroes:
                out.append("%s: '%s' is a mount and something else too" % (where, mid))
        fol = spec.get("following")
        if fol is not None and not isinstance(fol, dict):
            out.append("%s: following should be an object (name, names, most, each, risk)" % where)
        elif fol:
            for key in ("if", "most", "risk"):
                if key in fol:
                    read("following %s" % key, fol[key])
            for k in (fol.get("each") if isinstance(fol.get("each"), dict) else {"each": 0} if "each" in fol else {}):
                if k not in r.stat_names:
                    out.append("%s: following each '%s' is no strength a hero has" % (where, k))
        for wid, w in r.workings.items():
            what = "working '%s'" % wid
            if "learn" in w:
                read("%s learn" % what, w["learn"])
            if "lessons" in w and (isinstance(w["lessons"], bool) or not isinstance(w["lessons"], int) or w["lessons"] < 1):
                out.append("%s: %s lessons should be a number of seasons, 1 or more" % (where, what))
            for key in ("if", "chance", "lasts"):
                if key in w:
                    read("%s %s" % (what, key), w[key])
            if w.get("cost") is not None and not isinstance(w["cost"], dict):
                out.append("%s: %s cost should be an object of stocks and amounts" % (where, what))
            for k, n in (w.get("cost") if isinstance(w.get("cost"), dict) else {}).items():
                if k not in r.stocks:
                    out.append("%s: %s costs '%s', which is not a stock" % (where, what, k))
                read("%s cost %s" % (what, k), n)
            effects(what, w.get("do"))
            effects(what + " fail", w.get("fail"))

    def heroes(self):
        """Heroes and how they rise."""
        out, where, r, read, effects, called = self.out, self.where, self.r, self.read, self.effects, self.called
        for hid, h in r.heroes.items():
            if h.get("gear") and h["gear"] not in r.gear:
                out.append("%s: hero '%s' carries '%s', which is not in gear" % (where, hid, h["gear"]))
            if "at" in h and h["at"] not in r.sites:
                out.append("%s: hero '%s' starts at '%s', which is not a site" % (where, hid, h["at"]))
            if h.get("mount") and h["mount"] not in r.mounts:
                out.append("%s: hero '%s' rides '%s', which is not in mounts" % (where, hid, h["mount"]))
            learns = h.get("learns")
            if learns is not None and not isinstance(learns, dict):
                out.append("%s: hero '%s' learns should be an object of levels and workings" % (where, hid))
                learns = None
            for lv, wids in list((learns or {}).items()) + [("", h.get("knows"))]:
                if lv and (not str(lv).isdigit() or not 2 <= int(lv) <= TOP):
                    out.append("%s: hero '%s' learns at '%s', which is no level from 2 to %d" % (where, hid, lv, TOP))
                for wid in as_list(wids):
                    if wid not in r.workings or not r.workings[wid].get("learned"):
                        out.append("%s: hero '%s' %s '%s', which is not a working that is learned"
                                   % (where, hid, "learns" if lv else "knows", wid))
            for n, rule in enumerate(as_list(h.get("rise"))):
                what = "hero '%s' rise %d" % (hid, n + 1)
                if not isinstance(rule, dict) or not as_list(rule.get("on")):
                    out.append("%s: %s should be an object with on: one or more of %s, or an occasion an effect names"
                               % (where, what, ", ".join(RISES)))
                    continue
                for on in as_list(rule["on"]):
                    if on not in RISES and on not in called:
                        out.append("%s: %s waits for '%s', which is none of %s and which no effect names"
                                   % (where, what, on, ", ".join(RISES)))
                for of in as_list(rule.get("of")):
                    if of not in r.names() and of not in r.threats and of not in r.works and not any(
                            of in r.tasks(sid) for sid in r.sites):
                        out.append("%s: %s is of '%s', which nothing is called" % (where, what, of))
                for key in ("if", "chance"):
                    if key in rule:
                        read("%s %s" % (what, key), rule[key])
                effects(what, rule.get("do"))
                effects(what + " else", rule.get("else"))
            if "named_at" in h and (isinstance(h["named_at"], bool) or not isinstance(h["named_at"], int)
                                    or not 2 <= h["named_at"] <= TOP):
                out.append("%s: hero '%s' named_at should be a level from 2 to %d" % (where, hid, TOP))

    def names(self):
        """Words, names said by id, mounts' grounds."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        if spec.get("words") is not None and not isinstance(spec["words"], dict):
            out.append("%s: words should be an object of ids and names" % where)
        import json
        for kind, key in sorted(set(NAMED.findall(json.dumps(spec)))):
            if r.word(key) is None:
                out.append("%s: a text says {%s:%s}, and nothing is called '%s'" % (where, kind, key, key))
        grounds = {leg[1] for roads in r.roads.values() for leg in roads.values()}
        for mid, mount in r.mounts.items():
            for g in as_list(mount.get("ground")):
                if g not in grounds:
                    out.append("%s: mount '%s' knows the ground '%s', which no road has" % (where, mid, g))

    def aims(self):
        """How it is won, lost and scored."""
        spec, read = self.spec, self.read
        for key in ("win_if", "fail_if", "score"):
            if spec.get(key) is not None:
                read(key, spec[key])

    def fights(self):
        """A fight played out."""
        out, where, r, spec, read = self.out, self.where, self.r, self.spec, self.read
        sk = spec.get("skirmish")
        if sk is not None and not isinstance(sk, (dict, bool)):
            out.append("%s: skirmish should be true, or an object (rounds, moves, stands, art)" % where)
        if isinstance(sk, dict) and isinstance(sk.get("art"), dict):
            for key in ("if", "edge"):
                if key in sk["art"]:
                    read("skirmish art %s" % key, sk["art"][key])
        for tid, t in r.threats.items():
            for k in (t.get("moves") if isinstance(t.get("moves"), dict) else {}):
                if k not in MOVES:
                    out.append("%s: threat '%s' moves '%s', which is none of %s" % (where, tid, k, ", ".join(MOVES)))

    def endings(self):
        """Endings, and a realm with no end."""
        out, where, r, spec, read = self.out, self.where, self.r, self.spec, self.read
        if spec.get("endings") is not None and not isinstance(spec["endings"], list):
            out.append("%s: endings should be a list of endings" % where)
        seen_ends = set()
        for n, end in enumerate(as_list(spec.get("endings")) if isinstance(spec.get("endings"), list) else ()):
            what = "ending %d" % (n + 1)
            if not isinstance(end, dict) or not (end.get("id") or end.get("name")):
                out.append("%s: %s should be an object with an id" % (where, what))
                continue
            eid = str(end.get("id") or end.get("name"))
            if eid in seen_ends:
                out.append("%s: two endings are called '%s'" % (where, eid))
            seen_ends.add(eid)
            for key in ("if", "score"):
                if key in end:
                    read("%s %s" % (what, key), end[key])
        if not r.length and spec.get("win_if") is None and spec.get("fail_if") is None:
            out.append("%s: it never ends: give the calendar a length, or a win_if or fail_if" % where)


    def songs(self):
        """What is sung of the heroes at the end."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        if spec.get("songs") is None:
            return
        if not isinstance(spec["songs"], list):
            out.append("%s: songs should be a list of lines: each an if and a say" % where)
            return
        known = self.known
        self.known = known | set(SONG_NAMES)
        try:
            for n, line in enumerate(spec["songs"]):
                what = "song %d" % (n + 1)
                if not isinstance(line, dict) or not str(line.get("say") or "").strip():
                    out.append("%s: %s should be an object with something to say" % (where, what))
                    continue
                if "if" in line:
                    self.read(what + " if", line["if"])
                for hid in as_list(line.get("of")):
                    if hid not in r.heroes:
                        out.append("%s: %s is of '%s', who is not in heroes" % (where, what, hid))
            if spec["songs"] and all(isinstance(x, dict) and ("if" in x or "of" in x) for x in spec["songs"]):
                out.append("%s: songs: every line has an if or an of; give a last one without, for the hero no other fits"
                           % where)
        finally:
            self.known = known


    def meetings(self):
        """Meetings on the way."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        table = spec.get("meetings")
        if table is None:
            return
        if not isinstance(table, dict):
            out.append("%s: meetings should be an object: an id for each, and what it is" % where)
            return
        grounds = {str(road.get("ground")) for site in (spec.get("sites") or {}).values() if isinstance(site, dict)
                   for road in (site.get("roads") or {}).values() if isinstance(road, dict) and road.get("ground")}
        for mid, m in table.items():
            what = "meeting '%s'" % mid
            if not isinstance(m, dict):
                out.append("%s: %s should be an object" % (where, what))
                continue
            if str(m.get("on") or "road") not in ("road", "site", "any"):
                out.append("%s: %s is on '%s': road, site or any" % (where, what, m.get("on")))
            for key in ("if", "chance"):
                if key in m:
                    self.read("%s %s" % (what, key), m[key])
            for g in as_list(m.get("ground")):
                if grounds and g not in grounds:
                    out.append("%s: %s is on the ground '%s', which no road is" % (where, what, g))
            self.effects(what, m.get("do"))
            if not m.get("text") and not m.get("choices"):
                out.append("%s: %s has nothing to tell and nothing to choose" % (where, what))
            for i, c in enumerate(as_list(m.get("choices"))):
                if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                    out.append("%s: %s choice %d should be an object with a text" % (where, what, i + 1))
                    continue
                if "if" in c:
                    self.read("%s choice %d if" % (what, i + 1), c["if"])
                self.effects("%s choice %d" % (what, i + 1), c.get("do"))

    def battle(self):
        """A fight on a field."""
        out, where, spec = self.out, self.where, self.spec
        bt = spec.get("battle")
        if bt is None or bt is True:
            return
        if not isinstance(bt, dict):
            out.append("%s: battle should be an object (lanes, rounds, reserve, captain, scout...) or true" % where)
            return
        for key in ("lanes", "lanes_away"):
            lanes = bt.get(key)
            if lanes is not None and (not isinstance(lanes, (dict, list)) or len(lanes) < 2):
                out.append("%s: battle %s should be two lanes or more: a list of names, or ids and names" % (where, key))
        for key in ("captain", "scout"):
            if key in bt:
                self.read("battle %s" % key, bt[key])
        for key in ("reserve", "mass", "cut", "breach", "attrition", "margin", "weight"):
            v = bt.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
                out.append("%s: battle %s should be a part of the whole: a number from 0 to 1" % (where, key))
        if "rounds" in bt and (isinstance(bt["rounds"], bool) or not isinstance(bt["rounds"], int) or not 1 <= bt["rounds"] <= 6):
            out.append("%s: battle rounds should be a number from 1 to 6" % where)
        if isinstance(bt.get("art"), dict) and "if" in bt["art"]:
            self.read("battle art if", bt["art"]["if"])
        for k in (bt.get("moves") or {}) if isinstance(bt.get("moves"), dict) else ():
            if k not in MOVES:
                out.append("%s: battle moves names '%s': the moves are %s" % (where, k, ", ".join(MOVES)))
        for k in bt:
            if k not in BATTLE and k not in ("lanes", "lanes_away", "art", "moves", "lead", "leave", "reserve_name",
                                             "line_name"):
                out.append("%s: battle: unknown key '%s'" % (where, k))


def problems(data):
    """What is wrong with a game's realms, in words an author can act on."""
    out = []
    realms = getattr(data, "realms", None) or {}
    for rid, spec in realms.items():
        out += Check(data, rid, spec).all()
    for sid, sc in (getattr(data, "scenes", None) or {}).items():
        if sc.get("realm") and sc["realm"] not in realms:
            out.append("scene '%s': unknown realm '%s'" % (sid, sc["realm"]))
    return out
