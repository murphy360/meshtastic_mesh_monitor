"""Weather and local news for the mesh, from the weather and news MCP servers.

The servers fetch and parse; the bot decides what to broadcast and remembers what it has sent. Every broadcast is
fixed text: alerts are word for word from the National Weather Service.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from mcp_client import McpClient, McpError

# Sends one text. Only an answer of False means that it did not go out.
Send = Callable[[str], Optional[bool]]


def forecast_text(client: McpClient, latitude: float, longitude: float, max_bytes: int = 200) -> Optional[str]:
    """One line of weather for a point (alerts, now, the next periods), or None when the service fails."""
    try:
        data = client.call(
            "weather_brief",
            {"latitude": latitude, "longitude": longitude, "max_bytes": max_bytes},
        )
    except McpError as e:
        logging.warning(f"Could not get the weather brief: {e}")
        return None
    return data.get("text") or None


class ForecastSchedule:
    """When the routine forecast is due: every `interval`, and sooner again after one that failed.

    Only a forecast that was sent starts the next interval. One that failed is tried again after `retry`, so a
    single timeout does not cost the mesh six hours without a forecast. A failure is a warning until
    `failures_before_error` tries in a row have failed.
    """

    def __init__(
        self,
        last_sent: datetime,
        interval: timedelta = timedelta(hours=6),
        retry: timedelta = timedelta(minutes=10),
        failures_before_error: int = 3,
    ):
        self.last_sent = last_sent
        self.interval = interval
        self.retry = retry
        self.failures_before_error = failures_before_error
        self.failures = 0
        self.last_try: Optional[datetime] = None

    def send_if_due(self, send: Callable[[], bool], now: Optional[datetime] = None) -> bool:
        """Calls `send` when a forecast is due. `send` says whether it sent one; so does this."""
        now = now or datetime.now(timezone.utc)
        if now - self.last_sent < self.interval:
            return False
        if self.failures and self.last_try and now - self.last_try < self.retry:
            return False
        self.last_try = now
        if send():
            self.last_sent = now
            self.failures = 0
            return True
        self.failures += 1
        level = logging.ERROR if self.failures >= self.failures_before_error else logging.WARNING
        minutes = int(self.retry.total_seconds() // 60)
        logging.log(level, f"Weather forecast not sent ({self.failures} tries in a row), next try in {minutes} minutes")
        return False


def format_alert(prefix: str, alert: Dict[str, Any]) -> str:
    """One weather alert as fixed text, word for word from the National Weather Service."""
    severity = alert.get("severity") or "Unknown"
    headline = alert.get("headline") or alert.get("event")
    return f"⚠️ {prefix} NWS {alert['event']} ({severity}): {headline}"


def format_alert_ended(alert: Dict[str, Any]) -> str:
    """The "ended" line. It says when NWS issued the alert and what it was, for a reader who missed the start."""
    issued = _parse_time(alert.get("sent"))
    # NWS writes the time with the local offset of the alert's area, so this is local time there.
    when = f" from {issued.strftime('%I:%M %p').lstrip('0')}" if issued else ""
    text = f"NWS {alert['event']}{when} has ended"
    headline = alert.get("headline")
    return f"{text}: {headline}" if headline else text


class AlertWatcher:
    """Broadcasts NWS alerts for a point: new and updated ones, and an "ended" line when one goes away.

    NWS gives each alert an id. An update comes as a new id with messageType Update, and the old id goes away
    without an "ended" line, so an event that is still active is never announced as ended.

    A message that could not be sent is tried again at the next check. An alert whose start never went out gets no
    "ended" line.

    The check runs every minute, so one that fails now and then (NWS slow, a DNS hiccup) is only a warning. It
    becomes an error once `failures_before_error` checks in a row have failed, which means alerts are really down.
    """

    def __init__(
        self,
        client: McpClient,
        interval: timedelta = timedelta(minutes=1),
        failures_before_error: int = 5,
    ):
        self.client = client
        self.interval = interval
        self.failures_before_error = failures_before_error
        self.failures = 0
        self.last_check: Optional[datetime] = None
        self.active: Dict[str, Dict[str, Any]] = {}

    def check_if_due(self, latitude: float, longitude: float, send: Send, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        if self.last_check and now - self.last_check < self.interval:
            return
        self.last_check = now
        try:
            data = self.client.call("weather_alerts", {"latitude": latitude, "longitude": longitude})
        except McpError as e:
            self.failures += 1
            if self.failures >= self.failures_before_error:
                logging.error(f"Error checking for weather alerts ({self.failures} checks in a row): {e}")
            else:
                logging.warning(f"Weather alert check failed, will retry: {e}")
            return
        self.failures = 0
        current = {a["id"]: a for a in data.get("alerts", []) if a.get("id") and a.get("event")}
        announced: Dict[str, Dict[str, Any]] = {}
        for alert_id, alert in current.items():
            if alert_id not in self.active:
                prefix = "UPDATED" if alert.get("messageType") == "Update" else "NEW"
                if send(format_alert(prefix, alert)) is False:
                    continue
            announced[alert_id] = alert
        still = {a["event"] for a in current.values()}
        for alert_id, alert in self.active.items():
            if alert_id in current or alert["event"] in still:
                continue
            if send(format_alert_ended(alert)) is False:
                announced[alert_id] = alert
        self.active = announced


def format_item(item: Dict[str, Any]) -> str:
    """One news item as fixed text: where from, the title, when for an event, and the link."""
    lines = [f"📰 {item.get('sourceName', item.get('source', 'News'))}: {item.get('title', '')}"]
    event = item.get("event") or {}
    when = ", ".join(x for x in (event.get("dates"), event.get("times")) if x)
    if when:
        lines.append(when)
    if item.get("link"):
        lines.append(item["link"])
    return "\n".join(lines)


class NewsWatcher:
    """Broadcasts items the news server first saw since the last check.

    The server marks items that were there when it first read a source as old news, so a new source or a fresh
    install never floods the channel. A failed check keeps its start time, so nothing is lost. It is a warning until
    `failures_before_error` checks in a row have failed.
    """

    def __init__(
        self,
        client: McpClient,
        interval: timedelta = timedelta(minutes=15),
        topics: Optional[List[str]] = None,
        limit: int = 10,
        now: Optional[datetime] = None,
        failures_before_error: int = 3,
    ):
        self.client = client
        self.failures_before_error = failures_before_error
        self.failures = 0
        self.interval = interval
        self.topics = topics or []
        self.limit = limit
        self.since = now or datetime.now(timezone.utc)
        self.last_check: Optional[datetime] = None

    def check_if_due(self, send: Send, now: Optional[datetime] = None) -> int:
        now = now or datetime.now(timezone.utc)
        if self.last_check and now - self.last_check < self.interval:
            return 0
        self.last_check = now
        sent = 0
        checked_at = None
        for topic in self.topics or [None]:
            args: Dict[str, Any] = {"since": self.since.isoformat(), "limit": self.limit}
            if topic:
                args["topic"] = topic
            try:
                data = self.client.call("news_latest", args)
            except McpError as e:
                self.failures += 1
                if self.failures >= self.failures_before_error:
                    logging.error(f"Error checking the news ({self.failures} checks in a row): {e}")
                else:
                    logging.warning(f"News check failed, will retry: {e}")
                return sent
            for item in reversed(data.get("items", [])):
                send(format_item(item))
                sent += 1
            checked_at = data.get("checkedAt") or checked_at
        self.failures = 0
        # The server's own clock: an item it stamps while answering is after `now` here, and must not come back.
        self.since = _parse_time(checked_at) or now
        return sent


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def topics_from_env(raw: Optional[str]) -> List[str]:
    return [t.strip() for t in (raw or "").split(",") if t.strip()]
