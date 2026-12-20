"""Regression tests for errors the daily log review filed (issue #35). The feed fixes moved to news-mcp."""

import pytest

from sqlitehelper import SQLiteHelper


@pytest.fixture
def db():
    helper = SQLiteHelper(":memory:")
    yield helper
    helper.conn.close()


def test_upsert_connection_updates_existing_row(db):
    db._upsert_connection("BABL", "DPHB", "traceroute_to", 5.5, "2026-12-20T10:00:00", 1)
    db._upsert_connection("BABL", "DPHB", "traceroute_to", -3.25, "2026-12-20T11:00:00", 2)

    rows = db.conn.execute(
        "SELECT snr, last_seen, hop_count, updated_at FROM node_connections WHERE node1 = 'BABL'"
    ).fetchall()
    assert rows == [(-3.25, "2026-12-20T11:00:00", 2, "2026-12-20T11:00:00")]


def test_upsert_connection_handles_quotes_in_short_names(db):
    db._upsert_connection("O'Ne", "DPHB", "traceroute_to", 1.0, "2026-12-20T10:00:00", 1)
    db._upsert_connection("O'Ne", "DPHB", "traceroute_to", 2.0, "2026-12-20T11:00:00", 1)

    rows = db.conn.execute("SELECT node1, snr FROM node_connections").fetchall()
    assert rows == [("O'Ne", 2.0)]
