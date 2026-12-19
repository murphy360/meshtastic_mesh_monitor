import logging
from datetime import datetime, timezone

from log_review import DailyLogReview, ErrorCollector, format_summary, signature


def record(level, msg, lineno=10):
    return logging.LogRecord("bot", level, "/app/mesh-monitor.py", lineno, msg, None, None)


def test_signature_blanks_numbers_and_ids():
    assert signature("Error sending to !32390e57 after 3.5s") == signature("Error sending to !a1b2c3d4 after 12s")


def test_collector_counts_and_groups():
    c = ErrorCollector()
    for i in range(3):
        c.handle(record(logging.ERROR, f"Error sending message: timeout {i}"))
    c.handle(record(logging.WARNING, "Could not get short name", 20))
    c.handle(record(logging.INFO, "fine", 30))
    errors, warnings, examples, since = c.take()
    assert sum(errors.values()) == 3 and len(errors) == 1
    assert sum(warnings.values()) == 1
    # take() starts over
    assert not c.take()[0]


def test_summary_fits_one_packet():
    c = ErrorCollector()
    c.handle(record(logging.ERROR, "x" * 500))
    errors, warnings, _, _ = c.take()
    text = format_summary(errors, warnings, "BABL")
    assert text.startswith("BABL daily log review: 1 errors, 0 warnings.")
    assert len(text.encode()) <= 200
    assert format_summary({}, {}, "BABL") == "BABL daily log review: no errors or warnings."


def test_runs_once_a_day_at_the_set_hour(tmp_path):
    now = [datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc)]
    c = ErrorCollector()
    review = DailyLogReview(c, env={"LOG_REVIEW_HOUR_UTC": "16", "LOG_REVIEW_DIR": str(tmp_path)}, clock=lambda: now[0])
    sent = []
    assert review.run_if_due(sent.append, "BABL") is None
    c.handle(record(logging.ERROR, "Error checking for weather alerts: boom"))
    now[0] = datetime(2026, 12, 19, 16, 1, tzinfo=timezone.utc)
    assert review.run_if_due(sent.append, "BABL")
    assert len(sent) == 1 and "1 errors" in sent[0]
    report = (tmp_path / "log_review_2026-12-19.txt").read_text()
    assert "Error checking for weather alerts" in report
    # Not again until tomorrow
    now[0] = datetime(2026, 12, 19, 23, 0, tzinfo=timezone.utc)
    assert review.run_if_due(sent.append, "BABL") is None
    now[0] = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)
    assert review.run_if_due(sent.append, "BABL")
    assert len(sent) == 2
