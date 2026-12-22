"""A node is new until it has sent its name, and a known name is not lost."""

import pytest

from node_lookup import has_name
from sqlitehelper import SQLiteHelper


@pytest.fixture
def db():
    helper = SQLiteHelper(":memory:")
    yield helper
    helper.conn.close()


def node(short=None, long=None, hw=None):
    user = {"id": "!aa001a2b", "shortName": short, "longName": long, "hwModel": hw}
    return {"num": 0xAA001A2B, "user": {k: v for k, v in user.items() if v is not None}}


UNNAMED = [node(), node("1a2b", "Meshtastic 1a2b"), node("1a2b", "Meshtastic 1a2b", "UNSET")]


@pytest.mark.parametrize("unnamed", UNNAMED)
def test_unnamed_node_stays_new_until_it_has_a_name(db, unnamed):
    assert not has_name(unnamed)
    db.add_or_update_node(unnamed)
    named = node("ANN", "Ann Node", "RAK4631")
    assert has_name(named) and db.is_new_node(named)
    db.add_or_update_node(named)
    assert not db.is_new_node(named)


def test_default_name_with_a_hardware_model_is_a_real_name():
    assert has_name(node("1a2b", "Meshtastic 1a2b", "RAK4631"))


def test_no_user_record_has_no_name():
    assert not has_name({"num": 1})


@pytest.mark.parametrize("unnamed", UNNAMED)
def test_forgotten_name_does_not_replace_the_known_one(db, unnamed):
    named = node("ANN", "Ann Node", "RAK4631")
    db.add_or_update_node(named)
    db.add_or_update_node(unnamed)
    assert not db.is_new_node(named)
    assert db.is_name_change(named) == [False, "", ""]
