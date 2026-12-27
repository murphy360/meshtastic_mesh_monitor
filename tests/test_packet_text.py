"""Waypoint and neighbor packets with fields left out must not raise KeyError (issue #71)."""

from google.protobuf.json_format import MessageToDict
from meshtastic.protobuf import mesh_pb2

from packet_text import neighbors, waypoint_message


def waypoint(**fields):
    """A waypoint as the meshtastic library hands it to the bot."""
    return MessageToDict(mesh_pb2.Waypoint(id=7, **fields))


def test_a_waypoint_with_an_expiry_time():
    text = waypoint_message(
        waypoint(name="Camp", description="North gate", expire=1767225600)
    )
    assert text == "Waypoint Camp, North gate expires at 2026-01-01 00:00:00+00:00"


def test_a_deleted_waypoint():
    assert (
        waypoint_message(waypoint(name="Camp", expire=1)) == "Waypoint Camp is expired"
    )


def test_a_waypoint_that_never_expires_and_has_no_name():
    assert (
        waypoint_message(waypoint())
        == "Waypoint without a name, No description does not expire"
    )


def test_neighbors_are_read_where_the_library_puts_them():
    info = mesh_pb2.NeighborInfo(
        node_id=101, neighbors=[mesh_pb2.Neighbor(node_id=202, snr=5.5)]
    )
    packet = {
        "decoded": {"portnum": "NEIGHBORINFO_APP", "neighborinfo": MessageToDict(info)}
    }
    assert neighbors(packet) == [{"nodeId": 202, "snr": 5.5}]


def test_a_node_without_neighbors():
    assert neighbors({"decoded": {"neighborinfo": {"nodeId": 101}}}) == []
