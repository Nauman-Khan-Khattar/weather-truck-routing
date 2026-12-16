"""Turn user input into coordinates with no outside call."""
import re

from routing.models import City

from .geo import normalise_city

_COORDS = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
US_LAT, US_LON = (18.5, 71.6), (-179.2, -66.5)


class LocationError(ValueError):
    pass


def resolve(text: str) -> dict:
    """Accept "City, ST" or "lat,lon"."""
    match = _COORDS.match(text)
    if match:
        lat, lon = float(match.group(1)), float(match.group(2))
        if not (US_LAT[0] <= lat <= US_LAT[1] and US_LON[0] <= lon <= US_LON[1]):
            raise LocationError(f"'{text}' is outside the USA.")
        return {"label": f"{lat:.4f}, {lon:.4f}", "lat": lat, "lon": lon}

    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) < 2 or len(parts[1]) != 2:
        raise LocationError(f"'{text}' is not a location. Pick a city from the list, like 'Denver, CO'.")
    city = City.objects.filter(state=parts[1].upper(), name=normalise_city(parts[0])).first()
    if city is None:
        raise LocationError(f"'{text}' was not found. Pick a city from the list.")
    return {"label": f"{city.display}, {city.state}", "lat": city.lat, "lon": city.lon}


def search(query: str, limit: int = 8) -> list[str]:
    """City suggestions for the form's autocomplete."""
    text = query.split(",")[0]
    name = normalise_city(text)
    if len(name) < 2:
        return []
    found = City.objects.filter(name__startswith=name)
    parts = [p.strip() for p in query.split(",")]
    if len(parts) > 1 and parts[1]:
        found = found.filter(state__startswith=parts[1].upper()[:2])
    return [f"{c.display}, {c.state}" for c in found.order_by("name", "state")[:limit]]
