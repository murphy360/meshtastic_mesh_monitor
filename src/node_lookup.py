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


def is_learned_name(node_id: str, short: Optional[str], long: Optional[str], hw_model: Optional[str]) -> bool:
    """False for blank names, and for the placeholders the meshtastic library gives a node it has no NodeInfo for.

    New firmware uses the same default names, but a node that has introduced itself also has a hardware model.
    """
    if not short or not long:
        return False
    is_placeholder = short == node_id[-4:] and long == f"Meshtastic {node_id[-4:]}"
    return not is_placeholder or hw_model not in (None, "", "UNSET")


def has_name(node: Dict[str, Any]) -> bool:
    """True once the node has told the mesh its name."""
    user = node.get("user") or {}
    return is_learned_name(user.get("id", ""), user.get("shortName"), user.get("longName"), user.get("hwModel"))
