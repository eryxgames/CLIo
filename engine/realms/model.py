"""The Realm itself, put together from its parts; realms made from data, and one realm like another."""
from __future__ import annotations

import copy

from .core import Core
from .works import Works
from .effects import Effects
from .land import Land
from .heroes import Heroes
from .following import Following
from .workings import Workings
from .threats import Threats
from .fights import Fights
from .season import Season
from .songs import Songs
from .battle import Battles
from .meetings import Meetings
from .reckoning import Reckoning
from .outfit import Outfit


class Realm(Core, Works, Effects, Land, Heroes, Following, Workings, Threats, Fights, Season, Songs, Battles, Meetings, Reckoning,
            Outfit):
    """One realm: its rules (``spec``, never changed) and its state (a plain dict, saved with the game)."""


def merged(base, over):
    """One realm laid over another: objects are merged key by key, anything else is replaced, and
    ``null`` takes a key away."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merged(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def inherit(realms):
    """Realms with every ``"like": "other"`` worked out: such a realm is the other one with its own keys
    laid over (``merged``). One that is like nothing there is, or like itself in a circle, is left as it is
    written, for ``--check`` to say."""
    done = {}

    def one(rid, seen=()):
        if rid in done:
            return done[rid]
        spec = realms[rid]
        base = spec.get("like") if isinstance(spec, dict) else None
        if base is None or base not in realms or not isinstance(realms[base], dict) or base in seen or base == rid:
            done[rid] = spec
        else:
            under = one(base, seen + (rid,))
            if isinstance(under, dict) and "like" in under:      # the other is itself like nothing: say so of both
                done[rid] = spec
            else:
                done[rid] = merged(under, {k: v for k, v in spec.items() if k != "like"})
                done[rid]["like_of"] = base
        return done[rid]
    return {rid: one(rid) for rid in realms}


def make(data, rid, seed=1, state=None, difficulty=None):
    """The realm of a game. ``difficulty``: the id of the level it is played at (else the one laid over
    the game's data now, else its default): the realm's formulas read that level's numbers."""
    from ..difficulty import of
    levels = of(data)
    if levels:
        if levels.has(difficulty) and getattr(data, "difficulty_now", None) != difficulty and hasattr(data, "at_difficulty"):
            data.at_difficulty(difficulty)
        difficulty = difficulty if levels.has(difficulty) else (getattr(data, "difficulty_now", None) or levels.default)
    realm = Realm((getattr(data, "realms", None) or {}).get(rid) or {}, rid, seed, state)
    told(realm, levels.given(difficulty) if levels else None)
    return realm


def told(realm, given):
    """The realm told the game's level of difficulty (:meth:`engine.difficulty.Difficulty.given`), or that there is none."""
    if given:
        realm.state["difficulty"] = given
    else:
        realm.state.pop("difficulty", None)
    return realm
