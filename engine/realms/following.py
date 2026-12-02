"""A following: hands who leave the works to walk with a hero."""
from __future__ import annotations


class Following:
    """A following: a part of a Realm."""

    def led(self):
        """The hands who have left the works to follow a hero, all told."""
        return sum(int(h.get("hands", 0)) for h in self.state.get("heroes", {}).values())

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
                self.tally(hid, "bled")
                s["people"] = max(0, s["people"] - 1)
                news.append((self.fill(f.get("lost_text") or "One of those who followed %s does not come home."
                                       % self.hero_name(hid)), "combat"))
                self.settle_hands()
        finally:
            self._band = band
