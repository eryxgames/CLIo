"""What --check says of the parts of a realm that came later: its songs, its field, its meetings, its reckoning."""
from __future__ import annotations

from .base import MOVES, as_list
from .battle import BATTLE
from .songs import SONG_NAMES


class More:
    """More of a realm looked over: methods of ``Check`` (engine/realms/checks.py), which names them in ``PARTS``."""

    def songs(self):
        """What is sung of the heroes at the end."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        if spec.get("songs") is None:
            return
        if not isinstance(spec["songs"], list):
            out.append("%s: songs should be a list of lines: each an if and a say" % where)
            return
        known = self.known
        self.known = known | set(SONG_NAMES)
        try:
            for n, line in enumerate(spec["songs"]):
                what = "song %d" % (n + 1)
                if not isinstance(line, dict) or not str(line.get("say") or "").strip():
                    out.append("%s: %s should be an object with something to say" % (where, what))
                    continue
                if "if" in line:
                    self.read(what + " if", line["if"])
                for hid in as_list(line.get("of")):
                    if hid not in r.heroes:
                        out.append("%s: %s is of '%s', who is not in heroes" % (where, what, hid))
            if spec["songs"] and all(isinstance(x, dict) and ("if" in x or "of" in x) for x in spec["songs"]):
                out.append("%s: songs: every line has an if or an of; give a last one without, for the hero no other fits"
                           % where)
        finally:
            self.known = known


    def reckoning(self):
        """The reckoning at the end, what it changed, and the fights that are announced."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        rk = spec.get("reckoning")
        if rk is not None and rk is not True and not isinstance(rk, dict):
            out.append("%s: reckoning should be an object (rows, won, lost, button) or true" % where)
        for n, row in enumerate(as_list(rk.get("rows")) if isinstance(rk, dict) else ()):
            what = "reckoning row %d" % (n + 1)
            if not isinstance(row, dict) or not str(row.get("name") or "").strip() or "value" not in row:
                out.append("%s: %s should be an object with a name and a value" % (where, what))
                continue
            for key in ("value", "of", "if"):
                if key in row:
                    self.read("%s %s" % (what, key), row[key])
        if spec.get("legacy") is not None and not isinstance(spec["legacy"], list):
            out.append("%s: legacy should be a list of lines: each an if and a say" % where)
        for n, line in enumerate(as_list(spec.get("legacy")) if isinstance(spec.get("legacy"), list) else ()):
            what = "legacy %d" % (n + 1)
            if not isinstance(line, dict) or not (line.get("say") or line.get("else")):
                out.append("%s: %s should be an object with something to say" % (where, what))
                continue
            if "if" in line:
                self.read(what + " if", line["if"])
            for key in ("tone", "else_tone"):
                if line.get(key) not in (None, "good", "warn", "hot", "dim"):
                    out.append("%s: %s %s is '%s': good, warn, hot or dim" % (where, what, key, line[key]))
        for tid, t in r.threats.items():
            h = t.get("herald")
            if h is not None and h is not True and h is not False and not isinstance(h, dict):
                out.append("%s: threat '%s' herald should be true or an object (title, text, stake, button, music)"
                           % (where, tid))

    def meetings(self):
        """Meetings on the way."""
        out, where, r, spec = self.out, self.where, self.r, self.spec
        table = spec.get("meetings")
        if table is None:
            return
        if not isinstance(table, dict):
            out.append("%s: meetings should be an object: an id for each, and what it is" % where)
            return
        grounds = {str(road.get("ground")) for site in (spec.get("sites") or {}).values() if isinstance(site, dict)
                   for road in (site.get("roads") or {}).values() if isinstance(road, dict) and road.get("ground")}
        for mid, m in table.items():
            what = "meeting '%s'" % mid
            if not isinstance(m, dict):
                out.append("%s: %s should be an object" % (where, what))
                continue
            if str(m.get("on") or "road") not in ("road", "site", "any"):
                out.append("%s: %s is on '%s': road, site or any" % (where, what, m.get("on")))
            for key in ("if", "chance"):
                if key in m:
                    self.read("%s %s" % (what, key), m[key])
            for g in as_list(m.get("ground")):
                if grounds and g not in grounds:
                    out.append("%s: %s is on the ground '%s', which no road is" % (where, what, g))
            self.effects(what, m.get("do"))
            if not m.get("text") and not m.get("choices"):
                out.append("%s: %s has nothing to tell and nothing to choose" % (where, what))
            for i, c in enumerate(as_list(m.get("choices"))):
                if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                    out.append("%s: %s choice %d should be an object with a text" % (where, what, i + 1))
                    continue
                if "if" in c:
                    self.read("%s choice %d if" % (what, i + 1), c["if"])
                self.effects("%s choice %d" % (what, i + 1), c.get("do"))

    def battle(self):
        """A fight on a field."""
        out, where, spec = self.out, self.where, self.spec
        bt = spec.get("battle")
        if bt is None or bt is True:
            return
        if not isinstance(bt, dict):
            out.append("%s: battle should be an object (lanes, rounds, reserve, captain, scout...) or true" % where)
            return
        for key in ("lanes", "lanes_away"):
            lanes = bt.get(key)
            if lanes is not None and (not isinstance(lanes, (dict, list)) or len(lanes) < 2):
                out.append("%s: battle %s should be two lanes or more: a list of names, or ids and names" % (where, key))
        for key in ("captain", "scout"):
            if key in bt:
                self.read("battle %s" % key, bt[key])
        for key in ("reserve", "mass", "cut", "breach", "attrition", "margin", "weight"):
            v = bt.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
                out.append("%s: battle %s should be a part of the whole: a number from 0 to 1" % (where, key))
        if "rounds" in bt and (isinstance(bt["rounds"], bool) or not isinstance(bt["rounds"], int) or not 1 <= bt["rounds"] <= 6):
            out.append("%s: battle rounds should be a number from 1 to 6" % where)
        if isinstance(bt.get("art"), dict) and "if" in bt["art"]:
            self.read("battle art if", bt["art"]["if"])
        for k in (bt.get("moves") or {}) if isinstance(bt.get("moves"), dict) else ():
            if k not in MOVES:
                out.append("%s: battle moves names '%s': the moves are %s" % (where, k, ", ".join(MOVES)))
        for k in bt:
            if k not in BATTLE and k not in ("lanes", "lanes_away", "art", "moves", "lead", "leave", "reserve_name",
                                             "line_name"):
                out.append("%s: battle: unknown key '%s'" % (where, k))
