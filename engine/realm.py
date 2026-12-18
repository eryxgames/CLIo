"""Realms: turn-based strategy as data - a hold and its people, a season at a time.

A realm (``realms.json``) is stocks, people set to works, a calendar whose tides are told ahead,
events with choices, and threats that show themselves before they come::

    "calendar": {"seasons": ["Sowing", "High Sun", "Reaping", "Frost"], "length": 16},
    "stocks": {"food": {"start": 12, "max": "20 + 20 * granary"}, "stone": 6},
    "people": {"start": 5, "eats": {"food": 1}, "growth": "0.34 if food > people * 2 else 0", "room": "3 * huts"},
    "works": {"fields": {"start": 1, "cost": {"stone": 4}, "hands": 3, "yields": {"food": "2 - frost"}}},
    "threats": {"wolves": {"if": "frost", "chance": 0.5, "strength": "2 + turn / 4", "against": "watch"}}

A season: the player sets hands to works and gives the season's orders (build, find), then ends it -
works yield, people eat and grow, threats that were sighted arrive, events fire, new threats are
sighted. Every number may be a formula (the simulators' formulas: numbers, + - * /, comparisons,
``a if c else b``, min, max...) over the stocks, the works (how many) and ``<work>_hands``, ``people``,
``idle``, ``turn``, ``year``, ``left``, ``tide``, the season's and the tide's names (1 or 0), flags, and
the realm's own ``values``.

A realm may have a land as well (``sites`` joined by ``roads``) and ``heroes`` who are sent along
them to do a site's ``tasks``; a threat with a ``from`` walks the roads to where it is bound, a
season a step, and heroes standing in its way meet it::

    "sites": {"hold": {"hold": true}, "ford": {"roads": {"hold": 2}, "tasks": {"scout": {"do": {"stock": {"food": 4}}}}}},
    "heroes": {"ilka": {"name": "Ilka", "title": "Rider", "start": true, "might": 3}},
    "threats": {"wolves": {"from": "ford", "strength": 4, "field": "might"}}

Nothing is left to the clock or to the order of a dictionary: every roll comes from the game's seed,
the realm, the season and what is rolled for, so the same orders play the same years, and the sky can
be read ahead. The state is plain numbers and lists: it is saved with the game.

    python -m engine.realm GAME [REALM] [SEEDS]   # a steward plays each realm: stands or falls, the score
"""
from __future__ import annotations

from .realms.base import *      # noqa: F401,F403
from .realms.core import *      # noqa: F401,F403
from .realms.works import *      # noqa: F401,F403
from .realms.effects import *      # noqa: F401,F403
from .realms.land import *      # noqa: F401,F403
from .realms.heroes import *      # noqa: F401,F403
from .realms.following import *      # noqa: F401,F403
from .realms.workings import *      # noqa: F401,F403
from .realms.threats import *      # noqa: F401,F403
from .realms.fights import *      # noqa: F401,F403
from .realms.season import *      # noqa: F401,F403
from .realms.songs import *      # noqa: F401,F403
from .realms.battle import *      # noqa: F401,F403
from .realms.meetings import *      # noqa: F401,F403
from .realms.reckoning import *      # noqa: F401,F403
from .realms.outfit import *      # noqa: F401,F403
from .realms.cards import *      # noqa: F401,F403
from .realms.model import *      # noqa: F401,F403
from .realms.steward import *      # noqa: F401,F403
from .realms.telling import *      # noqa: F401,F403
from .realms.chart import *      # noqa: F401,F403
from .realms.screen import *      # noqa: F401,F403
from .realms.ordermenu import *      # noqa: F401,F403
from .realms.playing import *      # noqa: F401,F403
from .realms.scene import *      # noqa: F401,F403
from .realms.field import *      # noqa: F401,F403
from .realms.checks_more import *      # noqa: F401,F403
from .realms.checks import *      # noqa: F401,F403
from .realms.cli import *      # noqa: F401,F403


if __name__ == "__main__":
    import sys
    sys.exit(main())
