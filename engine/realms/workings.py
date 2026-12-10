"""Workings (what a hero does by his art), those that are learned and taught, and gear."""
from __future__ import annotations

from .base import number, whole


class Workings:
    """Workings (what a hero does by his art), those that are learned and taught, and gear.: a part of a Realm."""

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
            self.tally(hid, "taught")
            self.record(hid, "Taught %s: %s" % (self.hero_name(pupil), self.label(wid)))
            return True, " ".join(x for x, _ in news)
        return True, "%s sits with %s over %s: %d of %d seasons." % (
            self.Hero(pupil), self.hero_name(hid), self.label(wid).lower(), had[wid], need)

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
        if self.field_only(wid):                         # (a working of the fight: done from the line, in a round)
            return str(w["field"].get("where_text") or "It is done in a fight, from the line.")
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
                self.tally(hid, "workings")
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
