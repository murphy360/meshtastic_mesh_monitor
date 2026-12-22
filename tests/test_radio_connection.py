"""Radio drops are warnings. An outage that lasts is one error."""

import logging

import pytest

import radio_connection
from log_review import ErrorCollector


def record(name, message):
    return logging.LogRecord(name, logging.ERROR, "/lib/x.py", 1, message, None, None)


def test_library_drop_messages_count_as_warnings():
    collector = ErrorCollector()
    collector.handle(record("meshtastic.stream_interface", "Unexpected OSError, terminating meshtastic reader... [Errno 104] reset"))
    collector.handle(record("meshtastic.tcp_interface", "Socket send error, reconnecting: [Errno 32] Broken pipe"))
    collector.handle(record("meshtastic.stream_interface", "Error while handling message from radio 'num'"))
    collector.handle(record("root", "Socket send error, reconnecting: not the library"))
    errors, warnings, _, _ = collector.take()
    assert sum(warnings.values()) == 2 and sum(errors.values()) == 2


@pytest.mark.parametrize("error", [BrokenPipeError(), ConnectionResetError(), ConnectionRefusedError(), TimeoutError()])
def test_failed_send_on_a_dropped_connection_is_a_warning(error):
    assert radio_connection.failure_level(error) == logging.WARNING


def test_other_failures_are_errors():
    assert radio_connection.failure_level(KeyError("user")) == logging.ERROR


@pytest.mark.parametrize("failures, expected_errors", [(5, 0), (60, 1)])
def test_only_a_long_outage_is_an_error(monkeypatch, caplog, failures, expected_errors):
    now = [0.0]
    attempts = []

    def open_interface(config):
        attempts.append(config)
        if len(attempts) <= failures:
            raise ConnectionError("Nothing listening")
        return "radio"

    monkeypatch.setattr(radio_connection, "open_interface", open_interface)
    monkeypatch.setattr(radio_connection.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(radio_connection.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    config = radio_connection.RadioConnectionConfig(env={})
    assert radio_connection.connect_with_retry(config) == "radio"
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == expected_errors
