"""The parts of a realm (``engine.realm`` is the way in; see its text).

base       The words, numbers and small helpers every part of a realm shares.
core       A realm's rules and state, its calendar and sky, and the names and numbers its formulas read.
works      Works and the hands at them: what can be built or learned, what it costs, who is idle.
effects    Effects: what an event, a task, a working or a work does to a realm.
land       Sites and the roads between them: lairs, routes, tasks, heroes sent out and coming home.
heroes     Heroes: how they rise from the people, their names, strengths, levels, deeds and falls.
following  A following: hands who leave the works to walk with a hero.
workings   Workings (what a hero does by his art), those that are learned and taught, and gear.
threats    Threats: sighted, walking the roads, met on them, and at the wall.
fights     A fight played out: rounds of a stand against a move.
season     The season's end, and how a realm closes.
model      The Realm itself, put together from its parts; realms made from data, and one realm like another.
steward    The steward: plays a realm by looking ahead, for --check, for tests, and when the player asks.
telling    A realm told in lines of text: how it stands, what moves, the heroes, the works, the land.
chart      The land drawn: sites, roads, heroes and what walks, as rows of cells for a panel.
screen     The kept screen: panels at the top, a strip on a narrow one, menus over it, and the plain telling.
ordermenu  Everything that can be ordered, as menus: the works, the hands, each hero.
playing    A realm at the prompt: orders typed or chosen, seasons ended, fights led.
checks     What --check says of a game's realms.
cli        python -m engine.realm GAME [realm] [N]: the steward plays it.
"""
