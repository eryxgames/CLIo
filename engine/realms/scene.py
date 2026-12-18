"""A realm as a scene of a CLIo game: played at the prompt, kept in the game's variables, ended by its effects."""
from __future__ import annotations

from .model import Realm, told
from .playing import play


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
