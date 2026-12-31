"""route_inventory.json against the repository's route list and against the running server."""
import route_inventory

REGENERATE = "\nChanged on purpose? Run: python tests/contract/route_inventory.py"


def test_inventory_lists_every_route():
    listed = [(r["method"], r["path"]) for r in route_inventory.load()]
    assert listed == route_inventory.list_routes(), REGENERATE


def test_only_safe_gets_were_probed():
    for row in route_inventory.load():
        if row["method"] not in ("GET", route_inventory.WEBSOCKET) or row["path"] in route_inventory.SIDE_EFFECT_GETS:
            assert row["auth"] == route_inventory.NOT_PROBED, row


def test_server_guards_the_same_routes(server):
    lines = route_inventory.differences(route_inventory.load(), route_inventory.probe(server))
    assert not lines, "\n".join(lines) + REGENERATE
