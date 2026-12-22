"""An unhandled packet type is reported to the admin once a day for each node, not once for each packet."""

from datetime import datetime, timedelta, timezone

from unhandled_packets import HANDLED_PORTNUMS, UnhandledPacketReporter

T0 = datetime(2030, 1, 1, tzinfo=timezone.utc)


def test_repeats_from_one_node_are_reported_once_per_interval():
    r = UnhandledPacketReporter(interval=timedelta(hours=24))
    assert r.should_report("STORE_FORWARD_APP", 101, now=T0)
    assert not r.should_report("STORE_FORWARD_APP", 101, now=T0 + timedelta(minutes=1))
    assert not r.should_report("STORE_FORWARD_APP", 101, now=T0 + timedelta(hours=23))
    assert r.should_report("STORE_FORWARD_APP", 101, now=T0 + timedelta(hours=24))


def test_another_node_or_packet_type_is_reported_separately():
    r = UnhandledPacketReporter()
    assert r.should_report("STORE_FORWARD_APP", 101, now=T0)
    assert r.should_report("STORE_FORWARD_APP", 102, now=T0)
    assert r.should_report("PAXCOUNTER_APP", 101, now=T0)


def test_old_reports_are_forgotten():
    r = UnhandledPacketReporter()
    r.should_report("STORE_FORWARD_APP", 101, now=T0)
    r.should_report("STORE_FORWARD_APP", 102, now=T0 + timedelta(days=2))
    assert list(r.reported) == [("STORE_FORWARD_APP", 102)]


def test_range_test_has_a_handler():
    assert "RANGE_TEST_APP" in HANDLED_PORTNUMS
