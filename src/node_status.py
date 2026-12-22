"""The status text a node's owner sets, which the node sends in NODE_STATUS_APP packets.

A node repeats its status every few hours. The bot keeps the latest one for each node, and tells the admin channel only
when the text changes.
"""

MAX_STATUS_CHARS = 100


def clean_status(text: str) -> str:
    """One printable line: another node wrote this text, and it is sent on to the admin channel."""
    printable = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(printable.split())[:MAX_STATUS_CHARS]


def change_message(short_name: str, long_name: str, old: str, new: str) -> str:
    """The admin message for a status that changed from `old` to `new`, or "" when there is nothing to say."""
    if new == old:
        return ""
    if not new:
        return f"{short_name} ({long_name}) cleared its status"
    return f"{short_name} ({long_name}) status: {new}"
