"""A place name lookup that fails once is a warning; a run of failures is an error (issue #63)."""

import logging
from types import SimpleNamespace

from place_lookup import PlaceFinder


def place(**address):
    return SimpleNamespace(raw={"address": address})


def failing(latitude, longitude):
    raise OSError("Failed to resolve 'nominatim.example'")


def test_names_the_most_specific_place():
    assert (
        PlaceFinder(lambda lat, lon: place(county="Some County", town="Sometown")).find(
            1.0, 2.0
        )
        == "Sometown"
    )


def test_no_place_at_the_position_is_unknown():
    assert PlaceFinder(lambda lat, lon: None).find(1.0, 2.0) == "Unknown"
    assert (
        PlaceFinder(lambda lat, lon: place(country="Nowhere")).find(1.0, 2.0)
        == "Unknown"
    )


def test_failures_are_warnings_until_several_in_a_row(caplog):
    finder = PlaceFinder(failing, failures_before_error=3)
    assert [finder.find(1.0, 2.0) for _ in range(3)] == ["Unknown"] * 3
    assert [r.levelno for r in caplog.records] == [
        logging.WARNING,
        logging.WARNING,
        logging.ERROR,
    ]


def test_a_success_starts_the_count_again(caplog):
    finder = PlaceFinder(failing, failures_before_error=2)
    finder.find(1.0, 2.0)
    finder.reverse = lambda lat, lon: place(city="Sometown")
    assert finder.find(1.0, 2.0) == "Sometown"
    finder.reverse = failing
    finder.find(1.0, 2.0)
    assert [r.levelno for r in caplog.records] == [logging.WARNING, logging.WARNING]
