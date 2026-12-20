"""Regression tests for errors the daily log review filed (issues #18-23, #35)."""

from datetime import datetime, timezone

import pytest
import requests

import rss_interface
import web_scraper_interface
from rss_interface import RSSInterface
from sqlitehelper import SQLiteHelper
from web_scraper_interface import WebScraperInterface


class EmptyConfig:
    def get_enabled_rss_feeds(self):
        return []

    def get_enabled_web_scrapers(self):
        return []


def failing_get(*args, **kwargs):
    raise requests.exceptions.HTTPError("404 Client Error: Not Found")


def test_failed_feed_waits_a_full_interval(monkeypatch):
    monkeypatch.setattr(rss_interface.requests, "get", failing_get)
    rss = RSSInterface(config_manager=EmptyConfig())
    rss.add_feed("gone", "https://example.invalid/rss")
    before = datetime.now(timezone.utc)

    assert rss.check_feed("gone") == []
    # The failed attempt counts as a check, so the main loop skips it until next hour.
    assert rss.last_check_time["gone"] >= before


def test_failed_website_waits_a_full_interval(monkeypatch):
    monkeypatch.setattr(web_scraper_interface.requests, "get", failing_get)
    scraper = WebScraperInterface(config_manager=EmptyConfig())
    scraper.add_website("gone", "https://example.invalid/")
    before = datetime.now(timezone.utc)

    assert scraper.check_website("gone") == []
    assert scraper.last_check_time["gone"] >= before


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
