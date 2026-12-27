"""The bot's side of the weather and news MCP servers: the client, alert tracking and news announcements."""

from datetime import datetime, timedelta, timezone

import requests

from local_services import (
    AlertWatcher,
    ForecastSchedule,
    NewsWatcher,
    forecast_text,
    format_alert_ended,
    format_item,
    topics_from_env,
)
from mcp_client import McpClient, McpError, client_from_env

T0 = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeServer:
    """A made-up MCP server: answers tools/call with the structured data a test sets for each tool."""

    def __init__(self):
        self.data = {}
        self.calls = []
        self.fail = None

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        if self.fail == "down":
            raise requests.ConnectionError("no route")
        if isinstance(self.fail, int):
            return FakeResponse(self.fail, {})
        name = json["params"]["name"]
        if name not in self.data:
            return FakeResponse(200, {"jsonrpc": "2.0", "id": json["id"], "result": {"isError": True, "content": [{"type": "text", "text": f"no {name}"}]}})
        value = self.data[name]
        data = value(json["params"]["arguments"]) if callable(value) else value
        return FakeResponse(200, {"jsonrpc": "2.0", "id": json["id"], "result": {"content": [], "structuredContent": data}})


def client(server):
    return McpClient("https://mcp.example/weather", "test-key", post=server.post)


def alert(id_, event, message_type="Alert"):
    return {"id": id_, "event": event, "severity": "Moderate", "headline": f"{event} in effect", "messageType": message_type}


def test_client_sends_the_key_and_returns_structured_data():
    s = FakeServer()
    s.data["weather_brief"] = {"text": "Exampleville: Now 30F"}
    assert client(s).call("weather_brief", {"latitude": 1}) == {"text": "Exampleville: Now 30F"}
    url, body, headers = s.calls[0]
    assert headers["Authorization"] == "Bearer test-key"
    assert "text/event-stream" in headers["Accept"]
    assert body["method"] == "tools/call"
    assert body["params"] == {"name": "weather_brief", "arguments": {"latitude": 1}}


def test_client_errors_are_readable():
    s = FakeServer()
    c = client(s)
    for fail, want in (("down", "did not answer"), (401, "answered 401")):
        s.fail = fail
        try:
            c.call("weather_brief")
        except McpError as e:
            assert want in str(e)
        else:
            raise AssertionError("no error")
    s.fail = None
    try:
        c.call("weather_now")
    except McpError as e:
        assert "no weather_now" in str(e)


def test_client_from_env_needs_both_url_and_key():
    assert client_from_env({}, "WEATHER") is None
    assert client_from_env({"WEATHER_MCP_URL": "https://x"}, "WEATHER") is None
    c = client_from_env({"WEATHER_MCP_URL": " https://x ", "WEATHER_MCP_KEY": "k"}, "WEATHER")
    assert c.url == "https://x"


def test_forecast_text_or_none():
    s = FakeServer()
    s.data["weather_brief"] = lambda a: {"text": f"brief {a['max_bytes']}"}
    assert forecast_text(client(s), 1.0, 2.0, max_bytes=190) == "brief 190"
    s.fail = 503
    assert forecast_text(client(s), 1.0, 2.0) is None


def test_a_failed_forecast_is_retried_soon_and_a_sent_one_waits_the_interval():
    # Issues #53 and #54: one timeout used to skip the forecast for six hours.
    results = [False, True, True]
    tries = []

    def send():
        tries.append(1)
        return results[len(tries) - 1]

    schedule = ForecastSchedule(last_sent=T0 - timedelta(hours=6))
    assert schedule.send_if_due(send, now=T0) is False
    assert schedule.send_if_due(send, now=T0 + timedelta(minutes=5)) is False
    assert len(tries) == 1
    assert schedule.send_if_due(send, now=T0 + timedelta(minutes=10)) is True
    assert schedule.send_if_due(send, now=T0 + timedelta(hours=6)) is False
    assert len(tries) == 2
    assert schedule.send_if_due(send, now=T0 + timedelta(hours=6, minutes=10)) is True


def test_a_failed_forecast_is_an_error_only_when_it_keeps_failing(caplog):
    caplog.set_level("WARNING")
    schedule = ForecastSchedule(last_sent=T0 - timedelta(hours=6))
    for n in range(3):
        schedule.send_if_due(lambda: False, now=T0 + timedelta(minutes=10 * n))
    assert [r.levelname for r in caplog.records] == ["WARNING", "WARNING", "ERROR"]


def test_alerts_new_updated_and_ended():
    s = FakeServer()
    w = AlertWatcher(client(s))
    sent = []
    s.data["weather_alerts"] = {"alerts": [alert("a1", "Winter Storm Watch")]}
    w.check_if_due(1.0, 2.0, sent.append, now=T0)
    assert sent == ["⚠️ NEW NWS Winter Storm Watch (Moderate): Winter Storm Watch in effect"]

    # Within the interval: no call at all.
    w.check_if_due(1.0, 2.0, sent.append, now=T0 + timedelta(seconds=10))
    assert len(s.calls) == 1

    # NWS updates the watch (new id) and adds an advisory.
    s.data["weather_alerts"] = {"alerts": [alert("a2", "Winter Storm Watch", "Update"), alert("b1", "Wind Advisory")]}
    sent.clear()
    w.check_if_due(1.0, 2.0, sent.append, now=T0 + timedelta(minutes=2))
    assert sent == [
        "⚠️ UPDATED NWS Winter Storm Watch (Moderate): Winter Storm Watch in effect",
        "⚠️ NEW NWS Wind Advisory (Moderate): Wind Advisory in effect",
    ]

    s.data["weather_alerts"] = {"alerts": [alert("a2", "Winter Storm Watch", "Update")]}
    sent.clear()
    w.check_if_due(1.0, 2.0, sent.append, now=T0 + timedelta(minutes=4))
    assert sent == ["NWS Wind Advisory has ended: Wind Advisory in effect"]


def test_ended_line_says_when_the_alert_was_issued():
    a = alert("a1", "Special Weather Statement")
    a["sent"] = "2030-01-01T03:53:00-05:00"
    assert format_alert_ended(a) == (
        "NWS Special Weather Statement from 3:53 AM has ended: Special Weather Statement in effect"
    )
    assert format_alert_ended({"event": "Wind Advisory", "headline": None, "sent": None}) == "NWS Wind Advisory has ended"


class FakeRadio:
    """Records what was sent. While `down`, a send fails."""

    def __init__(self):
        self.sent = []
        self.down = False

    def send(self, text):
        if self.down:
            return False
        self.sent.append(text)
        return True


def test_alert_start_that_could_not_be_sent_is_tried_again():
    s = FakeServer()
    w = AlertWatcher(client(s))
    radio = FakeRadio()
    s.data["weather_alerts"] = {"alerts": [alert("a1", "Flood Warning")]}
    radio.down = True
    w.check_if_due(1.0, 2.0, radio.send, now=T0)
    radio.down = False
    for minute in (1, 2):
        w.check_if_due(1.0, 2.0, radio.send, now=T0 + timedelta(minutes=minute))
    assert radio.sent == ["⚠️ NEW NWS Flood Warning (Moderate): Flood Warning in effect"]


def test_alert_whose_start_never_went_out_gets_no_ended_line():
    s = FakeServer()
    w = AlertWatcher(client(s))
    radio = FakeRadio()
    s.data["weather_alerts"] = {"alerts": [alert("a1", "Flood Warning")]}
    radio.down = True
    w.check_if_due(1.0, 2.0, radio.send, now=T0)
    radio.down = False
    s.data["weather_alerts"] = {"alerts": []}
    w.check_if_due(1.0, 2.0, radio.send, now=T0 + timedelta(minutes=1))
    assert radio.sent == []


def test_ended_line_that_could_not_be_sent_is_tried_again():
    s = FakeServer()
    w = AlertWatcher(client(s))
    radio = FakeRadio()
    s.data["weather_alerts"] = {"alerts": [alert("a1", "Flood Warning")]}
    w.check_if_due(1.0, 2.0, radio.send, now=T0)
    s.data["weather_alerts"] = {"alerts": []}
    radio.sent.clear()
    radio.down = True
    w.check_if_due(1.0, 2.0, radio.send, now=T0 + timedelta(minutes=1))
    radio.down = False
    for minute in (2, 3):
        w.check_if_due(1.0, 2.0, radio.send, now=T0 + timedelta(minutes=minute))
    assert radio.sent == ["NWS Flood Warning has ended: Flood Warning in effect"]


def test_alerts_a_failed_check_changes_nothing():
    s = FakeServer()
    w = AlertWatcher(client(s))
    sent = []
    s.data["weather_alerts"] = {"alerts": [alert("a1", "Flood Warning")]}
    w.check_if_due(1.0, 2.0, sent.append, now=T0)
    s.fail = "down"
    w.check_if_due(1.0, 2.0, sent.append, now=T0 + timedelta(minutes=2))
    s.fail = None
    w.check_if_due(1.0, 2.0, sent.append, now=T0 + timedelta(minutes=4))
    assert sent == ["⚠️ NEW NWS Flood Warning (Moderate): Flood Warning in effect"]


def test_alerts_one_failed_check_is_a_warning_and_a_lasting_outage_an_error(caplog):
    # Issues #47, #48 and #49: NWS or DNS failing once in a day of checks every minute is not a bug.
    s = FakeServer()
    w = AlertWatcher(client(s), failures_before_error=3)
    s.fail = "down"
    caplog.set_level("WARNING")
    for minute in range(3):
        w.check_if_due(1.0, 2.0, lambda _: None, now=T0 + timedelta(minutes=minute))
    levels = [r.levelname for r in caplog.records]
    assert levels == ["WARNING", "WARNING", "ERROR"]
    assert "3 checks in a row" in caplog.records[-1].getMessage()

    caplog.clear()
    s.fail = None
    s.data["weather_alerts"] = {"alerts": []}
    w.check_if_due(1.0, 2.0, lambda _: None, now=T0 + timedelta(minutes=3))
    s.fail = "down"
    w.check_if_due(1.0, 2.0, lambda _: None, now=T0 + timedelta(minutes=4))
    assert [r.levelname for r in caplog.records] == ["WARNING"]


def item(title, **extra):
    return {"source": "town_news", "sourceName": "Exampletown news", "title": title, "link": f"https://town.example/{title}", **extra}


def test_news_sends_new_items_oldest_first_and_moves_since_to_the_server_time():
    s = FakeServer()
    w = NewsWatcher(client(s), interval=timedelta(minutes=15), now=T0)
    sent = []
    s.data["news_latest"] = {"items": [item("second"), item("first")], "checkedAt": "2030-01-01T12:05:00.000Z"}
    assert w.check_if_due(sent.append, now=T0 + timedelta(minutes=1)) == 2
    assert sent == [
        "📰 Exampletown news: first\nhttps://town.example/first",
        "📰 Exampletown news: second\nhttps://town.example/second",
    ]
    assert s.calls[0][1]["params"]["arguments"] == {"since": T0.isoformat(), "limit": 10}
    assert w.since == datetime(2030, 1, 1, 12, 5, tzinfo=timezone.utc)

    # Not due yet.
    assert w.check_if_due(sent.append, now=T0 + timedelta(minutes=5)) == 0
    assert len(s.calls) == 1


def test_news_a_failed_check_keeps_its_start_time():
    s = FakeServer()
    w = NewsWatcher(client(s), now=T0)
    s.fail = 500
    assert w.check_if_due(lambda t: None, now=T0 + timedelta(minutes=20)) == 0
    assert w.since == T0


def test_news_by_topic():
    s = FakeServer()
    s.data["news_latest"] = lambda a: {"items": [item(a["topic"])]}
    w = NewsWatcher(client(s), topics=topics_from_env(" alerts, events ,"), now=T0)
    sent = []
    w.check_if_due(sent.append, now=T0 + timedelta(minutes=1))
    assert [c[1]["params"]["arguments"]["topic"] for c in s.calls] == ["alerts", "events"]
    assert len(sent) == 2


def test_event_items_say_when():
    text = format_item(item("Council Meeting", event={"dates": "January 8, 2030", "times": "7:00 PM", "location": "Hall"}))
    assert text == "📰 Exampletown news: Council Meeting\nJanuary 8, 2030, 7:00 PM\nhttps://town.example/Council Meeting"


def test_news_one_failed_check_is_a_warning_and_a_lasting_outage_an_error(caplog):
    # Issue #56: a DNS hiccup loses nothing, because the next check covers the same time.
    s = FakeServer()
    w = NewsWatcher(client(s), interval=timedelta(minutes=15), now=T0)
    caplog.set_level("WARNING")
    s.fail = "down"
    for n in range(3):
        w.check_if_due(lambda t: None, now=T0 + timedelta(minutes=15 * n))
    assert [r.levelname for r in caplog.records] == ["WARNING", "WARNING", "ERROR"]

    caplog.clear()
    s.fail = None
    s.data["news_latest"] = {"items": []}
    w.check_if_due(lambda t: None, now=T0 + timedelta(hours=1))
    s.fail = "down"
    w.check_if_due(lambda t: None, now=T0 + timedelta(hours=2))
    assert [r.levelname for r in caplog.records] == ["WARNING"]
