"""Packets from nodes the radio has no NodeInfo for must not raise KeyError (issue #32)."""

from types import SimpleNamespace

from node_lookup import UNREADABLE_HOP, known_node, long_name, node_or_placeholder, short_name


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


def test_a_hop_the_radio_does_not_know_gets_placeholder_names():
    """A traceroute can pass through nodes the radio has never heard of (issue #71)."""
    hop = node_or_placeholder(radio(), 0x1234ABCD)
    assert hop["num"] == 0x1234ABCD
    assert hop["user"] == {"id": "!1234abcd", "shortName": "abcd", "longName": "Meshtastic abcd"}


def test_a_hop_that_could_not_read_the_traceroute_is_a_question_mark():
    assert node_or_placeholder(radio(), UNREADABLE_HOP)["user"]["shortName"] == "?"


def test_a_known_hop_keeps_its_record_and_a_nameless_one_keeps_what_it_has():
    iface = radio(n101={"num": 101, "user": {"shortName": "EXA"}}, n102={"num": 102, "snr": 4, "user": {"role": "CLIENT"}})
    assert node_or_placeholder(iface, 101) is iface.nodesByNum[101]
    nameless = node_or_placeholder(iface, 102)
    assert (nameless["snr"], nameless["user"]["role"], nameless["user"]["shortName"]) == (4, "CLIENT", "0066")
