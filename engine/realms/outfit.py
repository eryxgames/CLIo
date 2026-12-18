"""What a hero carries and rides: said in a line, compared, taken up where it is found, put back."""
from __future__ import annotations

from .base import number


class Outfit:
    """Gear and mounts in a hero's own hands: a part of a Realm.

    A thing a hero comes by - an effect ``gear`` or ``stable`` done while he is the one acting - is
    his to take up there and then, in place of what he has, before it goes to the hold's store or
    stable: it waits in the state's ``found`` till :meth:`settle_found` asks (``offer``) or decides
    (:meth:`better`). A realm with ``"finds": false`` sends everything straight to the hold."""

    offer = None                             # offer(realm, hero, thing, news) -> True to take it up; None: by `better`

    def is_mount(self, gid):
        return gid in self.mounts and gid not in self.gear

    def outfit_says(self, gid):
        """What a thing gives, in a few words: "might +2, kha +1"; a mount's ground: "flat, scarp"."""
        if gid is None:
            return ""
        if self.is_mount(gid):
            ground = self.mounts[gid].get("ground")
            return ", ".join(str(g) for g in ground) if isinstance(ground, list) and ground else "every ground"
        g = self.gear.get(gid) or {}
        bits = ["%s +%s" % (name, number(g[name])) for name in self.stat_names
                if isinstance(g.get(name), (int, float)) and not isinstance(g.get(name), bool) and g[name]]
        return ", ".join(bits) + ((", " if bits else "") + "wears out" if g.get("wear") else "")

    def outfit_worth(self, gid):
        """A number to compare two things of a kind by: what a piece of gear adds, in all; the grounds a mount knows."""
        if gid is None:
            return 0.0
        if self.is_mount(gid):
            ground = self.mounts[gid].get("ground")
            return float(len(ground)) if isinstance(ground, list) and ground else 9.0
        g = self.gear.get(gid) or {}
        return float(sum(g[name] for name in self.stat_names
                         if isinstance(g.get(name), (int, float)) and not isinstance(g.get(name), bool)))

    def has_of(self, hid, gid):
        """What the hero has now of the kind of ``gid``: the gear he carries, or the mount he rides."""
        h = self.state.get("heroes", {}).get(hid) or {}
        return h.get("mount" if self.is_mount(gid) else "gear")

    def better(self, hid, gid):
        """Whether a hero left to himself would take a thing up: he has none of the kind, or it is worth more."""
        has = self.has_of(hid, gid)
        return has != gid and self.outfit_worth(gid) > self.outfit_worth(has)

    def pool_word(self, gid):
        home = (" at %s" % self.label(self.hold)) if self.hold else ""
        return ("the stable" if self.is_mount(gid) else "the store") + home

    def to_pool(self, gid, n=1):
        key = "stable" if self.is_mount(gid) else "store"
        pool = self.state.setdefault(key, {})
        pool[gid] = max(0, pool.get(gid, 0) + n)

    def find(self, gid, n=1):
        """``n`` of a thing come by: one is the acting hero's to take up (it waits in ``found``), the rest
        - or all, with nobody acting, a loss, or ``"finds": false`` - go to the hold."""
        s = self.state
        hid = (self._band or [None])[0]
        if n > 0 and hid in s.get("heroes", {}) and self.spec.get("finds") is not False:
            s.setdefault("found", []).append([hid, gid])
            n -= 1
        self.to_pool(gid, n)

    def settle_found(self, news=None, offer=None):
        """What heroes came by is taken up or sent to the hold: ``offer(realm, hero, thing, news)`` says which
        (none: :meth:`better`). What a hero had goes to the hold in its place."""
        s = self.state
        news = news if news is not None else []
        offer = offer if offer is not None else self.offer
        for hid, gid in s.pop("found", None) or []:
            h = s.get("heroes", {}).get(hid)
            if h is None or (gid not in self.gear and gid not in self.mounts):
                if gid in self.gear or gid in self.mounts:
                    self.to_pool(gid)
                continue
            slot, has = ("mount" if self.is_mount(gid) else "gear"), self.has_of(hid, gid)
            take = has != gid and bool(offer(self, hid, gid, news) if offer else self.better(hid, gid))
            if not take:
                self.to_pool(gid)
                news.append(("The %s goes to %s." % (self.label(gid).lower(), self.pool_word(gid)), "hint"))
                continue
            if has:
                self.to_pool(has)
            h[slot] = gid
            verb = "rides" if slot == "mount" else "carries"
            news.append(("%s %s the %s now%s." % (self.Hero(hid), verb, self.label(gid).lower(),
                                                  ("; the %s goes to %s" % (self.label(has).lower(), self.pool_word(has))) if has else ""),
                         "success"))
        return news

    def stow(self, hid, what="gear"):
        """A hero at the hold puts back what he carries (``gear``) or rides (``mount``). ``(done, what to say)``."""
        s = self.state
        h = s.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        slot = "mount" if what in ("mount", "ride") else "gear"
        has = h.get(slot)
        if not has:
            return False, "%s %s nothing." % (self.Hero(hid), "rides" if slot == "mount" else "carries")
        if self.hold and (h["at"] != self.hold or h["path"]):
            return False, "%s is not at %s." % (self.Hero(hid), self.label(self.hold))
        self.to_pool(has)
        h[slot] = None
        return True, "%s puts the %s back in %s." % (self.Hero(hid), self.label(has).lower(), self.pool_word(has))
