# SPDX-License-Identifier: Apache-2.0
# Copyright 2024-2026 Daniel Sandner
"""Realms (engine/realm.py): the calendar and the tides, names for formulas, works and hands, the
season (yields, hunger, growth), orders, effects, threats told ahead, events and their choices, how a
realm ends, the steward, checks, and the realm starter played at a prompt, saved and loaded; sites,
roads, heroes sent to tasks, mounts, and threats that walk the roads and are met on them."""
from unittest import mock
import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from helpers import Session  # noqa: E402
from engine import realm as R  # noqa: E402
from engine.realms import ordermenu  # noqa: E402
from engine.data import GameData  # noqa: E402
from engine.realm import Realm  # noqa: E402
from engine.term import visible_len  # noqa: E402

STARTER = os.path.join(ROOT, "templates", "realm")
HOLD = {
    "name": "Hold",
    "calendar": {"seasons": ["Thaw", "Long Day", "Frost"], "length": 9, "start_year": 3},
    "tides": {"levels": ["Low", "High"], "weights": [1, 1], "forecast": 2},
    "stocks": {"food": {"start": 10, "max": "20 + 10 * barn"}, "wood": 6, "dread": {"start": 0, "show": False}},
    "values": {"watch": {"formula": "1 + 2 * wall + gate_hands", "show": True}},
    "people": {"start": 4, "eats": {"food": 1}, "growth": "0.5 if food >= people else 0", "room": "4 + 2 * hut"},
    "works": {
        "plot": {"start": 1, "staff": 2, "hands": 2, "max": 2, "cost": {"wood": 3}, "yields": {"food": "0 if frost else 3"}},
        "hut": {"cost": {"wood": 2}, "dearer": 0.5, "max": 3},
        "barn": {"cost": {"wood": 4}, "max": 1, "needs": "hut >= 1", "needs_text": "Huts first."},
        "wall": {"cost": {"wood": 5}, "max": 1},
        "gate": {"cost": {"wood": 1}, "max": 1, "hands": 2},
        "lore": {"name": "Old songs", "finding": True, "cost": {"food": 2}, "on_built": [{"set": "sung"}]},
    },
    "threats": {"wolves": {"called": True, "strength": 3, "against": "watch", "swing": 0.001,
                           "on_held": [{"stock": {"food": 1}}], "on_lost": [{"people": -1}]}},
}


def hold(seed=1, **more):
    spec = copy.deepcopy(HOLD)
    spec.update(more)
    return Realm(spec, "hold", seed)


class Data:
    def __init__(self, realms, scenes=None):
        self.realms = realms
        self.scenes = scenes or {}


class CalendarTests(unittest.TestCase):
    def test_seasons_years_and_names_for_formulas(self):
        r = hold()
        self.assertEqual((r.season(), r.year(), r.date()), ("Thaw", 3, "Year 3, Thaw"))
        self.assertEqual((r.season(4), r.year(4)), ("Long Day", 4))
        e = r.env()
        self.assertEqual((e["thaw"], e["long_day"], e["frost"]), (1.0, 0.0, 0.0))
        self.assertEqual((e["people"], e["idle"], e["plot"], e["plot_hands"], e["left"]), (4.0, 2.0, 1.0, 2.0, 9.0))
        self.assertEqual(R.name_of("High Sun"), "high_sun")
        self.assertEqual(e[R.name_of(r.levels[r.tide()])], 1.0)

    def test_the_tide_is_the_same_whoever_asks_and_depends_on_the_seed(self):
        a, b = hold(7), hold(7)
        self.assertEqual([a.tide(t) for t in range(40)], [b.tide(t) for t in range(40)])
        self.assertEqual([a.clone(blind=True).tide(t) for t in range(40)], [a.tide(t) for t in range(40)])
        self.assertNotEqual([a.tide(t) for t in range(40)], [hold(8).tide(t) for t in range(40)])
        self.assertEqual(len(a.forecast()), 3)
        far = hold(7, tides={"levels": ["Low", "High"], "forecast": "1 + 3 * sung"})
        self.assertEqual(len(far.forecast()), 2)
        far.build("lore")                                        # a finding lengthens what is read ahead
        self.assertEqual(len(far.forecast()), 5)
        self.assertEqual(a.forecast()[1], a.levels[a.tide(1)])

    def test_tides_rise_through_the_years_and_with_a_season(self):
        flat = hold(1, tides={"levels": ["a", "b", "c"], "weights": [1, 0, 0]})
        self.assertEqual({flat.tide(t) for t in range(9)}, {0})
        risen = hold(1, tides={"levels": ["a", "b", "c"], "weights": [1, 0, 0], "rise": 2})
        self.assertEqual(risen.tide(0), 0)
        self.assertGreaterEqual(risen.tide(8), 1)
        frost = hold(1, tides={"levels": ["a", "b", "c"], "weights": [1, 0, 0], "by_season": {"Frost": 1}})
        self.assertEqual([frost.tide(t) for t in range(3)], [0, 0, 1])


class SeasonTests(unittest.TestCase):
    def test_works_yield_by_the_hand_people_eat_and_stocks_keep_their_bounds(self):
        r = hold()
        self.assertEqual(r.flows()["food"], 2 * 3 - 4)
        r.end_season()
        self.assertEqual(r.state["stocks"]["food"], 12)
        r.state["stocks"]["food"] = 19
        r.end_season()
        self.assertEqual(r.state["stocks"]["food"], 20)          # its max, without a barn
        self.assertEqual(r.turn, 2)

    def test_hunger_takes_people_and_the_hands_they_were(self):
        r = hold()
        r.state["stocks"]["food"] = 0
        r.state["hands"]["plot"] = 0
        news = r.end_season()
        self.assertEqual(r.state["people"], 2)                   # all of the need unmet: half of them go
        self.assertTrue(any("not enough food" in t for t, _ in news))
        self.assertLessEqual(sum(r.state["hands"].values()), r.state["people"])

    def test_people_grow_while_there_is_room(self):
        r = hold()
        r.state["works"]["hut"] = 1
        for _ in range(2):
            r.end_season()
        self.assertEqual(r.state["people"], 5)
        r.state["works"]["hut"] = 0
        r.state["people"] = 4
        for _ in range(2):
            r.end_season()
        self.assertEqual(r.state["people"], 4)                   # no room

    def test_the_same_orders_play_the_same_years(self):
        def run(seed):
            r = Realm(GameData(STARTER).realms["ford"], "ford", seed)
            R.steward(r)
            return r.state_hash()
        self.assertEqual(run(4), run(4))
        self.assertNotEqual(run(4), run(5))


class OrderTests(unittest.TestCase):
    def test_building_costs_is_dearer_each_time_and_has_a_most(self):
        r = hold()
        self.assertEqual(r.build("hut"), (True, "Hut: built."))
        self.assertEqual(r.state["stocks"]["wood"], 4)
        self.assertIn("order to build is given", r.build("hut")[1])
        r.end_season()
        self.assertEqual(r.cost("hut"), {"wood": 3})             # half as much again
        r.state["works"]["hut"] = 3
        self.assertEqual(r.build("hut"), (False, "There is no room for another."))

    def test_needs_costs_and_findings(self):
        r = hold()
        self.assertEqual(r.build("barn"), (False, "Huts first."))
        self.assertNotIn("barn", [w for w, _ in r.open_works("build")])
        self.assertEqual(r.build("wall")[0], True)
        self.assertEqual(r.build("lore"), (True, "Old songs: known."))      # a finding is its own order
        self.assertIn("sung", r.state["flags"])
        self.assertEqual(r.env()["sung"], 1.0)
        self.assertEqual(r.build("lore"), (False, "It is known already."))
        r.end_season()
        r.state["stocks"]["wood"] = 0
        self.assertEqual(r.build("gate"), (False, "It wants 1 wood more."))

    def test_hands_go_as_far_as_places_and_idle_hands_allow(self):
        r = hold()
        self.assertEqual(r.put("plot", 5), (False, "Plot keeps 2."))
        self.assertEqual(r.put("plot", 0)[1], "Plot: 0 of 2.")
        self.assertEqual(r.idle(), 4)
        self.assertEqual(r.put("hut", 1), (False, "Hut takes no hands."))
        r.state["works"]["plot"] = 2
        r.state["works"]["gate"] = 1
        r.put("plot", 4)
        self.assertEqual(r.put("gate", 2), (False, "Gate keeps 0."))        # no one is idle
        self.assertEqual(r.find_work("pl"), "plot")
        self.assertEqual(r.find_work("old songs"), "lore")
        self.assertIsNone(r.find_work("mill"))


class EffectTests(unittest.TestCase):
    def test_effects_change_stocks_people_works_and_flags(self):
        r = hold()
        news = []
        r.do([{"stock": {"food": "people", "wood": -100}, "say": "A cart comes.", "role": "success"},
              {"people": 1}, {"work": {"hut": 2}}, {"set": ["a", "b"]}, {"clear": "a"},
              {"if": "b", "then": [{"stock": {"dread": 3}}], "else": [{"stock": {"dread": 9}}]},
              {"game": [{"set": "seen_by_the_game"}]}], news)
        s = r.state
        self.assertEqual((s["stocks"]["food"], s["stocks"]["wood"], s["stocks"]["dread"]), (14, 0, 3))
        self.assertEqual((s["people"], s["works"]["hut"], s["flags"]), (5, 2, ["b"]))
        self.assertEqual(news, [("A cart comes.", "success")])
        self.assertEqual(r.outbox, [[{"set": "seen_by_the_game"}]])
        r.do({"random": [[{"set": "x"}], [{"set": "y"}]]}, news)
        self.assertEqual(len(set(s["flags"]) & {"x", "y"}), 1)
        r.do({"lose": "The hold is ash."}, news)
        self.assertEqual((s["result"], s["why"]), ("lost", "The hold is ash."))

    def test_works_lost_take_their_hands(self):
        r = hold()
        r.do({"work": {"plot": -1}}, [])
        self.assertEqual((r.state["works"]["plot"], r.state["hands"]["plot"]), (0, 0))


class ThreatTests(unittest.TestCase):
    def test_a_threat_is_told_a_season_ahead_and_met_by_the_watch(self):
        r = hold()
        news = []
        r.do({"threat": "wolves"}, news)
        self.assertEqual(r.state["coming"], [{"id": "wolves", "strength": 3, "at": 1}])
        self.assertEqual(news[0][1], "warning")
        self.assertEqual(r.odds(r.state["coming"][0]), 0.0)
        text = " ".join(l[1] for l in R.status_lines(r) if l[0] == "text")
        self.assertIn("Wolves: strength 3, in 2 seasons. Watch 1 - no hope of holding.", text)
        r.end_season()
        self.assertEqual(r.state["people"], 4)                   # not yet
        r.state["works"]["wall"] = 1
        self.assertEqual(r.odds(r.state["coming"][0]), 0.5)      # as strong as the watch: either way
        r.state["works"]["gate"] = 1
        self.assertEqual(r.put("gate", 1)[0], True)
        self.assertEqual(r.odds(r.state["coming"][0]), 1.0)
        food = r.state["stocks"]["food"]
        news = r.end_season()
        self.assertEqual(r.state["coming"], [])
        self.assertEqual(r.state["stocks"]["food"], food + 2 + 1)        # the season's, and the held effect's
        self.assertIn(("Wolves came, and the hold stood.", "success"), news)
        self.assertEqual(r.stats()["held"], 1)

    def test_a_threat_that_breaks_in_and_one_that_comes_by_itself(self):
        r = hold()
        r.do({"threat": "wolves"}, [])
        r.end_season()
        r.end_season()
        self.assertEqual((r.state["people"], r.stats()["lost"]), (3, 1))
        spec = copy.deepcopy(HOLD)
        spec["threats"]["wolves"] = {"if": "frost", "chance": 1, "strength": "2 + turn", "warn": 1}
        r = Realm(spec, "hold", 1)
        r.end_season()
        r.end_season()
        self.assertEqual(r.state["coming"], [])
        r.end_season()                                           # the frost ends: sighted
        self.assertEqual(r.state["coming"], [{"id": "wolves", "strength": 4, "at": 3}])


class EventTests(unittest.TestCase):
    def test_events_fire_once_or_every_so_often_and_ask(self):
        asked = []

        def choose(realm, event, options, news):
            asked.append((event["id"], [o["text"] for o in options]))
            return len(options) - 1
        r = hold(events=[
            {"id": "cart", "if": "turn >= 1", "text": "A cart.", "do": [{"stock": {"wood": 2}}]},
            {"id": "toll", "once": False, "every": 3, "text": "The toll.", "choices": [
                {"text": "Pay.", "if": "food >= 100", "do": [{"stock": {"food": -100}}]},
                {"text": "Feast.", "say": "They feast.", "do": [{"stock": {"food": -1}}]},
                {"text": "Refuse.", "do": [{"set": "refused"}]}]},
            {"id": "never", "chance": 0, "do": [{"lose": "no"}]}])
        news = [r.end_season(choose) for _ in range(6)]
        self.assertEqual([t for t, _ in news[0]], [])
        self.assertIn(("A cart.", "story"), news[1])
        self.assertEqual(sum(("A cart.", "story") in n for n in news), 1)
        self.assertEqual(asked, [("toll", ["Feast.", "Refuse."])] * 2)   # the third and the sixth season
        self.assertIn("refused", r.state["flags"])
        self.assertIsNone(r.state["result"])
        r2 = hold(events=r.events)
        for _ in range(3):
            r2.end_season()                                       # no one to ask: the first that may be chosen
        self.assertEqual(r2.state["news"][-1], ["They feast.", "story"])


class EndTests(unittest.TestCase):
    def test_a_realm_stands_at_its_last_season_or_ends_by_a_formula(self):
        r = hold(end_text="Nine seasons.")
        r.state["stocks"]["food"] = 20
        for _ in range(9):
            r.end_season()
        self.assertEqual((r.state["result"], r.state["why"], r.turn), ("won", "Nine seasons.", 9))
        self.assertEqual(r.end_season(), [])
        r = hold(fail_if="wood < 1", fail_text="No wood.")
        r.state["stocks"]["wood"] = 0
        r.end_season()
        self.assertEqual((r.state["result"], r.state["why"]), ("lost", "No wood."))
        r = hold(win_if="hut >= 1")
        r.build("hut")
        r.end_season()
        self.assertEqual(r.state["result"], "won")
        r = hold()
        r.state["people"] = 0
        r.end_season()
        self.assertEqual((r.state["result"], r.state["why"]), ("lost", "No one is left."))
        self.assertEqual(r.worth() < -1e5, True)


class StewardTests(unittest.TestCase):
    def test_trying_things_on_copies_changes_nothing(self):
        r = hold()
        before = r.state_hash()
        R.ahead(r, 5)
        r.clone(blind=True).end_season()
        self.assertEqual(r.state_hash(), before)

    def test_the_steward_keeps_the_starter_standing_and_its_orders_play_back(self):
        spec = GameData(STARTER).realms["ford"]
        for seed in (1, 2, 3):
            journal = []
            r = R.steward(Realm(spec, "ford", seed), journal=journal)
            self.assertEqual(r.state["result"], "won", seed)
            self.assertGreaterEqual(r.state["people"], 8, seed)
            again = Realm(spec, "ford", seed)
            for turn, did in journal:                             # the orders, as a player would type them
                self.assertEqual(again.turn, turn)
                for line in did:
                    verb, rest = line.split(" ", 1)
                    if verb == "put":
                        again.state["hands"][rest.split(" ", 1)[1]] = 0
                for line in did:
                    verb, rest = line.split(" ", 1)
                    if verb == "put":
                        n, wid = rest.split(" ", 1)
                        again.put(wid, int(n))
                    else:
                        self.assertTrue(again.build(rest)[0], line)
                again.end_season(R.answer)
            self.assertEqual(again.state_hash(), r.state_hash(), seed)

    def test_the_steward_feeds_people_before_it_builds(self):
        r = hold()
        R.tend(r)
        self.assertEqual(r.state["hands"]["plot"], 2)
        r.state["stocks"]["wood"] = 30
        for _ in range(6):
            R.tend(r)
            r.end_season(R.answer)
        self.assertGreaterEqual(r.state["people"], 4)
        self.assertGreaterEqual(r.state["works"]["hut"], 1)


LAND = {
    "sites": {
        "hold": {"name": "the Hold", "hold": True},
        "ford": {"name": "the Ford", "roads": {"hold": 2}},
        "fen": {"name": "the Fen", "kind": "lair", "roads": {"ford": {"seasons": 2, "ground": "fen"}},
                "tasks": {"clear": {"name": "Clear", "if": "might >= 3", "if_text": "Too strong for one so green.",
                                    "say": "The fen is quiet.", "do": [{"set": "cleared", "stock": {"wood": 4}},
                                                                       {"mount": {"who": "strider"}}]},
                          "fish": {"once": False, "seasons": 1, "chance": 0, "hurt": 1, "fail": [{"stock": {"food": -1}}]}}},
        "cave": {"name": "the Cave", "if": "sung", "roads": {"hold": 1},
                 "tasks": {"sing": {"if": "voice", "do": [{"hero": "ost"}]}}},
    },
    "mounts": {"strider": {"name": "Strider", "ground": ["fen"]}},
    "heroes": {"ilka": {"name": "Ilka", "title": "Rider", "start": True, "might": 3},
               "sen": {"name": "Sen", "title": "Weaver", "start": True, "voice": 2, "at": "ford"},
               "ost": {"name": "Ost", "might": 1}},
    "threats": {"wolves": HOLD["threats"]["wolves"],
                "boars": {"called": True, "from": "fen", "strength": 3, "swing": 0.001, "field": "might + 2 * voice",
                          "on_met": [{"stock": {"food": 5}}], "on_lost": [{"people": -1}]},
                "crows": {"called": True, "from": "fen", "to": "ford", "strength": 9, "swing": 0.001, "hurt": 3,
                          "on_reached": [{"set": "crowed"}]}},
}


def land(seed=1, **more):
    return hold(seed, **dict(copy.deepcopy(LAND), **more))


class LandTests(unittest.TestCase):
    def test_roads_go_both_ways_and_the_quickest_is_taken(self):
        r = land()
        self.assertEqual(r.hold, "hold")
        self.assertEqual(r.route("hold", "fen"), ["ford", "fen"])
        self.assertEqual(r.route("fen", "hold"), ["ford", "hold"])
        self.assertEqual(r.route("hold", "hold"), [])
        self.assertEqual(r.trip("ilka", "fen"), 4)
        self.assertIsNone(Realm({"sites": {"a": {"hold": True}, "b": {}}}).route("a", "b"))

    def test_heroes_start_where_they_are_put_and_formulas_read_those_at_the_hold(self):
        r = land(values={"watch": {"formula": "1 + might + voice", "show": True}})
        self.assertEqual(sorted(r.state["heroes"]), ["ilka", "sen"])
        e = r.env()
        self.assertEqual((e["heroes"], e["ilka"], e["ost"], e["might"], e["voice"], e["watch"]), (2, 1, 0, 3, 0, 4))
        self.assertEqual((e["at_hold"], e["at_ford"], e["seen_ford"], e["seen_cave"]), (1, 1, 1, 0))
        r.do({"set": "sung"}, [])
        self.assertEqual(r.env()["seen_cave"], 1)

    def test_a_hero_is_sent_walks_and_does_the_task(self):
        r = land()
        self.assertEqual(r.send("sen", "fen", "clear"), (False, "Too strong for one so green."))
        self.assertEqual(r.send("ilka", "cave"), (False, "There is no such place."))
        self.assertEqual(r.send("ilka", "fen", "dance"), (False, "There is no such thing to do there."))
        self.assertEqual(r.send("ilka", "fen", "clear"), (True, "Ilka goes to the Fen to clear: 4 seasons."))
        self.assertEqual(r.env()["might"], 0)                    # she is not at the hold
        for _ in range(3):
            r.end_season()
        self.assertEqual(r.state["heroes"]["ilka"]["at"], "ford")
        news = r.end_season()
        self.assertIn(("The fen is quiet.", "success"), news)
        h = r.state["heroes"]["ilka"]
        self.assertEqual((h["at"], h["path"], h["task"], h["deeds"], h["mount"]), ("fen", [], None, 1, "strider"))
        self.assertEqual(r.state["sites"]["fen"]["done"], ["clear"])
        self.assertEqual(r.env()["cleared"], 1)
        self.assertEqual(r.send("ilka", "fen", "clear"), (False, "That is done."))
        self.assertEqual(r.trip("ilka", "hold"), 3)              # the strider halves the fen road
        self.assertEqual(r.open_tasks("ilka"), [("fen", "fish")])

    def test_a_task_can_fail_and_hurt_and_deeds_raise_the_level(self):
        r = land()
        r.state["heroes"]["ilka"]["at"] = "fen"
        self.assertEqual(r.send("ilka", "fen", "fish")[1], "Ilka stays at the Fen to fish.")
        food = r.state["stocks"]["food"]
        news = r.end_season()
        self.assertIn("comes away from the Fen with nothing", " ".join(t for t, _ in news))
        h = r.state["heroes"]["ilka"]
        self.assertEqual((h["at"], h["hurt"]), ("hold", 1))
        self.assertLess(r.state["stocks"]["food"], food + r.flows()["food"])
        self.assertIn("mending", r.send("ilka", "ford")[1])
        self.assertIn(("Ilka is fit again.", "success"), r.end_season())
        r.deed("ilka", [])
        news = []
        r.deed("ilka", news)
        self.assertEqual((r.level("ilka"), r.stat("ilka", "might"), r.stat("ilka", "voice")), (2, 3, 0))
        self.assertEqual(news, [("Ilka is Rider 2 now.", "success")])

    def test_a_hero_joins_by_an_effect(self):
        r = land()
        r.do({"set": "sung"}, [])
        r.state["heroes"]["sen"]["at"] = "cave"
        r.send("sen", "cave", "sing")
        r.end_season()
        self.assertEqual(r.state["heroes"]["ost"]["at"], "hold")
        self.assertEqual(r.env()["ost"], 1)

    def test_a_walking_threat_goes_a_step_a_season_and_comes_to_the_hold(self):
        r = land()
        r.do({"threat": "boars"}, [])
        c = r.state["coming"][0]
        self.assertEqual((c["site"], c["to"], c["path"], c["at"]), ("fen", "hold", ["ford", "hold"], 4))
        text = " ".join(l[1] for l in R.status_lines(r) if l[0] == "text")
        self.assertIn("Boars: strength 3, in 5 seasons. Watch 1 - no hope of holding. From the Fen; "
                      "Sen at the Ford: sure to hold.", text)
        r.send("sen", "hold")                                # out of its way
        r.end_season()
        r.end_season()
        self.assertEqual((r.state["coming"][0]["site"], r.state["coming"][0]["path"]), ("ford", ["hold"]))
        r.end_season()
        self.assertEqual(r.state["people"], 4)                   # not yet
        news = r.end_season()
        self.assertEqual(r.state["coming"], [])
        self.assertIn("Boars broke in.", [t for t, _ in news])
        self.assertEqual(r.state["fought"], [["boars", 0]])

    def test_heroes_in_its_way_stop_it_or_are_carried_home(self):
        r = land()
        r.do({"threat": "boars"}, [])
        food = r.state["stocks"]["food"]
        r.end_season()
        news = r.end_season()                                # at the ford: Sen's voice counts twice
        self.assertIn(("Boars: stopped at the Ford by Sen.", "success"), news)
        self.assertEqual((r.state["coming"], r.state["fought"], r.state["heroes"]["sen"]["deeds"]), ([], [["boars", 1]], 1))
        self.assertGreater(r.state["stocks"]["food"], food - 8)
        r = land()
        r.do({"threat": "crows"}, [])
        self.assertIn("bound for the Ford, in 3 seasons. From the Fen; Sen at the Ford: no hope of holding.",
                      " ".join(l[1] for l in R.status_lines(r) if l[0] == "text"))
        r.end_season()
        news = r.end_season()
        self.assertIn(("Sen cannot hold crows at the Ford, and is carried home.", "combat"), news)
        self.assertEqual((r.state["heroes"]["sen"]["at"], r.state["heroes"]["sen"]["hurt"]), ("hold", 3))
        self.assertEqual((r.state["coming"], r.env()["crowed"]), ([], 1))    # it reached what it came for
        self.assertEqual(r.exposure(), 0.0)

    def test_the_same_seed_plays_the_same_and_a_save_holds_the_heroes(self):
        a, b = land(5), land(5)
        for r in (a, b):
            r.send("ilka", "fen", "clear")
            r.do({"threat": "boars"}, [])
            for _ in range(5):
                r.end_season()
        self.assertEqual(a.state_hash(), b.state_hash())
        again = Realm(a.spec, "hold", 5, json.loads(json.dumps(a.state)))
        self.assertEqual(again.state_hash(), a.state_hash())
        old = hold().state                                   # a save from before the realm had a land
        self.assertEqual(Realm(a.spec, "hold", 1, old).state["heroes"], {})

    def test_the_steward_sends_a_hero_where_it_pays(self):
        r = land(score="people * 10 + wood")
        did = R.tend(r)
        self.assertIn("send ilka fen clear", did)
        self.assertEqual(r.state["heroes"]["ilka"]["path"], ["ford", "fen"])

    def test_texts_say_names_by_id_and_a_hero_can_be_named(self):
        r = land(words={"folk": "the Marsh folk"})
        r.spec["sites"]["fen"]["tasks"]["clear"]["say"] = "{Who} quiets {name:fen} for {name:folk}. {Name:sen} sings of it."
        self.assertEqual(r.fill("{Name:fen} and {name:ilka}, {name:food}, {name:nobody}, {key}x{/}"),
                         "The Fen and Ilka, Food, {name:nobody}, {key}x{/}")
        self.assertEqual(r.rename("ilka", "  Kara {of}  the Scarp and a great many more words "),
                         (True, "Ilka is Kara of the Scarp and a from now on."))
        self.assertEqual(r.rename("ilka", "Kara"), (True, "Kara of the Scarp and a is Kara from now on."))
        self.assertEqual(r.rename("ost", "x")[0], False)             # not with the hold yet
        self.assertEqual(r.rename("ilka", " ")[0], False)
        r.send("ilka", "fen", "clear")
        for _ in range(3):
            r.end_season()
        self.assertIn(("Kara quiets the Fen for the Marsh folk. Sen sings of it.", "success"), r.end_season())
        self.assertIn("{character}Kara{/} {hint}(Rider 1){/} at the Fen", " ".join(R.hero_lines(r)))
        self.assertEqual(Realm(dict(r.spec, rename=False), "hold").rename("ilka", "Kara")[0], False)
        bad = dict(HOLD, **copy.deepcopy(LAND))
        bad["intro"] = "Here {name:ilka} meets {Name:ghost}."
        self.assertEqual(R.problems(Data({"hold": bad})),
                         ["realm 'hold': a text says {Name:ghost}, and nothing is called 'ghost'"])

    def test_a_name_can_be_earned_and_the_player_is_asked_for_it(self):
        spec = copy.deepcopy(LAND)
        spec["heroes"]["sen"].update(call="the child", named_at=2)
        r = land(**spec)
        self.assertEqual(r.hero_name("sen"), "the child")
        news = []
        r.deed("sen", news)
        r.deed("sen", news)
        self.assertEqual(news, [("The child has earned a name: Sen.", "success"), ("Sen is Weaver 2 now.", "success")])
        self.assertEqual((r.hero_name("sen"), r.state["heroes"]["sen"]["ask"]), ("Sen", 1))
        bad = dict(HOLD, **copy.deepcopy(spec))
        bad["heroes"]["sen"]["named_at"] = 9
        self.assertIn("named_at should be a level from 2 to 5", "\n".join(R.problems(Data({"hold": bad}))))

        def change(blob):
            blob["ford"].update(copy.deepcopy(spec))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["sites"]["ford"]["tasks"] = {"wade": {"once": False}}
        folder = PlayTests.game(self, {"realms.json": change})
        s = Session(folder, ["name ilka Kara", "name bob x", "send child ford wade", "e", "1", "send child ford wade",
                             "e", "Mirel of the Ford", "heroes"], seed=3)
        flat = " ".join(s.run().split())
        for part in ("Ilka is Kara from now on.", "Say who, and the name", "The child stays at the Ford to wade.",
                     "The child has earned a name: Sen.", "A name for the child? (Enter: Sen)",
                     "Sen is Mirel of the Ford from now on.", "Mirel of the Ford (Weaver 2) at the Ford",
                     "The child (Weaver 1) at the Ford"):
            self.assertIn(part, flat)

    def test_the_land_is_drawn_as_a_map(self):
        spec = copy.deepcopy(LAND)
        for sid, at in (("hold", [20, 50]), ("ford", [80, 50]), ("fen", [80, 0]), ("cave", [20, 85])):
            spec["sites"][sid]["at"] = at
        spec["sites"]["fen"]["tone"] = "hot"
        spec["sites"]["cave"].update(rumour=True, rumour_text="unseen")
        r = land(**spec)
        r.do({"threat": "boars"}, [])
        r.send("ilka", "ford")
        r.end_season()
        rows = R.march_rows(r, 50, 13)
        text = ["".join(c[0] for c in row).rstrip() for row in rows]
        self.assertEqual((len(rows), {len(row) for row in rows}), (13, {50}))
        for part in ("┃ THE HOLD ┃", "┃ THE FORD ┃", "┃ THE FEN ┃", "┃ THE CAVE ┃", "◆ Sen", "◆ Ilka", "▲ 3", "lair",
                     "unseen", ":"):
            self.assertTrue(any(part in line for line in text), (part, text))
        cell = {c[0]: c[1] for row in rows for c in row}
        self.assertEqual(cell["▲"], R.TONES["hot"])
        plain = ["".join(c[0] for c in row) for row in R.march_rows(r, 50, 13, unicode=False)]
        self.assertTrue("".join(plain).isascii())
        self.assertTrue(any("| THE HOLD |" in line for line in plain))
        small = R.march_rows(r, 12, 4)                           # no room: what fits, and no error
        self.assertEqual(len(small), 4)
        bad = dict(HOLD, **copy.deepcopy(spec))
        bad["sites"]["fen"].update(at=[1, 200], tone="pink")
        text = "\n".join(R.problems(Data({"hold": bad})))
        self.assertIn("site 'fen' at should be [across, down]", text)
        self.assertIn("site 'fen' tone should be one of", text)

        def change(blob):
            blob["ford"].update(copy.deepcopy(spec))
            blob["ford"]["panels"] = {"lines": 14, "colour": "amber", "cols": [{"title": "LAND", "widgets": [{"map": True}]}]}
            blob["ford"]["flags"] = ["sung"]
        folder = PlayTests.game(self, {"realms.json": change})
        self.assertEqual(GameData(folder).validate(), [])
        out = Session(folder, ["look"], seed=3).run()
        self.assertIn("THE HOLD", out)
        self.assertIn("◆ Ilka", out)

    def test_a_realms_screen_says_names_shows_letters_and_can_be_wide(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["panels"] = {"lines": 9, "width": 100, "rows": [
                {"size": 5, "title": "{name:ilka} OF {name:fen}", "widgets": [{"text": "{name:ilka}", "letters": True}]},
                {"widgets": [{"text": "NEXT {tide_next:.0f} AFTER {tide_after:.0f} FOOD {food:.0f}"}]}]}
        folder = PlayTests.game(self, {"realms.json": change})
        self.assertEqual(GameData(folder).validate(), [])
        wide = Session(folder, ["name ilka Bo", "look"], seed=3, width=120).run()
        self.assertIn("─ Ilka OF the Fen ─", wide)
        self.assertIn("╻  ╻    ╻┏   ┏━┓", wide)                          # I L K A in line letters, a space between
        self.assertIn("─ Bo OF the Fen ─", wide)                       # the name is the one she has now
        self.assertIn("┏┓   ┏━┓", wide)
        self.assertEqual(max(visible_len(l) for l in wide.splitlines() if "─ Bo OF" in l), 100)
        narrow = Session(folder, ["look"], seed=3, width=70).run()
        self.assertLessEqual(max(visible_len(l) for l in narrow.splitlines()), 70)
        r = hold()
        e = r.env()
        self.assertEqual((e["tide_next"], e["tide_after"]), (float(r.tide(1)), float(r.tide(2))))
        self.assertEqual(Realm(dict(HOLD, tides=dict(HOLD["tides"], forecast=0)), "hold").env()["tide_next"], -1)

    def test_a_hero_steps_out_of_the_people_when_something_goes_well(self):
        spec = copy.deepcopy(LAND)
        spec["heroes"]["ost"]["rise"] = [{"on": "held", "of": "wolves", "say": "{Name:ost} held the gate.",
                                          "do": [{"stock": {"food": 1}}]}]
        spec["heroes"]["ana"] = {"name": "Ana", "voice": 1, "rise": {"on": ["built", "feast"], "of": "wall", "chance": 1}}
        spec["heroes"]["bo"] = {"name": "Bo", "might": 1, "rise": {"on": "task", "if": "cleared", "chance": 0}}
        spec["heroes"]["cy"] = {"name": "Cy", "might": 1, "rise": {"on": "feast"}}
        spec["sites"]["fen"]["tasks"]["fish"]["fail"].append({"rise": "feast"})
        r = land(**spec)
        r.state["stocks"].update(stone=20, wood=20)
        self.assertEqual(r.build("gate")[1], "Gate: built.")                 # not the work it waits for
        r.state["used"] = {}
        self.assertIn("Ana steps out from among the people.", r.build("wall")[1])
        self.assertEqual(sorted(r.state["heroes"]), ["ana", "ilka", "sen"])
        news = []
        r.do({"rise": "feast"}, news)                                        # an occasion of the realm's own
        self.assertEqual((news, "cy" in r.state["heroes"]), ([("Cy steps out from among the people.", "success"), ("level 1: might 1.", "hint")], True))
        r.do({"threat": "wolves"}, [])
        r.state["coming"][0]["strength"] = 0.1
        news = []
        while r.state["coming"]:
            news += r.end_season()
        self.assertIn(("Ost held the gate.", "success"), news)
        self.assertEqual(r.state["heroes"]["ost"]["at"], "hold")
        r2 = land(roster=2, **spec)                                          # no room in the roster
        r2.state["stocks"].update(stone=20, wood=20)
        self.assertEqual(r2.build("wall")[1], "Wall: built.")
        self.assertNotIn("ana", r2.state["heroes"])
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **spec)})), [])
        bad = copy.deepcopy(dict(HOLD, **spec))
        bad["heroes"]["ost"]["rise"] = [{"on": "moon", "of": "ghost", "chance": "luck"}, "soon"]
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("rise 1 waits for 'moon'", "rise 1 is of 'ghost'", "rise 1 chance reads luck", "rise 2 should be an object"):
            self.assertIn(part, text)

    def test_a_hero_can_be_lost_and_another_rises_in_his_place(self):
        spec = copy.deepcopy(LAND)
        spec["roster"] = 2
        spec["heroes"]["ost"]["rise"] = {"on": "feast", "else_say": "A family learns the spear.",
                                         "else": [{"stock": {"wood": 3}}]}
        spec["heroes"]["ost"]["fall_text"] = "{who} is not seen again."
        spec["sites"]["fen"]["tasks"]["fish"].update(deadly=1, fall_text="The fen keeps {who}.")
        spec["sites"]["fen"]["tasks"]["fish"]["fail"].append({"rise": "feast"})
        spec["threats"]["crows"]["deadly"] = "1 if voice else 0"
        r = land(**spec)
        wood = r.state["stocks"]["wood"]
        news = []
        r.do({"rise": "feast"}, news)                                        # the roster is full: a family gains by it
        self.assertEqual((news, "ost" in r.state["heroes"], r.state["stocks"]["wood"]),
                         ([("A family learns the spear.", "success")], False, wood + 3))
        r.do({"threat": "crows"}, [])
        r.end_season()
        news = r.end_season()                                                # Sen stands at the ford, and falls
        self.assertIn(("Sen does not come back.", "combat"), news)
        self.assertEqual((sorted(r.state["heroes"]), r.state["fallen"], r.env()["fallen"], r.env()["sen"]),
                         (["ilka"], ["sen"], 1, 0))
        news = []
        r.do({"rise": "feast"}, news)                                        # room again: Ost rises
        self.assertEqual(news, [("Ost steps out from among the people.", "success"), ("level 1: might 1.", "hint")])
        r.do({"hero": "sen"}, [])                                            # the fallen do not come back
        self.assertNotIn("sen", r.state["heroes"])
        r.state["heroes"]["ilka"]["at"] = "fen"
        r.send("ilka", "fen", "fish")
        news = r.end_season()
        self.assertIn(("The fen keeps Ilka.", "combat"), news)
        news = []
        r.do({"fall": "ost"}, news)
        self.assertEqual((news, r.state["heroes"], r.state["fallen"]),
                         ([("Ost is not seen again.", "combat")], {}, ["sen", "ilka", "ost"]))
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **spec)})), [])
        bad = copy.deepcopy(dict(HOLD, **spec))
        bad["threats"]["crows"]["deadly"] = "doom"
        bad["heroes"]["ost"]["rise"]["else"] = [{"hero": "nobody"}]
        text = "\n".join(R.problems(Data({"hold": bad})))
        self.assertIn("threat 'crows' deadly reads doom", text)
        self.assertIn("rise 1 else brings the hero 'nobody'", text)

    ARTS = {
        "workings": {
            "ward": {"name": "Ward", "verb": "sing", "kind": "lesser", "if": "voice >= 2", "if_text": "It wants a voice.",
                     "lasts": 2, "do": [{"stock": {"wood": -1}}]},
            "storm": {"name": "Storm", "verb": "sing", "if": "voice >= 2", "tires": 2, "deed": True,
                      "do": [{"weaken": {"by": "2 * voice", "threat": "boars"}}]},
            "whittle": {"name": "Make a spear", "verb": "make", "cost": {"wood": 3}, "anywhere": True,
                      "do": [{"gear": {"spear": 1}}]},
            "luck": {"name": "Try luck", "chance": 0, "fail": [{"set": "tried"}]}},
        "gear": {"spear": {"name": "Spear", "might": 2, "text": "Ash and iron."},
                 "charm": {"name": "Charm", "voice": 1, "wear": 1, "break_text": "{who}'s charm cracks."}},
    }

    def test_a_hero_does_workings_at_home(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(self.ARTS))
        spec["values"] = {"watch": {"formula": "1 + 3 * ward", "show": True}}
        r = land(**spec)
        self.assertEqual(r.work("ilka", "ward"), (False, "It wants a voice."))
        self.assertEqual(r.work("sen", "ward"), (False, "Sen is not at the Hold."))
        r.state["heroes"]["sen"]["at"] = "hold"
        self.assertEqual(r.open_workings("sen"), ["ward", "storm", "whittle", "luck"])
        wood = r.state["stocks"]["wood"]
        self.assertEqual(r.work("sen", "ward"), (True, "Sen: ward, done."))
        self.assertEqual((r.env()["ward"], r.env()["watch"], r.state["stocks"]["wood"]), (1, 4, wood - 1))
        self.assertEqual(r.work("sen", "storm"), (False, "Sen has done a working this season."))
        r.end_season()
        self.assertEqual(r.work("sen", "ward"), (False, "Ward holds yet."))
        self.assertEqual(r.env()["ward"], 1)
        r.end_season()
        self.assertEqual(r.env()["ward"], 0)                                 # two seasons, and it is gone
        r.do({"threat": "boars"}, [])
        self.assertEqual(r.work("sen", "storm")[0], True)
        h = r.state["heroes"]["sen"]
        self.assertEqual((r.state["coming"][0]["strength"], h["hurt"], h["deeds"]), (0.0, 2, 1))
        self.assertEqual(r.work("sen", "luck"), (False, "Sen is mending."))
        self.assertEqual(r.work("ilka", "luck"), (True, "Try luck: it does not answer."))
        self.assertEqual(r.env()["tried"], 1)
        r.state["stocks"]["wood"] = 1
        r.end_season()
        self.assertEqual(r.work("ilka", "whittle"), (False, "It wants 3 wood."))

    def test_gear_is_made_given_carried_and_wears(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(self.ARTS))
        spec["heroes"]["sen"]["gear"] = "charm"
        r = land(**spec)
        r.state["stocks"]["wood"] = 9
        self.assertEqual((r.stat("sen", "voice"), r.env()["charm"], r.env()["spear"]), (3, 1, 0))
        self.assertEqual(r.work("ilka", "whittle")[0], True)
        self.assertEqual(r.state["found"], [["ilka", "spear"]])              # hers to take up first (outfit.py)...
        r.settle_found(offer=lambda *a: False)                               # ...and she sends it to the store
        self.assertEqual((r.state["store"], r.env()["spear"]), ({"spear": 1}, 1))
        self.assertEqual(r.give("spear", "sen"), (False, "Sen is not at the Hold."))
        self.assertEqual(r.give("charm", "ilka"), (False, "There is none of that in store."))
        self.assertEqual(r.give("spear", "ilka"), (True, "Ilka carries the spear now."))
        self.assertEqual((r.stat("ilka", "might"), r.env()["might"], r.env()["spear"], r.state["store"]["spear"]), (5, 5, 1, 0))
        self.assertIn("carries a spear", " ".join(R.hero_lines(r)))
        news = r.end_season()
        self.assertIn(("Sen's charm cracks.", "warning"), news)
        self.assertEqual((r.state["heroes"]["sen"]["gear"], r.stat("sen", "voice")), (None, 2))
        r.state["heroes"]["sen"]["at"] = "hold"
        r.do({"gear": {"spear": 2}}, [])
        self.assertEqual(r.give("spear", "sen")[0], True)
        self.assertEqual(r.stat("sen", "might"), 2)                          # what he carries counts whoever he is
        did = R.tend(land(**dict(spec, score="people * 10 + 20 * spear")))
        self.assertIn("make ilka whittle", did)
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **spec)})), [])
        bad = copy.deepcopy(dict(HOLD, **spec))
        bad["workings"]["ward"].update(cost={"gold": 1}, lasts="often")
        bad["workings"]["whittle"]["do"] = [{"gear": {"axe": 1}}, {"weaken": {"by": 1, "threat": "ghosts"}}]
        bad["gear"]["charm"]["wear"] = "rust"
        bad["heroes"]["sen"]["gear"] = "crown"
        bad["gear"]["hold"] = {}
        bad["gear"]["ward"] = {}
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("working 'ward' costs 'gold'", "working 'ward' lasts reads often", "gives the gear 'axe'",
                     "weakens the threat 'ghosts'", "gear 'charm' wear reads rust", "hero 'sen' carries 'crown'",
                     "'hold' is gear and something else too", "'ward' is a working and something else too"):
            self.assertIn(part, text)

        def change(blob):
            blob["ford"].update(copy.deepcopy(spec))
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        flat = " ".join(Session(folder, ["help", "workings", "sing ilka ward", "make ilka spear", "2", "gear", "give spear ilka",
                                         "sing bob", "heroes"], seed=3).run().split())
        self.assertIn("Ilka has come by a spear (might +2). 1 Take it up. 2 Send it to the store at the Hold.", flat)
        self.assertIn("The spear goes to the store at the Hold.", flat)
        for part in ("make hero working sing hero working use hero working workings give gear hero gear stow hero [gear|ride]",
                     "sing ward Ward (lesser)", "make whittle Make a spear - 3 wood", "Ilka can, now.", "Nobody can, now.",
                     "Ilka: make a spear, done.", "Spear x1 Ash and iron.", "Sen: charm (voice +1, wears out).",
                     "Ilka carries the spear now.", "It wants a voice.", "Say who, and what: sing ilka ward",
                     "Ilka (Rider 1) at the Hold - carries a spear", "Ilka: might 5."):
            self.assertIn(part, flat)

    def test_strengths_grow_by_use_and_titles_change(self):
        spec = copy.deepcopy(LAND)
        spec["heroes"]["ilka"]["titles"] = ["Rider", "Outrider", "Road-captain"]
        spec["sites"]["fen"]["tasks"]["fish"] = {"name": "Fish", "once": False, "trains": ["might", "voice", "luck"],
                                                 "do": [{"stock": {"food": 1}}]}
        spec["threats"]["boars"]["trains"] = "voice"
        r = land(**spec)
        r.state["heroes"]["ilka"]["at"] = "fen"
        told = []
        for _ in range(3):
            r.send("ilka", "fen", "fish")
            told += r.end_season()
        self.assertIn(("Ilka's might grows: 4.", "success"), told)
        self.assertIn(("Ilka's voice grows: 1.", "success"), told)          # one she had none of
        self.assertIn(("Ilka is Outrider now, no more Rider.", "success"), told)
        h = r.state["heroes"]["ilka"]
        self.assertEqual((r.stat("ilka", "might"), r.stat("ilka", "voice"), h["trained"], h["grown"], r.title("ilka")),
                         (4, 1, {"might": 3, "voice": 3}, {"might": 1, "voice": 1}, "Outrider"))
        self.assertEqual((r.level("ilka"), r.to_next("ilka"), len(h["done"]), h["done"][0][1]), (2, 1, 3, "Fish, the Fen"))
        self.assertEqual(land(train=1, **spec).spec["train"], 1)
        r.do({"threat": "boars"}, [])
        r.end_season()
        r.end_season()                                                       # Sen stops them at the ford: his voice is used
        self.assertEqual(r.state["heroes"]["sen"]["trained"], {"voice": 1})
        self.assertEqual(r.state["heroes"]["sen"]["done"][-1][1], "Stopped boars at the Ford")
        lines = [R.strip_marks(t) for t, _r, _i in R.sheet_lines(r, "ilka")]
        self.assertEqual(lines[0], "Ilka, Outrider  level 2 ■□  1 deed to the next")
        self.assertIn("might  4  3 at first, +1 by use, 0 of 3 toward the next", lines)
        self.assertIn("voice  1  0 at first, +1 by use, 0 of 3 toward the next", lines)
        self.assertTrue(any(l.startswith("Year 3") and l.endswith(": Fish, the Fen") for l in lines))
        self.assertIn("Nothing is sung of Sen yet.", [R.strip_marks(t) for t, _r, _i in R.sheet_lines(land(**spec), "sen")])

        def change(blob):
            blob["ford"].update(copy.deepcopy(spec))
            del blob["ford"]["sites"]["cave"]
        flat = " ".join(Session(PlayTests.game(self, {"realms.json": change}), ["hero ilka", "sheet bob", "quit"],
                                seed=3).run().split())
        self.assertIn("Ilka, Rider level 1 □□ 2 deeds to the next", flat)
        self.assertIn("might 3 0 of 3 toward the next", flat)

    def test_a_realm_can_begin_with_no_heroes(self):
        spec = copy.deepcopy(LAND)
        for h in spec["heroes"].values():
            h.pop("start", None)
        spec["heroes"]["ost"]["rise"] = {"on": "built", "chance": "1 if heroes == 0 else 0"}
        spec["heroes"]["sen"]["rise"] = {"on": "built", "chance": "1 if heroes == 0 else 0"}
        r = land(**spec)
        self.assertEqual((r.state["heroes"], r.env()["heroes"], r.env()["might"]), ({}, 0, 0))
        self.assertEqual(R.hero_lines(r), [])
        r.state["stocks"].update(stone=20, wood=20)
        self.assertIn("Sen steps out from among the people.", r.build("wall")[1])
        r.state["used"] = {}
        r.build("gate")
        self.assertEqual(list(r.state["heroes"]), ["sen"])                   # the first one only
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **spec)})), [])

    def test_lairs_grow_and_a_threat_takes_a_site_until_it_is_driven_out(self):
        spec = copy.deepcopy(LAND)
        spec["works"] = dict(HOLD["works"], weir={"start": 1, "staff": 1, "hands": 2, "yields": {"wood": 2}})
        spec["sites"]["ford"]["work"] = "weir"
        spec["sites"]["fen"]["lair"] = {"start": 2, "grows": "0.5 + (1 if frost else 0)", "max": 4, "grow_text": "{Name:fen} stirs."}
        spec["sites"]["fen"]["tasks"]["clear"]["do"].append({"lair": {"fen": -3}})
        spec["threats"]["crows"].update(holds=True, strength="lair_fen + 1", wants="after the weir", deadly=0, hurt=1,
                                        on_retaken=[{"stock": {"food": 2}}])
        r = land(**spec)
        self.assertEqual((r.lair("fen"), r.env()["lair_fen"], r.lair("ford"), r.env()["held_ford"]), (2, 2, 0, 0))
        r.send("sen", "hold")
        r.end_season()                                                       # Thaw: half a point
        news = r.end_season()                                                # Long Day: another half, and it is 3
        self.assertIn(("The Fen stirs.", "warning"), news)
        self.assertEqual(r.lair("fen"), 3)
        r.end_season()                                                       # Frost: a point and a half, to its most
        self.assertEqual(r.lair("fen"), 4)
        drawn = land(**dict(spec, sites=dict(spec["sites"], fen=dict(spec["sites"]["fen"], at=[50, 10]),
                                             hold=dict(spec["sites"]["hold"], at=[50, 90]))))
        self.assertTrue(any("lair ▲ 2" in "".join(c[0] for c in row) for row in R.march_rows(drawn, 40, 14)))
        r.do({"threat": "crows"}, [])
        self.assertEqual(r.state["coming"][0]["strength"], 5)
        wood = r.flows()["wood"]
        r.end_season()
        news = r.end_season()                                                # nobody at the ford: they take it
        self.assertEqual(r.state["sites"]["ford"]["held"], {"id": "crows", "strength": 5})
        e = r.env()
        self.assertEqual((e["held_ford"], e["weir_hands"], r.hands_at("weir"), r.state["hands"]["weir"]), (1, 0, 0, 1))
        self.assertEqual(r.flows()["wood"], wood - 2)
        text = " ".join(l[1] for l in R.status_lines(r) if l[0] == "text")
        self.assertIn("The Ford is held by crows, strength 5: weir brings nothing.", text)
        r.send("ilka", "ford")                                               # might 3 against 5: she is carried home
        r.end_season()
        news = r.end_season()
        self.assertIn(("Ilka cannot hold crows at the Ford, and is carried home.", "combat"), news)
        self.assertEqual(r.env()["held_ford"], 1)
        r.state["sites"]["ford"]["held"]["strength"] = 1
        r.state["heroes"]["ilka"].update(hurt=0, at="ford")
        food = r.state["stocks"]["food"]
        news = r.end_season()
        self.assertIn(("Crows: stopped at the Ford by Ilka.", "success"), news)
        self.assertEqual((r.env()["held_ford"], r.hands_at("weir")), (0, 1))
        self.assertEqual(r.state["heroes"]["ilka"]["trained"], {"might": 1})
        r.do({"lair": {"fen": -3}}, [])
        self.assertEqual(r.lair("fen"), 1)
        r.do({"threat": "boars"}, [])                                        # one bound for the hold says what it is after
        r.spec["threats"]["boars"]["wants"] = "after the stores"
        self.assertIn("in 5 seasons, after the stores. Watch", " ".join(l[1] for l in R.status_lines(r) if l[0] == "text"))
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **spec)})), [])
        bad = copy.deepcopy(dict(HOLD, **spec))
        bad["sites"]["ford"]["work"] = "mill"
        bad["sites"]["fen"]["lair"]["grows"] = "soon"
        bad["threats"]["boars"]["holds"] = True
        bad["sites"]["fen"]["tasks"]["clear"]["do"].append({"lair": {"ford": 1}})
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("site 'ford' work 'mill' is not a work", "lair grows reads soon", "threat 'boars' holds what it reaches",
                     "changes the lair at 'ford', where there is none"):
            self.assertIn(part, text)

    def test_what_is_wrong_with_a_land_is_said(self):
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **LAND)})), [])
        bad = copy.deepcopy(dict(HOLD, **LAND))
        bad["sites"]["ford"]["roads"] = {"moon": 1, "hold": 0}
        bad["sites"]["isle"] = {"tasks": {"dig": {"if": "spade", "do": [{"hero": "nobody"}, {"mount": {"who": "horse"}}]}}}
        bad["sites"]["wall"] = {"hold": True}
        bad["heroes"]["ilka"]["at"] = "nowhere"
        bad["mounts"]["strider"]["ground"] = ["sand"]
        bad["threats"]["boars"]["from"] = "sea"
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("one site should be the hold", "road to 'moon', which is not another site",
                     "road to 'hold' should take a whole number of seasons", "site 'isle' cannot be reached",
                     "task 'dig' if reads spade", "brings the hero 'nobody'", "gives the mount 'horse'",
                     "'wall' is both a work and a site", "hero 'ilka' starts at 'nowhere'",
                     "knows the ground 'sand'", "threat 'boars' from 'sea' is not a site"):
            self.assertIn(part, text)


class Tty(io.StringIO):
    def isatty(self):
        return True


class KeptScreenTests(unittest.TestCase):
    """A realm's panels kept at the top of the screen, its words under them; the view of words; the menu."""

    def played(self, answers, rows=30, cols=80, change=None, seed=3):
        """A realm of the starter played on a terminal that takes escape sequences: what it wrote, the realm."""
        from engine.term import Term
        from engine.theme import load_theme
        from engine.ui import UI
        folder = PlayTests.game(self, {"realms.json": change} if change else {})
        data = GameData(folder)
        answers = iter(answers)
        box = {}

        def feed(prompt):
            box["t"].write(prompt or "> ")
            got = next(answers, None)
            if got is not None:
                box["t"].write(got + "\n")
            return got
        t = box["t"] = Term(out=Tty(), inp=feed, width=cols, height=rows, color=0, unicode=True, animate=False, env={})
        t.is_tty = t.ansi = True
        ui = UI(t, load_theme(data.theme, data.dir))
        ui.menus = "lines"                                   # (menus answered by typed numbers: there are no keys here)
        r = R.make(data, "ford", seed)
        outcome = R.play(r, ui, feed)
        return t, r, outcome

    def test_the_panels_stay_at_the_top_and_the_words_go_under(self):
        from screen_emu import render
        t, r, outcome = self.played(["put 0 woodlot", "e", "3", "look", "quit"])
        self.assertEqual(outcome, "quit")
        out = t.out.getvalue()
        self.assertEqual(out.count("\x1b[2J"), 1)                         # the screen is taken once
        self.assertIn("\x1b[10;30r", out)                                 # nine rows of panels, the words under
        self.assertTrue(out.endswith("\x1b7\x1b[r\x1b8"))                 # and given back at the end
        self.assertEqual((t.pinned, t.pin_n), (0, 1))
        seen = render(out, 80, 30)
        self.assertIn("STORES", seen[0])
        self.assertTrue(any("WOOD" in line for line in seen[:9]))
        self.assertEqual(sum(len(h) for h in r.__dict__["_view"][0].history.values()), 4)   # two plotted, two seasons
        under = "\n".join(seen[9:])
        self.assertIn("The Ford  Year 1, High Sun", under)
        self.assertNotIn("STORES", under)                                 # the panels are not said again in the text
        self.assertNotIn("Food 1", under)                                 # nor what they show
        first = render(out[:out.index("> e")], 80, 30)                    # an order shows on the screen at once
        self.assertTrue(any("IDLE HANDS" in line and "3 │" in line for line in first[:9]), first[:9])

    def test_the_view_of_words_and_back(self):
        from screen_emu import render
        t, r, outcome = self.played(["view text", "look", "view", "view moon", "quit"])
        out = t.out.getvalue()
        self.assertEqual(r.state["view"], "text")                         # the last one asked for: moon is no view
        a = out.index("> view text")
        b = out.index("> view\n")
        words = out[a:b]
        self.assertIn("\x1b7\x1b[r\x1b8", words)                          # the top is let go
        self.assertIn("Food", words)                                      # and the whole page is told
        self.assertNotIn("STORES", words)
        again = out[b:out.index("> view moon")]
        self.assertIn("\x1b[2J", again)
        self.assertIn("STORES", again)
        self.assertEqual(R.view_of(Realm(dict(HOLD, view="text", panels={}), "hold")), "text")
        self.assertEqual(R.view_of(Realm(dict(HOLD, panels={}), "hold")), "screen")
        self.assertEqual(R.view_of(hold()), "text")

    def test_a_narrow_window_keeps_a_strip_and_a_menu_goes_over_the_screen(self):
        from screen_emu import render
        t, r, outcome = self.played(["e", "3", "quit"], rows=40, cols=44)
        out = t.out.getvalue()
        strip = R.strip_lines(r, type("U", (), {"width": 44, "fmt": staticmethod(lambda text, role: R.strip_marks(text))})())
        self.assertLessEqual(len(strip), 3)
        self.assertIn("\x1b[%d;40r" % (len(strip) + 1), out)                 # a strip is kept, not panels
        seen = render(out, 44, 40)
        self.assertIn("Year 1, High Sun", seen[0])
        self.assertIn("Food", seen[1])
        self.assertNotIn("STORES", out)
        self.assertIn("Work", "\n".join(seen[len(strip):]))                  # and the page under it has the works
        from engine.term import Term
        t = Term(out=Tty(), inp=lambda p: "", width=80, height=30, color=0, unicode=True, animate=False, env={})
        t.is_tty = t.ansi = True
        self.assertTrue(t.pin_block(["A", "B"], clear=False))                # the top taken without clearing under it
        self.assertEqual(t.out.getvalue()[:len("\x1b7\x1b[3;30r\x1b8")], "\x1b7\x1b[3;30r\x1b8")
        self.assertNotIn("[2J", t.out.getvalue())

    def test_a_window_too_small_and_a_pipe_get_the_panels_as_text(self):
        t, r, outcome = self.played(["e", "3", "quit"], rows=13)
        out = t.out.getvalue()
        self.assertNotIn("\x1b[2J", out)
        self.assertEqual(out.count("STORES"), 2)                           # written above the words, each season
        self.assertNotIn("Food 1", out)
        piped = Session(PlayTests.game(self), ["e", "3", "view screen", "quit"], seed=3).run()
        self.assertNotIn("\x1b[2J", piped)
        self.assertIn("The screen cannot be kept at the top here", " ".join(piped.split()))

    def test_everything_can_be_ordered_from_the_menu(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            blob["ford"].update(copy.deepcopy(LandTests.ARTS))
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        r = R.make(GameData(folder), "ford", 3)
        r.do({"gear": {"spear": 1}}, [])
        m = R.orders_menu(r, ("make", "sing"))

        def ids(items):
            return [i.id for it in items for i in ([it] + ids_of(it))]

        def ids_of(it):
            return [x for sub in it.items for x in ([sub] + ids_of(sub))]
        got = ids(m.items)
        for want in ("end", "build huts", "hands", "send ilka fen clear", "send ilka ford", "make ilka whittle",
                     "sing sen ward", "give spear ilka", "map", "heroes", "workings", "gear", "view", "menu"):
            self.assertIn(want, got)
        locked = {i.id: m.why_not(i) for it in m.items for i in ids_of(it)}
        self.assertEqual(locked["sing ilka ward"], "It wants a voice.")
        self.assertEqual(locked["send ilka fen clear"], "")
        flat = " ".join(Session(folder, ["o", "2", "4", "orders", "5", "3", "2", "o", "1", "3", "quit"], seed=3).run().split())
        for part in ("1. End the season", "Hands to the works", "Huts: built.", "Ilka goes to the Fen to clear: 4 seasons.",
                     "Year 1, High Sun"):
            self.assertIn(part, flat)


class SkirmishTests(unittest.TestCase):
    ART = {"art": {"name": "Sing", "text": "A voice against them.", "if": "voice >= 1", "edge": "voice", "won": "They falter."}}

    def test_moves_stands_and_what_a_round_gains(self):
        r = land(skirmish=dict(self.ART, stands={"hold": {"name": "Shields"}}))
        sk = r.skirmish()
        self.assertEqual((sk["rounds"], sk["stands"]["hold"]["name"], sk["stands"]["press"]["name"], sk["art"]["name"]),
                         (3, "Shields", "Press them", "Sing"))
        self.assertIsNone(land().skirmish())
        self.assertEqual([r.round_edge(a, b) for a, b in (("hold", "charge"), ("hold", "feint"), ("hold", "brace"),
                                                          ("press", "brace"), ("press", "charge"), ("flank", "feint"),
                                                          ("flank", "brace"), ("flank", "charge"))],
                         [1, -1, 0, 1, -1, 1, -1, 0])
        self.assertEqual((r.round_edge("art", "charge", ["sen"]), r.can_art(["sen"]), r.can_art(["ilka"])), (2, True, False))
        moves = r.moves_of("boars", "ford")
        self.assertEqual((len(moves), moves, set(moves) <= set(R.MOVES)), (3, land(skirmish=True).moves_of("boars", "ford"), True))
        r.spec["threats"]["boars"]["moves"] = {"brace": 1}
        self.assertEqual(r.moves_of("boars", "ford"), ["brace"] * 3)
        self.assertEqual(land().moves_of("boars"), [])

    def test_a_fight_played_out_shifts_what_the_defenders_bring(self):
        seen = []

        def fighter(realm, coming, sid, band, defence, moves, news):
            seen.append((coming["id"], sid, band, defence, len(moves), list(news)))
            drawn = ["".join(c[0] for c in row) for row in R.march_rows(realm, 60, 16)]    # the screen is drawn meanwhile
            seen[-1] += (any("▲" in line for line in drawn),)
            return fighter.gives
        for gives, stopped in ((3, True), (-3, False)):
            spec = copy.deepcopy(LAND)
            for sid, at in (("hold", [20, 80]), ("ford", [80, 80]), ("fen", [80, 10])):
                spec["sites"][sid]["at"] = at
            spec["threats"]["boars"].update(strength=4, field="voice * 2")           # Sen brings 4 against 4: by a hair
            spec["threats"]["boars"]["swing"] = 0.2
            r = land(4, skirmish=True, **spec)
            fighter.gives = gives
            r.fighter = fighter
            r.do({"threat": "boars"}, [])
            r.end_season()
            news = r.end_season()
            self.assertEqual(any("stopped at the Ford by Sen" in t for t, _ in news), stopped, (gives, news))
        self.assertEqual(seen[0][:5], ("boars", "ford", ["sen"], 4.0, 3))
        spec = copy.deepcopy(LAND)                                           # one that comes to the site it was bound for,
        for sid, at in (("hold", [20, 80]), ("ford", [80, 80]), ("fen", [80, 10])):   # where a hero stands: its road is run
            spec["sites"][sid]["at"] = at
        r = land(skirmish=True, **spec)
        fighter.gives = 0
        r.fighter = fighter
        del seen[:]
        r.do({"threat": "crows"}, [])
        r.end_season()
        r.end_season()
        self.assertEqual(seen[0][:3] + seen[0][-1:], ("crows", "ford", ["sen"], True))    # and it is drawn there
        self.assertEqual(R.hero_state(r, "ilka"), ("idle", "warn"))
        self.assertEqual(R.hero_state(r, "sen"), ("mending", "dim"))
        r.send("ilka", "fen")
        self.assertEqual(R.hero_state(r, "ilka"), ("on the road", "good"))
        m = R.orders_menu(r)
        ilka = next(i for i in m.items if i.title == "Ilka")
        self.assertEqual((ilka.state, ilka.tone), ("on the road", "good"))
        self.assertEqual([(i.label, i.state) for i in ilka.items if i.state], [("the Fen (4 seasons)", "bound")])
        fighter.gives = -3
        r = land(skirmish=True)                                              # the hold's own fights too
        r.fighter = fighter
        del seen[:]
        r.do({"threat": "wolves"}, [])
        while r.state["coming"]:
            r.end_season()
        self.assertEqual(seen[0][:3], ("wolves", "hold", None))
        self.assertEqual(r.clone().fighter, None)                            # looking ahead is not played out
        self.assertEqual((land().edge({"id": "boars"}, "ford", ["sen"], 4), r.edge({"id": "wolves"}, "hold", None, 1)), (1.0, 0.7))

    def test_a_fight_at_the_prompt(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["skirmish"] = dict(self.ART)
            blob["ford"]["threats"]["boars"] = dict(LAND["threats"]["boars"], called=False, chance=1, strength=4,
                                                    moves={"brace": 1}, habit="Boars stand their ground.")
        folder = PlayTests.game(self, {"realms.json": change})
        self.assertEqual(GameData(folder).validate(), [])
        flat = " ".join(Session(folder, ["e", "3", "e", "e", "1", "2", "3", "1", "fights", "fights play", "quit"],
                                seed=3).run().split())
        for part in ("Boars at the Ford: strength 4, against 4 Sen.", "Boars stand their ground.",
                     "1 Lead it: a stand each round", "2 Leave it to them", "Round 1 of 3: it stands and waits.",
                     "2 Press them Best when they stand and wait", "4 Sing A voice against them.", "It answers them.",
                     "They falter.", "The day leans your way.", "Boars: stopped at the Ford by Sen.",
                     "Fights are left to those who fight them.", "Fights are played out: a stand each round."):
            self.assertIn(part, flat)
        bad = dict(HOLD, **copy.deepcopy(LAND))
        bad["skirmish"] = {"art": {"if": "luck", "edge": "fate"}, "rounds": 9}
        bad["threats"]["boars"]["moves"] = {"dance": 1}
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("skirmish art if reads luck", "skirmish art edge reads fate", "threat 'boars' moves 'dance'"):
            self.assertIn(part, text)


class HandsTests(unittest.TestCase):
    def test_all_the_hands_at_once_toward_one_end(self):
        r = hold()
        r.state["works"].update(plot=2, gate=1)                              # four places on the plots, two at the gate
        self.assertEqual(r.arrange("feed"), r.hands_word())
        self.assertEqual((r.state["hands"]["plot"], r.state["hands"]["gate"], r.idle()), (4, 0, 0))
        r.arrange("guard")
        self.assertEqual((r.state["hands"]["plot"], r.state["hands"]["gate"], r.idle()), (2, 2, 0))
        r.arrange("even")
        self.assertEqual(r.idle(), 0)
        self.assertRegex(r.hands_word(), r"^Idle: 0\. This season: Food [+-][0-9.]+\.$")
        r.arrange("guard")
        self.assertEqual(R.hand_brings(r, "plot"), "Food +3")                # what one more hand there would bring
        self.assertEqual(R.hand_brings(r, "gate"), "Watch +1")               # (a full work: what its last hand does)
        self.assertEqual(R.works_rows(r), [["Plot", "2/4", "Food +3"], ["Gate", "2/2", "Watch +1"]])

    def test_the_hands_menu_moves_households_as_its_sliders_move(self):
        r = hold()
        r.state["works"].update(plot=2, gate=1)
        r.state["hands"].update(plot=0, gate=0)
        m = R.hands_menu(r)
        ids = [i.id for i in m.items]
        self.assertEqual(ids[:2] + ids[-3:], ["put plot", "put gate", "hands feed", "hands guard", "hands even"])
        plot = m.items[0]
        self.assertEqual((plot.kind, plot.low, plot.high, plot.value, plot.hint), ("slide", 0, 4, 0, "Food +3"))
        m.set(plot, 3)
        self.assertEqual((r.state["hands"]["plot"], m.said), (3, r.hands_word()))
        m.set(m.items[1], 2)                                                 # no more than there are idle hands
        self.assertEqual((m.items[1].value, r.state["hands"]["gate"], r.idle()), (1, 1, 0))
        flat = " ".join(Session(PlayTests.game(self), ["hands", "hands feed", "hands moon", "quit"], seed=3).run().split())
        for part in ("Work Hands A hand brings", "put 2 fields; hands feed, hands guard, hands even set them all.", "Idle: 1. This season: Wood +4.",
                     "Say how many and where"):
            self.assertIn(part, flat)


class LearnAndFollowTests(unittest.TestCase):
    def spec(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
        spec["workings"]["storm"].update(learned=True, lessons=2, learn="voice >= 1", learn_text="{Who} has no voice for it.")
        spec["workings"]["drill"] = {"name": "Drill", "learned": True, "taught": False, "do": [{"stock": {"wood": 1}}]}
        spec["workings"]["knot"] = {"name": "Knot", "learned": True}
        spec["heroes"]["sen"].update(knows=["storm"], at="hold")
        spec["heroes"]["ilka"]["learns"] = {"2": "drill"}
        spec["heroes"]["ost"].update(start=True, voice=1)
        spec["sites"]["ford"]["tasks"] = {"read": {"seasons": 1, "do": [{"teach": "knot"}, {"stable": {"strider": 1}}]}}
        spec["following"] = {"name": "spear", "most": "level", "each": {"might": 1}, "risk": 1,
                             "lost_text": "One who followed {who} is lost."}
        return spec

    def test_a_working_that_is_learned_is_found_taught_or_come_to(self):
        r = land(**self.spec())
        self.assertEqual((r.knows("sen"), r.knows("ilka"), r.env()["knows_storm"]), (["storm"], [], 1))
        self.assertEqual(r.work("ost", "storm"), (False, "Ost has not learned it."))
        self.assertEqual(r.teach("sen", "storm", "ilka"), (False, "Ilka has no voice for it."))
        self.assertEqual(r.teach("ilka", "storm", "ost"), (False, "Ilka does not know that to teach it."))
        self.assertEqual(r.teach("sen", "storm", "ost"), (True, "Ost sits with Sen over storm: 1 of 2 seasons."))
        self.assertEqual(r.teach("sen", "storm", "ost"), (False, "Sen has done a working this season."))
        self.assertIn("Learning storm: 1 of 2 seasons.", " ".join(x for x, _, _ in R.sheet_lines(r, "ost")))
        r.end_season()
        self.assertEqual(r.teach("sen", "storm", "ost"), (True, "Ost has learned a working: Storm."))
        self.assertEqual((r.knows("ost"), r.env()["knows_storm"], r.state["heroes"]["ost"].get("lessons")), (["storm"], 2, {}))
        self.assertEqual(r.teach("sen", "storm", "ost"), (False, "Ost knows it already."))
        self.assertIn("{key}Knows{/} {item}Storm{/}.", [x for x, _, _ in R.sheet_lines(r, "ost")])
        self.assertIn("It is learned, not come by: Sen, Ost know it.", [x for x, _, _ in R.working_lines(r)])
        r.send("ilka", "ford", "read")                                       # found: who does the task learns it
        news = []
        for _ in range(3):
            news += r.end_season()
        self.assertIn(("Ilka has learned a working: Knot.", "success"), news)
        self.assertEqual((r.knows("ilka"), r.state["stable"], r.state["heroes"]["ilka"]["mount"]),
                         (["knot"], {"strider": 0}, "strider"))             # (what she brought in, she rides: she had none)
        r.deed("ilka", news)                                                 # the second deed: level 2, and what comes with it
        self.assertEqual(r.knows("ilka"), ["knot", "drill"])
        r.state["heroes"]["ilka"]["at"] = "hold"
        self.assertEqual(r.teach("ilka", "drill", "sen"), (False, "Drill cannot be taught. It is come to alone."))
        self.assertEqual(r.work("ilka", "drill")[0], True)
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["heroes"]["sen"]["knows"] = ["ward"]
        bad["heroes"]["ilka"]["learns"] = {"9": "ghost"}
        bad["workings"]["storm"].update(lessons=0, learn="wit > 1")
        bad["sites"]["ford"]["tasks"]["read"]["do"] = [{"teach": {"nobody": "luck"}}, {"stable": {"mule": 1}}]
        bad["following"].update(each={"wit": 1}, most="rank")
        bad["mounts"]["spear"] = {}
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("hero 'sen' knows 'ward', which is not a working that is learned", "learns at '9', which is no level",
                     "hero 'ilka' learns 'ghost'", "working 'storm' lessons should be", "working 'storm' learn reads wit",
                     "teaches 'nobody', who is not in heroes", "teaches 'luck', which is not a working that is learned",
                     "stable names 'mule', which is not a mount", "following each 'wit' is no strength",
                     "following most reads rank", "'spear' is a mount and something else too"):
            self.assertIn(part, text)

    def test_hands_follow_a_hero_and_a_mount_waits_in_the_stable(self):
        r = land(**self.spec())
        r.arrange("feed")
        idle = r.idle()
        self.assertEqual((r.follow_most("ilka"), idle), (1, 2))
        self.assertEqual(r.follow("ilka", 2), (False, "Ilka can lead 1 spear, no more."))
        self.assertEqual(r.follow("ilka", 1), (True, "Ilka leads 1 spear."))
        self.assertEqual((r.stat("ilka", "might"), r.idle(), r.env()["idle"], r.env()["busy"], r.env()["following"]),
                         (4, idle - 1, idle - 1, 3, 1))
        self.assertIn("leads 1 spear", " ".join(R.hero_lines(r)))
        self.assertIn("+1 from 1 spear", " ".join(x for x, _, _ in R.sheet_lines(r, "ilka")))
        r.state["heroes"]["ilka"]["deeds"] = 4
        self.assertEqual(r.follow("ilka", 3), (False, "There are not the idle hands for it: 1."))
        self.assertEqual(r.follow("ilka", 2)[0], True)
        r.lose_people(1)                                                     # fewer people: the works give first, then he does
        self.assertEqual((r.state["people"], sum(r.state["hands"].values()), r.led()), (3, 1, 2))
        r.lose_people(2)
        self.assertEqual((sum(r.state["hands"].values()), r.led(), r.idle()), (0, 1, 0))
        news = []
        r.bleed("ilka", news)                                                # hurt: one who followed does not come home
        self.assertEqual((news, r.state["people"], r.led()), ([("One who followed Ilka is lost.", "combat")], 0, 0))
        r.state["people"] = 4
        r.state["heroes"]["sen"]["at"] = "ford"
        self.assertEqual(r.follow("sen", 1), (False, "Sen is not at the Hold."))
        self.assertEqual(r.follow("ilka", 0), (True, "Ilka goes alone."))
        self.assertEqual(r.give("strider", "ilka"), (False, "There is none of those at the Hold."))
        r.do({"stable": {"strider": 1}}, [])
        self.assertEqual(r.env()["stable_strider"], 1)
        self.assertEqual(r.give("strider", "ilka"), (True, "Ilka rides the strider now."))
        self.assertEqual((r.state["heroes"]["ilka"]["mount"], r.state["stable"]["strider"], r.trip("ilka", "fen")), ("strider", 0, 3))
        self.assertEqual(r.give("strider", "ilka"), (False, "There is none of those at the Hold."))

    def test_teaching_following_and_the_stable_at_the_prompt_and_in_the_menu(self):
        def change(blob):
            blob["ford"].update(self.spec())
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        r = R.make(GameData(folder), "ford", 3)
        r.do({"stable": {"strider": 1}}, [])
        m = R.orders_menu(r, ("make", "sing"))

        def under(it):
            return [x for sub in it.items for x in ([sub] + under(sub))]
        got = {i.id: i for it in m.items for i in under(it)}
        for want in ("teach sen storm ost", "follow ilka 0", "follow ilka 1", "give strider ilka", "sing sen storm"):
            self.assertIn(want, got)
        self.assertNotIn("sing ilka storm", got)                             # not learned: not his to try
        with mock.patch.object(ordermenu, "GROUP", 9):                               # few workings: in his own menu, as they were
            sen = next(it for it in R.orders_menu(r, ("make", "sing")).items if it.title == "Sen")
        self.assertIn("sing sen storm", [i.id for i in sen.items])
        sen = next(it for it in m.items if it.title == "Sen")               # many: under one heading, saying how many are open
        group = next(i for i in sen.items if i.label == "Workings")
        self.assertIn("sing sen storm", [i.id for i in group.items])
        self.assertEqual((group.note, group.tone), ("%d OPEN" % sum(1 for i in group.items if not i.locked), "good"))
        self.assertNotIn("teach sen storm ilka", [k for k in got if not m.why_not(got[k])])
        flat = " ".join(Session(folder, ["teach sen storm ost", "teach sen", "follow ilka 1", "follow ilka", "heroes",
                                         "hero ost", "quit"], seed=3).run().split())
        for part in ("Ost sits with Sen over storm: 1 of 2 seasons.", "Say who teaches, what, and whom", "Ilka leads 1 spear. Idle:",
                     "Say who, and how many", "leads 1 spear", "Learning storm: 1 of 2 seasons."):
            self.assertIn(part, flat)


class SongsTests(unittest.TestCase):
    SONGS = [{"of": "sen", "if": "fell", "say": "{Who} went into the storm and is in it yet."},
             {"if": "won >= 1 and stood", "say": "{Who} held the ford, and the ford is {who}'s."},
             {"if": "failed > tasks", "say": "{Who} looked for a great deal and found the way home."},
             {"say": "{Who} was there."}]

    def spec(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
        spec.update(songs=copy.deepcopy(self.SONGS), songs_name="Sung at {name:ford}")
        spec["heroes"]["ost"]["start"] = True
        return spec

    def test_what_is_sung_of_each_hero_is_chosen_by_what_he_did(self):
        r = land(**self.spec())
        self.assertEqual([x[:2] + x[3:] for x in r.songs()], [("Ilka", "Rider", False), ("Sen", "Weaver", False),
                                                              ("Ost", "", False)])
        self.assertEqual({x[2] for x in r.songs()}, {"Ilka was there.", "Sen was there.", "Ost was there."})
        r.tally("ilka", "won")
        r.tally("ost", "failed", 2)
        r.tally("ost", "tasks")
        news = []
        r.hurt("ost", 1)
        r.fall("sen", news)                                                  # what he was is kept for the song
        self.assertEqual((r.state["gone"]["sen"]["name"], r.state["gone"]["sen"]["env"]["fell"],
                          r.song_env("ost")["hurts"], r.song_env("ost")["failed"]), ("Sen", 1, 1, 2))
        self.assertEqual(r.songs()[0][2], "Ilka was there.")                 # (not stood yet)
        r.state["result"] = "won"
        self.assertEqual(r.songs(), [("Ilka", "Rider", "Ilka held the ford, and the ford is Ilka's.", False),
                                     ("Ost", "", "Ost looked for a great deal and found the way home.", False),
                                     ("Sen", "Weaver", "Sen went into the storm and is in it yet.", True)])
        lines = R.song_lines(r)
        self.assertEqual(lines[0], ("Sung at the Ford", "title", " "))
        self.assertEqual(lines[3][0], "{item}Sen{/} the Weaver {hint}(fallen){/}. Sen went into the storm and is in it yet.")
        self.assertEqual(R.song_lines(land()), [])
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["songs"] = [{"if": "glory > 1", "say": "x"}, {"of": "nobody", "say": "y"}, {"if": "won"}]
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("song 1 if reads glory", "song 2 is of 'nobody', who is not in heroes",
                     "song 3 should be an object with something to say", "give a last one without"):
            self.assertIn(part, text)

    def test_the_songs_are_said_when_a_realm_ends_and_when_asked(self):
        def change(blob):
            blob["ford"].update(self.spec())
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        flat = " ".join(Session(folder, ["songs", "steward 40"], seed=3).run().split())
        self.assertIn("Sung at the Ford", flat)
        self.assertGreaterEqual(flat.count("Sung at the Ford"), 2)
        self.assertIn("Ilka the Rider.", flat)


class CardsTests(unittest.TestCase):
    def spec(self, arts=True):
        spec = dict(copy.deepcopy(LAND), **(copy.deepcopy(LandTests.ARTS) if arts else {}))
        spec["skirmish"] = True
        spec["threats"]["wolves"]["herald"] = {"title": "The Grey Pack", "stake": "If they pass, the ford is theirs.",
                                               "button": "Stand", "music": {"generate": {"mood": "battle", "seed": "w"}}}
        spec["threats"]["wolves"].update(wants="after the stores", habit="Wolves circle.")
        spec["reckoning"] = {"won": "The Ford Stood", "lost": "The Ford Fell",
                             "rows": [{"name": "Wood laid by", "value": "wood", "of": "20"},
                                      {"name": "Never shown", "value": "1", "if": "wood > 999"}]}
        spec["legacy"] = [{"if": "wood >= 1", "say": "There is wood for {name:ford}'s children.", "tone": "good"},
                          {"if": "wood > 999", "say": "No.", "else": "Nobody grew rich.", "else_tone": "dim"}]
        spec["songs"] = [{"say": "{Who} was there."}]
        return spec

    def test_a_key_fight_is_announced_and_a_realms_end_is_reckoned(self):
        r = land(**self.spec())
        self.assertEqual((R.herald_of(r, "boars"), R.herald_of(r, "wolves")["button"]), (None, "Stand"))
        title, sub, lines = R.herald_lines(r, {"id": "wolves", "strength": 6}, "hold", None, 7.0)
        self.assertEqual((title, sub), ("The Grey Pack", "It comes after the stores."))
        flat = " | ".join(t for t, _ in lines)
        for part in ("Strength 6, against 7 of the Hold.", "Wolves circle.", "With the line: Ilka", "If they pass, the ford is theirs."):
            self.assertIn(part, flat)
        rows = R.card_rows(title, lines, 70, 18, sub=sub)
        self.assertEqual((len(rows), {len(x) for x in rows}), (18, {70}))
        text = "\n".join("".join(ch for ch, _f, _b in row) for row in rows)
        self.assertIn("It comes after the stores.", text)
        self.assertIn("Strength 6, against 7", text)
        self.assertIn("THE GREY PACK", "\n".join("".join(ch for ch, _f, _b in row) for row in R.card_rows(title, lines, 70, 18, False)))
        r.state.update(result="won", why="The ford held.")
        r.state["fought"] = [["wolves", 1], ["boars", 0]]
        r.state["peak"] = 6
        tally = dict(r.tally_rows())
        self.assertEqual((tally["Seasons"].split()[0], tally["Turned back"], tally["Heroes"], tally["Wood laid by"],
                          "Never shown" in tally),
                         ("0", "1 of 2 that came", "2 risen", "%s of 20" % R.number(r.state["stocks"]["wood"]), False))
        self.assertIn("the most there were: 6", tally[r.folk_name().capitalize()])
        self.assertEqual(r.legacy(), [("There is wood for the Ford's children.", "good"), ("Nobody grew rich.", "dim")])
        lines = R.reckoning_lines(r)
        self.assertIn(("What it changed", "head"), lines)
        self.assertIn("row", {tone for _t, tone in lines})
        pages = R.card_pages("The Ford Stood", lines + [("Line %d of a long tale." % n, None) for n in range(30)], 70, 14)
        self.assertGreater(len(pages), 2)                                    # too long for one card: as many as it needs
        self.assertEqual(sum(1 for p in pages for x in p if x[0]), len([x for x in lines if x[0]]) + 30)
        self.assertTrue(all(p and p[-1][1] != "head" and p[0][0] for p in pages))
        self.assertEqual(land().tally_rows(), [])                           # a realm without a reckoning has none
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["reckoning"] = {"rows": [{"name": "X"}, {"name": "Y", "value": "fate"}]}
        bad["legacy"] = [{"if": "fate", "say": "x", "tone": "pink"}, {}]
        bad["threats"]["wolves"]["herald"] = "loud"
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("reckoning row 1 should be an object with a name and a value", "reckoning row 2 value reads fate",
                     "legacy 1 if reads fate", "legacy 1 tone is 'pink'", "legacy 2 should be an object with something to say",
                     "threat 'wolves' herald should be true or an object"):
            self.assertIn(part, text)

    def test_the_herald_and_the_reckoning_at_the_prompt(self):
        def change(blob):
            blob["ford"].update(self.spec(arts=False))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["threats"]["boars"] = dict(LAND["threats"]["boars"], called=False, chance=1, strength=4,
                                                    herald={"title": "The Boars of the Ford"}, wants="after the roots")
        folder = PlayTests.game(self, {"realms.json": change})
        self.assertEqual(GameData(folder).validate(), [])
        flat = " ".join(Session(folder, ["fights auto", "e", "3", "e", "e", "steward 40"], seed=3).run().split())
        for part in ("THE BOARS OF THE FORD", "It comes after the roots.", "Strength 4, against",
                     "Seasons", "Turned back", "What it changed", "Nobody grew rich.", "was there."):
            self.assertIn(part, flat)
        self.assertTrue("THE FORD STOOD" in flat or "THE FORD FELL" in flat)

    def test_music_can_be_put_back_as_it_was(self):
        from engine.audio import Audio
        a = Audio.__new__(Audio)
        a._wanted_track = ("gen:x", "gen", {"mood": "calm"})
        self.assertEqual(a.now(), ("gen:x", "gen", {"mood": "calm"}))
        self.assertEqual(Audio.resolve_track(a, a.now()), a.now())           # what now() gives, music() takes back
        self.assertIsNone(Audio.resolve_track(a, None))


class MeetingsTests(unittest.TestCase):
    def spec(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
        spec["gear"]["blade"] = {"name": "Blade", "might": 2}
        spec["meetings"] = {
            "smith": {"name": "A smith", "on": "road", "chance": 1, "once_each": True,
                      "text": "A smith falls in with {who} on the road.",
                      "choices": [{"text": "Buy a blade of him", "if": "wood >= 2", "say": "{Who} pays, and carries it.",
                                   "do": [{"stock": {"wood": -2}}, {"equip": "blade"}]},
                                  {"text": "Walk on"}]},
            "master": {"name": "A master", "on": "site", "chance": 1, "if": "might >= 1", "once": True,
                       "text": "A master watches {who} work.", "do": [{"grow": "might"}]}}
        return spec

    def test_a_hero_abroad_falls_in_with_someone_once_a_season_and_not_when_there_is_a_fight(self):
        r = land(**self.spec())
        self.assertEqual(r.meeting([]), None)                                # everyone at home: nobody is met
        r.send("ilka", "ford")
        wood, might = r.state["stocks"]["wood"], r.stat("ilka", "might")
        news = r.end_season()
        self.assertEqual(r.abroad("ilka"), "road")
        self.assertIn(("A smith falls in with Ilka on the road.", "story"), news)
        self.assertIn(("Ilka pays, and carries it.", "story"), news)
        h = r.state["heroes"]["ilka"]
        self.assertEqual((h["gear"], r.state["stocks"]["wood"] - wood < 0, r.stat("ilka", "might"), h["met_with"]),
                         ("blade", True, might + 2, ["smith"]))
        self.assertIn("Met a smith", " ".join(x for x, _, _ in R.sheet_lines(r, "ilka")))
        while h["path"]:                                                     # once to each: not again on this road
            self.assertNotIn("A smith", " ".join(t for t, _ in r.end_season()))
        news = r.end_season()                                                # standing at a site: the master, once
        self.assertEqual((r.abroad("ilka"), [t for t, _ in news if "master" in t or "grows" in t]),
                         ("site", ["A master watches Ilka work.", "Ilka's might grows: %d." % (might + 3)]))
        self.assertNotIn("master", " ".join(t for t, _ in r.end_season()))
        q = land(**self.spec())                                              # two abroad: one meeting a season, no more
        q.send("ilka", "ford")
        q.send("ost", "ford") if "ost" in q.state["heroes"] else q.do([{"hero": "ost"}], [])
        q.send("ost", "ford")
        self.assertEqual(sum(1 for t, _ in q.end_season() if "A smith falls in" in t), 1)
        q = land(**self.spec())                                              # something was fought this season: nobody is met
        q.send("ilka", "ford")
        q.state["clash"] = q.state["turn"]
        self.assertEqual((q.meeting([]), q.state["heroes"]["ilka"].get("met_with")), (None, None))
        q = land(**self.spec())                                              # the choice is the chooser's
        q.send("ilka", "ford")
        news = q.end_season(lambda realm, m, options, news: [o["text"] for o in options].index("Walk on"))
        self.assertEqual((q.state["heroes"]["ilka"]["gear"], "pays" in " ".join(t for t, _ in news)), (None, False))
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["meetings"] = {"a": {"on": "sea", "chance": "fate", "choices": [{"do": []}]},
                           "b": {"text": "x", "do": [{"equip": "crown"}, {"grow": "wit"}]}, "c": {}}
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("meeting 'a' is on 'sea'", "meeting 'a' chance reads fate", "meeting 'a' choice 1 should be an object with a text",
                     "meeting 'b' equips 'crown', which is not in gear", "meeting 'b' grows 'wit', which is no strength",
                     "meeting 'c' has nothing to tell"):
            self.assertIn(part, text)


class HeroNumbersTests(unittest.TestCase):
    def test_heroes_have_numbers_places_and_their_own_digit_in_the_orders(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        r = R.make(GameData(folder), "ford", 3)
        r.do({"gear": {"spear": 1}}, [])
        r.do({"stable": {"strider": 1}}, [])
        r.send("ilka", "fen")
        m = R.orders_menu(r, ())
        heroes = [it for it in m.items if it.key]
        self.assertEqual([(it.key, it.label, it.title) for it in heroes],
                         [("1", "1 Ilka [to Fen]", "Ilka"), ("2", "2 Sen [Ford]", "Sen")])
        self.assertEqual([it.label for it in R.orders_menu(r, (), digits=False).items if "[" in it.label],
                         ["Ilka [to Fen]", "Sen [Ford]"])
        m.key("2")                                                           # his digit: his orders
        self.assertEqual((len(m.stack), m.page().title), (2, "Sen"))
        m.to(next(n for n, row in enumerate(m.rows()) if row.label == "Gear and ride"))
        m.act()                                                              # what he carries and rides, and could
        take = {i.id: i for i in m.rows()}
        self.assertEqual((take["give spear sen"].ink, take["give spear sen"].note, bool(take["give spear sen"].locked),
                          take["give strider sen"].note), ("good", "MIGHT +2 · AT HOLD", True, "FEN · AT HOLD"))
        self.assertIn("not at", take["give spear sen"].locked)
        m = R.orders_menu(r, (), open_at="sen")                              # opened at one hero
        self.assertEqual((len(m.stack), m.page().title), (2, "Sen"))
        flat = " ".join(Session(folder, ["send 2 ford", "send 1 fen", "9", "quit"], seed=3).run().split())
        for part in ("Sen stays at the Ford.", "Ilka goes to the Fen"):
            self.assertIn(part, flat)

    def test_a_label_can_have_its_own_colour_and_a_row_its_own_digit(self):
        from engine import menu as menus
        m = menus.Menu(items=[{"id": "a", "label": "A"}, {"id": "b", "label": "B", "key": "1", "ink": "good"},
                              {"id": "c", "label": "C", "ink": "warn", "locked": "No."}])
        m.key("1")                                                           # the row that owns the digit, not the first row
        self.assertEqual((m.done, m.result.id), (True, "b"))
        m = menus.Menu(items=[{"id": "a", "label": "A"}, {"id": "b", "label": "B", "ink": "good"},
                              {"id": "c", "label": "C", "ink": "warn", "locked": "No."}])
        for look in ("box", "line"):
            m.look = look
            b = menus.board(m, 40, 14)
            styles = {ch: style for row in b.rows for ch, style, _lit in row if ch in "ABC"}
            self.assertEqual((styles["B"], styles["C"]), ("good", "dim"), look)   # (a locked row stays dim)
        m.key("2")
        self.assertEqual(m.result.id, "b")                                   # no row owns it: the second row, as before


class KeepsTests(unittest.TestCase):
    def spec(self):
        spec = copy.deepcopy(LAND)
        spec["sites"]["ford"]["tasks"] = {
            "fish": {"name": "Fish", "once": False, "keeps": True, "deed": 2, "if": "wood < 14", "if_text": "The racks are full.",
                     "do": [{"stock": {"wood": 2}}]},
            "ride": {"name": "Ride out", "once": False, "deed": False, "do": [{"stock": {"wood": 1}}]},
            "dare": {"name": "Dare the weir", "once": False, "keeps": True, "chance": 0, "hurt": 1}}
        return spec

    def test_a_task_that_keeps_is_done_each_season_until_told_otherwise(self):
        r = land(**self.spec())
        self.assertEqual((r.keeps("ford", "fish"), r.keeps("ford", "ride"), r.keeps("ford", "nothing")), (True, False, False))
        self.assertEqual(r.send("ilka", "ford", "fish"), (True, "Ilka goes to the Ford to fish: 2 seasons, and keeps at it."))
        h = r.state["heroes"]["ilka"]
        while h["path"]:                                                     # the road
            r.end_season()
        self.assertEqual(R.hero_state(r, "ilka"), ("keeps at it", "good"))
        self.assertIn("(keeps at it)", " ".join(R.hero_lines(r)))
        r.state["stocks"]["wood"] = wood = 0
        for _ in range(3):
            r.end_season()
        self.assertEqual((r.state["stocks"]["wood"] - wood >= 6, h["task"], h.get("keep"), h["at"]), (True, "fish", "fish", "ford"))
        self.assertEqual(r.rest("ilka"), (True, "Ilka leaves off, and stands at the Ford."))
        self.assertEqual((h["task"], h.get("keep"), R.hero_state(r, "ilka")[0]), (None, None, "idle"))
        self.assertEqual(r.rest("ilka"), (False, "Ilka is at nothing."))
        deeds = h.get("deeds", 0)
        self.assertEqual((h["times"]["fish"] >= 3, deeds), (True, h["times"]["fish"] // 2))    # every second time was a deed
        r.send("ilka", "ford", "ride")                                       # one that does not keep: done, and he is idle
        r.end_season()
        self.assertEqual((h["task"], h.get("keep"), h.get("deeds", 0)), (None, None, deeds))    # (and plain work: no deed)
        r.send("ilka", "ford", "fish")
        r.send("ilka", "hold")                                               # another order: it is not kept
        self.assertEqual((h["task"], h.get("keep")), (None, None))
        r.state["heroes"]["ilka"].update(at="ford", path=[], left=0)
        r.send("ilka", "ford", "fish")
        r.state["stocks"]["wood"] = 13
        news = r.end_season()                                                # it can no longer be done: he leaves off, and says why
        self.assertIn(("Ilka leaves off at the Ford: The racks are full.", "hint"), news)
        self.assertEqual((h["task"], h.get("keep")), (None, None))
        r.state["stocks"]["wood"] = 0
        r.send("ilka", "ford", "dare")
        news = r.end_season()                                                # hurt at it: carried home, and it is not kept
        self.assertEqual((h["hurt"] > 0, h.get("keep"), [t for t, _ in news if "leaves off" in t]), (True, None, []))
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["sites"]["ford"]["tasks"]["fish"].pop("once")
        self.assertIn("task 'fish' keeps, but is done once", "\n".join(R.problems(Data({"hold": bad}))))

    def test_keeping_at_it_in_the_menu_and_at_the_prompt(self):
        def change(blob):
            blob["ford"].update(self.spec())
            del blob["ford"]["sites"]["cave"]
        folder = PlayTests.game(self, {"realms.json": change})
        r = R.make(GameData(folder), "ford", 3)
        r.send("ilka", "ford", "fish")
        while r.state["heroes"]["ilka"]["path"]:
            r.end_season()
        m = R.orders_menu(r, ())

        def under(it):
            return [x for sub in it.items for x in ([sub] + under(sub))]
        got = {i.id: i for it in m.items for i in under(it) if i.id}
        self.assertEqual((got["send ilka ford fish"].note, got["send ilka ford ride"].note), ("KEEPS AT IT", ""))
        self.assertIn("till told otherwise", got["send ilka ford fish"].hint)
        self.assertIn("rest ilka", got)
        flat = " ".join(Session(folder, ["send sen ford fish", "heroes", "rest sen", "rest sen", "rest", "quit"],
                                seed=3).run().split())
        for part in ("and keeps at it.", "fish (keeps at it)", "Sen leaves off, and stands at the Ford.",
                     "Sen is at nothing.", "Say who: rest ilka."):
            self.assertIn(part, flat)


class BattleTests(unittest.TestCase):
    def spec(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
        spec["battle"] = {"lanes": {"gate": "the gate", "wall": "the wall", "ditch": "the ditch"},
                          "lanes_away": ["the road", "the rise"], "art": {"name": "Storm", "if": "voice >= 1"}}
        spec["heroes"]["sen"]["at"] = "hold"
        return spec

    def test_a_fight_on_a_field_lanes_a_reserve_captains_and_the_art(self):
        r = land(**self.spec())
        self.assertIsNone(land().battle())
        self.assertEqual((r.battle()["rounds"], list(r.battle()["lanes"]), r.battle()["lanes_away"]),
                         (3, ["gate", "wall", "ditch"], {"lane1": "the road", "lane2": "the rise"}))
        b = r.battle_open({"id": "wolves", "strength": 6}, "hold", None, 6.0)
        self.assertEqual((b["lanes"], b["captains"], b["art"], len(b["moves"])),
                         (["gate", "wall", "ditch"], {"ilka": "wall", "sen": "ditch"}, True, 3))
        self.assertAlmostEqual(sum(b["line"].values()) + b["reserve"], 6.0)
        self.assertAlmostEqual(b["boost"]["ilka"], 0.2)
        self.assertAlmostEqual(r.battle_stand(b, "wall"), 1.2 * 1.2)
        self.assertAlmostEqual(r.battle_stand(b, "gate", "gate"), 1.2 + 2.4)
        plan = r.battle_plan(b)
        self.assertAlmostEqual(sum(plan["true"].values()), 6.0)
        self.assertAlmostEqual(sum(plan["seen"].values()), 6.0)
        self.assertEqual(plan, r.battle_plan(b))                             # the same luck, asked twice
        at = max(plan["true"], key=lambda k: plan["true"][k])
        got = r.battle_round(b, at, at)                                      # the reserve and the art where the weight is
        self.assertEqual((got[at][2], b["round"], b["art"], b["last"]["art"]), (1, 1, False, at))
        self.assertLess(b["enemy"], 6.0)                                     # a lane won thins them
        away = r.battle_open({"id": "boars", "strength": 3}, "ford", ["sen"], 2.0)
        self.assertEqual((away["lanes"], away["captains"], away["names"]["lane2"]), (["lane1", "lane2"], {"sen": "lane2"}, "the rise"))
        weak = r.battle_open({"id": "wolves", "strength": 30}, "hold", None, 3.0)
        while not r.battle_over(weak):
            r.battle_round(weak, "gate")
        self.assertEqual((weak["score"], r.battle_worth(weak)), (-9, -0.45))
        self.assertLess(weak["line"]["wall"], 3.0 * 0.6 / 3)                 # a lane lost is breached
        self.assertEqual(r.edge({"id": "wolves", "strength": 6}, "hold", None, 6.0), 1.0)     # nobody leads it: as it was
        r.fighter = lambda realm, *a: -9 * 0.05 / R.EDGE
        self.assertAlmostEqual(r.edge({"id": "wolves", "strength": 6}, "hold", None, 6.0), 0.55)
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.spec())
        bad["battle"] = {"lanes": ["one"], "captain": "rank", "reserve": 2, "rounds": 9, "moves": {"dance": {}}, "luck": 1}
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("battle lanes should be two lanes or more", "battle captain reads rank", "battle reserve should be a part",
                     "battle rounds should be a number from 1 to 6", "battle moves names 'dance'", "battle: unknown key 'luck'"):
            self.assertIn(part, text)

    def fielded(self):
        spec = self.spec()
        spec["battle"]["art"] = False
        spec["skirmish"] = {"art": {"name": "Storm"}}
        spec["workings"].update({
            "dirge": {"name": "The dirge", "verb": "sing", "if": "voice >= 1", "trains": "voice", "text": "A song for a fight.",
                      "field": {"weaken": "0.1 * voice", "lasts": "fight", "text": "Weaker, till it is over.",
                                "say": "{Who} sings over {lane}."}},
            "squall": {"name": "Squall", "if": "voice >= 2", "field": {"weaken": 0.5}},
            "sight": {"name": "Read the sky", "if": "voice >= 1", "field": {"reveal": True}},
            "close": {"name": "Close the line", "if": "might >= 3", "field": {"mend": True, "strengthen": 0.5}}})
        return spec

    def test_the_captains_workings_on_the_field(self):
        r = land(**self.fielded())
        self.assertIsNone(r.battle()["art"])                                 # "art": false: none on the field
        b = r.battle_open({"id": "wolves", "strength": 6}, "hold", None, 6.0)
        self.assertEqual((r.field_workings(b, "sen"), r.field_workings(b, "ilka")), (["dirge", "squall", "sight"], ["close"]))
        self.assertEqual(r.field_workings(b, "ost"), [])                     # (not in the fight)
        does = r.field_working("dirge", "sen")
        self.assertEqual((does["weaken"], does["fight"], does["reveal"], does["mend"], does["text"]),
                         (0.2, True, False, False, "Weaker, till it is over."))
        self.assertIsNone(r.field_working("ward"))
        self.assertTrue(r.field_only("dirge") and not r.field_only("ward"))
        self.assertEqual(r.working_why_not("sen", "dirge"), "It is done in a fight, from the line.")
        self.assertNotIn("dirge", r.open_workings("sen"))
        b["moves"] = ["charge", "feint", "charge"]
        b["line"]["wall"] *= 0.5                                             # (a lane breached before)
        whole, before = b["whole"]["wall"], r.battle_plan(b)["true"]["ditch"]
        got = r.battle_round(b, "gate", None, {"sen": "dirge", "ilka": "close", "ost": "dirge"})
        self.assertEqual((b["used"], b["last"]["works"]), ([["sen", "dirge"], ["ilka", "close"]],
                                                            [("sen", "dirge", "ditch"), ("ilka", "close", "wall")]))
        self.assertAlmostEqual(b["thin"]["ditch"], 0.8)                      # the dirge: for the fight
        self.assertAlmostEqual(b["log"][0]["plan"]["true"]["ditch"], before * 0.8)
        self.assertAlmostEqual(got["wall"][0], whole * 1.5 * 1.2)            # mended, firmer for the round, and its captain
        self.assertEqual(r.field_workings(b, "sen"), ["squall", "sight"])    # each once a fight
        self.assertIn("Sen sings over the ditch.", R.round_words(r, b))
        self.assertIn("Sen: the dirge", "\n".join(R.field_lines(r, b)))
        self.assertEqual(r.battle_plan(b)["tell"], None)                     # a feint, not seen through...
        twin = copy.deepcopy(b)
        plain = r.battle_round(twin, "gate")
        r.battle_round(b, "gate", None, {"sen": "squall", "ilka": "close"})  # (the line was closed once already)
        self.assertEqual(b["used"][2:], [["sen", "squall"]])
        self.assertAlmostEqual(b["last"]["lanes"]["ditch"][1], plain["ditch"][1] * 0.5)      # the squall: this round
        self.assertAlmostEqual(r.battle_stand(b, "wall"), r.battle_stand(twin, "wall"))      # the firmness was the round's
        b2 = r.battle_open({"id": "wolves", "strength": 6}, "hold", None, 6.0)
        b2["moves"] = ["charge", "feint", "charge"]
        r.battle_round(b2, "gate", None, {"sen": "sight"})
        plan = r.battle_plan(b2)
        self.assertEqual((b2["sight"], plan["tell"]), (1, plan["at"]))       # ...but seen truly after the sky is read
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.fielded())})), [])
        bad = dict(copy.deepcopy(HOLD), **self.fielded())
        bad["workings"]["dirge"]["field"] = {"weaken": "tune", "lasts": "ever", "loud": 1}
        bad["workings"]["squall"]["field"] = {"text": "Wind."}
        bad["workings"]["sight"]["field"] = True
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("working 'dirge' field weaken reads tune", "field lasts should be \"round\" or \"fight\"",
                     "working 'dirge' field: unknown key 'loud'", "working 'squall' field does nothing",
                     "working 'sight' field should be an object"):
            self.assertIn(part, text)
        del bad["battle"]
        self.assertIn("has a field, but the realm has no battle", "\n".join(R.problems(Data({"hold": bad}))))

    def test_workings_on_the_field_led_in_lines(self):
        r = land(**self.fielded())
        b = r.battle_open({"id": "wolves", "strength": 6}, "hold", None, 6.0)
        said = []
        answers = [0, 1,            # where Ilka and Sen stand
                   0, 1, 1,         # round 1: the reserve; Ilka closes the line; Sen sings the dirge
                   0, 0,            # round 2: the reserve; Sen nothing (Ilka has nothing left: not asked)
                   0, 2]            # round 3: the reserve; Sen reads the sky

        class UI:
            width = 80
            term = type("T", (), {"unicode": False, "pinned": False, "is_tty": False, "ansi": False, "inp": None})()
            menus = None
        R.lead(UI(), r, b, lambda text, role="default", indent=" ": said.append(text), lambda options: answers.pop(0))
        self.assertEqual((answers, b["used"]), ([], [["ilka", "close"], ["sen", "dirge"], ["sen", "sight"]]))
        flat = "\n".join(said)
        for part in ("Ilka, at the gate: Close the line:", "Sen, at the wall: The dirge: Weaker, till it is over.",
                     "Sen sings over the wall.", "Sen: read the sky, at the wall."):
            self.assertIn(part, flat)
        self.assertNotIn("Storm", flat)                                      # (the stands' art is not the field's)

    def test_the_field_is_drawn_and_the_fight_led_in_lines(self):
        r = land(**self.spec())
        b = r.battle_open({"id": "wolves", "strength": 6}, "hold", None, 6.0)
        plan = r.battle_plan(b)
        rows = R.field_rows(r, b, 78, 14, plan=plan)
        self.assertEqual((len(rows), {len(row) for row in rows}), (14, {78}))
        text = "\n".join(R.field_lines(r, b, plan))
        for part in ("WOLVES", "ROUND 1 OF 3", "THE GATE", "THE WALL", "THE DITCH", "Ilka", "Sen", "RESERVE 2.4", "Storm: ready"):
            self.assertIn(part, text)
        said, answers = [], [0, 1, 4, 0, 0]                               # where each stands; then the reserve (and the art)

        class UI:
            width = 80
            term = type("T", (), {"unicode": False, "pinned": False, "is_tty": False, "ansi": False, "inp": None})()
            menus = None
        worth = R.lead(UI(), r, b, lambda text, role="default", indent=" ": said.append(text), lambda options: answers.pop(0))
        self.assertEqual((b["round"], b["captains"], b["log"][0]["art"], b["log"][0]["reserve"], worth),
                         (3, {"ilka": "gate", "sen": "wall"}, "wall", "wall", r.battle_worth(b)))
        flat = "\n".join(said)
        self.assertIn("Where does Ilka stand?", flat)
        self.assertEqual(flat.count("Round "), 3)
        self.assertIn("^", flat)                                             # (no Unicode: plain marks)
        after = "\n".join(R.field_lines(r, b))
        self.assertTrue("WON" in after or "LOST" in after or "held" in after)


    def test_a_fight_on_the_field_at_the_prompt(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["skirmish"] = True
            blob["ford"]["battle"] = {"lanes_away": ["the bank", "the shallows"], "lead": "Take the field"}
            blob["ford"]["threats"]["boars"] = dict(LAND["threats"]["boars"], called=False, chance=1, strength=4,
                                                    moves={"brace": 1}, habit="Boars stand their ground.")
        folder = PlayTests.game(self, {"realms.json": change})
        self.assertEqual(GameData(folder).validate(), [])
        flat = " ".join(Session(folder, ["e", "3", "e", "e", "1", "1", "1", "2", "1", "fights stands", "fights field",
                                         "fights auto", "quit"], seed=3).run().split())
        for part in ("Boars at the Ford: strength 4, against 4 Sen.", "1 Take the field", "ROUND 1 OF 3",
                     "THE BANK", "THE SHALLOWS", "It stands and waits.", "Where does Sen stand?", "1 the bank 2 the shallows",
                     "1 The reserve to the bank 2 The reserve to the shallows", "Round 1: the bank", "Round 3: the bank",
                     "Fights are played out: a stand each round. (fights field, fights stands, fights auto)",
                     "Fights are led on the field: lanes, a reserve, captains.", "Fights are left to those who fight them."):
            self.assertIn(part, flat)
        self.assertTrue("The day leans" in flat or "It hangs even" in flat)

    def test_a_new_game_from_the_prompt(self):
        s = Session(os.path.join("templates", "realm"), ["build huts", "e", "1", "new", "look", "quit"], seed=3)
        flat = " ".join(s.run().split())
        self.assertIn("Huts: built.", flat)
        self.assertGreaterEqual(flat.count("Year 1, Sowing"), 2)             # the first season again
        state = s.world.vars["realms"]["ford"]
        self.assertEqual((state["turn"], state["works"].get("huts", 0)), (0, 0))
        self.assertFalse(s.game.term.pinned)
        self.assertIn("new (a new game)", " ".join(Session(os.path.join("templates", "realm"), ["help"], seed=3).run().split()))


class MenuKeysTests(unittest.TestCase):
    def test_left_on_the_first_page_leaves_a_realms_menu_but_changes_a_value(self):
        from engine import menu as menus
        m = menus.Menu(title="Orders", items=[{"label": "Go", "items": [{"id": "a", "label": "A"}]},
                                              {"id": "n", "kind": "slide", "label": "N", "value": 2, "min": 0, "max": 4}])
        m.key("left")
        self.assertFalse(m.done)                                             # as it was, where it is not asked for
        m.left_closes = True
        m.key("right")
        self.assertEqual(len(m.stack), 2)
        m.key("left")                                                        # back a page first
        self.assertEqual((len(m.stack), m.done), (1, False))
        m.key("down")
        m.key("left")                                                        # on a value: it changes it
        self.assertEqual((m.items[1].value, m.done), (1, False))
        m.key("up")
        m.key("left")
        self.assertEqual((m.done, m.result), (True, None))
        m = menus.Menu(items=[{"id": "a", "label": "A"}], cancel=False, left_closes=True)
        m.key("left")
        self.assertFalse(m.done)                                             # a menu that cannot be left is not left


class OutfitTests(unittest.TestCase):
    def spec(self):
        spec = dict(copy.deepcopy(LAND), **copy.deepcopy(LandTests.ARTS))
        spec["gear"]["blade"] = {"name": "Blade", "might": 3, "voice": 1, "text": "Folded iron."}
        spec["mounts"]["drake"] = {"name": "Drake", "text": "It goes anywhere."}
        return spec

    def test_what_a_thing_gives_and_which_is_the_better(self):
        r = land(**self.spec())
        self.assertEqual((r.outfit_says("spear"), r.outfit_says("blade"), r.outfit_says("charm"), r.outfit_says(None)),
                         ("might +2", "might +3, voice +1", "voice +1, wears out", ""))
        self.assertEqual((r.outfit_says("strider"), r.outfit_says("drake")), ("fen", "every ground"))
        self.assertEqual((r.outfit_worth("spear"), r.outfit_worth("blade"), r.outfit_worth("strider"), r.outfit_worth("drake")),
                         (2.0, 4.0, 1.0, 9.0))
        self.assertTrue(r.is_mount("strider") and not r.is_mount("spear"))
        self.assertTrue(r.better("ilka", "spear"))                           # she carries nothing
        r.state["heroes"]["ilka"]["gear"] = "blade"
        self.assertFalse(r.better("ilka", "spear") or r.better("ilka", "blade"))
        self.assertEqual((r.has_of("ilka", "spear"), r.has_of("ilka", "strider")), ("blade", None))
        self.assertEqual((r.pool_word("spear"), r.pool_word("drake")), ("the store at the Hold", "the stable at the Hold"))

    def test_what_a_hero_comes_by_is_his_to_take_up_first(self):
        r = land(**self.spec())
        r.state["stocks"]["wood"] = 9
        r.state["heroes"]["ilka"]["gear"] = "spear"
        r._band = ["ilka"]
        r.do([{"gear": {"blade": 2}}, {"stable": {"drake": 1}}], [])
        r._band = None
        self.assertEqual((r.state["found"], r.state["store"], r.state.get("stable", {}).get("drake", 0)),
                         ([["ilka", "blade"], ["ilka", "drake"]], {"blade": 1}, 0))      # one each is hers; the rest is the hold's
        asked = []
        news = r.settle_found(offer=lambda realm, hid, gid, news: asked.append((hid, gid)) or gid == "blade")
        self.assertEqual(asked, [("ilka", "blade"), ("ilka", "drake")])
        self.assertEqual((r.state["heroes"]["ilka"]["gear"], r.state["heroes"]["ilka"]["mount"]), ("blade", None))
        self.assertEqual((r.state["store"], r.state["stable"], r.state.get("found")), ({"blade": 1, "spear": 1}, {"drake": 1}, None))
        self.assertEqual(news, [("Ilka carries the blade now; the spear goes to the store at the Hold.", "success"),
                                ("The drake goes to the stable at the Hold.", "hint")])
        r._band = ["ilka"]
        r.do([{"gear": {"spear": 1}}, {"stable": {"strider": 1}}], [])       # left to herself: only what is better
        r._band = None
        r.do([{"gear": {"spear": 1}}], [])                                   # (nobody acting: straight to the store)
        self.assertEqual((r.state["found"], r.state["store"]["spear"]), ([["ilka", "spear"], ["ilka", "strider"]], 2))
        r.end_season()
        self.assertEqual((r.state["heroes"]["ilka"]["gear"], r.state["heroes"]["ilka"]["mount"], r.state["store"]["spear"]),
                         ("blade", "strider", 3))
        r._band = ["ilka"]
        r.do([{"gear": {"blade": 1}}], [])
        r.fall("ilka", [])                                                   # lost before it was settled: to the hold
        r._band = None
        r.settle_found()
        self.assertEqual(r.state["store"]["blade"], 2)
        spec = self.spec()                                                   # at the prompt: asked; the steward's seasons: not
        spec["workings"]["whittle"]["do"] = [{"gear": {"blade": 1}}]
        folder = PlayTests.game(self, {"realms.json": lambda blob: blob["ford"].update(copy.deepcopy(spec))})
        spec["heroes"]["sen"]["gear"] = "charm"
        folder = PlayTests.game(self, {"realms.json": lambda blob: blob["ford"].update(copy.deepcopy(spec))})
        s = Session(folder, ["make ilka spear", "1", "make sen spear", "2", "steward 1", "quit"], seed=3)
        flat = " ".join(s.run().split())
        self.assertIn("Ilka has come by a blade (might +3, voice +1). 1 Take it up. 2 Send it to the store at the Hold.", flat)
        self.assertIn("Sen has come by a blade (might +3, voice +1). Carries now: the charm (voice +1, wears out). 1 Take it "
                      "up; the charm goes to the store at the Hold. 2 Send it to the store at the Hold.", flat)
        self.assertIn("Ilka carries the blade now.", flat)
        self.assertIn("The blade goes to the store at the Hold.", flat)
        self.assertEqual(s.world.vars["realms"]["ford"]["store"].get("blade"), 1)
        quiet = land(**dict(self.spec(), finds=False))                       # a realm that sends everything home
        quiet._band = ["ilka"]
        quiet.do([{"gear": {"blade": 1}}], [])
        self.assertEqual((quiet.state.get("found"), quiet.state["store"]), (None, {"blade": 1}))

    def test_putting_it_back_and_the_menu_of_what_he_carries_and_rides(self):
        r = land(**self.spec())
        r.state["store"] = {"spear": 1, "blade": 1}
        r.state["stable"] = {"strider": 1}
        self.assertEqual(r.stow("ilka"), (False, "Ilka carries nothing."))
        self.assertEqual(r.give("blade", "ilka")[0], True)
        m = R.orders_menu(r, (), open_at=("ilka", "outfit"))                 # straight to her gear and ride
        self.assertEqual((len(m.stack), m.page().label), (3, "Gear and ride"))
        rows = m.rows()
        self.assertEqual([(row.kind, row.label) for row in rows][:4],
                         [("head", "carries the blade (might +3, voice +1)"), ("do", "Take the spear"),
                          ("do", "Put the blade back"), ("head", "rides nothing")])
        spear = rows[1]
        self.assertEqual((spear.id, spear.note, spear.tone), ("give spear ilka", "MIGHT +2 · AT HOLD", "warn"))
        self.assertIn("In place of the blade (might +3, voice +1), which goes back to the store at the Hold.", spear.hint)
        self.assertEqual((rows[4].id, rows[4].note, rows[4].tone), ("give strider ilka", "FEN · AT HOLD", "good"))
        hero = R.orders_menu(r, (), open_at="ilka")
        row = next(row for row in hero.rows() if row.label == "Gear and ride")
        self.assertEqual(row.note, "BLADE")
        self.assertEqual(r.stow("ilka"), (True, "Ilka puts the blade back in the store at the Hold."))
        self.assertEqual((r.state["heroes"]["ilka"]["gear"], r.state["store"]["blade"]), (None, 1))
        r.give("strider", "ilka")
        r.send("ilka", "ford")
        self.assertEqual(r.stow("ilka", "ride"), (False, "Ilka is not at the Hold."))
        self.assertEqual(R.problems(Data({"hold": dict(HOLD, **self.spec())})), [])


class PartsTests(unittest.TestCase):
    def test_realms_are_in_parts_and_engine_realm_is_the_way_in(self):
        import importlib
        import subprocess
        folder = os.path.join(os.path.dirname(os.path.abspath(R.__file__)), "realms")
        parts = sorted(n[:-3] for n in os.listdir(folder) if n.endswith(".py") and n != "__init__.py")
        self.assertGreaterEqual(len(parts), 21)
        for part in parts:                                                   # each alone, in a fresh Python: no part
            done = subprocess.run([sys.executable, "-c", "import engine.realms.%s" % part],   # leans on being loaded after another
                                  cwd=os.path.dirname(os.path.dirname(folder)), capture_output=True, text=True)
            self.assertEqual((part, done.returncode, done.stderr), (part, 0, ""))
            mod = importlib.import_module("engine.realms." + part)
            self.assertTrue((mod.__doc__ or "").strip(), part)
            with open(mod.__file__, encoding="utf-8") as f:
                self.assertLess(len(f.read().splitlines()), 600, part)
            for name, thing in vars(mod).items():                            # and everything a part makes is in engine.realm
                if not name.startswith("_") and getattr(thing, "__module__", "") == mod.__name__:
                    self.assertIs(getattr(R, name), thing, name)
        self.assertEqual([c.__name__ for c in Realm.__mro__[1:-1]],
                         ["Core", "Works", "Effects", "Land", "Heroes", "Following", "Workings", "Threats", "Fights", "Season", "Songs", "Battles", "Meetings", "Reckoning", "Outfit"])
        with open(R.__file__, encoding="utf-8") as f:
            self.assertLess(len(f.read().splitlines()), 80)


    def test_a_realm_is_checked_a_part_at_a_time(self):
        self.assertEqual(R.problems(Data({"hold": HOLD})), R.Check(Data({"hold": HOLD}), "hold", HOLD).all())
        self.assertEqual(R.Check(Data({}), "x", []).all(), ["realm 'x' should be an object"])
        bad = dict(copy.deepcopy(HOLD), win_if="luck > 1", endings="none")
        bad["stocks"]["wood"] = {"start": 1, "max": "wit"}
        whole_ = R.problems(Data({"hold": bad}))
        said = {}
        for part in R.Check.PARTS:                                           # each part says its own, and only that
            c = R.Check(Data({"hold": bad}), "hold", bad)
            self.assertTrue(c.start())
            before = len(c.out)
            getattr(c, part)()
            said[part] = c.out[before:]
        c = R.Check(Data({"hold": bad}), "hold", bad)
        c.start()
        self.assertEqual(c.out + sum((said[p] for p in R.Check.PARTS), []), whole_)
        self.assertIn("wit", " ".join(said["stores"]))
        self.assertIn("luck", " ".join(said["aims"]))
        self.assertIn("endings", " ".join(said["endings"]))
        self.assertEqual([p for p in R.Check.PARTS if said[p]], ["stores", "aims", "endings"])


class LikeAndEndingsTests(unittest.TestCase):
    def test_a_realm_like_another_has_all_of_it_changed(self):
        realms = {"hold": HOLD,
                  "long": {"like": "hold", "name": "The long hold", "calendar": {"length": 30},
                           "works": {"wall": {"max": None, "cost": {"wood": 2}}}, "fail_if": None},
                  "longer": {"like": "long", "calendar": {"length": 60}},
                  "lost": {"like": "nowhere", "people": {"start": 1}},
                  "a": {"like": "b"}, "b": {"like": "a"}}
        got = R.inherit(realms)
        self.assertEqual(got["hold"], HOLD)
        long = got["long"]
        self.assertEqual((long["name"], long["calendar"]["length"], long["calendar"]["seasons"], long["like_of"]),
                         ("The long hold", 30, HOLD["calendar"]["seasons"], "hold"))
        self.assertNotIn("fail_if", long)
        self.assertEqual(long["works"]["wall"], {"cost": {"wood": 2}})
        self.assertEqual(long["works"]["gate"], HOLD["works"]["gate"])
        self.assertEqual(HOLD["works"]["wall"], {"cost": {"wood": 5}, "max": 1})      # the first is not touched
        self.assertEqual((got["longer"]["calendar"]["length"], got["longer"]["name"]), (60, "The long hold"))
        self.assertEqual(got["lost"]["like"], "nowhere")
        text = "\n".join(R.problems(Data(got)))
        self.assertIn("realm 'lost': is like 'nowhere', which is no other realm", text)
        self.assertIn("realm 'a': is like 'b'", text)
        self.assertNotIn("realm 'long'", text)

    def test_the_first_ending_that_holds_closes_the_realm(self):
        ends = [{"id": "rich", "name": "The Granary", "if": "food >= 9999", "text": "Fat years.", "score": 50},
                {"id": "walled", "if": "wall >= 1", "text": "{Name:wall} stood.", "score": "10 * wall", "won_text": "outro_wall"},
                {"id": "plain", "text": "It stood."}]
        r = hold(calendar=dict(HOLD["calendar"], length=1), endings=ends, score="people")
        r.end_season()
        self.assertEqual((r.state["result"], r.state["why"], r.state["ending"], r.stats()["ending"]),
                         ("won", "It stood.", "plain", "plain"))
        r = hold(calendar=dict(HOLD["calendar"], length=1), endings=ends, score="people")
        r.state["works"]["wall"] = 2
        r.end_season()
        self.assertEqual((r.state["why"], r.state["ending"], r.ending()["won_text"]), ("Wall stood.", "walled", "outro_wall"))
        self.assertEqual(r.score(), r.state["people"] + 20)
        bad = dict(HOLD, endings=[{"id": "x", "if": "luck"}, {"id": "x"}, "soon"])
        text = "\n".join(R.problems(Data({"hold": bad})))
        for part in ("ending 1 if reads luck", "two endings are called 'x'", "ending 3 should be an object"):
            self.assertIn(part, text)


class CheckTests(unittest.TestCase):
    def test_the_starter_and_the_hold_have_no_problems(self):
        self.assertEqual(GameData(STARTER).validate(), [])
        self.assertEqual(R.problems(Data({"hold": HOLD})), [])

    def test_what_is_wrong_is_said(self):
        bad = {
            "a": {"calendar": {"seasons": []}, "tides": {"weights": [1]},
                  "stocks": {"food": {"max": "barns * 2"}, "frost": 1},
                  "calendar_": 1,
                  "people": {"eats": {"meat": 1}, "growth": "open('x')"},
                  "works": {"plot": {"yields": {"food": 1}, "cost": {"gold": 1}, "needs": "food >"},
                            "food": {}, "odd": 3},
                  "events": [{"id": "e", "do": [{"stok": {}}, {"threat": "ghosts"}, 4]},
                             {"id": "e", "choices": [{"do": []}]}, "x"],
                  "threats": {"w": {"strength": "claws"}, "v": 1},
                  "score": "glory"},
            "b": 4,
        }
        text = "\n".join(R.problems(Data(bad, {"s": {"realm": "zz"}})))
        for part in ("realm 'a': calendar seasons should be a list of names", "tides need levels",
                     "stock food max reads barns, which nothing gives", "'food' is both a stock and a work",
                     "people eats names 'meat', which is not a stock", "people growth: not allowed",
                     "work 'plot' cost names 'gold'", "work 'plot' needs: cannot read",
                     "work 'plot' yields by the hand, and takes no hands", "work 'odd' should be an object",
                     "event 'e': unknown effect 'stok'", "calls the threat 'ghosts'",
                     "an effect should be an object", "two events are called 'e'", "a choice needs a text",
                     "event '2' should be an object", "threat 'w' strength reads claws",
                     "threat 'w' against reads watch", "threat 'v' should be an object", "score reads glory",
                     "it never ends", "realm 'b' should be an object", "scene 's': unknown realm 'zz'"):
            self.assertIn(part, text)


class PlayTests(unittest.TestCase):
    def game(self, more=None):
        folder = os.path.join(tempfile.mkdtemp(prefix="clio-realm-test-"), "ford")
        shutil.copytree(STARTER, folder)
        self.addCleanup(shutil.rmtree, os.path.dirname(folder), True)
        if more:
            for name, change in more.items():
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as f:
                    blob = json.load(f)
                change(blob)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(blob, f)
        return folder

    def test_the_pages_fit_narrow_screens_in_unicode_and_ascii(self):
        script = ["help", "build", "build huts", "put 1 woodlot", "fields 3", "works", "sky", "find", "e", "1",
                  "news", "", "steward 2", "look"]
        for width, uni in ((40, True), (40, False), (24, False), (100, True)):
            s = Session(os.path.join("templates", "realm"), list(script), seed=3, width=width, unicode=uni)
            text = s.run()
            self.assertLessEqual(max(visible_len(l) for l in text.splitlines()), width, (width, uni))
            self.assertIn("Year 1, Sowing", text)
            self.assertIn("Huts: built.", text)
            if not uni:
                self.assertTrue(text.isascii(), [c for c in text if ord(c) > 127][:5])

    def test_heroes_at_the_prompt(self):
        def change(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            blob["ford"]["threats"] = {k: v for k, v in blob["ford"]["threats"].items()}
            del blob["ford"]["sites"]["cave"]

        def threats(blob):
            change(blob)
            blob["ford"]["threats"]["boars"] = dict(LAND["threats"]["boars"], called=False, chance=1)
        folder = self.game({"realms.json": threats})
        self.assertEqual(GameData(folder).validate(), [])
        for width, uni in ((100, True), (40, False)):
            s = Session(folder, ["help", "heroes", "map", "send ilka fen clear", "send sen nowhere", "send bob fen",
                                 "send sen fen dance", "recall sen", "e", "1", "look"], seed=3, width=width, unicode=uni)
            text = s.run()
            self.assertLessEqual(max(visible_len(l) for l in text.splitlines()), width, (width, uni))
            flat = " ".join(text.split())
            for part in ("send hero place [task]", "Ilka (Rider 1) at the Hold", "Ilka: might 3.",
                         "the Fen (lair) - roads: the Ford 2", "Ilka goes to the Fen to clear: 4 seasons.",
                         "There is no such place.", "Say who, where, and what for", "no such thing to do at the Fen",
                         "Sen goes to the Hold: 2 seasons.", "on the road to the Fen, 3 seasons: clear",
                         "Boars: strength 3, in 4 seasons. Watch 1 - no hope of holding. From the Fen."):
                self.assertIn(part, flat, (width, part))
            self.assertEqual(s.world.vars["realms"]["ford"]["heroes"]["ilka"]["path"], ["ford", "fen"])

    def test_the_games_own_texts_say_names_by_id(self):
        from engine.ui import put_names
        self.assertEqual(put_names("{Name:a} and {name:b}, {key}x{/}", {"a": "the wend"}.get),
                         "The wend and {name:b}, {key}x{/}")

        def realm(blob):
            blob["ford"].update(copy.deepcopy(LAND))
            del blob["ford"]["sites"]["cave"]
            blob["ford"]["intro"] = ["{Name:river} runs low. {name:ilka} watches {name:ford}."]

        def scenes(blob):
            blob[0]["description"] = "By {name:river}, {name:ilka} keeps watch over {name:fen}."

        def config(blob):
            blob["words"] = {"river": "the Wend"}
        folder = self.game({"realms.json": realm, "scenes.json": scenes, "game.json": config})
        data = GameData(folder)
        self.assertEqual(data.validate(), [])
        self.assertIn("river", data.own_names())
        flat = " ".join(Session(folder, ["look"], seed=3).run().split())
        self.assertIn("By the Wend, Ilka keeps watch over the Fen.", flat)
        self.assertIn("The Wend runs low. Ilka watches the Ford.", flat)
        bad = self.game({"realms.json": realm, "scenes.json": scenes})       # nothing is called river now
        text = "\n".join(GameData(bad).validate())
        self.assertIn("scenes: a text says {name:river}, and nothing has that id", text)
        self.assertIn("realm 'ford': a text says {Name:river}, and nothing is called 'river'", text)

    def test_orders_at_the_prompt(self):
        s = Session(os.path.join("templates", "realm"),
                    ["build 4", "build quarry", "put 1 woodlot", "woodlot +1", "put 9 mill", "fly", "e", "3"], seed=3)
        text = s.run()
        for part in ("Huts: built.", "This season's order to build is given already.", "Woodlot: 1 of 2. Idle: 2.",
                     "Woodlot: 2 of 2. Idle: 1.", "Say how many and where", "Orders: orders (o: everything in a menu) end the season",
                     "Traders water their mules", "Year 1, High Sun"):
            self.assertIn(part, text)
        self.assertEqual(s.game.over, "quit")                     # the script ran out: the game is left
        self.assertEqual(s.world.vars["realms"]["ford"]["turn"], 1)
        self.assertEqual(s.world.turn, 1)                         # a season is a turn of the game

    def test_a_save_holds_the_season_and_a_load_goes_on_from_it(self):
        folder = self.game()
        s = Session(folder, ["steward 2", "build huts", "save", "steward 3", "load", "look", "quit"], seed=5)
        text = s.run()
        state = s.world.vars["realms"]["ford"]
        self.assertEqual(state["turn"], 2)
        self.assertEqual(text.count("The Ford  Year 1, Reaping"), 3)      # the page: reached, loaded, looked at
        self.assertIn("Year 1, Sowing. The steward", text)
        self.assertIn("Game saved.", text)
        again = Session(folder, [], seed=99)                      # the title screen offers it, by its season
        self.assertEqual(again.game.resumable(), [("save", "The Ford, season 3")])
        self.assertTrue(again.game.load_slot())
        self.assertEqual(again.world.vars["realms"]["ford"]["turn"], 2)
        self.assertEqual(again.world.vars["realms"]["ford"]["works"]["huts"], state["works"]["huts"])

    def test_a_load_with_nothing_saved_stays_in_the_realm(self):
        s = Session(self.game(), ["load", "e", "3"], seed=3)
        text = s.run()
        self.assertIn("There is no saved game.", text)
        self.assertEqual(s.world.vars["realms"]["ford"]["turn"], 1)

    def test_the_end_of_a_realm_ends_the_game_or_runs_the_scenes_effects(self):
        s = Session(self.game(), ["steward 40"], seed=2)
        text = s.run()
        self.assertEqual(s.game.over, "win")
        self.assertIn("The sixteenth season ends. The ford has held.", text)
        self.assertIn("smoke rises from the roofs", text)
        self.assertTrue(s.world.flags.get("ford_won"))
        self.assertEqual(s.world.vars["seasons"], 16)
        self.assertGreater(s.world.vars["realm_score"], 80)

        def scenes(blob):
            blob[0]["on_realm_lost"] = [{"say": "Only the ford is left."}, {"set": "fell"}]
            blob[0]["exits"] = []

        def realms(blob):
            blob["ford"]["fail_if"] = "turn >= 2"
            blob["ford"]["fail_text"] = "The river takes the bank."
        s = Session(self.game({"scenes.json": scenes, "realms.json": realms}), ["e", "3", "e", "3", "look"], seed=3)
        text = s.run()
        self.assertIn("The river takes the bank.", text)
        self.assertIn("Only the ford is left.", text)
        self.assertTrue(s.world.flags.get("fell"))
        self.assertIn("A shallow crossing", text.split("Only the ford is left.")[1])      # the scene is a scene again

    def test_effects_for_the_game_and_its_triggers_run_each_season(self):
        def realms(blob):
            blob["ford"]["events"] = [{"id": "gift", "text": "A pedlar leaves a knife.",
                                       "do": [{"game": [{"set": "knife_left"}, {"var": ["gifts", "+=", 1]}]}]}]

        def triggers(blob):
            blob.append({"id": "third", "when": {"turns": [">=", 3]}, "do": [{"say": "Three seasons gone."}]})
        folder = self.game({"realms.json": realms})
        with open(os.path.join(folder, "triggers.json"), "w", encoding="utf-8") as f:
            json.dump([{"id": "third", "when": {"turns": [">=", 3]}, "do": [{"say": "Three seasons gone."}]}], f)
        s = Session(folder, ["e", "e", "e"], seed=3)
        text = s.run()
        self.assertTrue(s.world.flags.get("knife_left"))
        self.assertEqual(s.world.vars.get("gifts"), 1)
        self.assertEqual(text.count("Three seasons gone."), 1)

    def test_a_new_game_can_start_in_a_realm_by_its_id(self):
        from engine.game import Game
        from engine.term import Term
        out = io.StringIO()
        term = Term(out=out, inp=lambda p: None, width=80, height=24, color=0, unicode=True, animate=False, env={})
        from test_level_saves import Silent
        g = Game(STARTER, term=term, audio=Silent(), settings={"start_level": "ford", "dev": True})
        g.begin_story()
        self.assertIn("Year 1, Sowing", out.getvalue())

    def test_the_steward_plays_from_the_command_line(self):
        out = io.StringIO()
        old = sys.stdout
        sys.stdout = out
        try:
            code = R.main([STARTER, "2"])
        finally:
            sys.stdout = old
        self.assertEqual(code, 0)
        self.assertIn("ford: stood 2 of 2", out.getvalue())


class ScreenTests(unittest.TestCase):
    """A realm's own screen of panels: its values in gauges and plots over the words."""

    def test_the_starters_screen_shows_its_stores(self):
        from helpers import Session
        from engine import realm as R
        from engine.data import GameData
        folder = os.path.join(ROOT, "templates", "realm")
        s = Session(folder, ["status", "quit", "y"], seed=3, width=90)
        text = s.run()
        self.assertIn("STORES", text)
        self.assertIn("FOOD AND PEOPLE", text)
        self.assertIn("FROST", text)
        self.assertLessEqual(max(len(l) for l in text.split("\n")), 90)
        narrow = Session(folder, ["status", "quit", "y"], seed=3, width=50).run()
        self.assertNotIn("FOOD AND PEOPLE", narrow)                  # too narrow for panels: the words alone
        data = GameData(folder)
        self.assertEqual(data.validate(), [])
        data.realms["ford"]["panels"]["cols"][0]["widgets"][0]["gauge"] = "gold"
        wrong = R.problems(data)
        self.assertEqual(len(wrong), 1)
        self.assertIn("realm 'ford': panels", wrong[0])
        self.assertIn("no value called 'gold'", wrong[0])
        plain = R.Realm({k: v for k, v in data.realms["ford"].items() if k != "panels"}, "ford")
        self.assertEqual(R.panel_lines(plain, s.game.ui), [])


if __name__ == "__main__":
    unittest.main()
