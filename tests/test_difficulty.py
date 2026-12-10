# SPDX-License-Identifier: Apache-2.0
# Copyright 2024-2026 Daniel Sandner
"""Levels of difficulty: a game's own names for them, and what rises with them (engine/difficulty.py)."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from helpers import Session, private_saves  # noqa: E402
from engine import difficulty as D  # noqa: E402
from engine import realm as R  # noqa: E402
from engine import records  # noqa: E402
from engine.data import GameData  # noqa: E402

RANKS = {
    "name": "Rank", "prompt": "At what rank?", "values": {"threat": 1, "hunger": 1},
    "levels": {
        "recruit": {"name": "Recruit", "description": "The wolves are fewer.", "values": {"threat": 0.5}, "score": 0.5},
        "soldier": {"description": "The ford as it is."},
        "commander": {"name": "Commander", "description": "More wolves, less to eat.", "score": 2,
                      "values": {"threat": 2, "hunger": 1.5}, "flags": ["hard_winter"],
                      "on_start": [{"set": "told_so"}],
                      "change": {"realms": {"ford": {"stocks": {"food": {"start": 9}}}}}},
    },
}


class LevelsTests(unittest.TestCase):
    def test_levels_rise_in_the_order_they_are_listed(self):
        d = D.Difficulty(RANKS)
        self.assertTrue(d)
        self.assertEqual(d.ids, ["recruit", "soldier", "commander"])
        self.assertEqual(d.default, "soldier")                               # the middle one, unless it is said
        self.assertEqual([d.rank(k) for k in d.ids], [1, 2, 3])
        self.assertEqual([d.harder(k) for k in d.ids], [-1, 0, 1])
        self.assertEqual((d.name("recruit"), d.name("soldier"), d.about("soldier")), ("Recruit", "Soldier", "The ford as it is."))
        self.assertEqual(d.values("recruit"), {"threat": 0.5, "hunger": 1})
        self.assertEqual(d.values("soldier"), {"threat": 1, "hunger": 1})
        self.assertEqual(d.values("commander"), {"threat": 2, "hunger": 1.5})
        self.assertEqual(d.names(), {"threat", "hunger"})
        self.assertEqual([d.score(k) for k in d.ids], [0.5, 1.0, 2.0])
        self.assertEqual(d.flags("commander"), ["hard_winter"])
        given = d.given("commander")
        self.assertEqual((given["id"], given["name"], given["label"], given["rank"], given["harder"], given["score"]),
                         ("commander", "Commander", "Rank", 3, 1, 2.0))
        json.dumps(given)                                                    # plain data: a save can hold it
        self.assertIsNone(d.given("general"))
        self.assertEqual((d.rank("general"), d.harder("general")), (0, 0))

    def test_a_list_of_names_is_enough_and_none_is_none(self):
        d = D.Difficulty({"levels": ["easy", "normal", "hard", "cruel"], "default": "normal"})
        self.assertEqual([d.harder(k) for k in d.ids], [-1, 0, 1, 2])
        self.assertEqual(d.name("cruel"), "Cruel")
        self.assertEqual(d.values("hard"), {})
        self.assertEqual(D.Difficulty(["easy", "hard"]).default, "easy")
        self.assertFalse(D.Difficulty(None))
        self.assertFalse(D.of({"title": "No levels"}))
        self.assertEqual(D.of({}).given(None), None)

    def test_a_level_that_waits_on_another(self):
        cfg = json.loads(json.dumps(RANKS))
        cfg["levels"]["marshal"] = {"name": "Marshal", "after": "commander", "opened": "Now: {name}."}
        cfg["levels"]["ghost"] = {"after": ["recruit", "soldier"], "after_played": "commander"}
        d = D.Difficulty(cfg)
        self.assertEqual((d.needs("marshal"), d.needs("ghost"), d.needs("soldier")),
                         ((["commander"], []), (["recruit", "soldier"], ["commander"]), ([], [])))
        self.assertEqual(d.open_ids(), ["recruit", "soldier", "commander"])
        self.assertEqual(d.open_ids({"won": ["commander"], "played": ["commander"]}), ["recruit", "soldier", "commander", "marshal"])
        self.assertTrue(d.open("ghost", {"won": ["recruit", "soldier"], "played": ["commander"]}))
        self.assertFalse(d.open("general"))
        folder = tempfile.mkdtemp(prefix="clio-difficulty-test-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.assertEqual(D.finished(folder), {"won": [], "played": []})
        self.assertEqual(D.finish(folder, d, "commander", False), [])        # lost: played, not won
        self.assertEqual(D.finished(folder), {"won": [], "played": ["commander"]})
        self.assertEqual(D.finish(folder, d, "commander", True), ["marshal"])
        self.assertEqual(D.finish(folder, d, "commander", True), [])         # (opened once)
        self.assertEqual(D.finish(folder, d, "general", True), [])
        D.finish(folder, d, "recruit", True)
        self.assertEqual(D.finish(folder, d, "soldier", True), ["ghost"])
        self.assertEqual(D.finished(folder), {"won": ["commander", "recruit", "soldier"],
                                              "played": ["commander", "recruit", "soldier"]})
        with open(os.path.join(folder, D.FILE), "w") as f:
            f.write("not json")
        self.assertEqual(D.finished(folder), {"won": [], "played": []})      # a damaged file: nothing finished

        class Data:
            def __init__(self, cfg):
                self.config = {"difficulty": cfg}
        bad = {"default": "b", "levels": {"a": {"after": "z"}, "b": {"after": "a", "after_played": 3}, "c": {"after": ["c"]}}}
        text = "\n".join(D.problems(Data(bad)))
        for part in ("level 'a': after names 'z', which is none of the levels (a, b, c)",
                     "level 'b': after_played should be a level's id, or a list of them",
                     "level 'c': after names itself: it could never be opened",
                     "its default 'b' waits on another level"):
            self.assertIn(part, text)
        self.assertEqual(D.problems(Data(cfg)), [])

    def test_one_thing_laid_over_another(self):
        under = {"a": {"b": 1, "c": [1, 2]}, "d": 4}
        over = {"a": {"c": [3], "e": {"f": 1}}, "g": 5}
        got = D.merged(under, over)
        self.assertEqual(got, {"a": {"b": 1, "c": [3], "e": {"f": 1}}, "d": 4, "g": 5})
        self.assertEqual(under, {"a": {"b": 1, "c": [1, 2]}, "d": 4})        # neither is touched
        got["a"]["e"]["f"] = 2
        self.assertEqual(over["a"]["e"], {"f": 1})

    def test_what_is_wrong_is_said(self):
        class Data:
            def __init__(self, cfg, **tables):
                self.config = {"difficulty": cfg, "modes": {"story": {"difficulty": "general"}}}
                self.__dict__.update(tables)
        self.assertEqual(D.problems(type("X", (), {"config": {}})()), [])
        self.assertIn("should be an object", D.problems(Data("hard"))[0])
        self.assertIn("it has no levels", D.problems(Data({"levels": {}}))[0])
        bad = {"default": "general", "values": {"threat": "many", "harder": 1},
               "levels": {"easy": {"values": {"wolves": 2, "threat": "few"}, "score": 0, "flags": 3, "on_start": "x",
                                   "change": {"songs": {}, "realms": {"moor": {}}, "items": []}},
                          "hard": 7, "cruel": {"values": {"wolves": 3}}}}
        text = "\n".join(D.problems(Data(bad, realms={"ford": {}}, items={})))
        for part in ("level 'hard': should be an object", "default 'general' is none of its levels (easy, hard, cruel)",
                     "the value 'threat' is not a number", "'harder' is the engine's own name",
                     "level 'easy': the value 'threat' is not a number",
                     "level 'cruel': sets 'wolves', which has no number at the other levels",
                     "score should be a number above 0", "flags should be a name or a list of names",
                     "on_start should be a list of effects", "change cannot reach 'songs'",
                     "change realms names 'moor', which the game has not", "change items should be an object of ids",
                     "mode 'story': its difficulty 'general' is none of the levels"):
            self.assertIn(part, text)
        self.assertEqual(D.problems(Data(RANKS, realms={"ford": {}})), ["mode 'story': its difficulty 'general' is none of the levels (recruit, soldier, commander)"])


class GameTests(unittest.TestCase):
    def game(self, levels=RANKS, realm=None, template="realm", more=None):
        folder = os.path.join(tempfile.mkdtemp(prefix="clio-difficulty-test-"), "ford")
        shutil.copytree(os.path.join(ROOT, "templates", template), folder)
        self.addCleanup(shutil.rmtree, os.path.dirname(folder), True)

        def edit(name, change):
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as f:
                blob = json.load(f)
            change(blob)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(blob, f)
        edit("game.json", lambda blob: blob.update({"difficulty": levels, "score": {"realm_score": 1}}, **(more or {})))
        if template == "realm":
            def ford(blob):
                blob["ford"].update({"threat_scale": "threat", "reckoning": True})
                blob["ford"]["people"]["eats"] = {"food": "hunger"}
                blob["ford"]["threats"]["wolves"].update({"if": "1", "chance": 1, "strength": 4})
                blob["ford"].update(realm or {})
            edit("realms.json", ford)
        return folder

    def test_the_games_tables_as_they_are_at_a_level(self):
        data = GameData(self.game())
        self.assertEqual(data.validate(), [])
        self.assertEqual(data.realms["ford"]["stocks"]["food"]["start"], 14)
        data.at_difficulty("commander")
        self.assertEqual((data.difficulty_now, data.realms["ford"]["stocks"]["food"]["start"]), ("commander", 9))
        self.assertEqual(data.plain("realms")["ford"]["stocks"]["food"]["start"], 14)
        self.assertEqual(data.realms["ford"]["stocks"]["wood"], data.plain("realms")["ford"]["stocks"]["wood"])
        data.at_difficulty("recruit")                                        # (a level with no change: as the files say)
        self.assertEqual((data.difficulty_now, data.realms["ford"]["stocks"]["food"]["start"]), ("recruit", 14))
        data.at_difficulty("commander")
        data.at_difficulty(None)
        self.assertEqual((data.difficulty_now, data.realms["ford"]["stocks"]["food"]["start"]), (None, 14))

    def test_a_realm_reads_the_levels_numbers(self):
        data = GameData(self.game())
        at = {lid: R.make(data, "ford", 1, None, lid) for lid in ("recruit", "soldier", "commander")}
        self.assertEqual([at[k].env()["threat"] for k in at], [0.5, 1.0, 2.0])
        self.assertEqual([at[k].env()["harder"] for k in at], [-1.0, 0.0, 1.0])
        self.assertEqual([at[k].env()["difficulty"] for k in at], [1.0, 2.0, 3.0])
        self.assertEqual([at[k].state["stocks"]["food"] for k in at], [14.0, 14.0, 9.0])
        for r in at.values():
            r.end_season()
        self.assertEqual([[c["strength"] for c in at[k].state["coming"]] for k in at], [[2], [4], [8]])
        self.assertEqual(at["commander"].clone().env()["threat"], 2.0)       # a copy to try things on is at the level too
        self.assertEqual(R.make(data, "ford").state["difficulty"]["id"], "commander")   # the level laid on the data now
        data.at_difficulty(None)
        self.assertEqual(R.make(data, "ford").state["difficulty"]["id"], "soldier")     # else the default
        rows = dict(at["commander"].tally_rows())
        self.assertEqual(rows["Rank"], "Commander (score x 2)")
        self.assertEqual(dict(at["soldier"].tally_rows())["Rank"], "Soldier")
        plain = R.Realm(data.realms["ford"], "ford")                         # told of no level: nothing is scaled away
        self.assertEqual((plain.env()["harder"], plain.env()["difficulty"]), (0.0, 0.0))
        self.assertNotIn("Rank", dict(plain.tally_rows()))

    def test_what_a_level_breaks_is_said_of_the_level(self):
        levels = json.loads(json.dumps(RANKS))
        levels["levels"]["commander"]["change"]["realms"]["ford"]["stocks"]["food"]["max"] = "24 + granaries"
        problems = GameData(self.game(levels)).validate()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("at difficulty 'commander': realm 'ford'", problems[0])
        self.assertIn("granaries", problems[0])
        text = "\n".join(GameData(self.game(realm={"stocks": {"food": 5, "threat": 1}})).validate())
        self.assertIn("'threat' is both a number of the game's difficulty and a stock", text)
        text = "\n".join(GameData(self.game(realm={"threat_scale": "wolfishness"})).validate())
        self.assertIn("threat_scale reads wolfishness, which nothing gives", text)

    def test_a_game_played_at_a_level(self):
        folder = self.game()
        s = Session(folder, ["e", "2", "save"], seed=3, difficulty="commander")
        saves = private_saves(s)
        s.run()
        w = s.world
        self.assertEqual((w.vars["difficulty"], w.vars["harder"], w.vars["threat"], w.vars["hunger"]), ("commander", 1, 2, 1.5))
        self.assertTrue(w.flags["difficulty_commander"] and w.flags["hard_winter"] and w.flags["told_so"])
        self.assertEqual(s.game.difficulty, "commander")
        state = w.vars["realms"]["ford"]
        self.assertEqual((state["difficulty"]["id"], state["difficulty"]["values"]["threat"]), ("commander", 2))
        self.assertEqual([c["strength"] for c in state["coming"]], [8])
        self.assertEqual(s.game.data.realms["ford"]["stocks"]["food"]["start"], 9)
        self.assertIn("Commander", s.game.resumable()[0][1])                 # the saved game says its level
        w.vars["realm_score"] = 40
        self.assertEqual(records.score(s.game), 80)                          # a harder level is worth more
        again = Session(folder, [], seed=3)                                  # a load lays the tables as they were for it
        again.game.save_dir = saves
        self.assertEqual(again.game.data.realms["ford"]["stocks"]["food"]["start"], 14)
        self.assertEqual(again.game.difficulty, "soldier")
        self.assertTrue(again.game.load_slot())
        self.assertEqual(again.game.difficulty, "commander")
        self.assertEqual(again.game.data.realms["ford"]["stocks"]["food"]["start"], 9)
        again.game.new_world(3)                                              # and a new game starts from the files
        self.assertEqual(again.game.data.realms["ford"]["stocks"]["food"]["start"], 14)

    def test_the_level_is_the_default_unless_asked_or_fixed(self):
        folder = self.game()
        plain = Session(folder, ["e", "2"], seed=3)
        plain.run()
        self.assertEqual((plain.world.vars["difficulty"], plain.world.vars["threat"]), ("soldier", 1))
        self.assertFalse(plain.world.flags.get("hard_winter"))
        self.assertNotIn("At what rank?", plain.text)
        asked = Session(folder, ["1", "e", "2"], seed=3, difficulty="?")
        text = asked.run()
        self.assertEqual(asked.world.vars["difficulty"], "recruit")
        flat = " ".join(text.split())
        for part in ("At what rank?", "Recruit", "The wolves are fewer.", "Commander", "More wolves, less to eat."):
            self.assertIn(part, flat)
        self.assertEqual([c["strength"] for c in asked.world.vars["realms"]["ford"]["coming"]], [2])
        modes = {"modes": {"long": {"name": "Long"}, "drill": {"name": "Drill", "difficulty": "commander"},
                           "walk": {"name": "Walk", "difficulty": False}}}
        folder = self.game(more=modes)
        self.assertEqual(GameData(folder).validate(), [])
        fixed = Session(folder, ["e", "2"], seed=3, mode="drill", difficulty="?")
        fixed.run()
        self.assertEqual(fixed.world.vars["difficulty"], "commander")        # the mode's own level: nothing is asked
        self.assertNotIn("At what rank?", fixed.text)
        none = Session(folder, ["e", "2"], seed=3, mode="walk", difficulty="?")
        none.run()
        self.assertEqual(none.world.vars["difficulty"], "soldier")

    def test_a_level_opens_when_another_is_won(self):
        levels = json.loads(json.dumps(RANKS))
        levels["levels"]["soldier"]["text"] = "You have chosen to soldier on. Walk well."
        levels["levels"]["marshal"] = {"name": "Marshal", "description": "Everything, at once.", "after": "commander",
                                       "values": {"threat": 3}}
        levels["opened"] = "A new rank is open: {name}."
        folder = self.game(levels)
        self.assertEqual(GameData(folder).validate(), [])
        first = Session(folder, ["2", "e", "2"], seed=3, difficulty="?")
        saves = private_saves(first)
        flat = " ".join(first.run().split())
        self.assertIn("Commander", flat)
        self.assertNotIn("Marshal", flat)                                    # it waits: not shown
        self.assertIn("You have chosen to soldier on. Walk well.", flat)     # the level's own line, once it is picked
        self.assertEqual(first.world.vars["difficulty"], "soldier")
        first.game.finish_run("win")
        self.assertNotIn("A new rank is open", first.text)                   # (won as a soldier: nothing opens)
        hard = Session(folder, [], seed=3, difficulty="commander").start()
        hard.game.save_dir = saves
        hard.game.finish_run("lose")
        self.assertNotIn("A new rank is open", hard.text)                    # lost: not yet
        hard.game.finish_run("win")
        self.assertIn("A new rank is open: Marshal.", hard.text)
        again = Session(folder, ["4", "e", "2"], seed=3, difficulty="?")
        again.game.save_dir = saves
        flat = " ".join(again.run().split())
        self.assertIn("Marshal", flat)
        self.assertIn("Everything, at once.", flat)
        self.assertEqual((again.world.vars["difficulty"], again.world.vars["threat"]), ("marshal", 3))
        asked = Session(folder, [], seed=3, difficulty="marshal").start()    # asked for outright: it need not be open
        self.assertEqual(asked.world.vars["difficulty"], "marshal")

    def test_a_level_changes_the_world_a_new_game_starts_from(self):
        levels = {"levels": {"easy": {}, "hard": {"change": {"items": {"corkscrew": {"description": "Bent. Blunt."},
                                                                         "ghost": {"name": "Not there"}}}}}}
        folder = self.game(levels, template="starter")
        text = "\n".join(GameData(folder).validate())
        self.assertIn("change items names 'ghost', which the game has not", text)
        hard = Session(folder, [], seed=1, difficulty="hard").start()
        self.assertEqual(hard.world.items["corkscrew"]["description"], "Bent. Blunt.")
        self.assertEqual(hard.world.items["corkscrew"]["name"], "Corkscrew")
        self.assertNotIn("ghost", hard.world.items)
        self.assertEqual((hard.world.vars["difficulty"], hard.world.vars["harder"]), ("hard", 1))
        easy = Session(folder, [], seed=1).start()
        self.assertEqual(easy.world.items["corkscrew"]["description"], "Sturdy. Pointed.")
        self.assertEqual(easy.game.data.items["corkscrew"]["description"], "Sturdy. Pointed.")
        self.assertEqual(hard.game.data.items["corkscrew"]["description"], "Sturdy. Pointed.")

    def test_the_steward_plays_a_level(self):
        import contextlib
        import io
        from engine.realms import cli
        folder = self.game()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main([folder, "ford", "1", "--difficulty", "recruit"])
            code = cli.main([folder, "ford", "1", "--difficulty", "general"])
        self.assertEqual(code, 2)
        self.assertIn("ford at Recruit: stood", out.getvalue())
        self.assertIn("No level of difficulty called 'general' (it has: recruit, soldier, commander).", out.getvalue())


if __name__ == "__main__":
    unittest.main()
