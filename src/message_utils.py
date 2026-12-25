"""
Splitting outgoing text so every part fits in one Meshtastic packet.

A text packet holds at most 233 bytes of payload (DATA_PAYLOAD_LEN in the
firmware), and the limit is in UTF-8 bytes, not characters: an emoji is four
bytes. Parts are split on word boundaries where possible and numbered "(1/3) ".
"""

import logging
import os
import threading
import time

DEFAULT_MAX_BYTES = 200  # Leaves headroom under the 233-byte payload limit
MIN_MAX_BYTES = 40  # Less than this and the "(1/9) " prefixes eat the airtime

# The radio waits about 7 seconds for a relay before it repeats a packet. A longer pause keeps the next packet
# from colliding with that relay or repeat.
PAUSE_SECONDS = 10.0

_sending = threading.Lock()  # The main loop and the command replies send from different threads


def max_bytes_from_env(env=None):
    """
    The largest packet to send, from MESSAGE_MAX_BYTES, kept between MIN_MAX_BYTES and DEFAULT_MAX_BYTES.

    Some radios garble long packets, so the owner can ask for shorter ones.
    """
    env = os.environ if env is None else env
    value = (env.get("MESSAGE_MAX_BYTES") or "").strip()
    if not value:
        return DEFAULT_MAX_BYTES
    try:
        wanted = int(value)
    except ValueError:
        logging.warning(f"MESSAGE_MAX_BYTES is not a whole number, using {DEFAULT_MAX_BYTES}")
        return DEFAULT_MAX_BYTES
    limit = min(max(wanted, MIN_MAX_BYTES), DEFAULT_MAX_BYTES)
    if limit != wanted:
        logging.warning(f"MESSAGE_MAX_BYTES must be {MIN_MAX_BYTES} to {DEFAULT_MAX_BYTES}, using {limit}")
    return limit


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


def send_packets(interface, chunks, channel, to_id, reliable=False, pause=PAUSE_SECONDS):
    """
    Hand each packet to the radio, in order. Raises what the radio library raises.

    With reliable, the radio listens for another node relaying the packet and sends it again when it hears none,
    three times in total at most. Receivers drop the repeats, so nobody reads a message twice. It costs airtime
    only when the first try was not relayed, so keep it for messages that matter.

    A message in several parts is always sent this way: one lost part spoils the rest.
    The pause after each part is also what separates it from the next message, so one message goes out at a time.
    """
    reliable = reliable or len(chunks) > 1
    with _sending:
        for chunk in chunks:
            interface.sendText(chunk, channelIndex=channel, destinationId=to_id, wantAck=reliable)
            if len(chunks) > 1:
                time.sleep(pause)
