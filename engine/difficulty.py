"""How hard a game is: its named levels, from the easiest to the hardest.

A game that wants them lists them in game.json. The names are the game's own (easy, normal, hard;
recruit, soldier, commander); what rises with them is the game's too::

    "difficulty": {
        "name": "Rank",                                  what the game calls it ("Difficulty")
        "prompt": "At what rank?",
        "default": "soldier",                            the level the game is written at (else the middle one)
        "values": {"threat": 1, "harvest": 1},           its numbers, as they are at the default
        "levels": {
            "recruit":   {"name": "Recruit", "description": "...", "values": {"threat": 0.8}, "score": 0.75},
            "soldier":   {"name": "Soldier", "description": "..."},
            "commander": {"name": "Commander", "description": "...", "values": {"threat": 1.3, "harvest": 0.9},
                          "score": 1.5, "flags": ["no_hints"], "on_start": [...],
                          "change": {"realms": {"hold": {"stocks": {"food": {"start": 12}}}}}}
        }
    }

``"levels": ["easy", "normal", "hard"]`` is enough for a game that only reads ``harder``.

What a level gives a game, whatever kind of game it is:

* ``values``: numbers by name. Each is a variable of the game (conditions and texts read it) and a
  name every formula of a realm can read.
* ``harder``: how many levels above the default it is (-1, 0, 1...), and ``difficulty``: the
  level's id as a variable (its place from 1 in a realm's formulas); the flag ``difficulty_ID``.
* ``flags``: flags set when the game begins; ``on_start``: effects run then, after the game's own.
* ``change``: the game's own data as it is at this level, laid over what its files say: any of
  :data:`PLAYED` (read when a scene begins to play, so a load brings them back) and of
  :data:`WORLD` (the world a new game starts from).
* ``score``: what the game's score is multiplied by.
* ``after``: a level (or a list of them) a game must have been **won** at before this one is shown
  to be picked; ``after_played``: the same for a game played to its end, won or lost. What has
  been finished is kept beside the saved games (:data:`FILE`), not in them: it outlasts every game.
  ``opened``: the line said when a finished game opens it.
* ``text``: the line said when it is picked.

This module knows the levels; :class:`engine.game.Game` asks which and sets it, and
:meth:`engine.data.GameData.at_difficulty` lays a level's ``change`` over the game's tables.
"""
from __future__ import annotations

import copy
import json
import os

FILE = "progress.dat"                                    # what the player has finished, beside the saved games
PLAYED = ("realms", "levels", "stages", "skirmishes", "sims", "cards", "monsters", "weapons")
WORLD = ("scenes", "items", "characters")
OWN = ("harder", "difficulty")                           # the names every level gives


def merged(under, over):
    """``over`` laid on ``under``: objects go into each other, anything else replaces. Neither is touched."""
    if isinstance(under, dict) and isinstance(over, dict):
        out = dict(under)
        for k, v in over.items():
            out[k] = merged(under[k], v) if k in under else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Difficulty:
    """The levels of a game, read from its ``"difficulty"``. False when it has none."""

    def __init__(self, cfg=None):
        cfg = cfg if isinstance(cfg, dict) else ({"levels": cfg} if isinstance(cfg, list) else {})
        self.cfg = cfg
        raw = cfg.get("levels")
        if isinstance(raw, list):
            raw = {str(k): {} for k in raw if isinstance(k, str)}
        self.levels = {str(k): (v if isinstance(v, dict) else {}) for k, v in (raw if isinstance(raw, dict) else {}).items()}
        self.ids = list(self.levels)
        d = cfg.get("default")
        self.default = d if d in self.levels else (self.ids[(len(self.ids) - 1) // 2] if self.ids else None)
        self.label = str(cfg.get("name") or "Difficulty")
        self.prompt = str(cfg.get("prompt") or "How hard?")

    def __bool__(self):
        return bool(self.ids)

    def has(self, lid):
        return lid in self.levels

    def spec(self, lid):
        return self.levels.get(lid) or {}

    def name(self, lid):
        return str(self.spec(lid).get("name") or str(lid).replace("_", " ").capitalize())

    def about(self, lid):
        return str(self.spec(lid).get("description") or "")

    def rank(self, lid):
        """Its place among the levels, from 1 (the easiest); 0 if it is none of them."""
        return self.ids.index(lid) + 1 if lid in self.levels else 0

    def harder(self, lid):
        """How many levels above the default: 0 there, -1 one below it."""
        return self.rank(lid) - self.rank(self.default) if lid in self.levels else 0

    def names(self):
        """Every name of a value any level sets."""
        out = {k for k in (self.cfg.get("values") or {})} if isinstance(self.cfg.get("values"), dict) else set()
        for spec in self.levels.values():
            if isinstance(spec.get("values"), dict):
                out |= set(spec["values"])
        return out

    def values(self, lid):
        """The level's numbers by name: the default's, and over them its own."""
        out = {}
        for table in (self.cfg.get("values"), self.spec(self.default).get("values"), self.spec(lid).get("values")):
            if isinstance(table, dict):
                out.update({str(k): v for k, v in table.items() if number(v)})
        return out

    def score(self, lid):
        s = self.spec(lid).get("score")
        return float(s) if number(s) and s > 0 else 1.0

    def flags(self, lid):
        f = self.spec(lid).get("flags") or []
        return [str(x) for x in ([f] if isinstance(f, str) else f)]

    def change(self, lid):
        c = self.spec(lid).get("change")
        return c if isinstance(c, dict) else {}

    def needs(self, lid):
        """What must be finished before a level is shown: ``(won at these, played to the end at these)``."""
        spec = self.spec(lid)

        def ids(key):
            v = spec.get(key)
            return [str(x) for x in ([v] if isinstance(v, str) else v if isinstance(v, list) else [])]
        return ids("after"), ids("after_played")

    def open(self, lid, done=None):
        """Whether a level may be picked, by what has been finished (:func:`finished`)."""
        if lid not in self.levels:
            return False
        done = done or {}
        won, played = self.needs(lid)
        return all(k in (done.get("won") or []) for k in won) and all(k in (done.get("played") or []) for k in played)

    def open_ids(self, done=None):
        return [k for k in self.ids if self.open(k, done)]

    def given(self, lid):
        """What a part of the engine that keeps its own state is handed: plain data, fit for a save."""
        if lid not in self.levels:
            return None
        return {"id": lid, "name": self.name(lid), "label": self.label, "rank": self.rank(lid),
                "harder": self.harder(lid), "values": self.values(lid), "score": self.score(lid)}


def of(config):
    """The levels of a game by its game.json (or its GameData)."""
    config = getattr(config, "config", config)
    return Difficulty((config or {}).get("difficulty") if isinstance(config, dict) else None)


def finished(folder):
    """What has been finished in a game, by the file beside its saves: ``{"won": [ids], "played": [ids]}``."""
    out = {"won": [], "played": []}
    try:
        with open(os.path.join(folder, FILE), "r", encoding="utf-8") as f:
            blob = json.load(f)
        got = blob.get("difficulty") if isinstance(blob, dict) else None
        for key in out:
            out[key] = [str(x) for x in (got or {}).get(key, []) if isinstance(x, str)]
    except (OSError, ValueError, AttributeError):
        pass
    return out


def finish(folder, levels, lid, won):
    """A game at a level is over: kept. Returns the levels this opens (ids), in their order."""
    if not levels or not levels.has(lid):
        return []
    done = finished(folder)
    before = levels.open_ids(done)
    for key in (("played", "won") if won else ("played",)):
        if lid not in done[key]:
            done[key].append(lid)
    try:
        path = os.path.join(folder, FILE)
        blob = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                blob = json.load(f)
        except (OSError, ValueError):
            pass
        blob = blob if isinstance(blob, dict) else {}
        blob["difficulty"] = done
        os.makedirs(folder, exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(blob, f, indent=1)
        os.replace(path + ".tmp", path)
    except OSError:
        return []
    return [k for k in levels.open_ids(done) if k not in before]


def problems(data):
    """What is wrong with a game's ``"difficulty"``, in words its author can act on."""
    cfg = (getattr(data, "config", None) or {}).get("difficulty")
    if cfg is None:
        return []
    out = []
    if not isinstance(cfg, (dict, list)):
        return ["difficulty: should be an object with \"levels\" (or a list of their names)"]
    d = Difficulty(cfg)
    raw = cfg.get("levels") if isinstance(cfg, dict) else cfg
    if not d.ids:
        return ["difficulty: it has no levels (an object of {id: {name, description, values...}}, easiest first)"]
    if isinstance(raw, dict):
        for lid, spec in raw.items():
            if not isinstance(spec, dict):
                out.append("difficulty level '%s': should be an object" % lid)
    if not isinstance(cfg, dict):
        return out
    if cfg.get("default") is not None and cfg["default"] not in d.levels:
        out.append("difficulty: its default '%s' is none of its levels (%s)" % (cfg["default"], ", ".join(d.ids)))
    top = cfg.get("values")
    if top is not None and not isinstance(top, dict):
        out.append("difficulty: values should be an object of names and numbers")
        top = None
    for k, v in (top or {}).items():
        if not number(v):
            out.append("difficulty: the value '%s' is not a number" % k)
    based = set(top or {}) | set(d.spec(d.default).get("values") or {} if isinstance(d.spec(d.default).get("values"), dict) else {})
    for k in sorted(d.names()):
        if k in OWN:
            out.append("difficulty: '%s' is the engine's own name; a value needs another" % k)
    for lid, spec in d.levels.items():
        where = "difficulty level '%s'" % lid
        vals = spec.get("values")
        if vals is not None and not isinstance(vals, dict):
            out.append("%s: values should be an object of names and numbers" % where)
            vals = None
        for k, v in (vals or {}).items():
            if not number(v):
                out.append("%s: the value '%s' is not a number" % (where, k))
            elif k not in based:
                out.append("%s: sets '%s', which has no number at the other levels (give it in difficulty values)" % (where, k))
        if spec.get("score") is not None and not (number(spec["score"]) and spec["score"] > 0):
            out.append("%s: score should be a number above 0 (what the score is multiplied by)" % where)
        if spec.get("flags") is not None and not (isinstance(spec["flags"], str) or (
                isinstance(spec["flags"], list) and all(isinstance(x, str) for x in spec["flags"]))):
            out.append("%s: flags should be a name or a list of names" % where)
        if spec.get("on_start") is not None and not isinstance(spec["on_start"], (list, dict)):
            out.append("%s: on_start should be a list of effects" % where)
        for key in ("after", "after_played"):
            v = spec.get(key)
            if v is None:
                continue
            ids = [v] if isinstance(v, str) else v if isinstance(v, list) else None
            if ids is None or not all(isinstance(x, str) for x in ids):
                out.append("%s: %s should be a level's id, or a list of them" % (where, key))
                continue
            for x in ids:
                if x not in d.levels:
                    out.append("%s: %s names '%s', which is none of the levels (%s)" % (where, key, x, ", ".join(d.ids)))
                elif x == lid:
                    out.append("%s: %s names itself: it could never be opened" % (where, key))
        change = spec.get("change")
        if change is None:
            continue
        if not isinstance(change, dict):
            out.append("%s: change should be an object of the game's tables (%s)" % (where, ", ".join(PLAYED + WORLD)))
            continue
        for table, patch in change.items():
            if table not in PLAYED + WORLD:
                out.append("%s: change cannot reach '%s' (it can: %s)" % (where, table, ", ".join(PLAYED + WORLD)))
                continue
            if not isinstance(patch, dict):
                out.append("%s: change %s should be an object of ids" % (where, table))
                continue
            plain = getattr(data, "plain", lambda t: getattr(data, t, None))(table)
            for key in patch:
                if isinstance(plain, dict) and key not in plain:
                    out.append("%s: change %s names '%s', which the game has not" % (where, table, key))
    if d.default and not d.open(d.default):
        out.append("difficulty: its default '%s' waits on another level (after): nothing could be picked first" % d.default)
    for mid, mode in ((getattr(data, "config", None) or {}).get("modes") or {}).items():
        fixed = mode.get("difficulty") if isinstance(mode, dict) else None
        if fixed not in (None, False, True) and fixed not in d.levels:
            out.append("mode '%s': its difficulty '%s' is none of the levels (%s)" % (mid, fixed, ", ".join(d.ids)))
    return out


def problems_at_levels(data, check):
    """``check(data)`` (a list of problems) run again with each level's ``change`` laid on, for what
    only a level breaks: those problems, said of the level. The data is left as it was."""
    d = of(data)
    was = getattr(data, "difficulty_now", None)
    out = []
    try:
        plain = None
        for lid in d.ids:
            if not any(t in PLAYED for t in d.change(lid)):
                continue
            if plain is None:
                data.at_difficulty(None)
                plain = set(check(data))
            data.at_difficulty(lid)
            out += ["at difficulty '%s': %s" % (lid, p) for p in check(data) if p not in plain]
    finally:
        data.at_difficulty(was)
    return out
