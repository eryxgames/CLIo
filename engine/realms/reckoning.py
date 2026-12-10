"""The reckoning: a realm's own count of how it went, and what its doings left changed."""
from __future__ import annotations

from .base import as_list, number


class Reckoning:
    """The reckoning: a part of a Realm."""

    def tally_rows(self):
        """How it went, in rows ``(name, value)``: the seasons, the people (and the most there ever
        were), the threats turned back, the heroes - and the realm's own rows (``"reckoning"``:
        ``rows``, each a ``name``, a ``value`` formula, and maybe ``of``, ``if``, ``unit``). Only where
        the realm has a ``reckoning`` at all."""
        spec = self.spec.get("reckoning")
        if not spec:
            return []
        spec = spec if isinstance(spec, dict) else {}
        s = self.state
        hard = s.get("difficulty") if isinstance(s.get("difficulty"), dict) else {}
        out = []
        if hard.get("name"):                             # the level it was played at, and what it is worth
            worth = float(hard.get("score") or 1)
            out.append((str(hard.get("label") or "Difficulty"), str(hard["name"])
                        + ("" if worth == 1 else " (score x %s)" % number(worth))))
        out += [("Seasons", "%d%s" % (s["turn"], " of %d" % self.length if self.length else "")),
               (self.folk_name().capitalize(), "%d (the most there were: %d)" % (s["people"], max(s.get("peak", 0), s["people"])))]
        fights = s.get("fought") if isinstance(s.get("fought"), list) else []
        if fights:
            out.append(("Turned back", "%d of %d that came" % (sum(1 for f in fights if f[1]), len(fights))))
        heroes, gone = len(s.get("heroes", {})), len(s.get("fallen", []))
        if self.heroes and (heroes or gone):
            out.append(("Heroes", "%d risen%s" % (heroes + gone, ", %d fallen" % gone if gone else "")))
        e = self.env()
        for row in as_list(spec.get("rows")):
            if not isinstance(row, dict) or ("if" in row and not self.f(row["if"])(e)):
                continue
            value = number(self.f(row.get("value", 0))(e))
            if "of" in row:
                value += " of %s" % number(self.f(row["of"])(e))
            out.append((self.fill(str(row.get("name") or "")), value + (" " + str(row["unit"]) if row.get("unit") else "")))
        if spec.get("score", True) and self.spec.get("score") is not None:
            out.append(("Score", number(self.score())))
        return out

    def legacy(self):
        """What the realm's doings left changed: every line of its ``"legacy"`` whose ``if`` holds, as
        ``(text, tone)`` (``tone``: good, warn, hot, dim; none: plain). ``else`` is said when it does not."""
        e = self.env()
        out = []
        for line in as_list(self.spec.get("legacy")):
            if not isinstance(line, dict):
                continue
            holds = "if" not in line or bool(self.f(line["if"])(e))
            text = line.get("say") if holds else line.get("else")
            if text:
                out.append((self.fill(str(text)), line.get("tone") if holds else line.get("else_tone")))
        return out
