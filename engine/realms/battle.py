"""A fight on a field: lanes, a line and a reserve, captains, and an enemy that masses and feints."""
from __future__ import annotations

from .base import MOVES, whole

# What a realm's "battle" may say, and what holds when it does not.
BATTLE = {"rounds": 3,          # rounds fought
          "reserve": 0.4,       # the part of the defence held back, sent to one lane each round
          "mass": 0.56,         # the part of the enemy on the lane it strikes (the rest is spread)
          "captain": "0.15 + 0.05 * level",  # what a hero adds to the lane he stands in (a part of it)
          "scout": 0,           # the chance a feint is seen through (a formula)
          "cut": 0.4,           # what the realm's art takes off the enemy in one lane, once a fight
          "breach": 0.25,       # what a lane lost costs the line there, for the rounds to come
          "attrition": 0.08,    # what a lane won costs the enemy, for the rounds to come
          "margin": 0.1,        # within this of even, a lane is held: neither won nor lost
          "weight": 0.05}       # what each lane won (or lost) is worth to the whole defence
LANES = ("left", "centre", "right")


class Battles:
    """A fight on a field: a part of a Realm."""

    def battle(self):
        """The realm's fights as they are fought on a field: None unless it has ``"battle"`` - then its
        numbers (``BATTLE``), its ``lanes`` (ids and names) and its words."""
        spec = self.spec.get("battle")
        if not spec:
            return None
        spec = spec if isinstance(spec, dict) else {}
        out = dict(BATTLE)
        out.update({k: spec[k] for k in BATTLE if k in spec})
        lanes = spec.get("lanes")
        if isinstance(lanes, dict) and len(lanes) >= 2:
            out["lanes"] = {str(k): str((v.get("name") if isinstance(v, dict) else v) or k) for k, v in lanes.items()}
        elif isinstance(lanes, list) and len(lanes) >= 2:
            out["lanes"] = {"lane%d" % (n + 1): str(v) for n, v in enumerate(lanes)}
        else:
            out["lanes"] = {k: "the " + k for k in LANES}
        away = spec.get("lanes_away")                    # the lanes of a fight away from the hold, where they differ
        if isinstance(away, dict) and len(away) >= 2:
            out["lanes_away"] = {str(k): str((v.get("name") if isinstance(v, dict) else v) or k) for k, v in away.items()}
        elif isinstance(away, list) and len(away) >= 2:
            out["lanes_away"] = {"lane%d" % (n + 1): str(v) for n, v in enumerate(away)}
        else:
            out["lanes_away"] = out["lanes"]
        out["rounds"] = max(1, min(6, whole(out["rounds"], 3)))
        sk = self.spec.get("skirmish") if isinstance(self.spec.get("skirmish"), dict) else {}
        art = spec.get("art") if isinstance(spec.get("art"), dict) else sk.get("art") if isinstance(sk.get("art"), dict) else None
        out["art"] = art
        out["moves"] = {k: dict(v, **((spec.get("moves") or sk.get("moves") or {}).get(k) or {})) for k, v in MOVES.items()}
        for k in ("lead", "leave", "reserve_name", "line_name"):
            out[k] = str(spec.get(k) or sk.get(k) or "")
        return out

    def _of(self, text, band):
        """A formula of the battle's, read with a band (or those at home) as the ones acting."""
        self._band, was = (list(band) if band is not None else None), self._band
        try:
            return float(self.f(text)(self.env()))
        finally:
            self._band = was

    def battle_open(self, coming, sid, band, defence):
        """A fight about to be fought on the field: the lanes, the line along them, the reserve, the
        captains (the band; at the hold, the heroes at home) each in a lane, and the enemy's rounds."""
        spec = self.battle()
        names = spec["lanes_away"] if band else spec["lanes"]
        lanes = list(names)
        share = max(0.0, min(0.9, float(spec["reserve"])))
        heroes = list(band) if band else [h for h in (self.standing(self.hold) if self.hold else [])
                                           if not self.state["heroes"][h]["hurt"]]
        art = spec["art"]
        return {"id": coming["id"], "site": sid, "band": list(band) if band else None, "lanes": lanes, "names": names,
                "defence": float(defence), "enemy": float(coming["strength"]),
                "line": {k: float(defence) * (1 - share) / len(lanes) for k in lanes},
                "reserve": float(defence) * share,
                "captains": {h: lanes[(n + len(lanes) // 2) % len(lanes)] for n, h in enumerate(heroes)},
                "boost": {h: max(0.0, self._of(spec["captain"], [h])) for h in heroes},
                "art": bool(art) and bool(self._of(art.get("if", 1), band)),
                "moves": self.moves_of(coming["id"], sid), "round": 0, "score": 0, "log": [], "last": {}}

    def battle_plan(self, b):
        """What the enemy does this round: how much of it comes down each lane (``true``), and how it
        looks from the wall (``seen``; a feint looks like a blow at another lane unless it is seen
        through: then ``tell`` is the lane it is really for). A threat that ``blinds`` shows nothing
        (``blind``) but what is seen through."""
        spec = self.battle()
        lanes, n = b["lanes"], b["round"]
        move = b["moves"][n] if n < len(b["moves"]) else "charge"
        s = self.state

        def spread(heavy):
            mass = max(1.0 / len(lanes), min(1.0, float(spec["mass"])))
            rest = (1 - mass) / (len(lanes) - 1)
            return {k: b["enemy"] * (mass if k == heavy else rest) for k in lanes}
        at = lanes[int(self.roll("lane", b["id"], b["site"], s["turn"], n) * len(lanes)) % len(lanes)]
        blind = bool(self.threats.get(b["id"], {}).get("blinds"))       # it cannot be seen coming: no lane shows
        seen = self.roll("scout", b["id"], b["site"], s["turn"], n) < self._of(spec["scout"], b["band"])
        if move == "brace":
            even = {k: b["enemy"] / len(lanes) for k in lanes}
            return {"move": move, "true": even, "seen": dict(even), "at": None, "tell": None, "blind": blind}
        if move == "feint":
            others = [k for k in lanes if k != at]
            show = others[int(self.roll("feint", b["id"], b["site"], s["turn"], n) * len(others)) % len(others)]
            return {"move": move, "true": spread(at), "seen": spread(show), "at": at, "tell": at if seen else None,
                    "blind": blind}
        return {"move": move, "true": spread(at), "seen": spread(at), "at": at, "tell": at if blind and seen else None,
                "blind": blind}

    def battle_stand(self, b, lane, reserve=None, art=None):
        """What the defenders have in a lane: the line there, more for each captain in it, and the
        reserve if it is sent there."""
        d = b["line"][lane] * (1 + sum(b["boost"][h] for h, at in b["captains"].items() if at == lane))
        return d + (b["reserve"] if reserve == lane else 0.0)

    def battle_round(self, b, reserve, art=None):
        """A round fought: the reserve to one lane, the realm's art (once) on another or the same. Each
        lane is won (+1), lost (-1) or held; a lane lost is breached for the rounds to come, a lane won
        thins the enemy. Returns ``{lane: (ours, theirs, +1/0/-1)}`` and keeps it as ``b["last"]``."""
        spec = self.battle()
        plan = self.battle_plan(b)
        if art is not None and not b["art"]:
            art = None
        out, won, lost = {}, 0, 0
        for lane in b["lanes"]:
            ours = self.battle_stand(b, lane, reserve)
            theirs = plan["true"][lane] * (1 - float(spec["cut"]) if art == lane else 1.0)
            theirs *= 0.95 + 0.1 * self.roll("clash", b["id"], b["site"], self.state["turn"], b["round"], lane)
            margin = float(spec["margin"])
            got = 1 if ours >= theirs * (1 + margin) else -1 if ours <= theirs * (1 - margin) else 0
            out[lane] = (ours, theirs, got)
            won += got > 0
            lost += got < 0
        for lane, (_o, _t, got) in out.items():
            if got < 0:
                b["line"][lane] *= 1 - float(spec["breach"])
        b["enemy"] *= (1 - float(spec["attrition"])) ** won
        if art is not None:
            b["art"] = False
        b["score"] += won - lost
        b["last"] = {"plan": plan, "lanes": out, "reserve": reserve, "art": art}
        b["log"].append(b["last"])
        b["round"] += 1
        return out

    def battle_over(self, b):
        return b["round"] >= self.battle()["rounds"]

    def battle_worth(self, b):
        """What the fight as fought is worth: the part the whole defence is the better or worse for it."""
        return float(self.battle()["weight"]) * b["score"]
