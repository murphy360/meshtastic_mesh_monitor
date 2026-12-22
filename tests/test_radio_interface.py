"""Node records are cleaned up before the meshtastic library reads them."""

from meshtastic.protobuf import mesh_pb2

from radio_interface import TCPInterface, clean_node_record


def record(num, **user):
    message = mesh_pb2.FromRadio()
    message.node_info.num = num
    message.node_info.last_heard = 5
    if user:
        message.node_info.user.CopyFrom(mesh_pb2.User(**user))
    return message.SerializeToString()


def parsed(data):
    message = mesh_pb2.FromRadio()
    message.ParseFromString(data)
    return message.node_info


def interface():
    return TCPInterface(hostname="nowhere.invalid", connectNow=False)


def test_node_number_zero_is_dropped():
    data = record(0, id="!00000000", short_name="ZERO", long_name="Zero")
    assert clean_node_record(data) is None
    radio = interface()
    radio.nodes, radio.nodesByNum = {}, {}
    radio._handleFromRadio(data)  # The library alone raises KeyError: 'num'
    assert radio.nodesByNum == {}


def test_missing_names_get_the_librarys_placeholders():
    node = parsed(clean_node_record(record(0xAA001A2B, id="!aa001a2b")))
    assert (node.user.short_name, node.user.long_name) == ("1a2b", "Meshtastic 1a2b")
    assert node.last_heard == 5


def test_other_records_are_untouched():
    named = record(0xAA000001, id="!aa000001", short_name="ANN", long_name="Ann Node")
    no_user = record(0xAA000002)
    other = mesh_pb2.FromRadio(config_complete_id=7).SerializeToString()
    for data in (named, no_user, other, b"\xff\xff"):
        assert clean_node_record(data) == data


def test_library_keeps_a_named_node():
    radio = interface()
    radio.nodes, radio.nodesByNum = {}, {}
    radio._handleFromRadio(record(0xAA000001, id="!aa000001", short_name="ANN", long_name="Ann Node"))
    assert radio.nodesByNum[0xAA000001]["user"]["shortName"] == "ANN"
