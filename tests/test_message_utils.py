from message_utils import PAUSE_SECONDS, chunk_message, max_bytes_from_env, send_packets, utf8_len


def test_short_message_is_unchanged():
    assert chunk_message("pong") == ["pong"]


def test_empty_message_sends_nothing():
    assert chunk_message("   ") == []


def test_long_message_splits_on_words_and_fits():
    text = " ".join(f"word{i}" for i in range(120))
    chunks = chunk_message(text, max_bytes=100)
    assert len(chunks) > 1
    for i, chunk in enumerate(chunks, start=1):
        assert utf8_len(chunk) <= 100
        assert chunk.startswith(f"({i}/{len(chunks)}) ")
    # No word was cut in half
    rebuilt = " ".join(c.split(") ", 1)[1] for c in chunks)
    assert rebuilt == text


def test_limit_counts_bytes_not_characters():
    text = "📡 " * 80  # 5 bytes each with the space, 400 bytes total
    chunks = chunk_message(text, max_bytes=60)
    assert all(utf8_len(c) <= 60 for c in chunks)
    assert sum(c.count("📡") for c in chunks) == 80


def test_word_longer_than_limit_is_split_on_character_boundaries():
    url = "https://example.com/" + "é" * 150
    chunks = chunk_message(url, max_bytes=80)
    assert all(utf8_len(c) <= 80 for c in chunks)
    assert "".join(c.split(") ", 1)[1] for c in chunks) == url


def test_prefix_grows_past_nine_parts():
    text = " ".join(["abcdefghij"] * 200)
    chunks = chunk_message(text, max_bytes=40)
    assert len(chunks) >= 10
    assert all(utf8_len(c) <= 40 for c in chunks)
    assert chunks[-1].startswith(f"({len(chunks)}/{len(chunks)}) ")


class FakeInterface:
    def __init__(self):
        self.sent = []

    def sendText(self, text, **options):
        self.sent.append((text, options))


def test_the_radio_repeats_reliable_and_split_messages_only():
    radio = FakeInterface()
    send_packets(radio, ["hello"], 1, "^all")
    send_packets(radio, ["warning"], 1, "^all", reliable=True)
    send_packets(radio, ["(1/2) long", "(2/2) forecast"], 1, "^all", pause=0)
    assert [(text, options["wantAck"]) for text, options in radio.sent] == [
        ("hello", False),
        ("warning", True),
        ("(1/2) long", True),
        ("(2/2) forecast", True),
    ]
    assert all(o["channelIndex"] == 1 and o["destinationId"] == "^all" for _, o in radio.sent)


def test_packet_size_can_be_lowered_but_stays_in_range():
    assert max_bytes_from_env({}) == 200
    assert max_bytes_from_env({"MESSAGE_MAX_BYTES": " 50 "}) == 50
    assert max_bytes_from_env({"MESSAGE_MAX_BYTES": "5"}) == 40
    assert max_bytes_from_env({"MESSAGE_MAX_BYTES": "500"}) == 200
    assert max_bytes_from_env({"MESSAGE_MAX_BYTES": "short"}) == 200


def test_parts_are_spaced_out_and_a_single_packet_does_not_wait(monkeypatch):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    send_packets(FakeInterface(), ["pong"], 1, "^all")
    assert waits == []
    send_packets(FakeInterface(), ["(1/2) a", "(2/2) b"], 1, "^all")
    assert waits == [PAUSE_SECONDS, PAUSE_SECONDS]


def test_a_failed_send_does_not_block_the_next_message():
    class BrokenInterface:
        def sendText(self, text, **options):
            raise OSError("radio gone")

    try:
        send_packets(BrokenInterface(), ["hello"], 1, "^all")
    except OSError:
        pass
    radio = FakeInterface()
    send_packets(radio, ["again"], 1, "^all")
    assert [text for text, _ in radio.sent] == ["again"]
