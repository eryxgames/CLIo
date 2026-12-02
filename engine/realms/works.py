"""Works and the hands at them: what can be built or learned, what it costs, who is idle."""
from __future__ import annotations

import math

from .base import number


class Works:
    """Works and the hands at them: a part of a Realm."""

    def slots(self, wid):
        return self.state["works"].get(wid, 0) * int(self.works[wid].get("hands", 0))

    def idle(self):
        return self.state["people"] - sum(self.state["hands"].values()) - self.led()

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
