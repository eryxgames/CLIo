"""A realm's rules and state, its calendar and sky, and the names and numbers its formulas read."""
from __future__ import annotations

import copy
import hashlib
import math

from ..sim import FormulaError, formula
from ..ui import put_names
from .base import GEAR_KEYS, HERO_KEYS, ORDERS, RESERVED, as_list, name_of, whole


class Core:
    """The heart of a Realm: rules, state, calendar, sky, names and numbers."""

    def __init__(self, spec, rid="realm", seed=1, state=None, formulas=None, sky=None):
        self.spec = spec if isinstance(spec, dict) else {}
        self.rid = rid
        self.seed = int(seed or 0)
        cal = self.spec.get("calendar") or {}
        self.seasons = [str(s) for s in (cal.get("seasons") or ["Spring", "Summer", "Autumn", "Winter"])]
        self.length = int(cal.get("length") or 0)
        self.calendar = cal
        tides = self.spec.get("tides") or {}
        self.tides = tides
        self.levels = [str(s) for s in (tides.get("levels") or [])]
        self.stocks = {k: (dict(v) if isinstance(v, dict) else {"start": v})
                       for k, v in (self.spec.get("stocks") or {}).items()}
        self.works = {k: v for k, v in (self.spec.get("works") or {}).items() if isinstance(v, dict)}
        self.values = {k: (dict(v) if isinstance(v, dict) else {"formula": v})
                       for k, v in (self.spec.get("values") or {}).items()}
        self.folk = self.spec.get("people") if isinstance(self.spec.get("people"), dict) else {}
        self.events = [e for e in as_list(self.spec.get("events")) if isinstance(e, dict)]
        self.threats = {k: v for k, v in (self.spec.get("threats") or {}).items() if isinstance(v, dict)}
        self.orders = dict(ORDERS, **(self.spec.get("orders") or {}))
        self.sites = {k: v for k, v in (self.spec.get("sites") or {}).items() if isinstance(v, dict)}
        self.heroes = {k: v for k, v in (self.spec.get("heroes") or {}).items() if isinstance(v, dict)}
        self.mounts = {k: v for k, v in (self.spec.get("mounts") or {}).items() if isinstance(v, dict)}
        self.hold = next((k for k, v in self.sites.items() if v.get("hold")), next(iter(self.sites), None))
        self.roads = {k: {} for k in self.sites}         # both ways: {site: {site: (seasons, ground)}}
        for a, site in self.sites.items():
            roads = site.get("roads")
            for b, road in (roads.items() if isinstance(roads, dict) else ()):
                if b in self.sites and b != a:
                    road = road if isinstance(road, dict) else {"seasons": road}
                    self.roads[a][b] = self.roads[b][a] = (max(1, whole(road.get("seasons"), 1)),
                                                           str(road.get("ground", "")))
        self.gear = {k: v for k, v in (self.spec.get("gear") or {}).items() if isinstance(v, dict)}
        self.workings = {k: v for k, v in (self.spec.get("workings") or {}).items() if isinstance(v, dict)}
        self.stat_names = sorted({k for h in self.heroes.values() for k, v in h.items() if k not in HERO_KEYS
                                  and isinstance(v, (int, float)) and not isinstance(v, bool)}
                                 | {k for g in self.gear.values() for k, v in g.items() if k not in GEAR_KEYS
                                    and isinstance(v, (int, float)) and not isinstance(v, bool)})
        self._band = None                                # the heroes whose strengths formulas read just now
        self.work_site = {v["work"]: k for k, v in self.sites.items() if v.get("work") in self.works}
        self.outer = None                                # the game's names by id (its words, characters, items...)
        self.fighter = None                              # who plays a fight out, round by round (a prompt): see edge()
        self._f = formulas if formulas is not None else {}
        self._sky = sky if sky is not None else {}       # the tides worked out so far, by season
        self.season_names = [name_of(x) for x in self.seasons]
        self.level_names = [name_of(x) for x in self.levels]
        self.outbox = []                                 # effects for the game that holds the realm
        self.state = state if state else self.fresh()
        if self.heroes or self.sites:                    # a save from before the realm had them
            self.state.setdefault("heroes", {})
            self.state.setdefault("sites", {})

    def fresh(self):
        people = int(self.folk.get("start", 4))
        state = {"turn": 0, "stocks": {k: float(v.get("start", 0)) for k, v in self.stocks.items()},
                 "people": people, "grown": 0.0,
                 "works": {k: int(w.get("start", 0)) for k, w in self.works.items()},
                 "hands": {k: 0 for k in self.works}, "flags": [], "fired": [], "coming": [],
                 "used": {}, "news": [], "result": None, "why": "", "salt": 0}
        left = people
        for k, w in self.works.items():                  # the hands a work starts with
            n = min(left, int(w.get("staff", 0)), state["works"][k] * int(w.get("hands", 0)))
            state["hands"][k] = max(0, n)
            left -= max(0, n)
        if self.heroes or self.sites:
            state["heroes"] = {k: self.new_hero(k) for k, h in self.heroes.items() if h.get("start")}
            state["sites"] = {}
        return state

    def new_hero(self, hid):
        h = self.heroes[hid]
        at = h.get("at") if h.get("at") in self.sites else self.hold
        return {"at": at, "path": [], "left": 0, "task": None, "work": 0, "deeds": 0, "hurt": 0,
                "mount": h.get("mount") if h.get("mount") in self.mounts else None,
                "gear": h.get("gear") if h.get("gear") in self.gear else None,
                "knows": [w for w in as_list(h.get("knows")) if w in self.workings],
                "since": int(getattr(self, "state", None) and self.state.get("turn", 0) or 0)}

    def clone(self, blind=0):
        """A copy to try things on. ``blind`` (1, 2...): its luck is not the luck that is coming."""
        c = type(self)(self.spec, self.rid, self.seed, copy.deepcopy(self.state), self._f, self._sky)
        if blind:
            c.state["salt"] = int(c.state.get("salt", 0)) + int(blind)
        return c

    def f(self, text):
        fn = self._f.get(text) if isinstance(text, (str, int, float)) else None
        if fn is None:
            try:
                fn = formula(text)
            except FormulaError:
                fn = formula(0)
            if isinstance(text, (str, int, float)):
                self._f[text] = fn
        return fn

    def roll(self, *what):
        """A number from 0 to 1 that depends on the seed, the realm and what it is for, and nothing else."""
        key = repr((self.seed, self.rid, self.state.get("salt", 0)) + what).encode("utf-8")
        return int.from_bytes(hashlib.sha256(key).digest()[:7], "big") / float(1 << 56)

    @property
    def turn(self):
        return int(self.state["turn"])

    def season_index(self, turn=None):
        turn = self.turn if turn is None else turn
        return (turn + int(self.calendar.get("start_season", 0))) % len(self.seasons)

    def season(self, turn=None):
        return self.seasons[self.season_index(turn)]

    def year(self, turn=None):
        turn = self.turn if turn is None else turn
        first = int(self.calendar.get("start_season", 0))
        return int(self.calendar.get("start_year", 1)) + (turn + first) // len(self.seasons)

    def date(self, turn=None):
        return "%s %d, %s" % (self.calendar.get("year", "Year"), self.year(turn), self.season(turn))

    def tide(self, turn=None):
        """The tide of a season (an index into its levels): the same for a seed whoever asks, and whenever."""
        if not self.levels:
            return 0
        turn = self.turn if turn is None else turn
        if turn in self._sky:
            return self._sky[turn]
        weights = [max(0.0, float(x)) for x in (self.tides.get("weights") or [1] * len(self.levels))]
        weights = (weights + [1.0] * len(self.levels))[:len(self.levels)]
        key = repr((self.seed, self.rid, "tide", turn)).encode("utf-8")
        d = hashlib.sha256(key).digest()
        a = int.from_bytes(d[:7], "big") / float(1 << 56)
        b = int.from_bytes(d[7:14], "big") / float(1 << 56)
        at, idx = a * (sum(weights) or 1.0), 0
        for i, wgt in enumerate(weights):
            idx = i
            if at < wgt:
                break
            at -= wgt
        lift = float((self.tides.get("by_season") or {}).get(self.season(turn), 0))
        if self.length:
            lift += float(self.tides.get("rise", 0)) * min(1.0, turn / float(self.length))
        whole = math.floor(lift)
        idx += int(whole) + (1 if b < lift - whole else 0)
        self._sky[turn] = max(0, min(len(self.levels) - 1, idx))
        return self._sky[turn]

    def forecast(self):
        """The tides that can be read ahead: this season's and the next ``forecast`` (2; a formula may say)."""
        return self.forecast_n(self.env())

    def forecast_n(self, e):
        if not self.levels:
            return []
        n = max(0, int(self.f(self.tides.get("forecast", 2))(e) + 1e-9))
        return [self.levels[self.tide(self.turn + i)] for i in range(n + 1)
                if not self.length or self.turn + i < self.length or i == 0]

    def env(self):
        s = self.state
        e = {k: float(v) for k, v in s["stocks"].items()}
        busy = built = 0
        for k, w in self.works.items():
            n = s["works"].get(k, 0)
            h = s["hands"].get(k, 0)
            e[k] = float(n)
            e[k + "_hands"] = float(self.hands_at(k))    # (none work at a site something holds)
            busy += h
            built += 0 if w.get("finding") else n
        season, tide = self.season_index(), self.tide()
        busy += self.led()
        e["following"] = float(self.led())
        e.update(people=float(s["people"]), busy=float(busy), idle=float(s["people"] - busy), turn=float(s["turn"]),
                 season=float(season), year=float(self.year()), length=float(self.length),
                 left=float(max(0, self.length - s["turn"])), tide=float(tide), works=float(built))
        for i, name in enumerate(self.season_names):
            e[name] = 1.0 if i == season else 0.0
        for i, name in enumerate(self.level_names):
            e[name] = 1.0 if i == tide else 0.0
        for k in s["flags"]:
            e[k] = 1.0
        for k in self.workings:                          # a working that lasts: 1 while it holds
            e[k] = 1.0 if s.get("lasting", {}).get(k, 0) > s["turn"] else 0.0
        for k in self.workings:                          # a working that is learned: how many of the heroes know it
            if self.workings[k].get("learned"):
                e["knows_" + k] = float(sum(1 for h in s.get("heroes", {}) if k in self.knows(h)))
        for k in self.mounts:                            # mounts kept at the hold for whoever wants one
            e["stable_" + k] = float(s.get("stable", {}).get(k, 0))
        for k in self.gear:                              # how many the hold has, stored and carried
            e[k] = float(s.get("store", {}).get(k, 0) + sum(1 for h in s.get("heroes", {}).values() if h.get("gear") == k))
        if self.heroes or self.sites:
            roster = s.get("heroes", {})
            band = self._band if self._band is not None else self.standing(self.hold)
            e["heroes"] = float(len(roster))
            e["fallen"] = float(len(s.get("fallen", [])))
            e["level"] = float(max([self.level(h) for h in band] or [0]))
            for hid in self.heroes:
                e[hid] = 1.0 if hid in roster else 0.0
            for name in self.stat_names:
                e[name] = float(sum(self.stat(h, name) for h in band))
            for sid, site in self.sites.items():
                e["at_" + sid] = float(len(self.standing(sid)))
                e["held_" + sid] = 1.0 if s.get("sites", {}).get(sid, {}).get("held") else 0.0
                if isinstance(site.get("lair"), dict):
                    e["lair_" + sid] = self.lair(sid)
        if self.levels:                                  # the tide read ahead (-1: not told yet)
            told = len(self.forecast_n(e))
            e["tide_next"] = float(self.tide(self.turn + 1)) if told > 1 else -1.0
            e["tide_after"] = float(self.tide(self.turn + 2)) if told > 2 else -1.0
        hard = s.get("difficulty") if isinstance(s.get("difficulty"), dict) else {}
        e["harder"] = float(hard.get("harder", 0))       # the game's level of difficulty (engine/difficulty.py):
        e["difficulty"] = float(hard.get("rank", 0))     # how far above its default, its place from 1, its numbers
        for k, v in (hard.get("values") or {}).items():
            e.setdefault(k, float(v))
        for k, v in self.values.items():
            e[k] = self.f(v.get("formula", 0))(e)
        for sid, site in self.sites.items():
            e["seen_" + sid] = 1.0 if "if" not in site or self.f(site["if"])(e) else 0.0
        return e

    def names(self):
        """Every name a formula of this realm may read."""
        out = set(RESERVED) | set(self.stocks) | set(self.works) | {k + "_hands" for k in self.works}
        out |= {name_of(s) for s in self.seasons} | {name_of(s) for s in self.levels} | set(self.values)
        out |= set(self.flag_names())
        out |= set(self.workings) | set(self.gear) | {"following"} | {"stable_" + k for k in self.mounts}
        out |= {"knows_" + k for k, w in self.workings.items() if w.get("learned")}
        if self.levels:
            out |= {"tide_next", "tide_after"}
        if self.heroes or self.sites:
            out |= {"heroes", "level", "fallen"} | set(self.heroes) | set(self.stat_names)
            out |= {"at_" + k for k in self.sites} | {"seen_" + k for k in self.sites} | {"held_" + k for k in self.sites}
            out |= {"lair_" + k for k, v in self.sites.items() if isinstance(v.get("lair"), dict)}
        return out

    def flag_names(self):
        found = set(as_list(self.spec.get("flags")))

        def walk(effects):
            for eff in as_list(effects):
                if not isinstance(eff, dict):
                    continue
                for k in ("set", "clear"):
                    found.update(str(x) for x in as_list(eff.get(k)))
                for k in ("then", "else"):
                    walk(eff.get(k))
                for branch in as_list(eff.get("random")):
                    walk(branch)
        for ev in self.events:
            walk(ev.get("do"))
            for ch in as_list(ev.get("choices")):
                if isinstance(ch, dict):
                    walk(ch.get("do"))
        for t in self.threats.values():
            for k in ("on_held", "on_lost", "on_met", "on_reached", "on_retaken"):
                walk(t.get(k))
        for site in self.sites.values():
            for task in (site.get("tasks") or {}).values() if isinstance(site.get("tasks"), dict) else ():
                if isinstance(task, dict):
                    walk(task.get("do"))
                    walk(task.get("fail"))
        for h in self.heroes.values():
            for rule in as_list(h.get("rise")):
                if isinstance(rule, dict):
                    walk(rule.get("do"))
                    walk(rule.get("else"))
        for w in self.workings.values():
            walk(w.get("do"))
            walk(w.get("fail"))
        for w in self.works.values():
            walk(w.get("on_built"))
        return found

    def label(self, key):
        for table in (self.stocks, self.works, self.values, self.threats, self.sites, self.heroes, self.mounts,
                      self.gear, self.workings):
            if key in table:
                return str(table[key].get("name") or key.replace("_", " ").capitalize())
        return key.replace("_", " ").capitalize()

    def word(self, key):
        """A name by its id, as texts say it (``{name:id}``): a hero's as it is now, a site's, a work's,
        a stock's..., or one of the realm's own ``words``. None if nothing has the id."""
        if key in self.heroes:
            return self.hero_name(key)
        words = self.spec.get("words")
        if isinstance(words, dict) and key in words:
            return str(words[key])
        for table in (self.sites, self.mounts, self.gear, self.workings, self.stocks, self.works, self.values,
                      self.threats):
            if key in table:
                return self.label(key)
        return self.outer(key) if self.outer else None

    def fill(self, text):
        """A text with its ``{name:id}`` (``{Name:id}``: with a capital) and ``{who}`` filled in."""
        text = str(text)
        if "{" not in text:
            return text
        if self._band and ("{who}" in text or "{Who}" in text):
            who = self.band_name(self._band)
            text = text.replace("{who}", who).replace("{Who}", who[:1].upper() + who[1:])

        return put_names(text, self.word)

    def score(self, e=None):
        e = e or self.env()
        extra = float(self.state.get("ending_score") or 0)
        if self.spec.get("score") is not None:
            return self.f(self.spec["score"])(e) + extra
        return self.state["people"] * 10 + sum(self.state["stocks"].values()) + extra

    def worth(self):
        """How well it stands, for the steward: the score, and far less when it has fallen."""
        if self.state["result"] == "lost":
            return -1e6 + self.turn * 100
        return self.score() + (1e4 if self.state["result"] == "won" else 0)

    def exposure(self):
        """What the threats would cost as things stand, for the steward: for each one that is coming, or
        may be sighted (by its chance; half of it out of its season), what its breaking in would take
        from the score, by how far the defence falls short of it."""
        s = self.state
        if s["result"]:
            return 0.0
        e = self.env()
        base = self.score(e)
        coming = {c["id"]: c for c in s["coming"]}
        total = 0.0
        for tid, t in self.threats.items():
            if (coming[tid].get("to") if tid in coming else t.get("to")) not in (None, self.hold):
                continue                                 # bound for somewhere else
            if tid in coming:
                likely, strength = 1.0, float(coming[tid]["strength"])
            elif t.get("called"):
                continue
            else:
                likely = max(0.0, min(1.0, self.f(t.get("chance", 1))(e)))
                if "if" in t and not self.f(t["if"])(e):
                    likely *= 0.5
                strength = max(1.0, self.f(t.get("strength", 1))(e))
            short = max(0.0, min(1.0, 1.25 - self.defence(tid, e) / strength))
            if short <= 0 or likely <= 0:
                continue
            c = self.clone()
            c.do(t.get("on_lost"), [])
            fail = self.spec.get("fail_if")
            if c.state["people"] <= 0 or (fail is not None and self.f(fail)(c.env())):
                loss = abs(base) + 100.0
            else:
                loss = max(0.0, base - c.score())
            total += likely * short * loss
        return total

    def means(self):
        """What is in store towards the works that could be built, for the steward: each stock counts
        up to the most that one of them costs."""
        if self.state["result"]:
            return 0.0
        e = self.env()
        need = {}
        for wid, _why in self.open_works(None, e, orders=False):
            for k, n in self.cost(wid, e).items():
                need[k] = max(need.get(k, 0), n)
        return sum(min(self.state["stocks"].get(k, 0), n) for k, n in need.items())

    def folk_name(self):
        return str(self.folk.get("name") or "people")

    def stats(self):
        s = self.state
        return {"result": s["result"], "seasons": s["turn"], "people": s["people"], "score": int(round(self.score())),
                "ending": s.get("ending") or "",
                "held": sum(h for _, h in s.get("fought", [])), "lost": sum(1 - h for _, h in s.get("fought", []))}

    def state_hash(self):
        return hashlib.sha256(repr(sorted((k, repr(v)) for k, v in self.state.items() if k != "news"))
                              .encode("utf-8")).hexdigest()[:16]
