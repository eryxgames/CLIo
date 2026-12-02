# SPDX-License-Identifier: Apache-2.0
# Copyright 2024-2026 Daniel Sandner
"""Realms: turn-based strategy as data - a hold and its people, a season at a time.

A realm (``realms.json``) is stocks, people set to works, a calendar whose tides are told ahead,
events with choices, and threats that show themselves before they come::

    "calendar": {"seasons": ["Sowing", "High Sun", "Reaping", "Frost"], "length": 16},
    "stocks": {"food": {"start": 12, "max": "20 + 20 * granary"}, "stone": 6},
    "people": {"start": 5, "eats": {"food": 1}, "growth": "0.34 if food > people * 2 else 0", "room": "3 * huts"},
    "works": {"fields": {"start": 1, "cost": {"stone": 4}, "hands": 3, "yields": {"food": "2 - frost"}}},
    "threats": {"wolves": {"if": "frost", "chance": 0.5, "strength": "2 + turn / 4", "against": "watch"}}

A season: the player sets hands to works and gives the season's orders (build, find), then ends it -
works yield, people eat and grow, threats that were sighted arrive, events fire, new threats are
sighted. Every number may be a formula (the simulators' formulas: numbers, + - * /, comparisons,
``a if c else b``, min, max...) over the stocks, the works (how many) and ``<work>_hands``, ``people``,
``idle``, ``turn``, ``year``, ``left``, ``tide``, the season's and the tide's names (1 or 0), flags, and
the realm's own ``values``.

A realm may have a land as well (``sites`` joined by ``roads``) and ``heroes`` who are sent along
them to do a site's ``tasks``; a threat with a ``from`` walks the roads to where it is bound, a
season a step, and heroes standing in its way meet it::

    "sites": {"hold": {"hold": true}, "ford": {"roads": {"hold": 2}, "tasks": {"scout": {"do": {"stock": {"food": 4}}}}}},
    "heroes": {"ilka": {"name": "Ilka", "title": "Rider", "start": true, "might": 3}},
    "threats": {"wolves": {"from": "ford", "strength": 4, "field": "might"}}

Nothing is left to the clock or to the order of a dictionary: every roll comes from the game's seed,
the realm, the season and what is rolled for, so the same orders play the same years, and the sky can
be read ahead. The state is plain numbers and lists: it is saved with the game.

    python -m engine.realm GAME [REALM] [SEEDS]   # a steward plays each realm: stands or falls, the score
"""

from __future__ import annotations

import copy
import hashlib
import math
import re

from .sim import FormulaError, formula

RESERVED = ("people", "idle", "busy", "turn", "season", "year", "left", "length", "tide", "works")
ORDERS = {"build": 1, "find": 1}
ODDS = ((0.95, "sure to hold"), (0.7, "likely to hold"), (0.4, "it could go either way"),
        (0.1, "unlikely to hold"), (-1.0, "no hope of holding"))
HERO_KEYS = ("name", "title", "titles", "start", "at", "text", "mount", "call", "named_at", "rise", "gear",
             "fall_text", "knows", "learns")
TRAIN = 3                                            # so many times at a thing, and a strength grows by one
# A fight played out (a realm's "skirmish"): the enemy's moves, the stands taken against them, and which
# stand answers which move (+1), is answered by it (-1), or neither. A stand is taken once in a fight.
MOVES = {"charge": {"name": "comes straight on", "habit": "comes straight on"},
         "feint": {"name": "feints and circles", "habit": "feints"},
         "brace": {"name": "stands and waits", "habit": "stands and waits"}}
STANDS = {"hold": {"name": "Hold the line", "text": "Best when they come straight on; worst against a feint.",
                   "beats": "charge", "loses": "feint"},
          "press": {"name": "Press them", "text": "Best when they stand and wait; worst when they come straight on.",
                    "beats": "brace", "loses": "charge"},
          "flank": {"name": "Go round", "text": "Best against a feint; worst when they stand and wait.",
                    "beats": "feint", "loses": "brace"}}
EDGE = 0.1                                           # each round won or lost: so much of the defence
GEAR_KEYS = ("name", "text", "wear", "break_text", "kind")
RISES = ("held", "met", "built", "found", "task", "full", "grown")    # what can bring a hero out of the people
from .ui import NAMED, put_names
TONES = {"good": (110, 240, 130), "warn": (255, 176, 40), "hot": (255, 84, 64), "cool": (64, 224, 208)}
HERO_HELP = (" {key}send{/} hero place [task] " "{key}recall{/} hero " "{key}name{/} hero new name "
             "{key}teach{/} hero working pupil " "{key}follow{/} hero N " "{key}heroes{/} " "{key}map{/}")
TOP = 5                                              # a hero's highest level
HELP = ("{key}orders{/} {hint}(o: everything in a menu){/} " "{key}end{/} the season {hint}(e){/} "
        "{key}build{/} [work] " "{key}find{/} [finding] " "{key}hands{/} [feed|guard|even] "
        "{key}put{/} N work {hint}(hands to a work){/} " "{key}works{/} " "{key}sky{/} " "{key}news{/} "
        "{key}steward{/} [N] {hint}(the steward plays N seasons){/} " "{key}view{/} [screen|text] "
        "{key}save{/} " "{key}load{/} "
        "{key}menu{/} " "{key}quit{/}")


def name_of(text):
    """A name as a formula reads it: lower case, anything else an underscore."""
    out = "".join(c if c.isalnum() else "_" for c in str(text).lower()).strip("_")
    return out if out and not out[0].isdigit() else "_" + out


def number(x):
    """A number as a person reads it: whole when it is whole, else one decimal."""
    x = float(x)
    if abs(x - round(x)) < 0.05:
        return "%d" % int(round(x))
    return "%.1f" % x


def whole(x, default=0):
    try:
        return int(x)
    except (TypeError, ValueError):
        return default


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


class Realm:
    """One realm: its rules (``spec``, never changed) and its state (a plain dict, saved with the game)."""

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

    # ------------------------------------------------------------------ #
    # state
    # ------------------------------------------------------------------ #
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
                "knows": [w for w in as_list(h.get("knows")) if w in self.workings]}

    def clone(self, blind=0):
        """A copy to try things on. ``blind`` (1, 2...): its luck is not the luck that is coming."""
        c = Realm(self.spec, self.rid, self.seed, copy.deepcopy(self.state), self._f, self._sky)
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

    # ------------------------------------------------------------------ #
    # the calendar and the sky
    # ------------------------------------------------------------------ #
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

    # ------------------------------------------------------------------ #
    # names and numbers
    # ------------------------------------------------------------------ #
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

    def slots(self, wid):
        return self.state["works"].get(wid, 0) * int(self.works[wid].get("hands", 0))

    def idle(self):
        return self.state["people"] - sum(self.state["hands"].values()) - self.led()

    def led(self):
        """The hands who have left the works to follow a hero, all told."""
        return sum(int(h.get("hands", 0)) for h in self.state.get("heroes", {}).values())

    def room(self, e=None):
        if "room" not in self.folk:
            return None
        return int(math.floor(self.f(self.folk["room"])(e or self.env()) + 1e-9))

    def bounds(self, sid, e):
        sp = self.stocks[sid]
        lo = self.f(sp.get("min", 0))(e)
        hi = self.f(sp["max"])(e) if "max" in sp else None
        return lo, hi

    def flows(self, e=None):
        """What each stock gains this season as things stand - before luck has its say."""
        e = e or self.env()
        s = self.state
        d = {k: 0.0 for k in self.stocks}

        def add(stock, amount):
            if stock in d:
                d[stock] += amount
        for k, w in self.works.items():
            n, h = s["works"].get(k, 0), self.hands_at(k)
            for stock, text in (w.get("yields") or {}).items():
                add(stock, h * self.f(text)(e))
            for stock, text in (w.get("makes") or {}).items():
                add(stock, n * self.f(text)(e))
            for stock, text in (w.get("upkeep") or {}).items():
                add(stock, -n * self.f(text)(e))
        for k, sp in self.stocks.items():
            if "rate" in sp:
                add(k, self.f(sp["rate"])(e))
        for stock, text in (self.folk.get("eats") or {}).items():
            add(stock, -s["people"] * self.f(text)(e))
        return d

    def hands_at(self, wid):
        """The hands that work at a work this season: all it has - or none, while something holds its site."""
        sid = self.work_site.get(wid)
        if sid and self.state.get("sites", {}).get(sid, {}).get("held"):
            return 0
        return self.state["hands"].get(wid, 0)

    def lair(self, sid):
        """How strong a site's lair has grown (0 where there is none)."""
        spec = self.sites.get(sid, {}).get("lair")
        if not isinstance(spec, dict):
            return 0.0
        return float(self.state.get("sites", {}).get(sid, {}).get("lair", spec.get("start", 0)))

    def grow_lairs(self, news):
        """A season for the lairs: each grows by its ``grows`` (a formula), from nothing up to its ``max``."""
        e = self.env()
        for sid, site in self.sites.items():
            spec = site.get("lair")
            if isinstance(spec, dict):
                was = self.lair(sid)
                now = max(0.0, min(float(spec.get("max", 99)), was + self.f(spec.get("grows", 0))(e)))
                self.state["sites"].setdefault(sid, {})["lair"] = round(now, 3)
                step = max(1, whole(spec.get("every"), 1))   # told each time it passes so many more
                if int(now) // step > int(was) // step and spec.get("grow_text") and e.get("seen_" + sid):
                    news.append((self.fill(spec["grow_text"]), "warning"))

    def retake(self, news):
        """Heroes standing at a site something holds fight it for the place, as they would meet it on a road."""
        s = self.state
        for sid in list(self.sites):
            held = s.get("sites", {}).get(sid, {}).get("held")
            if held and self.standing(sid) and not s["result"]:
                if self.meet({"id": held["id"], "strength": held["strength"]}, sid, news):
                    s["sites"][sid].pop("held", None)
                    self.do(self.threats.get(held["id"], {}).get("on_retaken"), news)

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

    # ------------------------------------------------------------------ #
    # orders
    # ------------------------------------------------------------------ #
    def kind(self, wid):
        return "find" if self.works[wid].get("finding") else "build"

    def orders_left(self, kind):
        return int(self.orders.get(kind, 1)) - int(self.state["used"].get(kind, 0))

    def most(self, wid, e=None):
        w = self.works[wid]
        if w.get("finding"):
            return 1
        if "max" not in w:
            return None
        return int(math.floor(self.f(w["max"])(e or self.env()) + 1e-9))

    def cost(self, wid, e=None):
        w = self.works[wid]
        dearer = 1.0 + float(w.get("dearer", 0)) * self.state["works"].get(wid, 0)
        e = e or self.env()
        return {k: math.ceil(self.f(v)(e) * dearer - 1e-9) for k, v in (w.get("cost") or {}).items()}

    def why_not(self, wid, e=None, orders=True):
        """Why a work cannot be built now ('' when it can). ``orders``: count the season's orders too."""
        if wid not in self.works:
            return "There is no such work."
        e = e or self.env()
        w = self.works[wid]
        kind = self.kind(wid)
        most = self.most(wid, e)
        if most is not None and self.state["works"].get(wid, 0) >= most:
            return "It is known already." if w.get("finding") else "There is no room for another."
        if "needs" in w and not self.f(w["needs"])(e):
            return str(w.get("needs_text") or "It cannot be done yet.")
        if orders and self.orders_left(kind) <= 0:
            return "This season's order to %s is given already." % kind
        short = ["%s %s" % (number(n - self.state["stocks"].get(k, 0)), self.label(k).lower())
                 for k, n in self.cost(wid, e).items() if self.state["stocks"].get(k, 0) < n]
        if short:
            return "It wants %s more." % " and ".join(short)
        return ""

    def open_works(self, kind=None, e=None, orders=True):
        """The works that could be built this season if they could be paid for: ``[(id, why not)]``."""
        e = e or self.env()
        out = []
        for wid, w in self.works.items():
            if kind and self.kind(wid) != kind:
                continue
            most = self.most(wid, e)
            if most is not None and self.state["works"].get(wid, 0) >= most:
                continue
            if "needs" in w and not self.f(w["needs"])(e):
                continue
            out.append((wid, self.why_not(wid, e, orders)))
        return out

    def build(self, wid):
        """Build a work (or make a finding). Returns ``(done, what to say)``."""
        why = self.why_not(wid)
        if why:
            return False, why
        w = self.works[wid]
        for k, n in self.cost(wid).items():
            self.state["stocks"][k] -= n
        self.state["works"][wid] = self.state["works"].get(wid, 0) + 1
        self.state["used"][self.kind(wid)] = self.state["used"].get(self.kind(wid), 0) + 1
        news = []
        self.do(w.get("on_built"), news)
        self.occasion("found" if w.get("finding") else "built", wid, news)
        said = str(w.get("built_text") or ("%s: known." if w.get("finding") else "%s: built.") % self.label(wid))
        return True, " ".join([said] + [t for t, _ in news])

    def put(self, wid, n):
        """Set a work's hands to ``n``, as far as its places and the idle hands allow."""
        if wid not in self.works:
            return False, "There is no such work."
        n = max(0, int(n))
        have = self.state["hands"].get(wid, 0)
        n = min(n, self.slots(wid), have + self.idle())
        self.state["hands"][wid] = n
        if n == have:
            if not self.slots(wid):
                return False, "%s takes no hands." % self.label(wid)
            return False, "%s keeps %d." % (self.label(wid), n)
        return True, "%s: %d of %d." % (self.label(wid), n, self.slots(wid))

    def arrange(self, goal):
        """All the hands set at once, toward one end: ``feed`` (what the people eat comes first), ``guard``
        (what threats are met with: ``watch`` unless a threat says), or ``even`` (whatever is worth most,
        a hand at a time). Returns what to say."""
        s = self.state
        eats = set(self.folk.get("eats") or {})
        guards = {str(t.get("against", "watch")) for t in self.threats.values()} or {"watch"}

        def good():
            e = self.env()
            flows = self.flows(e)
            if goal == "feed":
                return (sum(flows.get(k, 0) for k in eats), sum(flows.values()))
            if goal == "guard":
                return (sum(self.f(g)(e) for g in guards if g in e or g in self.values), sum(flows.get(k, 0) for k in eats))
            return (sum(min(v, 6) for v in flows.values()) + sum(self.f(g)(e) for g in guards if g in e), 0)
        hands = [wid for wid, w in self.works.items() if self.slots(wid)]
        for wid in hands:
            s["hands"][wid] = 0
        while self.idle() > 0:
            best, pick = good(), None
            for wid in hands:
                if s["hands"].get(wid, 0) < self.slots(wid):
                    s["hands"][wid] = s["hands"].get(wid, 0) + 1
                    now = good()
                    s["hands"][wid] -= 1
                    if now > best:
                        best, pick = now, wid
            if pick is None and goal != "even":          # no more to gain that way: the rest where they are worth most
                goal = "even"
                continue
            if pick is None:                             # nothing gains by another hand: the first free place
                pick = next((w for w in hands if s["hands"].get(w, 0) < self.slots(w)), None)
                if pick is None:
                    break
            s["hands"][pick] = s["hands"].get(pick, 0) + 1
        return self.hands_word()

    def hands_word(self):
        """Where the hands stand, and what the season will bring as they stand, in a line."""
        flows = self.flows()
        gains = ", ".join("%s %s%s" % (self.label(k), "+" if v >= 0 else "", number(v)) for k, v in flows.items()
                          if abs(v) > 1e-9 and self.stocks.get(k, {}).get("show", True))
        return "Idle: %d. This season: %s." % (self.idle(), gains or "nothing")

    def find_work(self, text):
        """A work from what was typed: its id, its name, the start of either, or its number in the list."""
        text = " ".join(str(text).lower().split())
        if not text:
            return None
        ids = list(self.works)
        for wid in ids:
            if text in (wid.lower(), self.label(wid).lower(), wid.lower().replace("_", " ")):
                return wid
        for wid in ids:
            if wid.lower().startswith(text) or self.label(wid).lower().startswith(text):
                return wid
        return None

    # ------------------------------------------------------------------ #
    # effects
    # ------------------------------------------------------------------ #
    def do(self, effects, news):
        """Run effects (a dict, or a list of them); what they say goes onto ``news`` as ``(text, role)``."""
        s = self.state
        for eff in as_list(effects):
            if not isinstance(eff, dict) or s["result"]:
                continue
            if "if" in eff and ("then" in eff or "else" in eff):
                self.do(eff.get("then") if self.f(eff["if"])(self.env()) else eff.get("else"), news)
                continue
            for key, val in eff.items():
                if key == "say":
                    news.append((self.fill(val), str(eff.get("role", "default"))))
                elif key == "stock" and isinstance(val, dict):
                    e = self.env()
                    for k, amount in val.items():
                        if k in s["stocks"]:
                            lo, hi = self.bounds(k, e)
                            v = s["stocks"][k] + self.f(amount)(e)
                            s["stocks"][k] = max(lo, v if hi is None else min(hi, v))
                elif key == "people":
                    self.lose_people(-int(round(self.f(val)(self.env()))))
                elif key == "work" and isinstance(val, dict):
                    for k, amount in val.items():
                        if k in s["works"]:
                            s["works"][k] = max(0, s["works"][k] + int(round(self.f(amount)(self.env()))))
                    self.settle_hands()
                elif key == "set":
                    for name in as_list(val):
                        if name not in s["flags"]:
                            s["flags"].append(str(name))
                elif key == "clear":
                    s["flags"] = [x for x in s["flags"] if x not in as_list(val)]
                elif key == "threat":
                    for tid in as_list(val):
                        self.sight(tid, news, self.env())
                elif key == "rise":
                    for name in as_list(val):
                        self.occasion(str(name), None, news)
                elif key == "gear" and isinstance(val, dict):
                    for gid, n in val.items():
                        if gid in self.gear:
                            store = s.setdefault("store", {})
                            store[gid] = max(0, store.get(gid, 0) + int(round(self.f(n)(self.env()))))
                elif key == "stable" and isinstance(val, dict):
                    for mid, n in val.items():
                        if mid in self.mounts:
                            stable = s.setdefault("stable", {})
                            stable[mid] = max(0, stable.get(mid, 0) + int(round(self.f(n)(self.env()))))
                elif key == "teach":                     # a working learned: by who is at it, or by who is named
                    pairs = val.items() if isinstance(val, dict) else [("who", val)]
                    for hid, wids in pairs:
                        hid = (self._band or [None])[0] if hid == "who" else hid
                        for wid in as_list(wids):
                            self.learn(hid, wid, news)
                elif key == "weaken":                    # what is on its way to the hold is the less for it
                    by = self.f(val.get("by", 0) if isinstance(val, dict) else val)(self.env())
                    only = as_list(val.get("threat")) if isinstance(val, dict) else []
                    for c in s["coming"]:
                        if not only or c["id"] in only:
                            c["strength"] = max(0.0, round(c["strength"] - by, 2))
                elif key == "lair" and isinstance(val, dict):
                    for sid, n in val.items():
                        spec = self.sites.get(sid, {}).get("lair")
                        if isinstance(spec, dict):
                            now = max(0.0, min(float(spec.get("max", 99)), self.lair(sid) + self.f(n)(self.env())))
                            s["sites"].setdefault(sid, {})["lair"] = round(now, 3)
                elif key == "fall":
                    for hid in as_list(val):
                        self.fall((self._band or [None])[0] if hid == "who" else hid, news)
                elif key == "hero":
                    for hid in as_list(val):
                        if hid in self.heroes and hid not in s.setdefault("heroes", {}) and hid not in s.get("fallen", []):
                            s["heroes"][hid] = self.new_hero(hid)
                elif key == "mount" and isinstance(val, dict):
                    for hid, mount in val.items():
                        hid = (self._band or [None])[0] if hid == "who" else hid
                        if hid in s.get("heroes", {}) and (mount in self.mounts or not mount):
                            s["heroes"][hid]["mount"] = mount or None
                elif key == "random":
                    branches = as_list(val)
                    if branches:
                        self.do(branches[int(self.roll("random", s["turn"], len(news), repr(val)[:40]) * len(branches))
                                         % len(branches)], news)
                elif key == "game":
                    self.outbox.append(val)
                elif key in ("win", "lose"):
                    s["result"] = "won" if key == "win" else "lost"
                    s["why"] = str(val) if isinstance(val, str) else ""

    def lose_people(self, n):
        """``n`` people go (fewer than none: they come)."""
        s = self.state
        s["people"] = max(0, s["people"] - int(n))
        self.settle_hands()

    def settle_hands(self):
        """No work has more hands than places, and no more hands work than there are people."""
        s = self.state
        for k in self.works:
            s["hands"][k] = min(s["hands"].get(k, 0), self.slots(k))
        over = sum(s["hands"].values()) + self.led() - s["people"]
        for k in reversed(list(self.works)):
            if over <= 0:
                break
            cut = min(over, s["hands"][k])
            s["hands"][k] -= cut
            over -= cut
        for h in s.get("heroes", {}).values():           # and then those who follow a hero
            if over <= 0:
                break
            cut = min(over, int(h.get("hands", 0)))
            if cut:
                h["hands"] -= cut
                over -= cut

    # ------------------------------------------------------------------ #
    # sites, roads and heroes
    # ------------------------------------------------------------------ #
    def occasion(self, on, of, news):
        """Something has gone well - a threat held (``held``) or met on the road (``met``), a work
        ``built``, a finding ``found``, a hero's ``task`` done, a stock ``full``, the people ``grown``, or
        an occasion of the realm's own that an effect names (``{"rise": "harvest"}``). A hero who is not
        with the hold yet and whose ``rise`` waits for it may step out of the people: one at a time, and
        nobody once the hold has its ``roster`` of heroes."""
        s = self.state
        roster = s.get("heroes")
        if roster is None or s["result"]:
            return
        room = whole(self.spec.get("roster"), 0)
        full = bool(room and len(roster) >= room)        # no room: one of the people is the better for it instead
        for hid, h in self.heroes.items():
            if hid in roster or hid in s.get("fallen", []):
                continue
            for rule in as_list(h.get("rise")):
                if not isinstance(rule, dict) or on not in as_list(rule.get("on")):
                    continue
                if rule.get("of") is not None and of not in as_list(rule["of"]):
                    continue
                e = self.env()
                if "if" in rule and not self.f(rule["if"])(e):
                    continue
                if self.roll("rise", hid, on, of, s["turn"]) >= self.f(rule.get("chance", 1))(e):
                    continue
                if full:
                    if rule.get("else") is None and not rule.get("else_say"):
                        continue
                    if rule.get("else_say"):
                        news.append((self.fill(rule["else_say"]), str(rule.get("role", "success"))))
                    self.do(rule.get("else"), news)
                    return
                roster[hid] = self.new_hero(hid)
                news.append((self.fill(rule.get("say") or "%s steps out from among the %s."
                                       % (self.Hero(hid), self.folk_name())), str(rule.get("role", "success"))))
                news.append((self.strengths(hid), "hint"))
                self.do(rule.get("do"), news)
                return

    def strengths(self, hid):
        """A hero in a line of numbers: what he is, his level, each strength as it stands."""
        title = self.title(hid)
        bits = ["%s %s" % (k, number(self.stat(hid, k))) for k in self.stat_names if self.stat(hid, k)]
        return "%s%s %d: %s." % (title + ", " if title else "", "level", self.level(hid), ", ".join(bits) or "no strengths")

    def title(self, hid):
        """What a hero is: his ``title`` - or, by his level, one of his ``titles`` (the last for all higher)."""
        h = self.heroes.get(hid, {})
        titles = [str(t) for t in as_list(h.get("titles")) if t]
        if titles:
            return titles[min(len(titles), self.level(hid)) - 1]
        return str(h.get("title") or "")

    def train(self, hid, names, news):
        """A hero has used a strength (or several): every third time (the realm's ``train``) it grows by one."""
        h = self.state.get("heroes", {}).get(hid)
        every = max(1, whole(self.spec.get("train"), TRAIN))
        for name in as_list(names) if h is not None else ():
            if name not in self.stat_names:
                continue
            done = h.setdefault("trained", {})
            done[name] = done.get(name, 0) + 1
            if done[name] % every == 0:
                grown = h.setdefault("grown", {})
                grown[name] = grown.get(name, 0) + 1
                news.append(("%s's %s grows: %s." % (self.Hero(hid), name, number(self.stat(hid, name))), "success"))

    def record(self, hid, text):
        """A line in a hero's own story: when, and what he did."""
        h = self.state.get("heroes", {}).get(hid)
        if h is not None and text:
            h.setdefault("done", []).append([self.date(), strip_marks(self.fill(text))])
            del h["done"][:-30]

    def fall(self, hid, news, text=None):
        """A hero is lost for good: out of the roster, and he does not rise again."""
        s = self.state
        if hid not in s.get("heroes", {}):
            return
        name = self.Hero(hid)
        self._band, band = [hid], self._band
        try:
            news.append((self.fill(text or self.heroes[hid].get("fall_text") or "%s does not come back." % name), "combat"))
        finally:
            self._band = band
        del s["heroes"][hid]
        s.setdefault("fallen", []).append(hid)

    def level(self, hid):
        return min(TOP, 1 + int(self.state.get("heroes", {}).get(hid, {}).get("deeds", 0)) // 2)

    def to_next(self, hid):
        """Deeds a hero is short of his next level (0 at the top)."""
        deeds = int(self.state.get("heroes", {}).get(hid, {}).get("deeds", 0))
        return 0 if self.level(hid) >= TOP else 2 - deeds % 2

    def stat(self, hid, name):
        """A hero's strength of one kind: what the data says, what it has grown by use (``train``), and
        what he carries."""
        base = self.heroes.get(hid, {}).get(name, 0)
        grown = float(self.state.get("heroes", {}).get(hid, {}).get("grown", {}).get(name, 0))
        carried = self.gear.get(self.state.get("heroes", {}).get(hid, {}).get("gear"), {}).get(name, 0)
        carried = float(carried) if isinstance(carried, (int, float)) and not isinstance(carried, bool) else 0.0
        if isinstance(base, bool) or not isinstance(base, (int, float)):
            base = 0
        return float(base) + grown + carried + self.led_worth(hid, name)

    # ------------------------------------------------------------------ #
    # a following: hands who leave the works to walk with a hero
    # ------------------------------------------------------------------ #
    def following(self):
        f = self.spec.get("following")
        return f if isinstance(f, dict) else {}

    def led_worth(self, hid, name):
        """What those who follow a hero add to one of his strengths."""
        n = int(self.state.get("heroes", {}).get(hid, {}).get("hands", 0))
        each = self.following().get("each") if n else None
        v = each.get(name, 0) if isinstance(each, dict) else 0
        return n * float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0

    def follow_word(self, n):
        f = self.following()
        one = str(f.get("name") or "follower")
        return "%d %s" % (n, one if n == 1 else str(f.get("names") or one + "s"))

    def follow_most(self, hid):
        """How many a hero can lead (the following's ``most``, a formula read with him as the band)."""
        f = self.following()
        if not f or hid not in self.state.get("heroes", {}):
            return 0
        self._band, band = [hid], self._band
        try:
            e = self.env()
            if "if" in f and not self.f(f["if"])(e):
                return 0
            return max(0, int(self.f(f.get("most", 1))(e) + 1e-9))
        finally:
            self._band = band

    def follow(self, hid, n):
        """So many hands follow a hero (they join and leave him at the hold). ``(done, what to say)``."""
        s = self.state
        h = s.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if not self.following():
            return False, "Nobody follows a hero here."
        if self.hold and (h["at"] != self.hold or h["path"]):
            return False, "%s is not at %s." % (self.Hero(hid), self.label(self.hold))
        had, most = int(h.get("hands", 0)), self.follow_most(hid)
        n = max(0, int(n))
        if n > most and n > had:
            if not most:
                self._band, band = [hid], self._band
                try:
                    return False, self.fill(self.following().get("if_text")
                                            or "Nobody would follow %s yet." % self.hero_name(hid))
                finally:
                    self._band = band
            return False, "%s can lead %s, no more." % (self.Hero(hid), self.follow_word(most))
        if n - had > self.idle():
            return False, "There are not the idle hands for it: %d." % self.idle()
        h["hands"] = n
        if not n:
            h.pop("hands")
            return True, "%s goes alone." % self.Hero(hid)
        return True, "%s leads %s." % (self.Hero(hid), self.follow_word(n))

    def bleed(self, hid, news):
        """A hero is hurt: one of those who follow him may not come home (the following's ``risk``)."""
        s, f = self.state, self.following()
        h = s.get("heroes", {}).get(hid)
        if h is None or not h.get("hands") or "risk" not in f:
            return
        self._band, band = [hid], self._band
        try:
            if self.roll("follow", hid, s["turn"]) < self.f(f["risk"])(self.env()):
                h["hands"] -= 1
                if not h["hands"]:
                    h.pop("hands")
                s["people"] = max(0, s["people"] - 1)
                news.append((self.fill(f.get("lost_text") or "One of those who followed %s does not come home."
                                       % self.hero_name(hid)), "combat"))
                self.settle_hands()
        finally:
            self._band = band

    # ------------------------------------------------------------------ #
    # workings that are learned: found, taught, or come to with a level
    # ------------------------------------------------------------------ #
    def knows(self, hid):
        """The learned workings a hero knows."""
        return [w for w in self.state.get("heroes", {}).get(hid, {}).get("knows", []) if w in self.workings]

    def learn(self, hid, wid, news, text=None):
        """A hero comes to know a working (one that is ``learned``). True when it is new to him."""
        h = self.state.get("heroes", {}).get(hid)
        if h is None or wid not in self.workings or wid in h.setdefault("knows", []):
            return False
        h["knows"].append(wid)
        h.get("lessons", {}).pop(wid, None)
        self._band, band = [hid], self._band
        try:
            news.append((self.fill(text or self.workings[wid].get("learn_say")
                                   or "%s has learned a working: %s." % (self.Hero(hid), self.label(wid))), "success"))
        finally:
            self._band = band
        self.record(hid, "Learned: %s" % self.label(wid))
        return True

    def teach_why_not(self, hid, wid, pupil):
        """Why one hero cannot teach another a working now ('' when he can)."""
        s = self.state
        a, b, w = s.get("heroes", {}).get(hid), s.get("heroes", {}).get(pupil), self.workings.get(wid)
        if a is None or b is None or hid == pupil:
            return "It takes two heroes: one to teach, one to learn."
        if w is None or not w.get("learned") or wid not in self.knows(hid):
            return "%s does not know that to teach it." % self.Hero(hid)
        if w.get("taught") is False:
            return str(w.get("taught_text") or "%s cannot be taught. It is come to alone." % self.label(wid))
        if wid in self.knows(pupil):
            return "%s knows it already." % self.Hero(pupil)
        for k, h in ((hid, a), (pupil, b)):
            if h["hurt"]:
                return "%s is mending." % self.Hero(k)
            if h["path"] or h["task"]:
                return "%s is about something else." % self.Hero(k)
            if h.get("spent") == s["turn"]:
                return "%s has done a working this season." % self.Hero(k)
        if a["at"] != b["at"]:
            return "%s and %s are not in one place." % (self.Hero(hid), self.hero_name(pupil))
        if "learn" in w:
            self._band, band = [pupil], self._band
            try:
                if not self.f(w["learn"])(self.env()):
                    return self.fill(w.get("learn_text") or "It is beyond %s yet." % self.hero_name(pupil))
            finally:
                self._band = band
        return ""

    def teach(self, hid, wid, pupil):
        """One hero teaches another a working he knows: a season of both, and as many seasons as the
        working's ``lessons`` (1). Returns ``(done, what to say)``."""
        why = self.teach_why_not(hid, wid, pupil)
        if why:
            return False, why
        s = self.state
        a, b, w = s["heroes"][hid], s["heroes"][pupil], self.workings[wid]
        a["spent"] = b["spent"] = s["turn"]
        had = b.setdefault("lessons", {})
        had[wid] = had.get(wid, 0) + 1
        need = max(1, whole(w.get("lessons"), 1))
        news = []
        if had[wid] >= need:
            self.learn(pupil, wid, news, w.get("taught_say"))
            self.record(hid, "Taught %s: %s" % (self.hero_name(pupil), self.label(wid)))
            return True, " ".join(x for x, _ in news)
        return True, "%s sits with %s over %s: %d of %d seasons." % (
            self.Hero(pupil), self.hero_name(hid), self.label(wid).lower(), had[wid], need)

    # ------------------------------------------------------------------ #
    # workings (what a hero can do by his art, at home) and gear
    # ------------------------------------------------------------------ #
    def working_why_not(self, hid, wid):
        """Why a hero cannot do a working now ('' when he can)."""
        s = self.state
        h = s.get("heroes", {}).get(hid)
        w = self.workings.get(wid)
        if h is None:
            return "There is no such hero."
        if w is None:
            return "There is no such working."
        if w.get("learned") and wid not in self.knows(hid):
            return str(w.get("learned_text") or "%s has not learned it." % self.Hero(hid))
        if h["hurt"]:
            return "%s is mending." % self.Hero(hid)
        if h["path"] or h["task"]:
            return "%s is about something else." % self.Hero(hid)
        if not w.get("anywhere") and self.hold and h["at"] != self.hold:
            return "%s is not at %s." % (self.Hero(hid), self.label(self.hold))
        if h.get("spent") == s["turn"]:
            return "%s has done a working this season." % self.Hero(hid)
        if s.get("lasting", {}).get(wid, 0) > s["turn"] and w.get("lasts"):
            return "%s holds yet." % self.label(wid)
        self._band = [hid]
        try:
            e = self.env()
            if "if" in w and not self.f(w["if"])(e):
                return str(w.get("if_text") or "It is beyond %s yet." % self.hero_name(hid))
            short = ["%s %s" % (number(self.f(n)(e)), self.label(k).lower()) for k, n in (w.get("cost") or {}).items()
                     if s["stocks"].get(k, 0) + 1e-9 < self.f(n)(e)]
        finally:
            self._band = None
        return "It wants %s." % ", ".join(short) if short else ""

    def open_workings(self, hid):
        return [wid for wid in self.workings if not self.working_why_not(hid, wid)]

    def work(self, hid, wid):
        """A hero does a working. Returns ``(done, what to say)``."""
        why = self.working_why_not(hid, wid)
        if why:
            return False, why
        s = self.state
        h, w = s["heroes"][hid], self.workings[wid]
        news = []
        self._band = [hid]
        try:
            e = self.env()
            for k, n in (w.get("cost") or {}).items():
                s["stocks"][k] -= self.f(n)(e)
            h["spent"] = s["turn"]
            if self.roll("working", hid, wid, s["turn"]) < self.f(w.get("chance", 1))(e):
                news.append((self.fill(w.get("say") or "%s: %s, done." % (self.Hero(hid), self.label(wid).lower())),
                             "success"))
                if w.get("lasts"):
                    s.setdefault("lasting", {})[wid] = s["turn"] + max(1, int(self.f(w["lasts"])(e) + 1e-9))
                self.do(w.get("do"), news)
                self.train(hid, w.get("trains"), news)
                if w.get("deed") and hid in s["heroes"]:
                    self.record(hid, str(w.get("name") or wid))
                    self.deed(hid, news)
            else:
                news.append((self.fill(w.get("fail_say") or "%s: it does not answer." % self.label(wid)), "warning"))
                self.do(w.get("fail"), news)
            if w.get("tires") and hid in s["heroes"]:
                s["heroes"][hid]["hurt"] = max(1, whole(w["tires"], 1))
        finally:
            self._band = None
        return True, " ".join(t for t, _ in news)

    def give(self, gid, hid):
        """Gear from the hold's store to a hero at the hold; what he carried goes back. ``(done, what to say)``."""
        s = self.state
        h = s.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if gid in self.mounts and gid not in self.gear:  # a mount kept at the hold: his own goes back to the stable
            if s.get("stable", {}).get(gid, 0) < 1:
                return False, "There is none of those at %s." % (self.label(self.hold) if self.hold else "hand")
            if self.hold and (h["at"] != self.hold or h["path"]):
                return False, "%s is not at %s." % (self.Hero(hid), self.label(self.hold))
            if h.get("mount") == gid:
                return False, "%s rides one already." % self.Hero(hid)
            if h.get("mount"):
                s["stable"][h["mount"]] = s["stable"].get(h["mount"], 0) + 1
            s["stable"][gid] -= 1
            h["mount"] = gid
            return True, "%s rides the %s now." % (self.Hero(hid), self.label(gid).lower())
        if gid not in self.gear or s.get("store", {}).get(gid, 0) < 1:
            return False, "There is none of that in store."
        if self.hold and (h["at"] != self.hold or h["path"]):
            return False, "%s is not at %s." % (self.Hero(hid), self.label(self.hold))
        if h.get("gear"):
            s["store"][h["gear"]] = s["store"].get(h["gear"], 0) + 1
        s["store"][gid] -= 1
        h["gear"] = gid
        return True, "%s carries the %s now." % (self.Hero(hid), self.label(gid).lower())

    def wear_gear(self, news):
        """A season on what the heroes carry: gear with ``wear`` (a formula: a chance) may fail for good."""
        s = self.state
        for hid, h in s.get("heroes", {}).items():
            g = self.gear.get(h.get("gear"))
            if g and "wear" in g:
                self._band = [hid]
                try:
                    if self.roll("gear", hid, h["gear"], s["turn"]) < self.f(g["wear"])(self.env()):
                        news.append((self.fill(g.get("break_text") or "%s's %s fails, and is scrap."
                                               % (self.Hero(hid), self.label(h["gear"]).lower())), "warning"))
                        h["gear"] = None
                finally:
                    self._band = None

    def standing(self, sid):
        """The heroes at a site: there, fit, and not on their way somewhere else."""
        return [hid for hid, h in self.state.get("heroes", {}).items()
                if h["at"] == sid and not h["path"] and not h["hurt"]]

    def hero_name(self, hid):
        """What a hero is called: the name the player gave, else the data's - or, until a name is earned
        (``named_at``: a level), what the data calls him meanwhile (``call``)."""
        h = self.heroes.get(hid, {})
        mine = self.state.get("heroes", {}).get(hid, {})
        if mine.get("name"):
            return str(mine["name"])
        if h.get("named_at") and not mine.get("named") and self.level(hid) < whole(h["named_at"], 0):
            return str(h.get("call") or h.get("title") or hid)
        return str(h.get("name") or hid.capitalize())

    def Hero(self, hid):
        """A hero's name where a sentence begins."""
        name = self.hero_name(hid)
        return name[:1].upper() + name[1:]

    def rename(self, hid, text):
        """The player names a hero. Returns ``(done, what to say)``."""
        h = self.state.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if self.spec.get("rename") is False:
            return False, "Names are not yours to give here."
        text = " ".join("".join(c for c in str(text) if c.isprintable() and c not in "{}[]<>\\").split())[:24].strip()
        if not text:
            return False, "Say the name too."
        was = self.hero_name(hid)
        h["name"], h["named"] = text, 1
        h.pop("ask", None)
        return True, "%s is %s from now on." % (was[:1].upper() + was[1:], text)

    def band_name(self, band):
        names = [self.hero_name(h) for h in band]
        return names[0] if len(names) == 1 else "%s and %s" % (", ".join(names[:-1]), names[-1])

    def leg(self, a, b, hid=None):
        """Seasons from a site to the next along their road: half (rounded up) on ground a hero's mount knows."""
        seasons, ground = self.roads[a][b]
        mount = self.state.get("heroes", {}).get(hid, {}).get("mount") if hid else None
        if mount and ground and ground in as_list(self.mounts.get(mount, {}).get("ground")):
            seasons = (seasons + 1) // 2
        return seasons

    def route(self, a, b, hid=None):
        """The sites to pass from ``a`` to ``b`` by the quickest roads (``[]``: there already; None: no road)."""
        if a not in self.roads or b not in self.roads:
            return None
        best, done, back = {a: 0}, set(), {}
        while True:
            open_ = [k for k in best if k not in done]
            if not open_:
                return None
            at = min(open_, key=lambda k: (best[k], list(self.sites).index(k)))
            if at == b:
                break
            done.add(at)
            for nxt in self.roads[at]:
                d = best[at] + self.leg(at, nxt, hid)
                if nxt not in best or d < best[nxt]:
                    best[nxt], back[nxt] = d, at
        out = []
        while b != a:
            out.insert(0, b)
            b = back[b]
        return out

    def trip(self, hid, sid):
        """Seasons a hero needs to reach a site from where he is (None: no road)."""
        h = self.state["heroes"][hid]
        start = h["path"][0] if h["path"] else h["at"]
        route = self.route(start, sid, hid)
        if route is None:
            return None
        return (h["left"] if h["path"] else 0) + sum(self.leg(a, b, hid) for a, b in zip([start] + route, route))

    def tasks(self, sid):
        tasks = self.sites.get(sid, {}).get("tasks")
        return {k: v for k, v in tasks.items() if isinstance(v, dict)} if isinstance(tasks, dict) else {}

    def task_why_not(self, hid, sid, tid):
        """Why a hero cannot do a site's task ('' when he can)."""
        task = self.tasks(sid).get(tid)
        if task is None:
            return "There is no such thing to do there."
        if task.get("once", True) and tid in self.state["sites"].get(sid, {}).get("done", []):
            return "That is done."
        if "if" in task:
            self._band = [hid]
            try:
                ok = self.f(task["if"])(self.env())
            finally:
                self._band = None
            if not ok:
                return str(task.get("if_text") or "It cannot be done yet.")
        return ""

    def open_tasks(self, hid):
        """What a hero could be sent to do now: ``[(site, task)]``, over the sites that are seen."""
        e = self.env()
        return [(sid, tid) for sid in self.sites if e.get("seen_" + sid) for tid in self.tasks(sid)
                if not self.task_why_not(hid, sid, tid) and self.trip(hid, sid) is not None]

    def send(self, hid, sid, task=None):
        """Send a hero to a site, to do a task there or to stand. Returns ``(done, what to say)``."""
        h = self.state.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if sid not in self.sites or not self.env().get("seen_" + sid):
            return False, "There is no such place."
        if h["hurt"]:
            return False, "%s is mending: %d season%s yet." % (self.Hero(hid), h["hurt"], "" if h["hurt"] == 1 else "s")
        start = h["path"][0] if h["path"] else h["at"]
        route = self.route(start, sid, hid)
        if route is None:
            return False, "No road leads there."
        if task is not None:
            why = self.task_why_not(hid, sid, task)
            if why:
                return False, why
        if h["path"]:                                    # on a road: to its end first
            h["path"] = [h["path"][0]] + route
        else:
            h["path"] = route
            h["left"] = self.leg(h["at"], route[0], hid) if route else 0
        h["task"] = task
        h["work"] = max(1, whole(self.tasks(sid)[task].get("seasons"), 1)) if task and not h["path"] else 0
        n = self.trip(hid, sid)
        what = " to %s" % str(self.tasks(sid)[task].get("name") or task).lower() if task else ""
        if not n:
            return True, "%s stays at %s%s." % (self.Hero(hid), self.label(sid), what)
        return True, "%s goes to %s%s: %d season%s." % (self.Hero(hid), self.label(sid), what, n,
                                                        "" if n == 1 else "s")

    def step_heroes(self, news):
        """A season for the heroes: the hurt mend, the sent walk, those who have arrived do what they came for."""
        for hid, h in list(self.state.get("heroes", {}).items()):
            if self.state["result"]:
                break
            if h["hurt"]:
                h["hurt"] -= 1
                if not h["hurt"]:
                    news.append(("%s is fit again." % self.Hero(hid), "success"))
            elif h["path"]:
                h["left"] -= 1
                if h["left"] <= 0:
                    h["at"] = h["path"].pop(0)
                    if h["path"]:
                        h["left"] = self.leg(h["at"], h["path"][0], hid)
                    elif h["task"]:
                        h["work"] = whole(self.tasks(h["at"]).get(h["task"], {}).get("seasons"), 0)
                        if h["work"] <= 0:
                            self.do_task(hid, news)
            elif h["task"]:
                h["work"] -= 1
                if h["work"] <= 0:
                    self.do_task(hid, news)

    def do_task(self, hid, news):
        s = self.state
        h = s["heroes"][hid]
        sid, tid = h["at"], h["task"]
        h["task"], h["work"] = None, 0
        task = self.tasks(sid).get(tid)
        name = self.Hero(hid)
        if task is None or self.task_why_not(hid, sid, tid):
            news.append(("%s finds nothing to do at %s." % (name, self.label(sid)), "hint"))
            return
        self._band = [hid]
        try:
            if self.roll("task", hid, sid, tid, s["turn"]) < self.f(task.get("chance", 1))(self.env()):
                if task.get("once", True):
                    s["sites"].setdefault(sid, {}).setdefault("done", []).append(tid)
                news.append((self.fill(task.get("say") or "%s: %s, done." % (name, str(task.get("name") or tid).lower())),
                             str(task.get("role", "success"))))
                self.do(task.get("do"), news)
                if hid in s["heroes"]:
                    self.record(hid, "%s, %s" % (str(task.get("name") or tid), self.label(sid)))
                    self.train(hid, task.get("trains"), news)
                    self.deed(hid, news)
                self._band = None
                self.occasion("task", tid, news)
            else:
                news.append((self.fill(task.get("fail_say") or "%s comes away from %s with nothing."
                                       % (name, self.label(sid))), "warning"))
                self.do(task.get("fail"), news)
                if "deadly" in task and hid in s["heroes"] and \
                        self.roll("deadly", hid, sid, tid, s["turn"]) < self.f(task["deadly"])(self.env()):
                    self.fall(hid, news, task.get("fall_text"))
                if task.get("hurt") and hid in s["heroes"]:
                    self.bleed(hid, news)
                    self.hurt(hid, whole(task["hurt"], 1))
        finally:
            self._band = None

    def deed(self, hid, news):
        h = self.state["heroes"][hid]
        before, was_title = self.level(hid), self.title(hid)
        h["deeds"] += 1
        if self.level(hid) > before:
            spec = self.heroes[hid]
            if spec.get("named_at") and not h.get("named") and self.level(hid) >= whole(spec["named_at"], 0):
                was = str(spec.get("call") or spec.get("title") or hid)
                h["named"] = 1
                if not h.get("name"):
                    h["ask"] = 1                         # at a prompt the player is asked; else the data's name stands
                news.append((self.fill(spec.get("named_text") or "%s has earned a name: %s."
                                       % (was[:1].upper() + was[1:], self.hero_name(hid))), "success"))
            for lv in range(before + 1, self.level(hid) + 1):        # what he comes to at this level
                learns = spec.get("learns") if isinstance(spec.get("learns"), dict) else {}
                for wid in as_list(learns.get(str(lv))):
                    self.learn(hid, wid, news)
            title = self.title(hid)
            if title and title != was_title:             # a new name for what he is
                news.append(("%s is %s now, no more %s." % (self.Hero(hid), title, was_title), "success"))
            else:
                news.append(("%s is %s%d now." % (self.Hero(hid), title + " " if title else "level ", self.level(hid)),
                             "success"))

    def hurt(self, hid, seasons):
        """A hero is carried home to mend."""
        h = self.state["heroes"][hid]
        h.update(at=self.hold or h["at"], path=[], left=0, task=None, work=0, hurt=max(1, seasons))

    def field(self, coming, band):
        """What a band of heroes brings against a threat in the field (its ``field``: ``might`` unless said)."""
        self._band = list(band)
        try:
            return self.f(self.threats[coming["id"]].get("field", "might"))(self.env())
        finally:
            self._band = None

    def field_odds(self, coming, band):
        swing = max(1e-6, float(self.threats[coming["id"]].get("swing", 0.25)))
        return max(0.0, min(1.0, (self.field(coming, band) / float(coming["strength"]) - 1.0 + swing) / (2 * swing)))

    def meet(self, coming, sid, news):
        """A threat comes to a site where heroes stand: they stop it there, or are carried home. True: stopped."""
        band = self.standing(sid)
        if not band:
            return False
        s = self.state
        tid = coming["id"]
        t = self.threats[tid]
        need = coming["strength"] * (1.0 + (self.roll("field", tid, sid, s["turn"]) * 2 - 1) * float(t.get("swing", 0.25)))
        who = self.band_name(band)
        Who = who[:1].upper() + who[1:]
        mine = self.field(coming, band)
        if mine * self.edge(coming, sid, band, mine, news) >= need:
            self._band = list(band)
            try:
                news.append((self.fill(t.get("met_text") or "%s: stopped at %s by %s."
                                       % (self.label(tid), self.label(sid), who)), "success"))
                self.do(t.get("on_met", t.get("on_held")), news)
            finally:
                self._band = None
            for hid in band:
                if hid in s["heroes"]:
                    self.record(hid, "Stopped %s at %s" % (self.label(tid).lower(), self.label(sid)))
                    self.train(hid, t.get("trains", "might"), news)
                    self.deed(hid, news)
            s.setdefault("fought", []).append([tid, 1])
            self.occasion("met", tid, news)
            return True
        self._band = list(band)
        try:
            news.append((self.fill(t.get("broke_text") or "%s cannot hold %s at %s, and %s carried home."
                                   % (Who, self.label(tid).lower(), self.label(sid), "is" if len(band) == 1 else "are")),
                         "combat"))
        finally:
            self._band = None
        for hid in band:
            if "deadly" in t:
                self._band = [hid]
                try:
                    gone = self.roll("deadly", hid, tid, s["turn"]) < self.f(t["deadly"])(self.env())
                finally:
                    self._band = None
                if gone:
                    self.fall(hid, news, t.get("fall_text"))
                    continue
            self.bleed(hid, news)
            self.hurt(hid, whole(t.get("hurt"), 2))
        return False

    def advance(self, coming, news):
        """A walking threat's season: a step along its road; at a site, whoever stands there; at its end, what it came for."""
        s = self.state
        coming["leg"] -= 1
        if coming["leg"] > 0:
            return
        sid = coming["site"] = coming["path"].pop(0)
        if not coming["path"] and sid == self.hold:
            self.arrive(coming, news)
            return
        if self.meet(coming, sid, news):
            s["coming"] = [c for c in s["coming"] if c is not coming]
        elif coming["path"]:
            coming["leg"] = self.roads[sid][coming["path"][0]][0]
        else:
            t = self.threats[coming["id"]]
            s["coming"] = [c for c in s["coming"] if c is not coming]
            news.append((self.fill(t.get("reached_text") or "%s: at %s now." % (self.label(coming["id"]), self.label(sid))),
                         "warning"))
            if t.get("holds"):                           # it stays: the place is its own until it is driven out
                s["sites"].setdefault(sid, {})["held"] = {"id": coming["id"], "strength": coming["strength"]}
            self.do(t.get("on_reached"), news)

    # ------------------------------------------------------------------ #
    # threats
    # ------------------------------------------------------------------ #
    def sight(self, tid, news, e):
        t = self.threats.get(tid)
        s = self.state
        if not t or any(c["id"] == tid for c in s["coming"]):
            return
        strength = max(1, int(round(self.f(t.get("strength", 1))(e))))
        warn = max(0, int(t.get("warn", 1)))
        dest = t.get("to") if t.get("to") in self.sites else self.hold
        route = self.route(t.get("from"), dest) if t.get("from") in self.sites else None
        if route:                                        # it walks the roads from its lair
            legs = [self.roads[a][b][0] for a, b in zip([t["from"]] + route, route)]
            s["coming"].append({"id": tid, "strength": strength, "at": s["turn"] + sum(legs), "site": t["from"],
                                "to": dest, "path": route, "leg": legs[0]})
            news.append((str(t.get("text") or "%s have been sighted." % self.label(tid)), "warning"))
            return
        s["coming"].append({"id": tid, "strength": strength, "at": s["turn"] + warn})
        if warn:
            news.append((str(t.get("text") or "%s have been sighted." % self.label(tid)), "warning"))
        else:
            self.arrive(s["coming"][-1], news)

    def defence(self, tid, e=None):
        return self.f(self.threats[tid].get("against", "watch"))(e or self.env())

    def odds(self, coming, e=None):
        """The chance of holding against a threat that is coming, as things stand."""
        t = self.threats[coming["id"]]
        swing = max(1e-6, float(t.get("swing", 0.25)))
        need = float(coming["strength"])
        return max(0.0, min(1.0, (self.defence(coming["id"], e) / need - 1.0 + swing) / (2 * swing)))

    # ------------------------------------------------------------------ #
    # a fight played out
    # ------------------------------------------------------------------ #
    def skirmish(self):
        """The realm's fights as they are played: None unless it has ``"skirmish"`` - then its rounds (3),
        its ``moves`` and ``stands`` (the engine's unless it names its own words for them), and its ``art``
        (a stand for those who have one: ``{"name", "text", "if", "edge"}``)."""
        spec = self.spec.get("skirmish")
        if not spec:
            return None
        spec = spec if isinstance(spec, dict) else {}
        moves = {k: dict(v, **(spec.get("moves", {}).get(k) or {})) for k, v in MOVES.items()}
        stands = {k: dict(v, **(spec.get("stands", {}).get(k) or {})) for k, v in STANDS.items()}
        return {"rounds": max(1, min(3, whole(spec.get("rounds"), 3))), "moves": moves, "stands": stands,
                "art": spec.get("art") if isinstance(spec.get("art"), dict) else None}

    def moves_of(self, tid, sid=None):
        """What a threat will do in each round of a fight here and now: by its ``moves`` (weights for
        charge, feint, brace; equal unless said), and the realm's luck."""
        sk = self.skirmish()
        weights = self.threats.get(tid, {}).get("moves")
        weights = {k: float(weights.get(k, 0)) for k in MOVES} if isinstance(weights, dict) else {k: 1.0 for k in MOVES}
        total = sum(weights.values()) or 1.0
        out = []
        for n in range(sk["rounds"] if sk else 0):
            at, pick = self.roll("move", tid, sid, self.state["turn"], n) * total, "charge"
            for k in MOVES:
                at -= weights[k]
                if at < 0:
                    pick = k
                    break
            out.append(pick)
        return out

    def round_edge(self, stand, move, band=None):
        """What a stand gains against a move: +1 if it answers it, -1 if it is answered by it, else 0 -
        or, for the realm's art, what its ``edge`` says (a formula; the band's strengths are its names)."""
        if stand == "art":
            art = (self.skirmish() or {}).get("art") or {}
            self._band, was = (list(band) if band is not None else None), self._band
            try:
                return float(self.f(art.get("edge", 1))(self.env()))
            finally:
                self._band = was
        st = STANDS.get(stand, {})
        return 1.0 if st.get("beats") == move else (-1.0 if st.get("loses") == move else 0.0)

    def can_art(self, band=None):
        """May the realm's art be used in a fight by this band (or, at the hold, by those at home)?"""
        art = (self.skirmish() or {}).get("art")
        if not art:
            return False
        self._band, was = (list(band) if band is not None else None), self._band
        try:
            return bool(self.f(art.get("if", 1))(self.env()))
        finally:
            self._band = was

    def edge(self, coming, sid, band, defence, news=None):
        """By how much a fight played out changes what the defenders bring: 1 if nobody plays it (the
        steward, a realm without ``skirmish``), else 1 + a tenth for each round won, less for each lost.
        ``self.fighter(realm, coming, site, band, defence, moves, news)`` plays it and gives the rounds'
        sum (``news``: what the season has said so far, for it to tell first)."""
        if not self.fighter or not self.skirmish():
            return 1.0
        got = self.fighter(self, coming, sid, band, defence, self.moves_of(coming["id"], sid),
                           news if news is not None else [])
        return max(0.5, 1.0 + EDGE * float(got or 0))

    def arrive(self, coming, news):
        s = self.state
        tid = coming["id"]
        t = self.threats[tid]
        s["coming"] = [c for c in s["coming"] if c is not coming]
        swing = float(t.get("swing", 0.25))
        need = coming["strength"] * (1.0 + (self.roll("fight", tid, s["turn"]) * 2 - 1) * swing)
        held = self.defence(tid) * self.edge(coming, self.hold, None, self.defence(tid), news) >= need
        if held:
            news.append((str(t.get("held_text") or "%s came, and the hold stood." % self.label(tid)), "success"))
            self.do(t.get("on_held"), news)
            self.occasion("held", tid, news)
        else:
            news.append((str(t.get("lost_text") or "%s broke in." % self.label(tid)), "combat"))
            self.do(t.get("on_lost"), news)
        s.setdefault("fought", []).append([tid, 1 if held else 0])

    # ------------------------------------------------------------------ #
    # the season
    # ------------------------------------------------------------------ #
    def end_season(self, choose=None):
        """The season passes. ``choose(realm, event, options)`` answers an event's choices (none: the
        first). Returns the news as ``[(text, role), ...]``."""
        s = self.state
        news = []
        if s["result"]:
            return news
        e = self.env()
        # works yield, people eat
        eats = self.folk.get("eats") or {}
        hunger = 0.0
        for k, delta in self.flows(e).items():
            lo, hi = self.bounds(k, e)
            v = s["stocks"][k] + delta
            if v < lo:
                if k in eats and s["people"]:
                    need = s["people"] * self.f(eats[k])(e)
                    hunger = max(hunger, min(1.0, (lo - v) / need) if need > 0 else 0.0)
                    news.append((str(self.stocks[k].get("short_text") or "There is not enough %s."
                                     % self.label(k).lower()), "warning"))
                v = lo
            full = hi is not None and v >= hi > s["stocks"].get(k, 0)
            s["stocks"][k] = v if hi is None else min(hi, v)
            if full:
                self.occasion("full", k, news)
        if hunger > 0:
            gone = min(s["people"], int(math.ceil(s["people"] * hunger * float(self.folk.get("starve", 0.5)) - 1e-9)))
            if gone:
                self.lose_people(gone)
                text = str(self.folk.get("starve_text") or "%d of the people are lost to want.")
                news.append((text % gone if "%d" in text else text, "combat"))
            s["grown"] = min(s["grown"], 0.0)
        elif "growth" in self.folk:
            s["grown"] += self.f(self.folk["growth"])(self.env())
            room = self.room()
            while s["grown"] >= 1.0:
                if room is not None and s["people"] >= room:
                    s["grown"] = 0.99
                    break
                s["grown"] -= 1.0
                s["people"] += 1
                news.append((str(self.folk.get("grow_text") or "The %s grow by one." % self.folk_name()), "success"))
                self.occasion("grown", None, news)
            while s["grown"] <= -1.0 and s["people"] > 0:
                s["grown"] += 1.0
                self.lose_people(1)
                news.append((str(self.folk.get("shrink_text") or "One of the %s leaves." % self.folk_name()),
                             "warning"))
        # heroes walk and do what they were sent to; what they carry wears
        self.step_heroes(news)
        self.wear_gear(news)
        if self.sites:
            self.retake(news)
            self.grow_lairs(news)
        # threats that were sighted arrive; those that walk go a step
        for coming in list(s["coming"]):
            if s["result"]:
                break
            if coming.get("path") is not None:
                self.advance(coming, news)
            elif coming["at"] <= s["turn"]:
                self.arrive(coming, news)
        # events
        fired = 0
        most = int(self.spec.get("events_a_season", 2))
        for i, ev in enumerate(self.events):
            if s["result"] or fired >= most:
                break
            eid = str(ev.get("id") or "event_%d" % i)
            if ev.get("once", True) and eid in s["fired"]:
                continue
            if ev.get("every") and (s["turn"] + 1) % max(1, int(ev["every"])):
                continue
            e = self.env()
            if "if" in ev and not self.f(ev["if"])(e):
                continue
            if self.roll("event", eid, s["turn"]) >= self.f(ev.get("chance", 1))(e):
                continue
            fired += 1
            if ev.get("once", True):
                s["fired"].append(eid)
            if ev.get("text"):
                news.append((str(ev["text"]), str(ev.get("role", "story"))))
            self.do(ev.get("do"), news)
            options = [c for c in as_list(ev.get("choices")) if isinstance(c, dict)
                       and ("if" not in c or self.f(c["if"])(self.env()))]
            if options and not s["result"]:
                pick = choose(self, ev, options, news) if choose else 0
                pick = options[pick if isinstance(pick, int) and 0 <= pick < len(options) else 0]
                if pick.get("say"):
                    news.append((str(pick["say"]), str(pick.get("role", "story"))))
                self.do(pick.get("do"), news)
        # new threats are sighted
        e = self.env()
        for tid, t in self.threats.items():
            if s["result"]:
                break
            if t.get("called") or ("if" in t and not self.f(t["if"])(e)):
                continue
            if self.roll("threat", tid, s["turn"]) < self.f(t.get("chance", 1))(e):
                self.sight(tid, news, e)
        # the year turns
        s["turn"] += 1
        s["used"] = {}
        if not s["result"]:
            e = self.env()
            if s["people"] <= 0:
                s["result"], s["why"] = "lost", str(self.spec.get("empty_text") or "No one is left.")
            elif self.spec.get("fail_if") is not None and self.f(self.spec["fail_if"])(e):
                s["result"], s["why"] = "lost", str(self.spec.get("fail_text") or "")
            elif self.spec.get("win_if") is not None and self.f(self.spec["win_if"])(e):
                s["result"], s["why"] = "won", str(self.spec.get("win_text") or "")
                self.close(e, "win_text")
            elif self.length and s["turn"] >= self.length:
                s["result"], s["why"] = "won", str(self.spec.get("end_text") or "")
                self.close(e, "end_text")
        s["news"] = [[t, r] for t, r in news][-12:]
        return news

    def folk_name(self):
        return str(self.folk.get("name") or "people")

    def close(self, e, key):
        """The realm has stood: which of its ``endings`` is this one? The first whose ``if`` holds (or that
        has none) gives the last words and its ``score``, and its id is kept."""
        s = self.state
        for end in as_list(self.spec.get("endings")):
            if isinstance(end, dict) and ("if" not in end or self.f(end["if"])(e)):
                s["ending"] = str(end.get("id") or end.get("name") or "")
                s["ending_score"] = float(self.f(end.get("score", 0))(e))
                s["why"] = self.fill(end.get("text") or self.spec.get(key) or "")
                return

    def ending(self):
        """The ending the realm came to (its object in ``endings``), or None."""
        for end in as_list(self.spec.get("endings")):
            if isinstance(end, dict) and str(end.get("id") or end.get("name") or "") == self.state.get("ending"):
                return end
        return None

    def stats(self):
        s = self.state
        return {"result": s["result"], "seasons": s["turn"], "people": s["people"], "score": int(round(self.score())),
                "ending": s.get("ending") or "",
                "held": sum(h for _, h in s.get("fought", [])), "lost": sum(1 - h for _, h in s.get("fought", []))}

    def state_hash(self):
        return hashlib.sha256(repr(sorted((k, repr(v)) for k, v in self.state.items() if k != "news"))
                              .encode("utf-8")).hexdigest()[:16]


def merged(base, over):
    """One realm laid over another: objects are merged key by key, anything else is replaced, and
    ``null`` takes a key away."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merged(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def inherit(realms):
    """Realms with every ``"like": "other"`` worked out: such a realm is the other one with its own keys
    laid over (``merged``). One that is like nothing there is, or like itself in a circle, is left as it is
    written, for ``--check`` to say."""
    done = {}

    def one(rid, seen=()):
        if rid in done:
            return done[rid]
        spec = realms[rid]
        base = spec.get("like") if isinstance(spec, dict) else None
        if base is None or base not in realms or not isinstance(realms[base], dict) or base in seen or base == rid:
            done[rid] = spec
        else:
            under = one(base, seen + (rid,))
            if isinstance(under, dict) and "like" in under:      # the other is itself like nothing: say so of both
                done[rid] = spec
            else:
                done[rid] = merged(under, {k: v for k, v in spec.items() if k != "like"})
                done[rid]["like_of"] = base
        return done[rid]
    return {rid: one(rid) for rid in realms}


def make(data, rid, seed=1, state=None):
    return Realm((getattr(data, "realms", None) or {}).get(rid) or {}, rid, seed, state)


# --------------------------------------------------------------------------- #
# The steward: a player that tries things on copies
# --------------------------------------------------------------------------- #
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


# --------------------------------------------------------------------------- #
# Playing it
# --------------------------------------------------------------------------- #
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
            where += ": {key}%s{/}" % task.lower()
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
    from . import panels
    from .frame import Painter
    from .sim import formula
    layout = named_layout(realm, layout)
    view, was = realm.__dict__.get("_view") or (None, None)
    if view is None or was != layout:                    # (a name changed: the screen is made again)
        view = panels.View(layout, formula, models, planets)
        realm.__dict__["_view"] = (view, layout)
    from .vector import COLOURS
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


def march_rows(realm, w, h, unicode=True, ink=(255, 176, 40)):
    """The land drawn as a map of ``w`` by ``h`` cells (rows of ``(char, fg, bg)``): each site that is seen
    a box where its ``"at": [x, y]`` puts it (parts of a hundred, across and down) with its ``sign`` (its
    name in capitals unless said) in its ``tone`` (good, warn, hot, cool), its ``kind`` under it; roads as
    lines; heroes and walking threats where they are. A site not yet seen with ``"rumour": true`` is
    drawn dim, its road in dots."""
    s, e = realm.state, realm.env()
    rows = [[(" ", None, None)] * w for _ in range(h)]
    dim = tuple(int(c * 0.45) for c in ink)
    faint = tuple(int(c * 0.25) for c in ink)
    hot = TONES["hot"]
    if unicode:
        H, V, DH, DV, box, hero, threat = "─", "│", "·", ":", "┏━┓┃┗┛", "◆", "▲"
        corner = {(1, 1): "┐", (-1, 1): "┌", (1, -1): "┘", (-1, -1): "└"}
    else:
        H, V, DH, DV, box, hero, threat = "-", "|", ".", ":", "+-+|++", "*", "!"
        corner = {k: "+" for k in ((1, 1), (-1, 1), (1, -1), (-1, -1))}

    def put(x, y, text, fg, bg=None, over=True):
        for i, ch in enumerate(text):
            if 0 <= y < h and 0 <= x + i < w and (over or rows[y][x + i][0] == " "):
                rows[y][x + i] = (ch, fg, bg)

    shown = {}
    for sid, site in realm.sites.items():
        seen = bool(e.get("seen_" + sid))
        at = site.get("at")
        if not (seen or site.get("rumour")) or not isinstance(at, (list, tuple)) or len(at) != 2:
            continue
        sign = str(site.get("sign") or realm.label(sid).upper())
        if seen and site.get("work") in realm.works and realm.slots(site["work"]):    # the hands at its work
            sign += " %d/%d" % (s["hands"].get(site["work"], 0), realm.slots(site["work"]))
        sign = sign[:max(3, w - 4)]
        bw = len(sign) + 4
        x = max(0, min(w - bw, int(round(float(at[0]) / 100.0 * (w - 1) - bw / 2.0))))
        y = max(0, min(h - 3, int(round(float(at[1]) / 100.0 * (h - 1) - 1))))

        def clear(x, y):
            return all(x + bw + 1 <= ox or ox + obw + 1 <= x or y + 3 <= oy or oy + 3 <= y
                       for ox, oy, obw, _sg, _sn in shown.values())
        spots = sorted(((abs(nx - x) + 3 * abs(ny - y), nx, ny) for ny in range(0, max(1, h - 2))
                        for nx in range(0, max(1, w - bw + 1))), key=lambda t: t[0])
        spot = next(((nx, ny) for _d, nx, ny in spots if clear(nx, ny)), None)
        if spot is None:                                 # no room for it on a map this small
            continue
        shown[sid] = (spot[0], spot[1], bw, sign, seen)

    def centre(sid):
        x, y, bw = shown[sid][:3]
        return x + bw // 2, y + 1

    def cells(a, b):
        """The cells of the road between two sites: along from the first, then up or down to the second."""
        (ax, ay), (bx, by) = centre(a), centre(b)
        if realm.sites[a].get("at")[1] > realm.sites[b].get("at")[1] and ay != by:    # leave the lower one upward
            return list(reversed(cells(b, a)))
        dx, dy = (1 if bx > ax else -1), (1 if by > ay else -1)
        out = [(x, ay, H) for x in range(ax, bx, dx)] if ax != bx else []
        if ay != by:
            out.append((bx, ay, corner[(dx, dy)] if ax != bx else V))
            out += [(bx, y, V) for y in range(ay + dy, by, dy)]
        out.append((bx, by, V if ay != by else H))
        return out

    def inside(x, y):
        return any(bx <= x < bx + bw and by <= y < by + 3 for bx, by, bw, _sg, _sn in shown.values())

    roads = {}
    for a in shown:
        for b in realm.roads.get(a, {}):
            if b in shown and (b, a) not in roads:
                roads[(a, b)] = [c for c in cells(a, b) if not inside(c[0], c[1])]
    for (a, b), way in roads.items():
        known = shown[a][4] and shown[b][4]
        for x, y, ch in way:
            put(x, y, ch if known else {H: DH, V: DV}.get(ch, ch), dim if known else faint)
    for sid, (x, y, bw, sign, seen) in shown.items():
        site = realm.sites[sid]
        tone = TONES.get(site.get("tone"), ink) if seen else faint
        if seen and s.get("sites", {}).get(sid, {}).get("held"):
            tone = hot
        home = (tuple(int(c * 0.18) for c in ink) if sid == realm.hold else None)
        put(x, y, box[0] + box[1] * (bw - 2) + box[2], tone, home)
        put(x, y + 1, box[3] + " " * (bw - 2) + box[3], tone, home)
        put(x + 2, y + 1, sign, tone if sid != realm.hold else (255, 255, 255), home)
        put(x, y + 2, box[4] + box[1] * (bw - 2) + box[5], tone, home)

    def free(x, y, n):
        return 0 <= y < h and 0 <= x and x + n <= w and not any(inside(i, y) for i in range(x - 1, x + n + 1)) \
            and all(rows[y][i][0] in " " + H + V + DH + DV + "".join(corner.values()) for i in range(x, x + n))

    for sid, (x, y, bw, sign, seen) in shown.items():    # what stands at each, and what kind of place it is
        site = realm.sites[sid]
        tone = TONES.get(site.get("tone"), ink) if seen else faint
        tags = [(hero + " " + realm.hero_name(k), (255, 255, 255) if hero_state(realm, k)[0] == "idle" else TONES["cool"])
                for k in realm.standing(sid)]            # white: nothing ordered yet; else, about something
        tags += [(hero + " " + realm.hero_name(k), dim) for k, v in s.get("heroes", {}).items()
                 if v["at"] == sid and v["hurt"]]
        tags += [("%s %d" % (threat, c["strength"]), hot) for c in s["coming"]
                 if c.get("site") == sid and c.get("path") is not None     # standing there: not yet gone on,
                 and (not c["path"] or c["leg"] == realm.roads[sid][c["path"][0]][0])]   # or come to where it was bound
        held = s.get("sites", {}).get(sid, {}).get("held")
        if held and seen:                                # something holds the place
            tags.append(("%s %d" % (threat, held["strength"]), hot))
        if len(tags) > 2:                                # a crowd: the first, and how many more
            tags = tags[:1] + [("%s +%d" % (hero, len(tags) - 1), (255, 255, 255))]
        for text, fg in tags:
            n = len(text)
            spots = ((x + bw + 1, y + 1), (x - n - 1, y + 1), (x + bw + 1, y), (x + bw + 1, y + 2), (x - n - 1, y),
                     (x - n - 1, y + 2), (x + 1, y - 1), (x + 1, y + 3), (x + bw - n - 1, y - 1), (x + bw - n - 1, y + 3))
            spot = next((p for p in spots if free(p[0], p[1], n)
                         and all(rows[p[1]][i][0] == " " for i in range(p[0], p[0] + n))), None) \
                or next((p for p in spots if free(p[0], p[1], n)), None)
            if spot:
                put(spot[0], spot[1], text, fg)
        kind = str(site.get("kind") or "") if seen else str(site.get("rumour_text") or "")
        if seen and isinstance(site.get("lair"), dict) and realm.lair(sid) >= 1:     # how strong the lair has grown
            kind = ("%s %s %d" % (kind, threat, int(realm.lair(sid)))).strip()
        kind = kind[:bw - 1]
        if kind and sid != realm.hold and free(x + 1, y + 3, len(kind)):
            put(x + 1, y + 3, kind, tuple(int(c * 0.6) for c in tone))

    def on_road(a, b, part, text, fg):
        """A mark on the road between two sites, so far along it, and its words beside the road."""
        way = roads.get((a, b)) or list(reversed(roads.get((b, a)) or []))
        lines = H + V + DH + DV + "".join(corner.values())
        at = max(0, min(len(way) - 1, int(round(part * (len(way) - 1)))))
        spots = sorted(range(len(way)), key=lambda i: abs(i - at))
        spot = next((i for i in spots if rows[way[i][1]][way[i][0]][0] in lines), None)
        if spot is None:
            return
        x, y, _ch = way[spot]
        put(x, y, text[0], fg)
        words, n = text[2:], len(text) - 2
        for tx, ty in ((x + 2, y), (x - n - 1, y), (x - n // 2, y - 1), (x - n // 2, y + 1), (x + 1, y - 1), (x + 1, y + 1),
                       (x - n, y - 1), (x - n, y + 1)):
            if free(tx, ty, n):
                put(tx - (1 if (tx, ty) == (x + 2, y) else 0), ty, (" " if (tx, ty) == (x + 2, y) else "") + words, fg)
                return
        put(x + 2, y, words, fg)

    for hid, v in s.get("heroes", {}).items():
        if v["path"] and v["at"] in shown and v["path"][0] in shown:
            total = float(realm.leg(v["at"], v["path"][0], hid))
            on_road(v["at"], v["path"][0], max(0.2, min(0.8, 1 - v["left"] / total)), hero + " " + realm.hero_name(hid),
                    (255, 255, 255))
    for c in s["coming"]:
        if c.get("path") and c.get("site") in shown and c["path"][0] in shown:
            total = float(realm.roads[c["site"]][c["path"][0]][0])
            if c["leg"] < total:
                on_road(c["site"], c["path"][0], max(0.2, min(0.8, 1 - c["leg"] / total)),
                        "%s %d" % (threat, c["strength"]), hot)
    return rows


ARRANGE = ("feed", "guard", "even")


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
    from . import menu as menus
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
        return "at work", "good"
    if h.get("spent") == realm.state["turn"]:
        return "done", "good"
    return "idle", "warn"


GROUP = 3                 # more workings than this in a hero's menu go under one heading


def orders_menu(realm, arts=(), game_menu=True):
    """Everything that can be ordered, as one menu of menus. Each thing to do has as its id the order as
    it would be typed (``send ilka fen clear``), and the prompt does it as if it were."""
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
                there.append({"id": "send %s %s %s" % (hid, sid, tid), "label": str(task.get("name") or tid),
                              "hint": realm.fill(task.get("text") or ""), "locked": why or None})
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
        for gid, n in s.get("store", {}).items():
            if n > 0:
                mine.append({"id": "give %s %s" % (gid, hid), "label": "Take the %s" % realm.label(gid).lower(),
                             "hint": realm.fill(realm.gear[gid].get("text") or "")})
        for mid, n in s.get("stable", {}).items():
            if n > 0 and mid in realm.mounts and h.get("mount") != mid:
                mine.append({"id": "give %s %s" % (mid, hid), "label": "Ride the %s" % realm.label(mid).lower(),
                             "hint": realm.fill(realm.mounts[mid].get("text") or "")})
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
            items.append({"label": realm.Hero(hid), "note": state.upper(), "state": state, "tone": tone,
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
    from . import menu as menus
    return menus.Menu(title=str(realm.spec.get("name") or "Orders"), items=items, hint=realm.date())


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
    from . import menu as menus
    term = ui.term
    if not (menus.able(ui) and term.pinned and term.pin_n > 1):
        return menus.show(ui, m)
    from .frame import Screen
    from .keys import KeyReader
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


def play(realm, ui, read, save=None, audio=None, after=None, menu=None):
    """A realm at a prompt: orders typed or chosen from the menu, a season at a time. Returns won, lost,
    quit or load. In the ``screen`` view its panels are kept at the top of the screen meanwhile."""
    try:
        return play_on(realm, ui, read, save, audio, after, menu)
    finally:
        if ui.term.pinned and ui.term.pin_n > 1:         # the screen is the game's again
            ui.term.unpin()


def play_on(realm, ui, read, save=None, audio=None, after=None, menu=None):
    s = realm.state

    def say(text, role="default", indent=" "):
        for l in ui.wrap(realm.fill(text), role, indent=indent):
            ui.line(l)

    def sfx(name):
        if audio:
            try:
                audio.sfx(name)
            except Exception:
                pass

    def keys():
        from . import menu as menus
        return menus.able(ui)


    def choose(r, event, options, news):
        report(news)
        del news[:]
        if keys():                                       # the game's own look of menu, answered with keys
            from . import menu as menus
            keep_screen(ui, realm)
            got = menus.choose(ui, [realm.fill(opt.get("text", "...")) for opt in options], cancel=False)
            return got if got is not None else 0
        for i, opt in enumerate(options):
            say("{key}%d{/} %s" % (i + 1, opt.get("text", "...")), "menu")
        while True:
            line = read("%s " % ui.g("arrow"))
            if line is None:
                return 0
            line = line.strip()
            if line.isdigit() and 1 <= int(line) <= len(options):
                return int(line) - 1
            say("A number from 1 to %d." % len(options), "error")

    def report(news):
        for text, role in news:
            say(text, role)

    def ask(options):
        """One of a few things, by the game's menu where keys can be read, else by its number."""
        if keys():
            from . import menu as menus
            keep_screen(ui, realm)
            got = menus.choose(ui, [realm.fill(o) for o in options], cancel=False)
            return got if got is not None else 0
        for i, opt in enumerate(options):
            say("{key}%d{/} %s" % (i + 1, opt), "menu")
        while True:
            line = read("%s " % ui.g("arrow"))
            if line is None:
                return 0
            if line.strip().isdigit() and 1 <= int(line) <= len(options):
                return int(line) - 1
            say("A number from 1 to %d." % len(options), "error")

    def fight(r, coming, sid, band, defence, moves, news):
        """A fight played out: each round the enemy shows what it will do, and a stand is taken against it."""
        if s.get("fights") == "auto":
            return 0
        report(news)
        del news[:]
        sk, t = r.skirmish(), r.threats[coming["id"]]
        who = r.band_name(band) if band else r.label(r.hold) if r.hold else str(r.spec.get("name") or "The hold")
        where = "" if not band else " at %s" % r.label(sid)
        say("{combat}%s{/}%s: strength %d, against %s %s." % (r.label(coming["id"]), where, coming["strength"],
                                                             number(defence), who[:1].upper() + who[1:]), "combat")
        weights = t.get("moves") if isinstance(t.get("moves"), dict) else {}
        most = max(MOVES, key=lambda k: float(weights.get(k, 1))) if weights else None
        habit = str(t.get("habit") or ("Mostly it %s." % sk["moves"][most]["habit"] if most else ""))
        if habit:
            say(habit, "hint")
        if ask([str(sk.get("lead") or "Lead it: a stand each round"), str(sk.get("leave") or "Leave it to them")]) == 1:
            return 0
        left = list(sk["stands"]) + (["art"] if r.can_art(band) else [])
        total = 0.0
        for n, move in enumerate(moves):
            say("Round %d of %d: it {warning}%s{/}." % (n + 1, len(moves), sk["moves"][move]["name"]), "default")
            names = [("{key}%s{/} {hint}%s{/}" % (str((sk["art"] if k == "art" else sk["stands"][k]).get("name") or k),
                                                   str((sk["art"] if k == "art" else sk["stands"][k]).get("text") or "")))
                     for k in left]
            if len(left) == 1:                           # one stand left: there is nothing to choose
                say("What is left: %s" % names[0], "default")
                stand = left.pop(0)
            else:
                stand = left.pop(ask(names))
            got = r.round_edge(stand, move, band)
            total += got
            spec = sk["art"] if stand == "art" else sk["stands"][stand]
            say(str(spec.get("won" if got > 0 else "lost" if got < 0 else "even") or
                    ("It answers them." if got > 0 else "They were ready for it." if got < 0 else "Neither side gives.")),
                "success" if got > 0 else "warning" if got < 0 else "hint")
        say("%s." % ("The day leans your way" if total > 0 else "The day leans their way" if total < 0 else "It hangs even"),
            "hint")
        return total
    realm.fighter = fight if realm.skirmish() else None

    def namings():                                       # heroes who have earned a name: the player may give it
        for hid, h in s.get("heroes", {}).items():
            if h.pop("ask", None) and realm.spec.get("rename") is not False:
                spec = realm.heroes[hid]
                line = read("%s %s " % (realm.fill(spec.get("name_prompt") or "A name for %s? (Enter: %s)" % (
                    str(spec.get("call") or spec.get("title") or hid), realm.hero_name(hid))), ui.g("arrow")))
                if line and line.strip():
                    say(realm.rename(hid, line)[1], "success")

    def season():
        news = realm.end_season(choose)
        ui.gap()
        report(news)
        namings()
        if any(role == "combat" for _, role in news):
            sfx("hurt")
        if after:
            after(realm)

    def listed(kind):
        spent = realm.orders_left(kind) <= 0
        rows = works_lines(realm, kind, orders=not spent)
        if not rows:
            say("There is nothing to %s now." % kind, "hint")
        elif spent:
            say("This season's order to %s is given already. Next season:" % kind, "hint")
        for n, wid, head, text in rows:
            say("{key}%d{/} %s" % (n, head))
            if text:
                say(text, "hint", "   ")
        return rows

    helps = HELP + (HERO_HELP if realm.heroes else "")
    arts = sorted({str(w.get("verb") or "use") for w in realm.workings.values()})    # the words workings are done by
    if realm.workings:
        helps += " " + " ".join("{key}%s{/} hero working" % v for v in arts) + " {key}workings{/}"
    if realm.gear:
        helps += " {key}give{/} gear hero {key}gear{/}"

    def named(table, text, among=None):
        """An id of a table (heroes, sites, a site's tasks) from what was typed: the id, the name, or how either starts."""
        text = " ".join(str(text).lower().split())
        keys = [k for k in table if among is None or k in among]
        names = {k: (realm.hero_name(k) if table is realm.heroes else str(table[k].get("name") or k)).lower()
                 for k in keys}
        for k in keys:
            if text and text in (k.lower(), names[k]):
                return k
        for k in keys:
            if text and (k.lower().startswith(text) or names[k].startswith(text)
                         or any(w.startswith(text) for w in names[k].split())):
                return k
        return None

    if s["turn"] == 0 and not s.get("met"):
        s["met"] = 1
        intro = realm.spec.get("intro") or []
        for t in intro if isinstance(intro, list) else [intro]:
            say(str(t), "story")
        say(helps, "hint")
    show(ui, realm)
    queued = None                                        # an order chosen in the menu: done as if it were typed
    while not s["result"]:
        keep_screen(ui, realm)                           # (what the last order changed shows at once)
        line, queued = (queued, None) if queued is not None else (read(None), None)
        if line is None:
            return "quit"
        words = line.strip().split()
        if not words:
            show(ui, realm)
            continue
        verb, rest = words[0].lower(), words[1:]
        if verb in ("quit", "q", "exit"):
            return "quit"
        if verb in ("orders", "o", "order"):
            got = menu_over(ui, realm, orders_menu(realm, arts, bool(menu)))
            queued = got.id if got is not None and got.id and got.id != "back" else None
            continue
        if verb in ("view", "screen", "text"):
            want = verb if verb in VIEWS else (rest[0].lower() if rest else "")
            if want not in VIEWS:
                want = "text" if view_of(realm) == "screen" else "screen"
            s["view"] = want
            if want == "screen" and not isinstance(realm.spec.get("panels"), dict):
                say("This realm has no screen of its own: it is told in words.", "hint")
            elif want == "screen" and not keep_screen(ui, realm):
                say("The screen cannot be kept at the top here (the window is too small, or this is not a "
                    "terminal): it is drawn above the words instead.", "hint")
            show(ui, realm)
            continue
        if verb in ("help", "h", "?"):
            say(helps, "hint")
        elif verb in ("end", "e", "next", "n", "pass"):
            season()
            if not s["result"]:
                show(ui, realm)
        elif verb in ("build", "b", "find", "f", "learn"):
            kind = "build" if verb in ("build", "b") else "find"
            if not rest and keys():                      # what can be built, as a menu
                from . import menu as menus
                got = menu_over(ui, realm, menus.Menu(title=kind.capitalize(), items=work_items(realm, kind)))
                queued = got.id if got is not None and got.id != "back" else None
                continue
            if not rest:
                listed(kind)
                continue
            rows = works_lines(realm, kind)
            wid = rows[int(rest[0]) - 1][1] if rest[0].isdigit() and 1 <= int(rest[0]) <= len(rows) \
                else realm.find_work(" ".join(rest))
            if wid is None or realm.kind(wid) != kind:
                say("There is no such thing to %s. Try {key}%s{/} alone for the list." % (kind, kind), "error")
                continue
            done, text = realm.build(wid)
            say(text, "success" if done else "error")
            if done:
                sfx("craft")
        elif verb in ("hands", "hand") and (not rest or rest[0].lower() in ARRANGE):
            if rest:
                say(realm.arrange(rest[0].lower()))
            elif keys():
                got = menu_over(ui, realm, hands_menu(realm))
                queued = got.id if got is not None and got.id.startswith("hands ") else None
                if queued is None:
                    say(realm.hands_word(), "hint")
            else:
                tell(ui, [("table", works_rows(realm), ["Work", "Hands", "A hand brings"])], realm.fill)
                first = next((wid for wid in realm.works if realm.slots(wid)), "work")
                say(realm.hands_word() + " {key}put 2 %s{/}; {key}hands feed{/}, {key}hands guard{/}, "
                    "{key}hands even{/} set them all." % first, "hint")
        elif verb in ("put", "set", "hands") or (len(words) == 2 and (words[1].lstrip("+-").isdigit())
                                                 and realm.find_work(words[0])):
            if verb not in ("put", "set", "hands"):
                rest = [words[1], words[0]]
            nums = [w for w in rest if w.lstrip("+-").isdigit()]
            wid = realm.find_work(" ".join(w for w in rest if not w.lstrip("+-").isdigit()
                                           and w not in ("to", "on", "in")))
            if not nums or wid is None:
                say("Say how many and where: {key}put 3 fields{/}.", "error")
                continue
            n = int(nums[0])
            if nums[0][0] in "+-":
                n += s["hands"].get(wid, 0)
            done, text = realm.put(wid, n)
            say(text + " Idle: %d." % realm.idle(), "default" if done else "hint")
        elif verb in ("works", "w"):
            for k, w in realm.works.items():
                if w.get("finding") or not s["works"].get(k, 0):
                    continue
                gives = ["%s %s a hand" % (number(realm.f(t)(realm.env())), realm.label(st).lower())
                         for st, t in (w.get("yields") or {}).items()]
                hands = ", hands %d/%d" % (s["hands"].get(k, 0), realm.slots(k)) if w.get("hands") else ""
                say("{item}%s{/} x%d%s%s" % (realm.label(k), s["works"][k], hands,
                                             ": " + ", ".join(gives) if gives else ""))
            listed("build")
            listed("find")
        elif realm.workings and (verb in arts or verb == "use"):
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            mine = [k for k, w in realm.workings.items() if verb == "use" or str(w.get("verb") or "use") == verb]
            wid = named(realm.workings, " ".join(rest[1:]), mine) if hid and len(rest) > 1 else None
            if hid is None or wid is None:
                say("Say who, and what: {key}%s %s %s{/}. {key}workings{/} lists what each can do."
                    % (verb, next(iter(s.get("heroes", {})), "hero"), (mine or ["working"])[0]), "error")
                continue
            done, text = realm.work(hid, wid)
            say(text, "default" if done else "error")
        elif verb in ("workings", "arts", "art") and realm.workings:
            for text, role, indent in working_lines(realm):
                say(text, role, indent)
        elif verb == "teach" and realm.workings:
            roster = s.get("heroes", {})
            hid = named(realm.heroes, rest[0] if rest else "", roster)
            pupil = named(realm.heroes, rest[-1] if len(rest) > 2 else "", roster)
            wid = named(realm.workings, " ".join(w for w in rest[1:-1] if w != "to")) if len(rest) > 2 else None
            done, text = realm.teach(hid, wid, pupil) if hid and pupil and wid else (
                False, "Say who teaches, what, and whom: {key}teach sen ward ka{/}.")
            say(text, "success" if done else "error")
        elif verb in ("follow", "lead") and realm.following():
            hid = named(realm.heroes, next((w for w in rest if not w.isdigit()), ""), s.get("heroes", {}))
            nums = [w for w in rest if w.isdigit()]
            done, text = realm.follow(hid, int(nums[0])) if hid and nums else (
                False, "Say who, and how many: {key}follow gram 2{/}.")
            say(text + (" Idle: %d." % realm.idle() if done else ""), "default" if done else "error")
        elif verb == "give" and (realm.gear or realm.mounts):
            gid = named(realm.gear, rest[0] if rest else "") or named(realm.mounts, rest[0] if rest else "")
            hid = named(realm.heroes, rest[-1] if len(rest) > 1 else "", s.get("heroes", {}))
            done, text = realm.give(gid, hid) if gid and hid else (False, "Say what, and to whom: {key}give spear ilka{/}.")
            say(text, "default" if done else "error")
        elif verb in ("gear", "store", "armoury", "stable") and (realm.gear or realm.mounts):
            lines = ["{item}%s{/} x%d {hint}%s{/}" % (realm.label(k), n, str(realm.gear[k].get("text") or ""))
                     for k, n in s.get("store", {}).items() if n > 0]
            lines += ["{item}%s{/} x%d {hint}%s{/}" % (realm.label(k), n, str(realm.mounts[k].get("text") or "a mount, waiting"))
                      for k, n in s.get("stable", {}).items() if n > 0 and k in realm.mounts]
            for l in lines or ["{hint}Nothing is in store.{/}"]:
                say(l)
            for hid, h in s.get("heroes", {}).items():
                if h.get("gear"):
                    say("%s carries a %s." % (realm.Hero(hid), realm.label(h["gear"]).lower()), "hint")
        elif verb in ("send", "recall") and realm.heroes:
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            if hid is None:
                say("Say who, where, and what for: {key}send ilka ford scout{/}. {key}heroes{/} lists them.", "error")
                continue
            if verb == "recall" or len(rest) < 2:
                sid, tid = realm.hold, None
            else:
                seen = [k for k in realm.sites if realm.env().get("seen_" + k)]
                sid = named(realm.sites, " ".join(rest[1:]), seen)
                tid = None
                if sid is None and len(rest) > 2:        # the last word is what to do there
                    sid = named(realm.sites, " ".join(rest[1:-1]), seen)
                    tid = named(realm.tasks(sid), rest[-1]) if sid else None
                    if sid and tid is None:
                        say("There is no such thing to do at %s. {key}map{/} lists what there is." % realm.label(sid), "error")
                        continue
                if sid is None:
                    say("There is no such place. {key}map{/} lists them.", "error")
                    continue
            done, text = realm.send(hid, sid, tid)
            say(text, "default" if done else "error")
        elif verb in ("name", "rename") and realm.heroes:
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            done, text = realm.rename(hid, " ".join(rest[1:])) if hid else (False, "Say who, and the name: {key}name ilka Kara{/}.")
            say(text, "success" if done else "error")
        elif verb in ("hero", "heroes", "sheet", "who") and realm.heroes and rest and \
                named(realm.heroes, " ".join(rest), s.get("heroes", {})):
            for text, role, indent in sheet_lines(realm, named(realm.heroes, " ".join(rest), s.get("heroes", {}))):
                say(text, role, indent)
        elif verb in ("heroes", "roster", "hero") and realm.heroes:
            lines = hero_lines(realm)
            for l in lines or ["{hint}No hero stands with the hold yet.{/}"]:
                say(l)
            for hid in s.get("heroes", {}):
                bits = ["%s %s" % (k, number(realm.stat(hid, k))) for k in realm.stat_names if realm.stat(hid, k)]
                text = str(realm.heroes[hid].get("text") or "")
                n = realm.to_next(hid)
                more = " %d deed%s to the next level." % (n, "" if n == 1 else "s") if n else ""
                say("%s: %s.%s %s" % (realm.Hero(hid), ", ".join(bits) or "no strengths", more, text), "hint", "   ")
        elif verb in ("map", "m", "sites", "land") and realm.sites:
            for text, role, indent in map_lines(realm):
                say(text, role, indent)
        elif verb in ("sky", "tide", "forecast"):
            sky = realm.forecast()
            if not sky:
                say("The sky says nothing here.", "hint")
            for i, name in enumerate(sky):
                note = (realm.tides.get("notes") or {}).get(name, "")
                say("{key}%s{/}: %s%s" % (realm.season(realm.turn + i), name, (" - " + note) if note else ""))
        elif verb in ("news", "log"):
            report([(t, r) for t, r in s.get("news", [])] or [("Nothing of note last season.", "hint")])
        elif verb in ("steward", "auto"):
            n = int(rest[0]) if rest and rest[0].isdigit() else 1
            for _ in range(max(1, min(n, 400))):
                if s["result"]:
                    break
                did = [d for d in tend(realm) if not d.startswith("put")]
                say("%s. The steward %s." % (realm.date(), "orders: " + ", ".join(did) if did else "sets the hands"),
                    "hint")
                mine, realm.fighter = realm.fighter, None    # (the steward's seasons: its fights are not played out)
                try:
                    news = realm.end_season(answer)
                finally:
                    realm.fighter = mine
                report(news)
                if after:
                    after(realm)
            if not s["result"]:
                show(ui, realm)
        elif verb in ("fights", "fight") and realm.skirmish():
            want = rest[0].lower() if rest else ("play" if s.get("fights") == "auto" else "auto")
            s["fights"] = "auto" if want in ("auto", "off", "leave") else "play"
            say("Fights are %s." % ("left to those who fight them" if s["fights"] == "auto"
                                    else "played out: a stand each round"), "hint")
        elif verb in ("menu", "options", "settings") and menu:
            act = menu("menu" if verb == "menu" else "options")
            if act in ("quit", "load"):
                return act
            if act == "save" and save:
                save()
            elif act == "help":
                say(helps, "hint")
        elif verb == "save":
            if save:
                save()
            else:
                say("There is nowhere to save here.", "error")
        elif verb == "load":
            return "load"
        elif verb in ("look", "l", "status"):
            show(ui, realm)
        else:
            say("Orders: " + helps, "hint")
    if s.get("why"):
        say(s["why"], "story")
    return s["result"]


def play_scene(game, scene):
    """Play the realm of a CLIo scene, then the scene's (or the realm's) effects: won, lost (none: the
    game is won or lost), left (none: the game ends). The realm's state is kept in the game's variables,
    so a save holds it and a load goes on with it."""
    from . import conditions
    w, ui = game.world, game.ui
    rid = scene.get("realm")
    spec = (getattr(game.data, "realms", None) or {}).get(rid) or {}
    kept = w.vars.setdefault("realms", {})
    realm = Realm(spec, rid, w.seed, kept.get(rid) if isinstance(kept.get(rid), dict) else None)
    realm.outer = lambda key: game.word(key, realms=False)
    if realm.state.get("result") in ("won", "lost"):     # played to its end already: the scene is a scene again
        return "played"
    realm.state["result"] = None
    kept[rid] = realm.state
    if spec.get("music"):
        try:
            game.audio.music(spec["music"])
        except Exception:
            pass

    def read(prompt):
        try:
            return ui.prompt(prompt)
        except Exception as e:
            if e.__class__.__name__ == "QuitGame":
                return None
            raise

    def menu(word):                                      # the game's menu, or its options: what was chosen
        from . import menu as menus
        if word == "options":
            menus.show(ui, menus.options(game))
            return None
        got = menus.show(ui, menus.game_menu(game, ("save", "load", "help", "quit")))
        return got.id if got is not None else None

    def after(r):                                        # a season is a turn of the game: its triggers and quests
        while r.outbox and not game.over:
            conditions.run(r.outbox.pop(0), game)
        if not game.over:
            game.end_turn()
        if game.over and not r.state["result"]:
            r.state["result"] = "quit"

    while True:
        outcome = play(realm, ui, read, save=game.save_slot, audio=game.audio, after=after, menu=menu)
        if outcome != "load":
            break
        if getattr(game, "permadeath", False):
            game.say("There is no going back on a one-life run.", "error")
        elif game.load_slot():                           # the loaded game plays on from its own scene
            return "load"
    if game.over:
        return outcome
    stats = realm.stats()
    w.vars["realm_score"] = stats["score"]
    w.vars["seasons"] = stats["seasons"]
    if outcome == "won":
        w.flags["%s_won" % rid] = True
        end = realm.ending() or {}
        if end:
            w.flags["%s_%s" % (rid, realm.state["ending"])] = True
            w.vars["ending"] = str(end.get("name") or realm.state["ending"])
        effects = end.get("on_won") or scene.get("on_realm_won") or spec.get("on_won")
        if effects:
            conditions.run(effects, game)
        else:
            game.end_game("win", end.get("won_text") or spec.get("won_text") or "outro_win")
    elif outcome == "lost":
        effects = scene.get("on_realm_lost") or spec.get("on_lost")
        if effects:
            conditions.run(effects, game)
        else:
            game.end_game("lose", spec.get("lost_text") or "outro_lose")
    else:
        effects = scene.get("on_realm_quit")
        if effects:
            conditions.run(effects, game)
        else:
            game.over = "quit"
    if not game.over:
        game.resume_music()
    return outcome


# --------------------------------------------------------------------------- #
# Checking
# --------------------------------------------------------------------------- #
EFFECTS = ("say", "role", "stock", "people", "work", "set", "clear", "threat", "random", "game", "win", "lose",
           "if", "then", "else", "hero", "mount", "rise", "fall", "gear", "weaken", "lair", "teach", "stable")


def problems(data):
    out = []
    realms = getattr(data, "realms", None) or {}
    for rid, spec in realms.items():
        where = "realm '%s'" % rid
        if not isinstance(spec, dict):
            out.append("%s should be an object" % where)
            continue
        if "like" in spec:
            out.append("%s: is like '%s', which is no other realm (or is like it in a circle)" % (where, spec["like"]))
        r = Realm(spec, rid)
        called = set()                                   # occasions of the realm's own: {"rise": "name"}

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
            from . import panels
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
        names = r.names()
        taken = {}
        for group, keys in (("a stock", r.stocks), ("a work", r.works), ("a value", r.values),
                            ("a season", [name_of(x) for x in r.seasons]), ("a tide", [name_of(x) for x in r.levels]),
                            ("a word of the engine's", RESERVED),
                            ("a work's hands", [k + "_hands" for k in r.works])):
            for k in keys:
                if k in taken and taken[k] != group:
                    out.append("%s: '%s' is both %s and %s" % (where, k, taken[k], group))
                taken[k] = group

        def read(what, text):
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

        def amounts(what, table, known, kind="stock"):
            if table is None:
                return
            if not isinstance(table, dict):
                out.append("%s: %s should be an object of %ss and amounts" % (where, what, kind))
                return
            for k, v in table.items():
                if k not in known:
                    out.append("%s: %s names '%s', which is not a %s" % (where, what, k, kind))
                read("%s %s" % (what, k), v)

        def effects(what, effs):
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
        for key in ("win_if", "fail_if", "score"):
            if spec.get(key) is not None:
                read(key, spec[key])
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
    for sid, sc in (getattr(data, "scenes", None) or {}).items():
        if sc.get("realm") and sc["realm"] not in realms:
            out.append("scene '%s': unknown realm '%s'" % (sid, sc["realm"]))
    return out


def main(argv=None):
    import os
    import sys
    import time
    from .data import GameData
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    path = argv.pop(0)
    seeds = int(argv.pop()) if argv and argv[-1].isdigit() else 5
    data = GameData(path if os.path.isdir(path) else os.path.join("games", path))
    stood_any = True
    for rid in argv or sorted(data.realms):
        t0 = time.time()
        runs = [steward(make(data, rid, seed)).stats() for seed in range(1, seeds + 1)]
        stood = [r for r in runs if r["result"] == "won"]
        scores = sorted(r["score"] for r in runs)
        stood_any = stood_any and bool(stood)
        print("%s: stood %d of %d, score %d (the middle one; %d to %d), %d seasons at the least, "
              "threats held %d of %d (%.1fs)" % (
                  rid, len(stood), len(runs), scores[len(scores) // 2], scores[0], scores[-1],
                  min(r["seasons"] for r in runs), sum(r["held"] for r in runs),
                  sum(r["held"] + r["lost"] for r in runs), time.time() - t0))
        ends = sorted({r["ending"] for r in runs if r.get("ending")})
        if ends:
            print("   endings: " + ", ".join("%s %d" % (k, sum(1 for r in runs if r.get("ending") == k)) for k in ends))
    return 0 if stood_any else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
