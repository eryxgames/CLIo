"""A fight played out: rounds of a stand against a move."""
from __future__ import annotations

from .base import EDGE, MOVES, STANDS, whole


class Fights:
    """A fight played out: a part of a Realm."""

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
        field = self.battle()
        for n in range(field["rounds"] if field else sk["rounds"] if sk else 0):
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
        if not self.fighter or not (self.skirmish() or self.battle()):
            return 1.0
        got = self.fighter(self, coming, sid, band, defence, self.moves_of(coming["id"], sid),
                           news if news is not None else [])
        return max(0.5, min(1.5, 1.0 + EDGE * float(got or 0)))
