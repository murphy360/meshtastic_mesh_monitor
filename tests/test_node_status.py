"""A node's status text is kept, and reported only when it changes."""

import pytest

from bot_commands import CommandParser
from node_status import MAX_STATUS_CHARS, change_message, clean_status
from sqlitehelper import SQLiteHelper
from unhandled_packets import HANDLED_PORTNUMS


@pytest.fixture
def db():
    helper = SQLiteHelper(":memory:")
    yield helper
    helper.conn.close()


def test_the_latest_status_is_kept_for_each_node(db):
    assert db.get_node_status(101) is None
    assert db.set_node_status(101, "On battery", "2030-01-01 10:00Z") == ""
    assert db.set_node_status(102, "Testing", "2030-01-01 10:30Z") == ""
    assert db.set_node_status(101, "On mains", "2030-01-01 11:00Z") == "On battery"
    assert db.get_node_status(101) == ("On mains", "2030-01-01 11:00Z")
    assert db.get_node_status(102) == ("Testing", "2030-01-01 10:30Z")


def test_only_a_change_is_reported():
    assert change_message("EXA", "Example node", "", "On battery") == "EXA (Example node) status: On battery"
    assert change_message("EXA", "Example node", "On battery", "On battery") == ""
    assert change_message("EXA", "Example node", "On battery", "") == "EXA (Example node) cleared its status"
    assert change_message("EXA", "Example node", "", "") == ""


def test_status_text_is_one_short_printable_line():
    assert clean_status("  On\nbattery\x07 now ") == "On battery now"
    assert len(clean_status("x" * 500)) == MAX_STATUS_CHARS


def test_node_status_is_handled_and_has_a_command():
    assert "NODE_STATUS_APP" in HANDLED_PORTNUMS
    parsed = CommandParser().parse("node status EXA")
    assert (parsed.command.name, parsed.args, parsed.command.admin_only) == ("nodestatus", "EXA", True)
