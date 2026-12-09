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


class Realm(Core, Works, Effects, Land, Heroes, Following, Workings, Threats, Fights, Season, Songs, Battles, Meetings, Reckoning):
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


def make(data, rid, seed=1, state=None):
    return Realm((getattr(data, "realms", None) or {}).get(rid) or {}, rid, seed, state)
