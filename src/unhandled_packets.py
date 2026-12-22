"""Deciding when a packet type the bot has no handler for is worth a message on the admin channel.

A node that sends such packets often (range test, store and forward) would otherwise fill the admin channel, one
message for each packet. The admin hears about each packet type from each node once a day. Every packet still goes
to the bot's log.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

# Packet types that mesh-monitor.py has its own handler for.
HANDLED_PORTNUMS = frozenset(
    {
        "TEXT_MESSAGE_APP",
        "POSITION_APP",
        "NEIGHBORINFO_APP",
        "WAYPOINT_APP",
        "TRACEROUTE_APP",
        "TELEMETRY_APP",
        "NODEINFO_APP",
        "ROUTING_APP",
        "RANGE_TEST_APP",
        "NODE_STATUS_APP",
    }
)


def is_own_admin_packet(packet: Dict[str, Any]) -> bool:
    """True for a node's admin message to itself: MeshMonitor managing the radio the bot is connected to.

    The bot normally skips its own node's packets by node number. After meshtasticd comes back with a new node number
    the bot does not know the new one yet, so these would look like a stranger's. An admin message from one node to
    another is still reported.
    """
    return packet["decoded"]["portnum"] == "ADMIN_APP" and packet["from"] == packet.get("to")


class UnhandledPacketReporter:
    """Remembers which (packet type, node) pairs the admin was told about, and when. A restart forgets them."""

    def __init__(self, interval: timedelta = timedelta(hours=24)):
        self.interval = interval
        self.reported: Dict[Tuple[Any, int], datetime] = {}

    def should_report(self, portnum: Any, node_num: int, now: Optional[datetime] = None) -> bool:
        """True the first time a node sends this packet type, then at most once per interval."""
        now = now or datetime.now(timezone.utc)
        self.reported = {k: t for k, t in self.reported.items() if now - t < self.interval}
        if (portnum, node_num) in self.reported:
            return False
        self.reported[(portnum, node_num)] = now
        return True
