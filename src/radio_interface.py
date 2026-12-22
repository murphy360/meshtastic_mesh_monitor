"""The meshtastic library's interfaces, with node records cleaned up before the library reads them.

MeshMonitor's virtual node sends two kinds of record that the library or the bot trips over:

- A record for node number 0, on every connect. Protobuf leaves out a zero, so the library fails on the missing number
  and logs "Error while handling message from radio 'num'". Number 0 is no real node, so the record is dropped.
- A record for a node whose name nobody has heard yet, with the names left out. It gets the placeholder names the
  library itself gives such a node ("Meshtastic 1a2b" and "1a2b"), so code that reads the names always finds them.
  node_lookup.has_name() tells a placeholder from a real name.
"""

from typing import Optional

import meshtastic.serial_interface
import meshtastic.tcp_interface
from google.protobuf.message import DecodeError
from meshtastic.protobuf import mesh_pb2


def clean_node_record(data: bytes) -> Optional[bytes]:
    """The FromRadio message to hand to the library, or None to drop it."""
    message = mesh_pb2.FromRadio()
    try:
        message.ParseFromString(data)
    except DecodeError:
        return data  # The library reports it
    if not message.HasField("node_info"):
        return data
    node = message.node_info
    if node.num == 0:
        return None
    # A record with no user at all already gets the placeholders from the library.
    if not node.HasField("user") or (node.user.id and node.user.short_name and node.user.long_name):
        return data
    node_id = f"!{node.num:08x}"
    node.user.id = node.user.id or node_id
    node.user.short_name = node.user.short_name or node_id[-4:]
    node.user.long_name = node.user.long_name or f"Meshtastic {node_id[-4:]}"
    return message.SerializeToString()


class CleanNodeRecords:
    """Mixin for a meshtastic interface class."""

    def _handleFromRadio(self, fromRadioBytes):
        data = clean_node_record(fromRadioBytes)
        if data is not None:
            super()._handleFromRadio(data)


class TCPInterface(CleanNodeRecords, meshtastic.tcp_interface.TCPInterface):
    pass


class SerialInterface(CleanNodeRecords, meshtastic.serial_interface.SerialInterface):
    pass
