"""
Daily review of the bot's own log for errors.

A logging handler counts every WARNING and ERROR the bot logs, grouped by
message with numbers and IDs blanked out, so one problem repeated 500 times is
one line. Once a day the bot writes the full review to
/data/log_review_YYYY-MM-DD.txt and sends a one-packet summary to the admin
channel, then starts counting again.

Environment variables:
    LOG_REVIEW_HOUR_UTC    Hour of the day (UTC) to send the review
                           (default: 16, which is 8 AM Pacific in winter).
    LOG_REVIEW_DIR         Where the daily review files go (default: /data).
"""

import logging
import os
import re
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone

_NUMBERS = re.compile(r"![0-9a-f]{8}|0x[0-9a-f]+|\d[\d.:,-]*", re.IGNORECASE)


def signature(message: str) -> str:
    """Group key for a log message: numbers, node IDs and times blanked out."""
    first_line = message.strip().splitlines()[0] if message.strip() else ""
    return _NUMBERS.sub("#", first_line)[:160]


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
        key = f"{record.filename}:{record.lineno} {signature(message)}"
        with self._lock_counts:
            bucket = self.errors if record.levelno >= logging.ERROR else self.warnings
            bucket[key] += 1
            self.examples.setdefault(key, message.strip()[:300])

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
    def __init__(self, collector, env=None, clock=lambda: datetime.now(timezone.utc)):
        env = os.environ if env is None else env
        self.collector = collector
        self.hour = int(env.get("LOG_REVIEW_HOUR_UTC", 16))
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
        send_summary(summary)
        return summary
