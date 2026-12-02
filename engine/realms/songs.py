"""The songs: what is remembered of each hero when a realm ends, chosen by what he did."""
from __future__ import annotations

from .base import as_list

# What a song's ``if`` can read of the hero it is about, besides his strengths and ``level``.
SONG_NAMES = ("deeds", "fell", "served", "tasks", "failed", "won", "beaten", "hurts", "bled", "taught",
              "workings", "learned", "spears", "named", "mounted", "armed", "stood")


class Songs:
    """The songs: a part of a Realm."""

    def tally(self, hid, key, n=1):
        """One more of a thing a hero has done or had done to him (``SONG_NAMES``), for his song."""
        h = self.state.get("heroes", {}).get(hid)
        if h is not None:
            t = h.setdefault("tally", {})
            t[key] = t.get(key, 0) + n

    def song_env(self, hid):
        """What the songs read of a hero: the realm as it stands, with him as the one acting, and his
        own count. Of a hero who fell, what was kept of him when he did."""
        s = self.state
        gone = s.get("gone", {}).get(hid)
        if gone is not None:
            e = self.env()
            e.update(gone.get("env", {}))
            return e
        h = s.get("heroes", {}).get(hid)
        if h is None:
            return None
        self._band, band = [hid], self._band
        try:
            e = self.env()
        finally:
            self._band = band
        t = h.get("tally", {})
        e.update({k: float(t.get(k, 0)) for k in SONG_NAMES})
        e.update(deeds=float(h.get("deeds", 0)), fell=0.0, served=float(s["turn"] - h.get("since", 0)),
                 learned=float(len(self.knows(hid))), spears=float(h.get("hands", 0)),
                 named=1.0 if h.get("named") or h.get("name") else 0.0, mounted=1.0 if h.get("mount") else 0.0,
                 armed=1.0 if h.get("gear") else 0.0, stood=1.0 if s.get("result") == "won" else 0.0)
        return e

    def keep(self, hid):
        """A hero is about to fall: what the songs will want of him is kept."""
        e = self.song_env(hid)
        if e is None or not self.spec.get("songs"):
            return
        own = {k: e[k] for k in SONG_NAMES + ("level",) + tuple(self.stat_names) if k in e}
        own["fell"] = 1.0
        self.state.setdefault("gone", {})[hid] = {"name": self.hero_name(hid), "title": self.title(hid) or "",
                                                  "when": self.date(), "env": own}

    def songs(self):
        """A line for every hero the realm had, the living and then the fallen: ``(name, title, line,
        fell)``. A hero's line is the first of the realm's ``songs`` whose ``if`` holds of him (none
        holds: he has no line, and is left out)."""
        s = self.state
        lines = [x for x in as_list(self.spec.get("songs")) if isinstance(x, dict)]
        out = []
        if not lines:
            return out
        for hid in list(s.get("heroes", {})) + [h for h in s.get("fallen", []) if h in s.get("gone", {})]:
            if hid not in self.heroes:
                continue
            e = self.song_env(hid)
            fell = hid in s.get("gone", {})
            name = s["gone"][hid]["name"] if fell else self.hero_name(hid)
            title = s["gone"][hid]["title"] if fell else (self.title(hid) or "")
            for line in lines:
                only = as_list(line.get("of"))
                if only and hid not in only:
                    continue
                if "if" in line and not self.f(line["if"])(e):
                    continue
                self._band, band = [hid], self._band
                try:
                    text = self.fill(str(line.get("say") or "")).replace("{who}", name).replace("{Who}", name)
                finally:
                    self._band = band
                out.append((name, title, text, fell))
                break
        return out
