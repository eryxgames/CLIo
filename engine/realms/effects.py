"""Effects: what an event, a task, a working or a work does to a realm."""
from __future__ import annotations

from .base import as_list, number


class Effects:
    """Effects: a part of a Realm."""

    def do(self, effects, news):
        """Run effects (a dict, or a list of them); what they say goes onto ``news`` as ``(text, role)``."""
        s = self.state
        for eff in as_list(effects):
            if not isinstance(eff, dict) or s["result"]:
                continue
            if "if" in eff and ("then" in eff or "else" in eff):
                self.do(eff.get("then") if self.f(eff["if"])(self.env()) else eff.get("else"), news)
                continue
            for key, val in eff.items():
                if key == "say":
                    news.append((self.fill(val), str(eff.get("role", "default"))))
                elif key == "stock" and isinstance(val, dict):
                    e = self.env()
                    for k, amount in val.items():
                        if k in s["stocks"]:
                            lo, hi = self.bounds(k, e)
                            v = s["stocks"][k] + self.f(amount)(e)
                            s["stocks"][k] = max(lo, v if hi is None else min(hi, v))
                elif key == "people":
                    self.lose_people(-int(round(self.f(val)(self.env()))))
                elif key == "work" and isinstance(val, dict):
                    for k, amount in val.items():
                        if k in s["works"]:
                            s["works"][k] = max(0, s["works"][k] + int(round(self.f(amount)(self.env()))))
                    self.settle_hands()
                elif key == "set":
                    for name in as_list(val):
                        if name not in s["flags"]:
                            s["flags"].append(str(name))
                elif key == "clear":
                    s["flags"] = [x for x in s["flags"] if x not in as_list(val)]
                elif key == "threat":
                    for tid in as_list(val):
                        self.sight(tid, news, self.env())
                elif key == "rise":
                    for name in as_list(val):
                        self.occasion(str(name), None, news)
                elif key == "gear" and isinstance(val, dict):
                    for gid, n in val.items():
                        if gid in self.gear:             # (one is the acting hero's to take up first: outfit.py)
                            n = int(round(self.f(n)(self.env())))
                            self.find(gid, n) if n > 0 else self.to_pool(gid, n)
                elif key == "equip":                     # a thing put straight into the hands of who is acting
                    hid = (self._band or [None])[0]
                    h = s.get("heroes", {}).get(hid)
                    gid = str(val)
                    if h is not None and gid in self.gear:
                        if h.get("gear"):
                            store = s.setdefault("store", {})
                            store[h["gear"]] = store.get(h["gear"], 0) + 1
                        h["gear"] = gid
                elif key == "grow":                      # a strength of who is acting grows: taught, not practised
                    hid = (self._band or [None])[0]
                    h = s.get("heroes", {}).get(hid)
                    for name, n in (val.items() if isinstance(val, dict) else [(str(val), 1)]):
                        if h is not None and name in self.stat_names:
                            grown = h.setdefault("grown", {})
                            grown[name] = grown.get(name, 0) + int(round(self.f(n)(self.env())))
                            news.append(("%s's %s grows: %s." % (self.Hero(hid), name, number(self.stat(hid, name))),
                                         "success"))
                elif key == "stable" and isinstance(val, dict):
                    for mid, n in val.items():
                        if mid in self.mounts:
                            n = int(round(self.f(n)(self.env())))
                            self.find(mid, n) if n > 0 else self.to_pool(mid, n)
                elif key == "teach":                     # a working learned: by who is at it, or by who is named
                    pairs = val.items() if isinstance(val, dict) else [("who", val)]
                    for hid, wids in pairs:
                        hid = (self._band or [None])[0] if hid == "who" else hid
                        for wid in as_list(wids):
                            self.learn(hid, wid, news)
                elif key == "weaken":                    # what is on its way to the hold is the less for it
                    by = self.f(val.get("by", 0) if isinstance(val, dict) else val)(self.env())
                    only = as_list(val.get("threat")) if isinstance(val, dict) else []
                    for c in s["coming"]:
                        if not only or c["id"] in only:
                            c["strength"] = max(0.0, round(c["strength"] - by, 2))
                elif key == "lair" and isinstance(val, dict):
                    for sid, n in val.items():
                        spec = self.sites.get(sid, {}).get("lair")
                        if isinstance(spec, dict):
                            now = max(0.0, min(float(spec.get("max", 99)), self.lair(sid) + self.f(n)(self.env())))
                            s["sites"].setdefault(sid, {})["lair"] = round(now, 3)
                elif key == "fall":
                    for hid in as_list(val):
                        self.fall((self._band or [None])[0] if hid == "who" else hid, news)
                elif key == "hero":
                    for hid in as_list(val):
                        if hid in self.heroes and hid not in s.setdefault("heroes", {}) and hid not in s.get("fallen", []):
                            s["heroes"][hid] = self.new_hero(hid)
                elif key == "mount" and isinstance(val, dict):
                    for hid, mount in val.items():
                        hid = (self._band or [None])[0] if hid == "who" else hid
                        if hid in s.get("heroes", {}) and (mount in self.mounts or not mount):
                            s["heroes"][hid]["mount"] = mount or None
                elif key == "random":
                    branches = as_list(val)
                    if branches:
                        self.do(branches[int(self.roll("random", s["turn"], len(news), repr(val)[:40]) * len(branches))
                                         % len(branches)], news)
                elif key == "game":
                    self.outbox.append(val)
                elif key in ("win", "lose"):
                    s["result"] = "won" if key == "win" else "lost"
                    s["why"] = str(val) if isinstance(val, str) else ""
