"""Heroes: how they rise from the people, their names, strengths, levels, deeds and falls."""
from __future__ import annotations

from .base import TOP, TRAIN, as_list, number, whole
from .telling import strip_marks


class Heroes:
    """Heroes: a part of a Realm."""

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
        self.keep(hid)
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
        self.tally(hid, "hurts")
        h.update(at=self.hold or h["at"], path=[], left=0, task=None, work=0, hurt=max(1, seasons))
