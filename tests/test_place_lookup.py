"""A place name lookup that fails once is a warning; a run of failures is an error (issue #63).

Answers are remembered, and a failure pauses the lookups (issue #77).
"""

import logging
from types import SimpleNamespace

from place_lookup import PlaceFinder


def place(**address):
    return SimpleNamespace(raw={"address": address})


def failing(latitude, longitude):
    raise OSError("Failed to resolve 'nominatim.example'")


class Clock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class Service:
    """Counts the lookups, and answers or refuses them."""

    def __init__(self, refusing=False):
        self.refusing = refusing
        self.lookups = 0

    def __call__(self, latitude, longitude):
        self.lookups += 1
        if self.refusing:
            raise OSError("Non-successful status code 629")
        return place(city="Sometown")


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
    clock = Clock()
    finder = PlaceFinder(failing, failures_before_error=3, clock=clock)
    for _ in range(3):
        assert finder.find(1.0, 2.0) == "Unknown"
        clock.now += 3600
    assert [r.levelno for r in caplog.records] == [
        logging.WARNING,
        logging.WARNING,
        logging.ERROR,
    ]


def test_a_success_starts_the_count_again(caplog):
    clock = Clock()
    service = Service(refusing=True)
    finder = PlaceFinder(service, failures_before_error=2, clock=clock)
    finder.find(1.0, 2.0)
    clock.now += 60
    service.refusing = False
    assert finder.find(1.0, 2.0) == "Sometown"
    service.refusing = True
    finder.find(3.0, 4.0)
    assert [r.levelno for r in caplog.records] == [logging.WARNING, logging.WARNING]


def test_a_position_is_looked_up_once():
    service = Service()
    finder = PlaceFinder(service)
    assert [finder.find(1.0, 2.0), finder.find(1.0001, 2.0001)] == ["Sometown"] * 2
    assert service.lookups == 1
    finder.find(1.01, 2.0)
    assert service.lookups == 2


def test_a_place_without_a_name_is_looked_up_once():
    lookups = []
    finder = PlaceFinder(lambda lat, lon: lookups.append(lat))
    assert [finder.find(1.0, 2.0) for _ in range(2)] == ["Unknown"] * 2
    assert len(lookups) == 1


def test_the_oldest_remembered_position_is_dropped_first():
    finder = PlaceFinder(Service())
    for number in range(1001):
        finder.find(number / 100, 2.0)
    assert len(finder.names) == 1000
    assert (0.0, 2.0) not in finder.names


def test_a_refusal_pauses_lookups_and_each_further_one_doubles_the_pause():
    clock = Clock()
    service = Service(refusing=True)
    finder = PlaceFinder(service, clock=clock)
    for attempt, wait in enumerate([60, 120, 240, 480, 960, 1920, 3600, 3600], start=1):
        finder.find(1.0, 2.0)
        assert service.lookups == attempt
        clock.now += wait - 1
        finder.find(1.0, 2.0)
        assert service.lookups == attempt  # Still waiting
        clock.now += 1


def test_a_remembered_name_is_given_during_a_pause():
    service = Service()
    finder = PlaceFinder(service, clock=Clock())
    finder.find(1.0, 2.0)
    service.refusing = True
    assert finder.find(3.0, 4.0) == "Unknown"
    assert finder.find(1.0, 2.0) == "Sometown"
