"""The land drawn: sites, roads, heroes and what walks, as rows of cells for a panel."""
from __future__ import annotations

from .base import TONES
from .telling import hero_state


def march_rows(realm, w, h, unicode=True, ink=(255, 176, 40)):
    """The land drawn as a map of ``w`` by ``h`` cells (rows of ``(char, fg, bg)``): each site that is seen
    a box where its ``"at": [x, y]`` puts it (parts of a hundred, across and down) with its ``sign`` (its
    name in capitals unless said) in its ``tone`` (good, warn, hot, cool), its ``kind`` under it; roads as
    lines; heroes and walking threats where they are. A site not yet seen with ``"rumour": true`` is
    drawn dim, its road in dots."""
    s, e = realm.state, realm.env()
    rows = [[(" ", None, None)] * w for _ in range(h)]
    dim = tuple(int(c * 0.45) for c in ink)
    faint = tuple(int(c * 0.25) for c in ink)
    hot = TONES["hot"]
    if unicode:
        H, V, DH, DV, box, hero, threat = "─", "│", "·", ":", "┏━┓┃┗┛", "◆", "▲"
        corner = {(1, 1): "┐", (-1, 1): "┌", (1, -1): "┘", (-1, -1): "└"}
    else:
        H, V, DH, DV, box, hero, threat = "-", "|", ".", ":", "+-+|++", "*", "!"
        corner = {k: "+" for k in ((1, 1), (-1, 1), (1, -1), (-1, -1))}

    def put(x, y, text, fg, bg=None, over=True):
        for i, ch in enumerate(text):
            if 0 <= y < h and 0 <= x + i < w and (over or rows[y][x + i][0] == " "):
                rows[y][x + i] = (ch, fg, bg)

    shown = {}
    for sid, site in realm.sites.items():
        seen = bool(e.get("seen_" + sid))
        at = site.get("at")
        if not (seen or site.get("rumour")) or not isinstance(at, (list, tuple)) or len(at) != 2:
            continue
        sign = str(site.get("sign") or realm.label(sid).upper())
        if seen and site.get("work") in realm.works and realm.slots(site["work"]):    # the hands at its work
            sign += " %d/%d" % (s["hands"].get(site["work"], 0), realm.slots(site["work"]))
        sign = sign[:max(3, w - 4)]
        bw = len(sign) + 4
        x = max(0, min(w - bw, int(round(float(at[0]) / 100.0 * (w - 1) - bw / 2.0))))
        y = max(0, min(h - 3, int(round(float(at[1]) / 100.0 * (h - 1) - 1))))

        def clear(x, y):
            return all(x + bw + 1 <= ox or ox + obw + 1 <= x or y + 3 <= oy or oy + 3 <= y
                       for ox, oy, obw, _sg, _sn in shown.values())
        spots = sorted(((abs(nx - x) + 3 * abs(ny - y), nx, ny) for ny in range(0, max(1, h - 2))
                        for nx in range(0, max(1, w - bw + 1))), key=lambda t: t[0])
        spot = next(((nx, ny) for _d, nx, ny in spots if clear(nx, ny)), None)
        if spot is None:                                 # no room for it on a map this small
            continue
        shown[sid] = (spot[0], spot[1], bw, sign, seen)

    def centre(sid):
        x, y, bw = shown[sid][:3]
        return x + bw // 2, y + 1

    def cells(a, b):
        """The cells of the road between two sites: along from the first, then up or down to the second."""
        (ax, ay), (bx, by) = centre(a), centre(b)
        if realm.sites[a].get("at")[1] > realm.sites[b].get("at")[1] and ay != by:    # leave the lower one upward
            return list(reversed(cells(b, a)))
        dx, dy = (1 if bx > ax else -1), (1 if by > ay else -1)
        out = [(x, ay, H) for x in range(ax, bx, dx)] if ax != bx else []
        if ay != by:
            out.append((bx, ay, corner[(dx, dy)] if ax != bx else V))
            out += [(bx, y, V) for y in range(ay + dy, by, dy)]
        out.append((bx, by, V if ay != by else H))
        return out

    def inside(x, y):
        return any(bx <= x < bx + bw and by <= y < by + 3 for bx, by, bw, _sg, _sn in shown.values())

    roads = {}
    for a in shown:
        for b in realm.roads.get(a, {}):
            if b in shown and (b, a) not in roads:
                roads[(a, b)] = [c for c in cells(a, b) if not inside(c[0], c[1])]
    for (a, b), way in roads.items():
        known = shown[a][4] and shown[b][4]
        for x, y, ch in way:
            put(x, y, ch if known else {H: DH, V: DV}.get(ch, ch), dim if known else faint)
    for sid, (x, y, bw, sign, seen) in shown.items():
        site = realm.sites[sid]
        tone = TONES.get(site.get("tone"), ink) if seen else faint
        if seen and s.get("sites", {}).get(sid, {}).get("held"):
            tone = hot
        home = (tuple(int(c * 0.18) for c in ink) if sid == realm.hold else None)
        put(x, y, box[0] + box[1] * (bw - 2) + box[2], tone, home)
        put(x, y + 1, box[3] + " " * (bw - 2) + box[3], tone, home)
        put(x + 2, y + 1, sign, tone if sid != realm.hold else (255, 255, 255), home)
        put(x, y + 2, box[4] + box[1] * (bw - 2) + box[5], tone, home)

    def free(x, y, n):
        return 0 <= y < h and 0 <= x and x + n <= w and not any(inside(i, y) for i in range(x - 1, x + n + 1)) \
            and all(rows[y][i][0] in " " + H + V + DH + DV + "".join(corner.values()) for i in range(x, x + n))

    for sid, (x, y, bw, sign, seen) in shown.items():    # what stands at each, and what kind of place it is
        site = realm.sites[sid]
        tone = TONES.get(site.get("tone"), ink) if seen else faint
        tags = [(hero + " " + realm.hero_name(k), (255, 255, 255) if hero_state(realm, k)[0] == "idle" else TONES["cool"])
                for k in realm.standing(sid)]            # white: nothing ordered yet; else, about something
        tags += [(hero + " " + realm.hero_name(k), dim) for k, v in s.get("heroes", {}).items()
                 if v["at"] == sid and v["hurt"]]
        tags += [("%s %d" % (threat, c["strength"]), hot) for c in s["coming"]
                 if c.get("site") == sid and c.get("path") is not None     # standing there: not yet gone on,
                 and (not c["path"] or c["leg"] == realm.roads[sid][c["path"][0]][0])]   # or come to where it was bound
        held = s.get("sites", {}).get(sid, {}).get("held")
        if held and seen:                                # something holds the place
            tags.append(("%s %d" % (threat, held["strength"]), hot))
        if len(tags) > 2:                                # a crowd: the first, and how many more
            tags = tags[:1] + [("%s +%d" % (hero, len(tags) - 1), (255, 255, 255))]
        for text, fg in tags:
            n = len(text)
            spots = ((x + bw + 1, y + 1), (x - n - 1, y + 1), (x + bw + 1, y), (x + bw + 1, y + 2), (x - n - 1, y),
                     (x - n - 1, y + 2), (x + 1, y - 1), (x + 1, y + 3), (x + bw - n - 1, y - 1), (x + bw - n - 1, y + 3))
            spot = next((p for p in spots if free(p[0], p[1], n)
                         and all(rows[p[1]][i][0] == " " for i in range(p[0], p[0] + n))), None) \
                or next((p for p in spots if free(p[0], p[1], n)), None)
            if spot:
                put(spot[0], spot[1], text, fg)
        kind = str(site.get("kind") or "") if seen else str(site.get("rumour_text") or "")
        if seen and isinstance(site.get("lair"), dict) and realm.lair(sid) >= 1:     # how strong the lair has grown
            kind = ("%s %s %d" % (kind, threat, int(realm.lair(sid)))).strip()
        kind = kind[:bw - 1]
        if kind and sid != realm.hold and free(x + 1, y + 3, len(kind)):
            put(x + 1, y + 3, kind, tuple(int(c * 0.6) for c in tone))

    def on_road(a, b, part, text, fg):
        """A mark on the road between two sites, so far along it, and its words beside the road."""
        way = roads.get((a, b)) or list(reversed(roads.get((b, a)) or []))
        lines = H + V + DH + DV + "".join(corner.values())
        at = max(0, min(len(way) - 1, int(round(part * (len(way) - 1)))))
        spots = sorted(range(len(way)), key=lambda i: abs(i - at))
        spot = next((i for i in spots if rows[way[i][1]][way[i][0]][0] in lines), None)
        if spot is None:
            return
        x, y, _ch = way[spot]
        put(x, y, text[0], fg)
        words, n = text[2:], len(text) - 2
        for tx, ty in ((x + 2, y), (x - n - 1, y), (x - n // 2, y - 1), (x - n // 2, y + 1), (x + 1, y - 1), (x + 1, y + 1),
                       (x - n, y - 1), (x - n, y + 1)):
            if free(tx, ty, n):
                put(tx - (1 if (tx, ty) == (x + 2, y) else 0), ty, (" " if (tx, ty) == (x + 2, y) else "") + words, fg)
                return
        put(x + 2, y, words, fg)

    for hid, v in s.get("heroes", {}).items():
        if v["path"] and v["at"] in shown and v["path"][0] in shown:
            total = float(realm.leg(v["at"], v["path"][0], hid))
            on_road(v["at"], v["path"][0], max(0.2, min(0.8, 1 - v["left"] / total)), hero + " " + realm.hero_name(hid),
                    (255, 255, 255))
    for c in s["coming"]:
        if c.get("path") and c.get("site") in shown and c["path"][0] in shown:
            total = float(realm.roads[c["site"]][c["path"][0]][0])
            if c["leg"] < total:
                on_road(c["site"], c["path"][0], max(0.2, min(0.8, 1 - c["leg"] / total)),
                        "%s %d" % (threat, c["strength"]), hot)
    return rows
