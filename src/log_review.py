"""
Daily review of the bot's own log for errors.

A logging handler counts every WARNING and ERROR the bot logs, grouped by
message with numbers and IDs blanked out, so one problem repeated 500 times is
one line. Once a day the bot writes the full review to
/data/log_review_YYYY-MM-DD.txt and sends a one-packet summary to the admin
channel, then starts counting again.

Environment variables:
    LOG_REVIEW_HOUR_UTC    Hour of the day (UTC) to send the review
                           (default: 13, which is 8 AM Eastern in winter).
    LOG_REVIEW_DIR         Where the daily review files go (default: /data).
    LOG_REVIEW_GITHUB_TOKEN, LOG_REVIEW_GITHUB_REPO
                           Also open a GitHub issue per kind of error (see
                           GitHubIssueFiler).
"""

import logging
import os
import re
import sys
import threading
import traceback
from collections import Counter
from datetime import datetime, timedelta, timezone

_NUMBERS = re.compile(r"![0-9a-f]{8}|0x[0-9a-f]+|\d[\d.:,-]*", re.IGNORECASE)

# A latitude or longitude in a message or URL: four or more decimals
_COORDINATE = re.compile(r"-?\d{1,3}\.\d{4,}")

# Lines the meshtastic library logs as errors when the radio connection drops. The bot reconnects by itself, so they
# count as warnings. An outage that lasts is an error from radio_connection.py.
_LIBRARY_DROP_MESSAGES = ("Unexpected OSError, terminating meshtastic reader", "Socket send error, reconnecting")

# What the library logs when one of the bot's packet handlers fails
_LIBRARY_HANDLER_ERROR = "Unexpected error in deferred execution"


def is_routine_drop(record) -> bool:
    return record.name.startswith("meshtastic") and str(record.msg).startswith(_LIBRARY_DROP_MESSAGES)


def handler_error(record):
    """Where one of the bot's packet handlers failed, as (function, "file:line function: error"), or None.

    The meshtastic library runs the handlers. When one fails it logs only the kind of error, from inside its except
    block, and prints the traceback to stdout. The log handlers run in that block too, so the error is still at hand.
    """
    error = sys.exc_info()[1]
    if error is None or not str(record.msg).startswith(_LIBRARY_HANDLER_ERROR):
        return None
    frames = traceback.extract_tb(error.__traceback__)
    bot_directory = os.path.dirname(os.path.abspath(__file__))
    own = [frame for frame in frames if os.path.dirname(os.path.abspath(frame.filename)) == bot_directory]
    frame = (own or frames)[-1]
    return frame.name, f"{os.path.basename(frame.filename)}:{frame.lineno} {frame.name}: {error!r}"


def signature(message: str) -> str:
    """Group key for a log message: numbers, node IDs and times blanked out."""
    first_line = message.strip().splitlines()[0] if message.strip() else ""
    return _NUMBERS.sub("#", first_line)[:160]


def hide_positions(text: str) -> str:
    """Blanks coordinates. The issues can be public, and a node's position is often someone's home."""
    return _COORDINATE.sub("#", text)


class ErrorCollector(logging.Handler):
    """Counts WARNING and ERROR records by signature."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self._lock_counts = threading.Lock()
        self.errors = Counter()
        self.warnings = Counter()
        self.examples = {}
        self.since = datetime.now(timezone.utc)

    def emit(self, record):
        if record.levelno < self.level:
            return
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        failed = handler_error(record)
        if failed:
            message = f"{message.strip()} in {failed[0]}\n{failed[1]}"
        # Line numbers stay out of the key, so a redeploy doesn't make every error look new
        key = f"{record.filename} {signature(message)}"
        with self._lock_counts:
            is_error = record.levelno >= logging.ERROR and not is_routine_drop(record)
            bucket = self.errors if is_error else self.warnings
            bucket[key] += 1
            self.examples.setdefault(key, f"{record.filename}:{record.lineno} {message.strip()[:300]}")

    def take(self):
        """Return (errors, warnings, examples, since) and start counting again."""
        with self._lock_counts:
            result = (self.errors, self.warnings, self.examples, self.since)
            self.errors, self.warnings, self.examples = Counter(), Counter(), {}
            self.since = datetime.now(timezone.utc)
        return result


def format_report(errors, warnings, examples, since, until, bot_name):
    lines = [
        f"Log review for {bot_name}",
        f"Period: {since:%Y-%m-%d %H:%M} to {until:%Y-%m-%d %H:%M} UTC",
        f"Errors: {sum(errors.values())} ({len(errors)} kinds)",
        f"Warnings: {sum(warnings.values())} ({len(warnings)} kinds)",
    ]
    for title, counts in (("ERRORS", errors), ("WARNINGS", warnings)):
        if counts:
            lines += ["", title]
            for key, count in counts.most_common():
                lines.append(f"{count:>5}x  {key}")
                lines.append(f"       e.g. {examples.get(key, '')}")
    return "\n".join(lines) + "\n"


def format_summary(errors, warnings, bot_name):
    """One mesh packet for the admin channel."""
    n_err, n_warn = sum(errors.values()), sum(warnings.values())
    if not n_err and not n_warn:
        return f"{bot_name} daily log review: no errors or warnings."
    text = f"{bot_name} daily log review: {n_err} errors, {n_warn} warnings."
    top = (errors or warnings).most_common(1)[0]
    text += f" Top: {top[1]}x {top[0].split(' ', 1)[-1]}"
    return text[:190]


class DailyLogReview:
    def __init__(self, collector, env=None, clock=lambda: datetime.now(timezone.utc), issue_filer=None):
        env = os.environ if env is None else env
        self.collector = collector
        self.issue_filer = issue_filer if issue_filer is not None else GitHubIssueFiler(env)
        self.hour = int(env.get("LOG_REVIEW_HOUR_UTC", 13))
        self.directory = env.get("LOG_REVIEW_DIR", "/data")
        self.clock = clock
        self.next_run = self._next_after(clock())

    def _next_after(self, now):
        run = now.replace(hour=self.hour, minute=0, second=0, microsecond=0)
        return run if run > now else run + timedelta(days=1)

    def run_if_due(self, send_summary, bot_name):
        """Write the review file and call send_summary(text) once a day. Returns the summary when it ran."""
        now = self.clock()
        if now < self.next_run:
            return None
        self.next_run = self._next_after(now)
        errors, warnings, examples, since = self.collector.take()
        report = format_report(errors, warnings, examples, since, now, bot_name)
        path = os.path.join(self.directory, f"log_review_{now:%Y-%m-%d}.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(report)
            logging.info(f"Log review written to {path}")
        except OSError as e:
            logging.error(f"Could not write log review to {path}: {e}")
        summary = format_summary(errors, warnings, bot_name)
        opened, updated = self.issue_filer.file(errors, examples, bot_name, f"{now:%Y-%m-%d}")
        if opened or updated:
            summary = f"{summary[:150]} Issues: {opened} new, {updated} updated."
        send_summary(summary)
        return summary


class GitHubIssueFiler:
    """
    Opens one GitHub issue per kind of error, so the daily review shows up as
    tickets. An error that already has an open issue gets a comment with the
    day's count instead of a new issue.

    Environment variables:
        LOG_REVIEW_GITHUB_TOKEN   Fine-grained token with Issues read/write on
                                  the repository. Without it no issues are filed.
        LOG_REVIEW_GITHUB_REPO    owner/name (default: murphy360/meshtastic_mesh_monitor)
    """

    LABEL = "log-review"
    API = "https://api.github.com"

    def __init__(self, env=None, opener=None):
        env = os.environ if env is None else env
        self.token = env.get("LOG_REVIEW_GITHUB_TOKEN", "").strip()
        self.repo = env.get("LOG_REVIEW_GITHUB_REPO", "murphy360/meshtastic_mesh_monitor")
        self._opener = opener  # For tests: function(method, url, body) -> parsed JSON

    @property
    def enabled(self):
        return bool(self.token)

    def _request(self, method, path, body=None):
        url = f"{self.API}{path}"
        if self._opener:
            return self._opener(method, url, body)
        import json
        import urllib.request
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "meshtastic-mesh-monitor-log-review",
        })
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read() or b"null")

    @staticmethod
    def title_for(key):
        return f"[log] {key}"[:200]

    def file(self, errors, examples, bot_name, day):
        """File or update one issue per error kind. Returns (opened, updated)."""
        if not self.enabled or not errors:
            return 0, 0
        opened = updated = 0
        try:
            existing = {}
            page = 1
            while True:
                issues = self._request("GET", f"/repos/{self.repo}/issues?state=open&labels={self.LABEL}&per_page=100&page={page}") or []
                for issue in issues:
                    existing[issue["title"]] = issue["number"]
                if len(issues) < 100:
                    break
                page += 1
            for key, count in errors.most_common():
                title = self.title_for(key)
                line = f"{day}: {count}x on {bot_name}\n\nExample:\n```\n{hide_positions(examples.get(key, ''))}\n```"
                if title in existing:
                    self._request("POST", f"/repos/{self.repo}/issues/{existing[title]}/comments", {"body": line})
                    updated += 1
                else:
                    body = (f"The daily log review found this error.\n\n"
                            f"File: `{key.split(' ', 1)[0]}`\n\n{line}\n\n"
                            "New occurrences are added as comments. Close this issue once it is fixed.")
                    self._request("POST", f"/repos/{self.repo}/issues", {"title": title, "body": body, "labels": [self.LABEL]})
                    opened += 1
        except Exception as e:
            # A warning, not an error, so a GitHub outage doesn't file an issue about itself
            logging.warning(f"Could not file log review issues on {self.repo}: {e}")
        return opened, updated
