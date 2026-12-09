"""Meetings on the way: who a hero falls in with on a road or at a far site - a peddler, a master, a drover."""
from __future__ import annotations

from .base import as_list


class Meetings:
    """Meetings on the way: a part of a Realm."""

    def meetings(self):
        table = self.spec.get("meetings")
        return table if isinstance(table, dict) else {}

    def abroad(self, hid):
        """Where a hero is, for a meeting: ``"road"`` if he walked this season, ``"site"`` if he stands or
        works away from the hold, None at home or mending."""
        s = self.state
        h = s.get("heroes", {}).get(hid)
        if h is None or h["hurt"]:
            return None
        if h["path"] or h.get("moved") == s["turn"]:
            return "road"
        return "site" if self.hold and h["at"] != self.hold else None

    def meeting(self, news, choose=None):
        """At most one meeting a season (the realm's ``meetings_a_season``), and none in a season when
        something was fought: the first of the realm's ``meetings`` that falls to a hero who is abroad
        (``on``: ``road``, ``site`` or ``any``; ``ground``: the kinds of road; ``if`` and ``chance``, read
        with him as the one acting; ``once``; ``once_each``: once to each hero). Its ``text`` is told, its
        ``do`` done, and one of its ``choices`` taken, as an event's are - by him. Returns its id, or None."""
        s = self.state
        table = self.meetings()
        most = int(self.spec.get("meetings_a_season", 1))
        if not table or s["result"] or s.get("clash") == s["turn"] or most < 1:
            return None
        roster = list(s.get("heroes", {}))
        roster = roster[s["turn"] % len(roster):] + roster[:s["turn"] % len(roster)] if roster else []
        met = 0
        first = None
        for hid in roster:
            where = self.abroad(hid)
            if where is None:
                continue
            h = s["heroes"][hid]
            ground = None
            if h["path"] and h["at"] in self.roads and h["path"][0] in self.roads[h["at"]]:
                ground = self.roads[h["at"]][h["path"][0]][1]
            for mid, m in table.items():
                if not isinstance(m, dict) or str(m.get("on") or "road") not in (where, "any"):
                    continue
                if (m.get("once") and mid in s.get("met_with", [])) or \
                        (m.get("once_each") and mid in h.get("met_with", [])):
                    continue
                if "ground" in m and where == "road" and ground is not None and ground not in as_list(m["ground"]):
                    continue
                self._band, was = [hid], self._band
                try:
                    e = self.env()
                    if "if" in m and not self.f(m["if"])(e):
                        continue
                    if self.roll("meeting", mid, hid, s["turn"]) >= self.f(m.get("chance", 0.1))(e):
                        continue
                    s.setdefault("met_with", []).append(mid) if mid not in s.get("met_with", []) else None
                    h.setdefault("met_with", []).append(mid) if mid not in h.get("met_with", []) else None
                    if m.get("text"):
                        news.append((self.fill(str(m["text"])), str(m.get("role", "story"))))
                    self.do(m.get("do"), news)
                    options = []
                    for c in as_list(m.get("choices")):
                        if isinstance(c, dict) and ("if" not in c or self.f(c["if"])(self.env())):
                            options.append(dict(c, text=self.fill(str(c.get("text", "...")))))
                    if options and not s["result"]:
                        pick = choose(self, m, options, news) if choose else 0
                        pick = options[pick if isinstance(pick, int) and 0 <= pick < len(options) else 0]
                        if pick.get("say"):
                            news.append((self.fill(str(pick["say"])), str(pick.get("role", "story"))))
                        self.do(pick.get("do"), news)
                    self.record(hid, "Met %s" % str(m.get("name") or mid).lower())
                finally:
                    self._band = was
                met += 1
                first = first or mid
                break
            if met >= most:
                break
        return first
