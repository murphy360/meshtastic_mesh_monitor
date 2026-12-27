"""Reading waypoint and neighbor packets, whose empty fields are left out.

Protobuf leaves out a field that is zero or empty, so a waypoint that never expires has no "expire", and one without a
name has no "name". Indexing them raises KeyError on the library's publishing thread (issue #71).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List

DELETED = 1  # The "expire" time the apps send to delete a waypoint


def waypoint_message(waypoint: Dict[str, Any]) -> str:
    """What to tell the admin channel about a waypoint."""
    name = waypoint.get("name") or "without a name"
    expire = waypoint.get("expire", 0)
    if expire == DELETED:
        return f"Waypoint {name} is expired"
    description = waypoint.get("description") or "No description"
    if not expire:
        return f"Waypoint {name}, {description} does not expire"
    return f"Waypoint {name}, {description} expires at {datetime.fromtimestamp(expire, tz=timezone.utc)}"


def neighbors(packet: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The neighbors a node reports hearing, empty when it hears none."""
    return packet["decoded"].get("neighborinfo", {}).get("neighbors", [])
