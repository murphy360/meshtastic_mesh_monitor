"""Packets from nodes the radio has no NodeInfo for must not raise KeyError (issue #32)."""

from types import SimpleNamespace

from node_lookup import known_node, long_name, short_name


def radio(**nodes_by_num):
    return SimpleNamespace(nodesByNum={int(k[1:]): v for k, v in nodes_by_num.items()})


def test_a_known_node_and_its_names():
    iface = radio(n101={"num": 101, "user": {"shortName": "EXA", "longName": "Example node"}})
    assert known_node(iface, 101)["num"] == 101
    assert short_name(iface, 101) == "EXA"
    assert long_name(iface, 101) == "Example node"


def test_an_unknown_node_is_none_and_unknown():
    iface = radio(n101={"num": 101, "user": {"shortName": "EXA"}})
    assert known_node(iface, 202) is None
    assert short_name(iface, 202) == "Unknown"
    assert long_name(iface, 202) == "Unknown"


def test_a_node_without_user_or_names():
    iface = radio(n101={"num": 101}, n102={"num": 102, "user": {}})
    assert short_name(iface, 101) == "Unknown"
    assert long_name(iface, 102, default="?") == "?"


def test_an_interface_without_a_node_db():
    assert known_node(SimpleNamespace(), 101) is None
    assert known_node(SimpleNamespace(nodesByNum=None), 101) is None
