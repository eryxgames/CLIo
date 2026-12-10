"""python -m engine.realm GAME [realm] [N] [--difficulty LEVEL|all]: the steward plays it."""
from __future__ import annotations

from .model import make
from .steward import steward


def main(argv=None):
    import os
    import sys
    import time
    from ..data import GameData
    from ..difficulty import of
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    path = argv.pop(0)
    asked = None
    if "--difficulty" in argv:
        i = argv.index("--difficulty")
        asked = argv[i + 1] if i + 1 < len(argv) else None
        del argv[i:i + 2]
    seeds = int(argv.pop()) if argv and argv[-1].isdigit() else 5
    data = GameData(path if os.path.isdir(path) else os.path.join("games", path))
    levels = of(data)
    if asked is not None and asked != "all" and not levels.has(asked):
        print("No level of difficulty called '%s'%s." % (asked, (" (it has: %s)" % ", ".join(levels.ids)) if levels else ""))
        return 2
    stood_any = True
    for level in (levels.ids if asked == "all" else [asked if asked else levels.default]):
        data.at_difficulty(level)
        at = (" at %s" % levels.name(level)) if level else ""
        for rid in argv or sorted(data.realms):
            t0 = time.time()
            runs = [steward(make(data, rid, seed, None, level)).stats() for seed in range(1, seeds + 1)]
            stood = [r for r in runs if r["result"] == "won"]
            scores = sorted(r["score"] for r in runs)
            stood_any = stood_any and bool(stood)
            print("%s%s: stood %d of %d, score %d (the middle one; %d to %d), %d seasons at the least, "
                  "threats held %d of %d (%.1fs)" % (
                      rid, at, len(stood), len(runs), scores[len(scores) // 2], scores[0], scores[-1],
                      min(r["seasons"] for r in runs), sum(r["held"] for r in runs),
                      sum(r["held"] + r["lost"] for r in runs), time.time() - t0))
            ends = sorted({r["ending"] for r in runs if r.get("ending")})
            if ends:
                print("   endings: " + ", ".join("%s %d" % (k, sum(1 for r in runs if r.get("ending") == k)) for k in ends))
    return 0 if stood_any else 1
