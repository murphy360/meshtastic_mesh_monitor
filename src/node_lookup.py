"""Looking up a node the radio knows, without failing on one it does not know yet.

A packet can come from a node the radio has no NodeInfo for: an encrypted packet from a stranger, or a text heard
before its sender's NodeInfo. Indexing interface.nodesByNum with it raises KeyError. The meshtastic library runs the
packet handlers on its publishing thread, so the log only says "Unexpected error in deferred execution
<class 'KeyError'>" (issue #32).
"""

from typing import Any, Dict, Optional


def known_node(interface: Any, node_num: Any) -> Optional[Dict[str, Any]]:
    """The radio's record of a node, or None when it has not heard the node's NodeInfo."""
    return (getattr(interface, "nodesByNum", None) or {}).get(node_num)


def _user_field(interface: Any, node_num: Any, field: str, default: str) -> str:
    node = known_node(interface, node_num) or {}
    return (node.get("user") or {}).get(field) or default


def short_name(interface: Any, node_num: Any, default: str = "Unknown") -> str:
    return _user_field(interface, node_num, "shortName", default)


def long_name(interface: Any, node_num: Any, default: str = "Unknown") -> str:
    return _user_field(interface, node_num, "longName", default)
