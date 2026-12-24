from message_utils import utf8_len
from sitrep import SITREP


class FakeInterface:
    def __init__(self):
        self.sent = []

    def sendText(self, text, **options):
        self.sent.append(text)


def test_report_lines_keep_to_the_packet_limit(monkeypatch):
    monkeypatch.setenv("MESSAGE_MAX_BYTES", "50")
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    report = SITREP(None, "TST", "Test Node", None)
    report.lines = ["short line", "a much longer line " * 6]
    radio = FakeInterface()
    report.send_report(radio, 1, "^all")
    assert radio.sent[0] == "short line"
    assert len(radio.sent) > 2
    assert all(utf8_len(text) <= 50 for text in radio.sent)
