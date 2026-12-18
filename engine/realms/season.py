"""The season's end, and how a realm closes."""
from __future__ import annotations

import math

from .base import as_list
from .telling import delta


class Season:
    """The season's end, and how a realm closes.: a part of a Realm."""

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
        # who a hero falls in with on the way: one at most, and none in a season something was fought
        self.meeting(news, choose)
        # what heroes came by this season is taken up, or sent to the hold
        self.settle_found(news)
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
        s["peak"] = max(s.get("peak", 0), s["people"])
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
