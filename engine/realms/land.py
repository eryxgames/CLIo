"""Sites and the roads between them: lairs, routes, tasks, heroes sent out and coming home."""
from __future__ import annotations

from .base import as_list, whole


class Land:
    """Sites and the roads between them: a part of a Realm."""

    def lair(self, sid):
        """How strong a site's lair has grown (0 where there is none)."""
        spec = self.sites.get(sid, {}).get("lair")
        if not isinstance(spec, dict):
            return 0.0
        return float(self.state.get("sites", {}).get(sid, {}).get("lair", spec.get("start", 0)))

    def grow_lairs(self, news):
        """A season for the lairs: each grows by its ``grows`` (a formula), from nothing up to its ``max``."""
        e = self.env()
        for sid, site in self.sites.items():
            spec = site.get("lair")
            if isinstance(spec, dict):
                was = self.lair(sid)
                now = max(0.0, min(float(spec.get("max", 99)), was + self.f(spec.get("grows", 0))(e)))
                self.state["sites"].setdefault(sid, {})["lair"] = round(now, 3)
                step = max(1, whole(spec.get("every"), 1))   # told each time it passes so many more
                if int(now) // step > int(was) // step and spec.get("grow_text") and e.get("seen_" + sid):
                    news.append((self.fill(spec["grow_text"]), "warning"))

    def retake(self, news):
        """Heroes standing at a site something holds fight it for the place, as they would meet it on a road."""
        s = self.state
        for sid in list(self.sites):
            held = s.get("sites", {}).get(sid, {}).get("held")
            if held and self.standing(sid) and not s["result"]:
                if self.meet({"id": held["id"], "strength": held["strength"]}, sid, news):
                    s["sites"][sid].pop("held", None)
                    self.do(self.threats.get(held["id"], {}).get("on_retaken"), news)

    def standing(self, sid):
        """The heroes at a site: there, fit, and not on their way somewhere else."""
        return [hid for hid, h in self.state.get("heroes", {}).items()
                if h["at"] == sid and not h["path"] and not h["hurt"]]

    def leg(self, a, b, hid=None):
        """Seasons from a site to the next along their road: half (rounded up) on ground a hero's mount knows."""
        seasons, ground = self.roads[a][b]
        mount = self.state.get("heroes", {}).get(hid, {}).get("mount") if hid else None
        if mount and ground and ground in as_list(self.mounts.get(mount, {}).get("ground")):
            seasons = (seasons + 1) // 2
        return seasons

    def route(self, a, b, hid=None):
        """The sites to pass from ``a`` to ``b`` by the quickest roads (``[]``: there already; None: no road)."""
        if a not in self.roads or b not in self.roads:
            return None
        best, done, back = {a: 0}, set(), {}
        while True:
            open_ = [k for k in best if k not in done]
            if not open_:
                return None
            at = min(open_, key=lambda k: (best[k], list(self.sites).index(k)))
            if at == b:
                break
            done.add(at)
            for nxt in self.roads[at]:
                d = best[at] + self.leg(at, nxt, hid)
                if nxt not in best or d < best[nxt]:
                    best[nxt], back[nxt] = d, at
        out = []
        while b != a:
            out.insert(0, b)
            b = back[b]
        return out

    def trip(self, hid, sid):
        """Seasons a hero needs to reach a site from where he is (None: no road)."""
        h = self.state["heroes"][hid]
        start = h["path"][0] if h["path"] else h["at"]
        route = self.route(start, sid, hid)
        if route is None:
            return None
        return (h["left"] if h["path"] else 0) + sum(self.leg(a, b, hid) for a, b in zip([start] + route, route))

    def tasks(self, sid):
        tasks = self.sites.get(sid, {}).get("tasks")
        return {k: v for k, v in tasks.items() if isinstance(v, dict)} if isinstance(tasks, dict) else {}

    def task_why_not(self, hid, sid, tid):
        """Why a hero cannot do a site's task ('' when he can)."""
        task = self.tasks(sid).get(tid)
        if task is None:
            return "There is no such thing to do there."
        if task.get("once", True) and tid in self.state["sites"].get(sid, {}).get("done", []):
            return "That is done."
        if "if" in task:
            self._band = [hid]
            try:
                ok = self.f(task["if"])(self.env())
            finally:
                self._band = None
            if not ok:
                return str(task.get("if_text") or "It cannot be done yet.")
        return ""

    def open_tasks(self, hid):
        """What a hero could be sent to do now: ``[(site, task)]``, over the sites that are seen."""
        e = self.env()
        return [(sid, tid) for sid in self.sites if e.get("seen_" + sid) for tid in self.tasks(sid)
                if not self.task_why_not(hid, sid, tid) and self.trip(hid, sid) is not None]

    def send(self, hid, sid, task=None):
        """Send a hero to a site, to do a task there or to stand. Returns ``(done, what to say)``."""
        h = self.state.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if sid not in self.sites or not self.env().get("seen_" + sid):
            return False, "There is no such place."
        if h["hurt"]:
            return False, "%s is mending: %d season%s yet." % (self.Hero(hid), h["hurt"], "" if h["hurt"] == 1 else "s")
        start = h["path"][0] if h["path"] else h["at"]
        route = self.route(start, sid, hid)
        if route is None:
            return False, "No road leads there."
        if task is not None:
            why = self.task_why_not(hid, sid, task)
            if why:
                return False, why
        if h["path"]:                                    # on a road: to its end first
            h["path"] = [h["path"][0]] + route
        else:
            h["path"] = route
            h["left"] = self.leg(h["at"], route[0], hid) if route else 0
        h["task"] = task
        h["work"] = max(1, whole(self.tasks(sid)[task].get("seasons"), 1)) if task and not h["path"] else 0
        h.pop("keep", None)
        keeps = bool(task) and self.keeps(sid, task)     # a task he keeps at, season after season, till told otherwise
        if keeps:
            h["keep"] = task
        n = self.trip(hid, sid)
        what = " to %s" % str(self.tasks(sid)[task].get("name") or task).lower() if task else ""
        more = ", and keeps at it" if keeps else ""
        if not n:
            return True, "%s stays at %s%s%s." % (self.Hero(hid), self.label(sid), what, more)
        return True, "%s goes to %s%s: %d season%s%s." % (self.Hero(hid), self.label(sid), what, n,
                                                          "" if n == 1 else "s", more)

    def keeps(self, sid, tid):
        """Whether a task is one a hero keeps at: done again each season until he is given another
        order, is hurt, or it can no longer be done (the task's ``"keeps": true``; never one done once)."""
        task = self.tasks(sid).get(tid) or {}
        return bool(task.get("keeps")) and task.get("once", True) is False

    def rest(self, hid):
        """A hero leaves off what he was at and stands where he is. ``(done, what to say)``."""
        h = self.state.get("heroes", {}).get(hid)
        if h is None:
            return False, "There is no such hero."
        if h["path"]:
            return False, "%s is on the road." % self.Hero(hid)
        if not h["task"] and not h.get("keep"):
            return False, "%s is at nothing." % self.Hero(hid)
        h["task"], h["work"] = None, 0
        h.pop("keep", None)
        return True, "%s leaves off, and stands at %s." % (self.Hero(hid), self.label(h["at"]))

    def step_heroes(self, news):
        """A season for the heroes: the hurt mend, the sent walk, those who have arrived do what they came for."""
        for hid, h in list(self.state.get("heroes", {}).items()):
            if self.state["result"]:
                break
            if h["hurt"]:
                h["hurt"] -= 1
                if not h["hurt"]:
                    news.append(("%s is fit again." % self.Hero(hid), "success"))
            elif h["path"]:
                h["moved"] = self.state["turn"]          # (he walked this season, even if he has arrived by its end)
                h["left"] -= 1
                if h["left"] <= 0:
                    h["at"] = h["path"].pop(0)
                    if h["path"]:
                        h["left"] = self.leg(h["at"], h["path"][0], hid)
                    elif h["task"]:
                        h["work"] = whole(self.tasks(h["at"]).get(h["task"], {}).get("seasons"), 0)
                        if h["work"] <= 0:
                            self.do_task(hid, news)
            elif h["task"]:
                h["work"] -= 1
                if h["work"] <= 0:
                    self.do_task(hid, news)

    def do_task(self, hid, news):
        s = self.state
        h = s["heroes"][hid]
        sid, tid = h["at"], h["task"]
        h["task"], h["work"] = None, 0
        task = self.tasks(sid).get(tid)
        name = self.Hero(hid)
        if task is None or self.task_why_not(hid, sid, tid):
            h.pop("keep", None)
            news.append(("%s finds nothing to do at %s." % (name, self.label(sid)), "hint"))
            return
        self._band = [hid]
        try:
            if self.roll("task", hid, sid, tid, s["turn"]) < self.f(task.get("chance", 1))(self.env()):
                if task.get("once", True):
                    s["sites"].setdefault(sid, {}).setdefault("done", []).append(tid)
                news.append((self.fill(task.get("say") or "%s: %s, done." % (name, str(task.get("name") or tid).lower())),
                             str(task.get("role", "success"))))
                self.do(task.get("do"), news)
                if hid in s["heroes"]:
                    self.record(hid, "%s, %s" % (str(task.get("name") or tid), self.label(sid)))
                    self.tally(hid, "tasks")
                    self.train(hid, task.get("trains"), news)
                    every = task.get("deed", True)       # plain work, done over and over: no deed ("deed": false),
                    times = s["heroes"][hid].setdefault("times", {})     # or one every so many times ("deed": 3)
                    times[tid] = times.get(tid, 0) + 1
                    if every is True or (every and not isinstance(every, bool) and times[tid] % max(1, whole(every, 1)) == 0):
                        self.deed(hid, news)
                self._band = None
                self.occasion("task", tid, news)
            else:
                news.append((self.fill(task.get("fail_say") or "%s comes away from %s with nothing."
                                       % (name, self.label(sid))), "warning"))
                self.do(task.get("fail"), news)
                self.tally(hid, "failed")
                if "deadly" in task and hid in s["heroes"] and \
                        self.roll("deadly", hid, sid, tid, s["turn"]) < self.f(task["deadly"])(self.env()):
                    self.fall(hid, news, task.get("fall_text"))
                if task.get("hurt") and hid in s["heroes"]:
                    self.bleed(hid, news)
                    self.hurt(hid, whole(task["hurt"], 1))
        finally:
            self._band = None
        h = s["heroes"].get(hid)
        if h is not None and h.get("keep") == tid:       # he keeps at it: the same again, where it still can be done
            why = "" if not (h["hurt"] or h["path"] or h["at"] != sid or s["result"]) else "x"
            why = why or self.task_why_not(hid, sid, tid)
            if why:
                h.pop("keep", None)
                if not h["hurt"] and not s["result"]:
                    news.append(("%s leaves off at %s: %s" % (self.Hero(hid), self.label(sid), why), "hint"))
            else:
                h["task"], h["work"] = tid, max(1, whole(task.get("seasons"), 1))
