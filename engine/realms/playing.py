"""A realm at the prompt: orders typed or chosen, seasons ended, fights led."""
from __future__ import annotations

from .base import ARRANGE, EDGE, HELP, HERO_HELP, MOVES, number
from .model import Realm, told
from .steward import answer, tend
from .telling import hero_lines, map_lines, sheet_lines, song_lines, working_lines, works_lines
from .screen import VIEWS, keep_screen, menu_over, show, tell, view_of
from .cards import herald_lines, herald_of, show_card, show_end
from .field import lead
from .ordermenu import hands_menu, orders_menu, work_items, works_rows


def play(realm, ui, read, save=None, audio=None, after=None, menu=None, anew=False):
    """A realm at a prompt: orders typed or chosen from the menu, a season at a time. Returns won, lost,
    quit, load or (where ``anew``: a new game can be begun from here) new. In the ``screen`` view its
    panels are kept at the top of the screen meanwhile."""
    try:
        return play_on(realm, ui, read, save, audio, after, menu, anew)
    finally:
        if ui.term.pinned and ui.term.pin_n > 1:         # the screen is the game's again
            ui.term.unpin()


def play_on(realm, ui, read, save=None, audio=None, after=None, menu=None, anew=False):
    s = realm.state

    def say(text, role="default", indent=" "):
        for l in ui.wrap(realm.fill(text), role, indent=indent):
            ui.line(l)

    def sfx(name):
        if audio:
            try:
                audio.sfx(name)
            except Exception:
                pass

    def keys():
        from .. import menu as menus
        return menus.able(ui)


    def choose(r, event, options, news):
        report(news)
        del news[:]
        if keys():                                       # the game's own look of menu, answered with keys
            from .. import menu as menus
            keep_screen(ui, realm)
            got = menus.choose(ui, [realm.fill(opt.get("text", "...")) for opt in options], cancel=False)
            return got if got is not None else 0
        for i, opt in enumerate(options):
            say("{key}%d{/} %s" % (i + 1, opt.get("text", "...")), "menu")
        while True:
            line = read("%s " % ui.g("arrow"))
            if line is None:
                return 0
            line = line.strip()
            if line.isdigit() and 1 <= int(line) <= len(options):
                return int(line) - 1
            say("A number from 1 to %d." % len(options), "error")

    def report(news):
        for text, role in news:
            say(text, role)

    def ask(options):
        """One of a few things, by the game's menu where keys can be read, else by its number."""
        if keys():
            from .. import menu as menus
            keep_screen(ui, realm)
            got = menus.choose(ui, [realm.fill(o) for o in options], cancel=False)
            return got if got is not None else 0
        for i, opt in enumerate(options):
            say("{key}%d{/} %s" % (i + 1, opt), "menu")
        while True:
            line = read("%s " % ui.g("arrow"))
            if line is None:
                return 0
            if line.strip().isdigit() and 1 <= int(line) <= len(options):
                return int(line) - 1
            say("A number from 1 to %d." % len(options), "error")

    def fight(r, coming, sid, band, defence, moves, news):
        """A fight that is led - and, led or not, announced first if it is one of the realm's key fights
        (the threat's ``herald``), with its own music while it lasts."""
        herald = herald_of(r, coming["id"])
        if herald is None:
            return led(r, coming, sid, band, defence, moves, news)
        report(news)
        del news[:]
        before = audio.now() if audio and hasattr(audio, "now") else None
        if audio and herald.get("music"):
            try:
                audio.music(herald["music"])
            except Exception:
                pass
        try:
            title, sub, lines = herald_lines(r, coming, sid, band, defence)
            show_card(ui, r, title, lines, sub=sub, button=str(herald.get("button") or "To the line"), say=say)
            return led(r, coming, sid, band, defence, moves, news)
        finally:
            if audio and herald.get("music"):
                try:
                    audio.music(before)
                except Exception:
                    pass

    def led(r, coming, sid, band, defence, moves, news):
        """A fight played out: each round the enemy shows what it will do, and a stand is taken against it."""
        if s.get("fights") == "auto":
            return 0
        report(news)
        del news[:]
        sk, t = r.skirmish() or r.battle(), r.threats[coming["id"]]
        moves = moves[:sk["rounds"]]
        who = r.band_name(band) if band else r.label(r.hold) if r.hold else str(r.spec.get("name") or "The hold")
        where = "" if not band else " at %s" % r.label(sid)
        say("{combat}%s{/}%s: strength %d, against %s %s." % (r.label(coming["id"]), where, coming["strength"],
                                                             number(defence), who[:1].upper() + who[1:]), "combat")
        weights = t.get("moves") if isinstance(t.get("moves"), dict) else {}
        most = max(MOVES, key=lambda k: float(weights.get(k, 1))) if weights else None
        habit = str(t.get("habit") or ("Mostly it %s." % sk["moves"][most]["habit"] if most else ""))
        if habit:
            say(habit, "hint")
        field = r.battle() if not (s.get("fights") == "stands" and r.skirmish()) else None
        if field:                                        # fought on a field: lanes, a reserve, captains
            if ask([field["lead"] or "Lead it: the field, round by round", field["leave"] or "Leave it to them"]) == 1:
                return 0
            b = r.battle_open(coming, sid, band, defence)
            worth = lead(ui, r, b, say, ask)
            for hid, wid in b["used"]:                   # what was worked in it counts as a working done
                if hid in s.get("heroes", {}):
                    r.tally(hid, "workings")
                    r.train(hid, r.workings[wid].get("trains"), news)
            say("%s." % ("The day leans your way" if worth > 0 else "The day leans their way" if worth < 0
                         else "It hangs even"), "hint")
            return worth / EDGE
        if ask([str(sk.get("lead") or "Lead it: a stand each round"), str(sk.get("leave") or "Leave it to them")]) == 1:
            return 0
        left = list(sk["stands"]) + (["art"] if r.can_art(band) else [])
        total = 0.0
        for n, move in enumerate(moves):
            say("Round %d of %d: it {warning}%s{/}." % (n + 1, len(moves), sk["moves"][move]["name"]), "default")
            names = [("{key}%s{/} {hint}%s{/}" % (str((sk["art"] if k == "art" else sk["stands"][k]).get("name") or k),
                                                   str((sk["art"] if k == "art" else sk["stands"][k]).get("text") or "")))
                     for k in left]
            if len(left) == 1:                           # one stand left: there is nothing to choose
                say("What is left: %s" % names[0], "default")
                stand = left.pop(0)
            else:
                stand = left.pop(ask(names))
            got = r.round_edge(stand, move, band)
            total += got
            spec = sk["art"] if stand == "art" else sk["stands"][stand]
            say(str(spec.get("won" if got > 0 else "lost" if got < 0 else "even") or
                    ("It answers them." if got > 0 else "They were ready for it." if got < 0 else "Neither side gives.")),
                "success" if got > 0 else "warning" if got < 0 else "hint")
        say("%s." % ("The day leans your way" if total > 0 else "The day leans their way" if total < 0 else "It hangs even"),
            "hint")
        return total
    realm.fighter = fight if realm.skirmish() or realm.battle() else None

    def namings():                                       # heroes who have earned a name: the player may give it
        for hid, h in s.get("heroes", {}).items():
            if h.pop("ask", None) and realm.spec.get("rename") is not False:
                spec = realm.heroes[hid]
                line = read("%s %s " % (realm.fill(spec.get("name_prompt") or "A name for %s? (Enter: %s)" % (
                    str(spec.get("call") or spec.get("title") or hid), realm.hero_name(hid))), ui.g("arrow")))
                if line and line.strip():
                    say(realm.rename(hid, line)[1], "success")

    def season():
        news = realm.end_season(choose)
        ui.gap()
        report(news)
        namings()
        if any(role == "combat" for _, role in news):
            sfx("hurt")
        if after:
            after(realm)

    def listed(kind):
        spent = realm.orders_left(kind) <= 0
        rows = works_lines(realm, kind, orders=not spent)
        if not rows:
            say("There is nothing to %s now." % kind, "hint")
        elif spent:
            say("This season's order to %s is given already. Next season:" % kind, "hint")
        for n, wid, head, text in rows:
            say("{key}%d{/} %s" % (n, head))
            if text:
                say(text, "hint", "   ")
        return rows

    helps = (HELP if anew else HELP.replace("{key}new{/} {hint}(a new game){/} ", "")) + (HERO_HELP if realm.heroes else "")
    arts = sorted({str(w.get("verb") or "use") for w in realm.workings.values()})    # the words workings are done by
    if realm.workings:
        helps += " " + " ".join("{key}%s{/} hero working" % v for v in arts) + " {key}workings{/}"
    if realm.gear:
        helps += " {key}give{/} gear hero {key}gear{/}"

    def named(table, text, among=None):
        """An id of a table (heroes, sites, a site's tasks) from what was typed: the id, the name, or how either starts."""
        text = " ".join(str(text).lower().split())
        keys = [k for k in table if among is None or k in among]
        if table is realm.heroes and among is not None and text.isdigit():       # a hero by his number in the roster
            roster = list(among)
            return roster[int(text) - 1] if 1 <= int(text) <= len(roster) else None
        names = {k: (realm.hero_name(k) if table is realm.heroes else str(table[k].get("name") or k)).lower()
                 for k in keys}
        for k in keys:
            if text and text in (k.lower(), names[k]):
                return k
        for k in keys:
            if text and (k.lower().startswith(text) or names[k].startswith(text)
                         or any(w.startswith(text) for w in names[k].split())):
                return k
        return None

    if s["turn"] == 0 and not s.get("met"):
        s["met"] = 1
        intro = realm.spec.get("intro") or []
        for t in intro if isinstance(intro, list) else [intro]:
            say(str(t), "story")
        say(helps, "hint")
    show(ui, realm)
    queued = None                                        # an order chosen in the menu: done as if it were typed
    while not s["result"]:
        keep_screen(ui, realm)                           # (what the last order changed shows at once)
        line, queued = (queued, None) if queued is not None else (read(None), None)
        if line is None:
            return "quit"
        words = line.strip().split()
        if not words:                                    # Enter alone: the orders, where the screen is kept
            from .. import menu as menus                 # (how the realm stands is on it already); else how it stands
            if ui.term.pinned and menus.able(ui):
                words = ["orders"]
            else:
                show(ui, realm)
                continue
        verb, rest = words[0].lower(), words[1:]
        if verb in ("quit", "q", "exit"):
            return "quit"
        if verb in ("new", "restart") and anew:          # a new game, from the title: asked first
            if not ui.term.interactive or ui.confirm("Begin a new game? This one stays as it was last saved."):
                return "new"
            continue
        if verb in ("songs", "song") and realm.spec.get("songs"):
            for text, role, ind in song_lines(realm) or [("Nobody is sung of yet.", "hint", " ")]:
                say(text, role, ind)
            continue
        whose = None                                     # a hero's number, or his name alone: his orders
        if not rest and realm.heroes and s.get("heroes"):
            whose = named(realm.heroes, verb, s["heroes"]) if verb.isdigit() else \
                next((k for k in s["heroes"] if verb in (k.lower(), realm.hero_name(k).lower())), None)
        if verb in ("orders", "o", "order") or whose:
            got = menu_over(ui, realm, orders_menu(realm, arts, bool(menu), digits=keys(), open_at=whose))
            queued = got.id if got is not None and got.id and got.id != "back" else None
            continue
        if verb in ("view", "screen", "text"):
            want = verb if verb in VIEWS else (rest[0].lower() if rest else "")
            if want not in VIEWS:
                want = "text" if view_of(realm) == "screen" else "screen"
            s["view"] = want
            if want == "screen" and not isinstance(realm.spec.get("panels"), dict):
                say("This realm has no screen of its own: it is told in words.", "hint")
            elif want == "screen" and not keep_screen(ui, realm):
                say("The screen cannot be kept at the top here (the window is too small, or this is not a "
                    "terminal): it is drawn above the words instead.", "hint")
            show(ui, realm)
            continue
        if verb in ("help", "h", "?"):
            say(helps, "hint")
        elif verb in ("end", "e", "next", "n", "pass"):
            season()
            if not s["result"]:
                show(ui, realm)
        elif verb in ("build", "b", "find", "f", "learn"):
            kind = "build" if verb in ("build", "b") else "find"
            if not rest and keys():                      # what can be built, as a menu
                from .. import menu as menus
                got = menu_over(ui, realm, menus.Menu(title=kind.capitalize(), items=work_items(realm, kind)))
                queued = got.id if got is not None and got.id != "back" else None
                continue
            if not rest:
                listed(kind)
                continue
            rows = works_lines(realm, kind)
            wid = rows[int(rest[0]) - 1][1] if rest[0].isdigit() and 1 <= int(rest[0]) <= len(rows) \
                else realm.find_work(" ".join(rest))
            if wid is None or realm.kind(wid) != kind:
                say("There is no such thing to %s. Try {key}%s{/} alone for the list." % (kind, kind), "error")
                continue
            done, text = realm.build(wid)
            say(text, "success" if done else "error")
            if done:
                sfx("craft")
        elif verb in ("hands", "hand") and (not rest or rest[0].lower() in ARRANGE):
            if rest:
                say(realm.arrange(rest[0].lower()))
            elif keys():
                got = menu_over(ui, realm, hands_menu(realm))
                queued = got.id if got is not None and got.id.startswith("hands ") else None
                if queued is None:
                    say(realm.hands_word(), "hint")
            else:
                tell(ui, [("table", works_rows(realm), ["Work", "Hands", "A hand brings"])], realm.fill)
                first = next((wid for wid in realm.works if realm.slots(wid)), "work")
                say(realm.hands_word() + " {key}put 2 %s{/}; {key}hands feed{/}, {key}hands guard{/}, "
                    "{key}hands even{/} set them all." % first, "hint")
        elif verb in ("put", "set", "hands") or (len(words) == 2 and (words[1].lstrip("+-").isdigit())
                                                 and realm.find_work(words[0])):
            if verb not in ("put", "set", "hands"):
                rest = [words[1], words[0]]
            nums = [w for w in rest if w.lstrip("+-").isdigit()]
            wid = realm.find_work(" ".join(w for w in rest if not w.lstrip("+-").isdigit()
                                           and w not in ("to", "on", "in")))
            if not nums or wid is None:
                say("Say how many and where: {key}put 3 fields{/}.", "error")
                continue
            n = int(nums[0])
            if nums[0][0] in "+-":
                n += s["hands"].get(wid, 0)
            done, text = realm.put(wid, n)
            say(text + " Idle: %d." % realm.idle(), "default" if done else "hint")
        elif verb in ("works", "w"):
            for k, w in realm.works.items():
                if w.get("finding") or not s["works"].get(k, 0):
                    continue
                gives = ["%s %s a hand" % (number(realm.f(t)(realm.env())), realm.label(st).lower())
                         for st, t in (w.get("yields") or {}).items()]
                hands = ", hands %d/%d" % (s["hands"].get(k, 0), realm.slots(k)) if w.get("hands") else ""
                say("{item}%s{/} x%d%s%s" % (realm.label(k), s["works"][k], hands,
                                             ": " + ", ".join(gives) if gives else ""))
            listed("build")
            listed("find")
        elif realm.workings and (verb in arts or verb == "use"):
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            mine = [k for k, w in realm.workings.items() if verb == "use" or str(w.get("verb") or "use") == verb]
            wid = named(realm.workings, " ".join(rest[1:]), mine) if hid and len(rest) > 1 else None
            if hid is None or wid is None:
                say("Say who, and what: {key}%s %s %s{/}. {key}workings{/} lists what each can do."
                    % (verb, next(iter(s.get("heroes", {})), "hero"), (mine or ["working"])[0]), "error")
                continue
            done, text = realm.work(hid, wid)
            say(text, "default" if done else "error")
        elif verb in ("workings", "arts", "art") and realm.workings:
            for text, role, indent in working_lines(realm):
                say(text, role, indent)
        elif verb == "teach" and realm.workings:
            roster = s.get("heroes", {})
            hid = named(realm.heroes, rest[0] if rest else "", roster)
            pupil = named(realm.heroes, rest[-1] if len(rest) > 2 else "", roster)
            wid = named(realm.workings, " ".join(w for w in rest[1:-1] if w != "to")) if len(rest) > 2 else None
            done, text = realm.teach(hid, wid, pupil) if hid and pupil and wid else (
                False, "Say who teaches, what, and whom: {key}teach sen ward ka{/}.")
            say(text, "success" if done else "error")
        elif verb in ("follow", "lead") and realm.following():
            hid = named(realm.heroes, next((w for w in rest if not w.isdigit()), ""), s.get("heroes", {}))
            nums = [w for w in rest if w.isdigit()]
            done, text = realm.follow(hid, int(nums[0])) if hid and nums else (
                False, "Say who, and how many: {key}follow gram 2{/}.")
            say(text + (" Idle: %d." % realm.idle() if done else ""), "default" if done else "error")
        elif verb == "give" and (realm.gear or realm.mounts):
            gid = named(realm.gear, rest[0] if rest else "") or named(realm.mounts, rest[0] if rest else "")
            hid = named(realm.heroes, rest[-1] if len(rest) > 1 else "", s.get("heroes", {}))
            done, text = realm.give(gid, hid) if gid and hid else (False, "Say what, and to whom: {key}give spear ilka{/}.")
            say(text, "default" if done else "error")
        elif verb in ("gear", "store", "armoury", "stable") and (realm.gear or realm.mounts):
            lines = ["{item}%s{/} x%d {hint}%s{/}" % (realm.label(k), n, str(realm.gear[k].get("text") or ""))
                     for k, n in s.get("store", {}).items() if n > 0]
            lines += ["{item}%s{/} x%d {hint}%s{/}" % (realm.label(k), n, str(realm.mounts[k].get("text") or "a mount, waiting"))
                      for k, n in s.get("stable", {}).items() if n > 0 and k in realm.mounts]
            for l in lines or ["{hint}Nothing is in store.{/}"]:
                say(l)
            for hid, h in s.get("heroes", {}).items():
                if h.get("gear"):
                    say("%s carries a %s." % (realm.Hero(hid), realm.label(h["gear"]).lower()), "hint")
        elif verb in ("rest", "stop", "leave") and realm.heroes:
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            done, text = realm.rest(hid) if hid else (False, "Say who: {key}rest ilka{/}.")
            say(text, "default" if done else "error")
        elif verb in ("send", "recall") and realm.heroes:
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            if hid is None:
                say("Say who, where, and what for: {key}send ilka ford scout{/}. {key}heroes{/} lists them.", "error")
                continue
            if verb == "recall" or len(rest) < 2:
                sid, tid = realm.hold, None
            else:
                seen = [k for k in realm.sites if realm.env().get("seen_" + k)]
                sid = named(realm.sites, " ".join(rest[1:]), seen)
                tid = None
                if sid is None and len(rest) > 2:        # the last word is what to do there
                    sid = named(realm.sites, " ".join(rest[1:-1]), seen)
                    tid = named(realm.tasks(sid), rest[-1]) if sid else None
                    if sid and tid is None:
                        say("There is no such thing to do at %s. {key}map{/} lists what there is." % realm.label(sid), "error")
                        continue
                if sid is None:
                    say("There is no such place. {key}map{/} lists them.", "error")
                    continue
            done, text = realm.send(hid, sid, tid)
            say(text, "default" if done else "error")
        elif verb in ("name", "rename") and realm.heroes:
            hid = named(realm.heroes, rest[0] if rest else "", s.get("heroes", {}))
            done, text = realm.rename(hid, " ".join(rest[1:])) if hid else (False, "Say who, and the name: {key}name ilka Kara{/}.")
            say(text, "success" if done else "error")
        elif verb in ("hero", "heroes", "sheet", "who") and realm.heroes and rest and \
                named(realm.heroes, " ".join(rest), s.get("heroes", {})):
            for text, role, indent in sheet_lines(realm, named(realm.heroes, " ".join(rest), s.get("heroes", {}))):
                say(text, role, indent)
        elif verb in ("heroes", "roster", "hero") and realm.heroes:
            lines = hero_lines(realm)
            for l in lines or ["{hint}No hero stands with the hold yet.{/}"]:
                say(l)
            for hid in s.get("heroes", {}):
                bits = ["%s %s" % (k, number(realm.stat(hid, k))) for k in realm.stat_names if realm.stat(hid, k)]
                text = str(realm.heroes[hid].get("text") or "")
                n = realm.to_next(hid)
                more = " %d deed%s to the next level." % (n, "" if n == 1 else "s") if n else ""
                say("%s: %s.%s %s" % (realm.Hero(hid), ", ".join(bits) or "no strengths", more, text), "hint", "   ")
        elif verb in ("map", "m", "sites", "land") and realm.sites:
            for text, role, indent in map_lines(realm):
                say(text, role, indent)
        elif verb in ("sky", "tide", "forecast"):
            sky = realm.forecast()
            if not sky:
                say("The sky says nothing here.", "hint")
            for i, name in enumerate(sky):
                note = (realm.tides.get("notes") or {}).get(name, "")
                say("{key}%s{/}: %s%s" % (realm.season(realm.turn + i), name, (" - " + note) if note else ""))
        elif verb in ("news", "log"):
            report([(t, r) for t, r in s.get("news", [])] or [("Nothing of note last season.", "hint")])
        elif verb in ("steward", "auto"):
            n = int(rest[0]) if rest and rest[0].isdigit() else 1
            for _ in range(max(1, min(n, 400))):
                if s["result"]:
                    break
                did = [d for d in tend(realm) if not d.startswith("put")]
                say("%s. The steward %s." % (realm.date(), "orders: " + ", ".join(did) if did else "sets the hands"),
                    "hint")
                mine, realm.fighter = realm.fighter, None    # (the steward's seasons: its fights are not played out)
                try:
                    news = realm.end_season(answer)
                finally:
                    realm.fighter = mine
                report(news)
                if after:
                    after(realm)
            if not s["result"]:
                show(ui, realm)
        elif verb in ("fights", "fight") and (realm.skirmish() or realm.battle()):
            want = rest[0].lower() if rest else ("play" if s.get("fights") == "auto" else "auto")
            both = realm.skirmish() and realm.battle()       # both ways of fighting: field (the first), or stands
            s["fights"] = "auto" if want in ("auto", "off", "leave") else \
                "stands" if both and want in ("stands", "stand", "rounds") else "play"
            say("Fights are %s.%s" % ("left to those who fight them" if s["fights"] == "auto"
                                      else "played out: a stand each round" if s["fights"] == "stands" or not realm.battle()
                                      else "led on the field: lanes, a reserve, captains",
                                      " ({key}fights field{/}, {key}fights stands{/}, {key}fights auto{/})" if both else ""),
                "hint")
        elif verb in ("menu", "options", "settings") and menu:
            act = menu("menu" if verb == "menu" else "options")
            if act in ("quit", "load") or (act == "new" and anew):
                return act
            if act == "save" and save:
                save()
            elif act == "help":
                say(helps, "hint")
        elif verb == "save":
            if save:
                save()
            else:
                say("There is nowhere to save here.", "error")
        elif verb == "load":
            return "load"
        elif verb in ("look", "l", "status"):
            show(ui, realm)
        else:
            say("Orders: " + helps, "hint")
    if s["result"] in ("won", "lost"):
        show_end(ui, realm, say)
    elif s.get("why"):
        say(s["why"], "story")
    return s["result"]


def play_scene(game, scene):
    """Play the realm of a CLIo scene, then the scene's (or the realm's) effects: won, lost (none: the
    game is won or lost), left (none: the game ends). The realm's state is kept in the game's variables,
    so a save holds it and a load goes on with it."""
    from .. import conditions
    w, ui = game.world, game.ui
    rid = scene.get("realm")
    spec = (getattr(game.data, "realms", None) or {}).get(rid) or {}
    kept = w.vars.setdefault("realms", {})
    realm = Realm(spec, rid, w.seed, kept.get(rid) if isinstance(kept.get(rid), dict) else None)
    told(realm, game.difficulty_given() if hasattr(game, "difficulty_given") else None)
    realm.outer = lambda key: game.word(key, realms=False)
    if realm.state.get("result") in ("won", "lost"):     # played to its end already: the scene is a scene again
        return "played"
    realm.state["result"] = None
    kept[rid] = realm.state
    if spec.get("music"):
        try:
            game.audio.music(spec["music"])
        except Exception:
            pass

    def read(prompt):
        try:
            return ui.prompt(prompt)
        except Exception as e:
            if e.__class__.__name__ == "QuitGame":
                return None
            raise

    def menu(word):                                      # the game's menu, or its options: what was chosen
        from .. import menu as menus
        if word == "options":
            menus.show(ui, menus.options(game))
            return None
        got = menus.show(ui, menus.game_menu(game, ("save", "load", "new", "help", "quit")))
        return got.id if got is not None else None

    def after(r):                                        # a season is a turn of the game: its triggers and quests
        while r.outbox and not game.over:
            conditions.run(r.outbox.pop(0), game)
        if not game.over:
            game.end_turn()
        if game.over and not r.state["result"]:
            r.state["result"] = "quit"

    while True:
        outcome = play(realm, ui, read, save=game.save_slot, audio=game.audio, after=after, menu=menu, anew=True)
        if outcome == "new":                             # a new game: the title, and the game's questions again
            game.begin_anew()
            return "new"
        if outcome != "load":
            break
        if getattr(game, "permadeath", False):
            game.say("There is no going back on a one-life run.", "error")
        elif game.load_slot():                           # the loaded game plays on from its own scene
            return "load"
    if game.over:
        return outcome
    stats = realm.stats()
    w.vars["realm_score"] = stats["score"]
    w.vars["seasons"] = stats["seasons"]
    if outcome == "won":
        w.flags["%s_won" % rid] = True
        end = realm.ending() or {}
        if end:
            w.flags["%s_%s" % (rid, realm.state["ending"])] = True
            w.vars["ending"] = str(end.get("name") or realm.state["ending"])
        effects = end.get("on_won") or scene.get("on_realm_won") or spec.get("on_won")
        if effects:
            conditions.run(effects, game)
        else:
            game.end_game("win", end.get("won_text") or spec.get("won_text") or "outro_win")
    elif outcome == "lost":
        effects = scene.get("on_realm_lost") or spec.get("on_lost")
        if effects:
            conditions.run(effects, game)
        else:
            game.end_game("lose", spec.get("lost_text") or "outro_lose")
    else:
        effects = scene.get("on_realm_quit")
        if effects:
            conditions.run(effects, game)
        else:
            game.over = "quit"
    if not game.over:
        game.resume_music()
    return outcome
