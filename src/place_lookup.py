"""Names the town at a position, from OpenStreetMap's Nominatim service."""

import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

UNKNOWN = "Unknown"

# The address fields that can name the place, most specific first
_PLACE_KEYS = ("city", "town", "township", "municipality", "county")


# Positions are remembered to three decimals, about 110 metres
_DECIMALS = 3
_MAX_REMEMBERED = 1000

# After a failed lookup the next one waits a minute, doubling with each failure in a row, up to an hour
_FIRST_WAIT_SECONDS = 60
_LONGEST_WAIT_SECONDS = 3600


class PlaceFinder:
    """Looks up the place name for a position.

    Nominatim is a shared, free service that limits how often a client may ask, and its usage policy asks clients to
    cache. So each answer is remembered, and after a failure (a refusal, a DNS hiccup) no lookup is sent for a while.

    The name only decorates a message, so a lookup that fails now and then gives "Unknown" and a warning. It becomes
    an error once `failures_before_error` lookups in a row have failed.
    """

    def __init__(
        self,
        reverse: Callable[[float, float], Any],
        failures_before_error: int = 5,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.reverse = reverse  # Returns a geopy Location, or None when there is nothing at the position
        self.failures_before_error = failures_before_error
        self.clock = clock
        self.failures = 0
        self.next_lookup = float("-inf")
        self.names: OrderedDict[tuple[float, float], str] = OrderedDict()

    def find(self, latitude: float, longitude: float) -> str:
        key = (round(latitude, _DECIMALS), round(longitude, _DECIMALS))
        if key in self.names:
            return self.names[key]
        if self.clock() < self.next_lookup:
            return UNKNOWN
        try:
            location = self.reverse(latitude, longitude)
            address = location.raw.get("address", {}) if location else {}
        except Exception as e:
            self._failed(e)
            return UNKNOWN
        self.failures = 0
        name = next((address[k] for k in _PLACE_KEYS if k in address), UNKNOWN)
        self.names[key] = name
        if len(self.names) > _MAX_REMEMBERED:
            self.names.popitem(last=False)
        return name

    def _failed(self, error: Exception) -> None:
        self.failures += 1
        # The exponent is capped too, so a long outage cannot grow a huge number
        wait = min(
            _FIRST_WAIT_SECONDS * 2 ** min(self.failures - 1, 10), _LONGEST_WAIT_SECONDS
        )
        self.next_lookup = self.clock() + wait
        retry = f"next try in {wait // 60} min"
        if self.failures >= self.failures_before_error:
            logging.error(
                f"Place name lookup failed ({self.failures} in a row): {error} ({retry})"
            )
        else:
            logging.warning(f"Place name lookup failed: {error} ({retry})")
