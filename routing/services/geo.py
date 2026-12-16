"""Small geometry helpers. No external calls happen in this module."""
import math
import re

import numpy as np

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


def normalise_city(name: str) -> str:
    """Lower-case a city name and smooth out common spelling differences."""
    text = name.strip().lower()
    text = re.sub(r"[.'`]", "", text)
    text = re.sub(r"\bsaint\b", "st", text)
    text = re.sub(r"\bfort\b", "ft", text)
    text = re.sub(r"\bmount\b", "mt", text)
    return re.sub(r"\s+", " ", text)


def decode_polyline(encoded: str, precision: int = 5) -> list[tuple[float, float]]:
    """Decode a Google/OSRM encoded polyline into (lat, lon) pairs."""
    coords, index, lat, lon = [], 0, 0, 0
    factor = 10**precision
    while index < len(encoded):
        for is_lon in (False, True):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lon:
                lon += delta
            else:
                lat += delta
        coords.append((lat / factor, lon / factor))
    return coords


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles. Works on floats or numpy arrays."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def cumulative_miles(points: np.ndarray) -> np.ndarray:
    """Distance from the first point to each point along the line, in miles."""
    seg = haversine_miles(points[:-1, 0], points[:-1, 1], points[1:, 0], points[1:, 1])
    return np.concatenate(([0.0], np.cumsum(seg)))


def resample(points: np.ndarray, cum: np.ndarray, step_miles: float) -> tuple[np.ndarray, np.ndarray]:
    """Return points roughly every `step_miles` along the line, with their mile marks."""
    marks = np.arange(0.0, cum[-1], step_miles)
    marks = np.append(marks, cum[-1])
    lat = np.interp(marks, cum, points[:, 0])
    lon = np.interp(marks, cum, points[:, 1])
    return np.column_stack((lat, lon)), marks


def miles_to_degrees_lat(miles: float) -> float:
    return miles / 69.0


def miles_to_degrees_lon(miles: float, at_lat: float) -> float:
    return miles / (69.172 * max(math.cos(math.radians(at_lat)), 0.2))
