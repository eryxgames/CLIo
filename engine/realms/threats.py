"""Threats: sighted, walking the roads, met on them, and at the wall."""
from __future__ import annotations

from .base import whole


class Threats:
    """Threats: a part of a Realm."""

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
        s["clash"] = s["turn"]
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
                    self.tally(hid, "won")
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
            self.tally(hid, "beaten")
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

    def threat_scale(self, e=None):
        """What every threat's strength is multiplied by as it is sighted: the realm's ``threat_scale``
        (a formula; 1). A game with levels of difficulty reads one of their numbers here."""
        if self.spec.get("threat_scale") is None:
            return 1.0
        return max(0.0, float(self.f(self.spec["threat_scale"])(e if e is not None else self.env())))

    def sight(self, tid, news, e):
        t = self.threats.get(tid)
        s = self.state
        if not t or any(c["id"] == tid for c in s["coming"]):
            return
        strength = max(1, int(round(self.f(t.get("strength", 1))(e) * self.threat_scale(e))))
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

    def arrive(self, coming, news):
        s = self.state
        tid = coming["id"]
        t = self.threats[tid]
        s["clash"] = s["turn"]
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
