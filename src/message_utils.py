"""
Splitting outgoing text so every part fits in one Meshtastic packet.

A text packet holds at most 233 bytes of payload (DATA_PAYLOAD_LEN in the
firmware), and the limit is in UTF-8 bytes, not characters: an emoji is four
bytes. Parts are split on word boundaries where possible and numbered "(1/3) ".
"""

import time

DEFAULT_MAX_BYTES = 200  # Leaves headroom under the 233-byte payload limit


def utf8_len(text):
    return len(text.encode("utf-8"))


def _hard_split(word, max_bytes):
    """Split one word that is longer than max_bytes, never inside a character."""
    pieces, current = [], ""
    for char in word:
        if utf8_len(current + char) > max_bytes:
            pieces.append(current)
            current = char
        else:
            current += char
    if current:
        pieces.append(current)
    return pieces


def _pack_words(text, max_bytes):
    """Pack the words of text into lines of at most max_bytes bytes."""
    parts, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if utf8_len(candidate) <= max_bytes:
            current = candidate
            continue
        if current:
            parts.append(current)
        if utf8_len(word) <= max_bytes:
            current = word
        else:
            pieces = _hard_split(word, max_bytes)
            parts.extend(pieces[:-1])
            current = pieces[-1]
    if current:
        parts.append(current)
    return parts


def chunk_message(text, max_bytes=DEFAULT_MAX_BYTES):
    """
    Return the packets to send for text, each at most max_bytes UTF-8 bytes.

    A message that fits is returned as is (whitespace kept). A longer one is
    split on spaces and each part gets an "(i/n) " prefix that counts toward
    the limit.
    """
    text = text.strip()
    if not text:
        return []
    if utf8_len(text) <= max_bytes:
        return [text]

    # The prefix length depends on the number of parts, so grow the reserved
    # room until the count is stable.
    reserve = utf8_len("(1/9) ")
    while True:
        parts = _pack_words(text, max_bytes - reserve)
        total = len(parts)
        needed = utf8_len(f"({total}/{total}) ")
        if needed <= reserve:
            return [f"({i}/{total}) {part}" for i, part in enumerate(parts, start=1)]
        reserve = needed


def send_packets(interface, chunks, channel, to_id, reliable=False, pause=1.0):
    """
    Hand each packet to the radio, in order. Raises what the radio library raises.

    With reliable, the radio listens for another node relaying the packet and sends it again when it hears none,
    three times in total at most. Receivers drop the repeats, so nobody reads a message twice. It costs airtime
    only when the first try was not relayed, so keep it for messages that matter.
    """
    for chunk in chunks:
        interface.sendText(chunk, channelIndex=channel, destinationId=to_id, wantAck=reliable)
        if len(chunks) > 1:
            time.sleep(pause)  # Keep the parts in order and give the mesh a moment
