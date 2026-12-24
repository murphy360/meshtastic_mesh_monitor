"""Names the town at a position, from OpenStreetMap's Nominatim service."""

import logging
from collections.abc import Callable
from typing import Any

UNKNOWN = "Unknown"

# The address fields that can name the place, most specific first
_PLACE_KEYS = ("city", "town", "township", "municipality", "county")


class PlaceFinder:
    """Looks up the place name for a position.

    The name only decorates a message, so a lookup that fails now and then (a DNS hiccup, a slow answer) gives
    "Unknown" and a warning. It becomes an error once `failures_before_error` lookups in a row have failed.
    """

    def __init__(
        self, reverse: Callable[[float, float], Any], failures_before_error: int = 5
    ):
        self.reverse = reverse  # Returns a geopy Location, or None when there is nothing at the position
        self.failures_before_error = failures_before_error
        self.failures = 0

    def find(self, latitude: float, longitude: float) -> str:
        try:
            location = self.reverse(latitude, longitude)
            address = location.raw.get("address", {}) if location else {}
        except Exception as e:
            self.failures += 1
            if self.failures >= self.failures_before_error:
                logging.error(
                    f"Place name lookup failed ({self.failures} in a row): {e}"
                )
            else:
                logging.warning(f"Place name lookup failed: {e}")
            return UNKNOWN
        self.failures = 0
        return next((address[key] for key in _PLACE_KEYS if key in address), UNKNOWN)
