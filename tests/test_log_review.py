import logging
from datetime import datetime, timezone

import packet_text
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
    review = DailyLogReview(c, env={"LOG_REVIEW_HOUR_UTC": "16", "LOG_REVIEW_DIR": str(tmp_path)}, clock=lambda: now[0], issue_filer=GitHubIssueFiler(env={}))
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


from collections import Counter

from log_review import GitHubIssueFiler


class FakeGitHub:
    def __init__(self, open_titles=()):
        self.calls = []
        self.issues = [{"title": t, "number": i + 1} for i, t in enumerate(open_titles)]

    def __call__(self, method, url, body):
        self.calls.append((method, url, body))
        return self.issues if method == "GET" else {}


def test_issue_filer_is_off_without_a_token():
    fake = FakeGitHub()
    filer = GitHubIssueFiler(env={}, opener=fake)
    assert filer.file(Counter({"a": 1}), {}, "BABL", "2026-12-19") == (0, 0)
    assert not fake.calls


def test_issue_filer_opens_new_and_comments_on_existing():
    known = "mesh-monitor.py:# Error sending message: timeout #"
    fake = FakeGitHub(open_titles=[GitHubIssueFiler.title_for(known)])
    filer = GitHubIssueFiler(env={"LOG_REVIEW_GITHUB_TOKEN": "t", "LOG_REVIEW_GITHUB_REPO": "o/r"}, opener=fake)
    errors = Counter({known: 4, "weather.py:# Error checking alerts": 1})
    assert filer.file(errors, {known: "Error sending message: timeout 3"}, "BABL", "2026-12-19") == (1, 1)
    posts = [c for c in fake.calls if c[0] == "POST"]
    assert posts[0][1].endswith("/repos/o/r/issues/1/comments") and "4x on BABL" in posts[0][2]["body"]
    assert posts[1][1].endswith("/repos/o/r/issues") and posts[1][2]["labels"] == ["log-review"]
    assert posts[1][2]["title"] == "[log] weather.py:# Error checking alerts"


def test_github_failure_does_not_stop_the_review(tmp_path):
    def broken(method, url, body):
        raise OSError("no network")
    now = datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc)
    c = ErrorCollector()
    filer = GitHubIssueFiler(env={"LOG_REVIEW_GITHUB_TOKEN": "t"}, opener=broken)
    review = DailyLogReview(c, env={"LOG_REVIEW_DIR": str(tmp_path)}, clock=lambda: now, issue_filer=filer)
    review.next_run = now
    c.handle(record(logging.ERROR, "boom"))
    sent = []
    assert review.run_if_due(sent.append, "BABL")
    assert sent and "1 errors" in sent[0]


def test_issue_example_hides_positions():
    fake = FakeGitHub()
    filer = GitHubIssueFiler(env={"LOG_REVIEW_GITHUB_TOKEN": "t"}, opener=fake)
    example = "timeout after 2.5s: /reverse?lat=12.34567&lon=-98.76543&format=json, /points/12.3456,-98.7654"
    filer.file(Counter({"k": 1}), {"k": example}, "BABL", "2026-12-24")
    body = fake.calls[-1][2]["body"]
    assert "timeout after 2.5s: /reverse?lat=#&lon=#&format=json, /points/#,#" in body


def test_a_failed_packet_handler_is_named():
    """The library logs only the kind of error, which was all that issue #71 could say."""
    c = ErrorCollector()
    message = "Unexpected error in deferred execution <class 'KeyError'>"
    for handler in (packet_text.neighbors, packet_text.waypoint_message):
        try:
            handler({} if handler is packet_text.neighbors else None)
        except Exception:
            c.handle(record(logging.ERROR, message))
    c.handle(record(logging.ERROR, message))
    errors, _, examples, _ = c.take()
    key = f"mesh-monitor.py {message}"
    assert dict(errors) == {f"{key} in neighbors": 1, f"{key} in waypoint_message": 1, key: 1}
    example = examples[f"{key} in neighbors"]
    assert "packet_text.py:" in example and example.endswith("neighbors: KeyError('decoded')")


def test_other_errors_are_left_as_they_are():
    c = ErrorCollector()
    try:
        raise KeyError("num")
    except KeyError:
        c.handle(record(logging.ERROR, "Error sending message"))
    assert dict(c.take()[0]) == {"mesh-monitor.py Error sending message": 1}
