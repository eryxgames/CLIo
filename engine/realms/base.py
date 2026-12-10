"""The words, numbers and small helpers every part of a realm shares."""
from __future__ import annotations


RESERVED = ("people", "idle", "busy", "turn", "season", "year", "left", "length", "tide", "works", "harder", "difficulty")
ORDERS = {"build": 1, "find": 1}
ODDS = ((0.95, "sure to hold"), (0.7, "likely to hold"), (0.4, "it could go either way"),
        (0.1, "unlikely to hold"), (-1.0, "no hope of holding"))
HERO_KEYS = ("name", "title", "titles", "start", "at", "text", "mount", "call", "named_at", "rise", "gear",
             "fall_text", "knows", "learns")
TRAIN = 3                                            # so many times at a thing, and a strength grows by one
# A fight played out (a realm's "skirmish"): the enemy's moves, the stands taken against them, and which
# stand answers which move (+1), is answered by it (-1), or neither. A stand is taken once in a fight.
MOVES = {"charge": {"name": "comes straight on", "habit": "comes straight on"},
         "feint": {"name": "feints and circles", "habit": "feints"},
         "brace": {"name": "stands and waits", "habit": "stands and waits"}}
STANDS = {"hold": {"name": "Hold the line", "text": "Best when they come straight on; worst against a feint.",
                   "beats": "charge", "loses": "feint"},
          "press": {"name": "Press them", "text": "Best when they stand and wait; worst when they come straight on.",
                    "beats": "brace", "loses": "charge"},
          "flank": {"name": "Go round", "text": "Best against a feint; worst when they stand and wait.",
                    "beats": "feint", "loses": "brace"}}
EDGE = 0.1                                           # each round won or lost: so much of the defence
GEAR_KEYS = ("name", "text", "wear", "break_text", "kind")
RISES = ("held", "met", "built", "found", "task", "full", "grown")    # what can bring a hero out of the people
TONES = {"good": (110, 240, 130), "warn": (255, 176, 40), "hot": (255, 84, 64), "cool": (64, 224, 208)}
HERO_HELP = (" {key}send{/} hero place [task] " "{key}recall{/} hero " "{key}rest{/} hero " "{key}name{/} hero new name "
             "{key}teach{/} hero working pupil " "{key}follow{/} hero N " "{key}heroes{/} " "{key}map{/}")
TOP = 5                                              # a hero's highest level
HELP = ("{key}orders{/} {hint}(o: everything in a menu){/} " "{key}end{/} the season {hint}(e){/} "
        "{key}build{/} [work] " "{key}find{/} [finding] " "{key}hands{/} [feed|guard|even] "
        "{key}put{/} N work {hint}(hands to a work){/} " "{key}works{/} " "{key}sky{/} " "{key}news{/} "
        "{key}steward{/} [N] {hint}(the steward plays N seasons){/} " "{key}view{/} [screen|text] "
        "{key}save{/} " "{key}load{/} " "{key}new{/} {hint}(a new game){/} "
        "{key}menu{/} " "{key}quit{/}")


def name_of(text):
    """A name as a formula reads it: lower case, anything else an underscore."""
    out = "".join(c if c.isalnum() else "_" for c in str(text).lower()).strip("_")
    return out if out and not out[0].isdigit() else "_" + out


def number(x):
    """A number as a person reads it: whole when it is whole, else one decimal."""
    x = float(x)
    if abs(x - round(x)) < 0.05:
        return "%d" % int(round(x))
    return "%.1f" % x


def whole(x, default=0):
    try:
        return int(x)
    except (TypeError, ValueError):
        return default


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]
ARRANGE = ("feed", "guard", "even")
