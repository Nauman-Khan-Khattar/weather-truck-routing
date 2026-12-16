"""The two outside services: OSRM for routes, Open-Meteo for weather.

Both are free and need no key. Each has a fake twin (enabled with
FAKE_PROVIDERS=1) that returns made-up but realistic data, so the app and the
tests can run with no network.
"""
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings

import numpy as np

from .geo import METERS_PER_MILE, cumulative_miles, decode_polyline, haversine_miles


class ProviderError(Exception):
    """An outside service failed or returned nothing usable."""


@dataclass(frozen=True)
class RawRoute:
    points: list[tuple[float, float]]  # (lat, lon)
    distance_miles: float
    duration_hours: float
    name: str


_http = requests.Session()
_http.headers["User-Agent"] = "weather-truck-routing/1.0"


def _get(url: str, params: dict, timeout: float) -> dict:
    try:
        response = _http.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        host, code = url.split("/")[2], exc.response.status_code
        if code == 429:
            raise ProviderError(f"{host} is rate-limiting requests right now. Wait a minute and try again.") from exc
        raise ProviderError(f"{host} answered with an error ({code}).") from exc
    except (requests.RequestException, ValueError) as exc:
        raise ProviderError(f"{url.split('/')[2]} could not be reached ({type(exc).__name__}).") from exc


# ---- Routing ---------------------------------------------------------------

def _osrm(coords: list[tuple[float, float]], alternatives: int) -> list[RawRoute]:
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in coords)
    data = _get(
        f"{settings.ROUTING_BASE_URL}/route/v1/driving/{path}",
        {"overview": "full", "geometries": "polyline", "steps": "false",
         "alternatives": alternatives if alternatives else "false"},
        settings.HTTP_TIMEOUT_SECONDS,
    )
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ProviderError(data.get("message") or "No drivable route was found between these places.")
    routes = []
    for r in data["routes"]:
        names = [leg.get("summary", "") for leg in r.get("legs", []) if leg.get("summary")]
        routes.append(
            RawRoute(
                points=decode_polyline(r["geometry"]),
                distance_miles=r["distance"] / METERS_PER_MILE,
                duration_hours=r["duration"] / 3600,
                name=", ".join(names),
            )
        )
    return routes


def _detour_point(start, finish, side: float) -> tuple[float, float]:
    """A point off to one side of the straight line, to force a different road."""
    mid_lat, mid_lon = (start[0] + finish[0]) / 2, (start[1] + finish[1]) / 2
    d_lat, d_lon = finish[0] - start[0], finish[1] - start[1]
    # Perpendicular to the direction of travel, 12% of the trip length away.
    return mid_lat - d_lon * 0.12 * side, mid_lon + d_lat * 0.12 * side


def trim_spur(route: RawRoute, via: tuple[float, float]) -> RawRoute:
    """Cut the out-and-back stub a forced via point can leave on a route.

    When the via point sits off the through road, the router drives to it and
    straight back the same way. A driver would skip that, so the stub is
    removed and its length and time are taken off the totals.
    """
    pts = np.asarray(route.points, dtype=np.float64)
    if len(pts) < 20:
        return route
    v = int(haversine_miles(pts[:, 0], pts[:, 1], via[0], via[1]).argmin())
    span = min(1500, v, len(pts) - 1 - v)
    if span < 3:
        return route
    before = pts[v - span : v][::-1]          # walking back from the via point
    after = pts[v + 1 : v + 1 + span]         # walking on from the via point
    # Where does the way out rejoin the way in? Find pairs of points that sit
    # on top of each other (within about 60 metres).
    gap = haversine_miles(before[:, None, 0], before[:, None, 1], after[None, :, 0], after[None, :, 1])
    i_back, j_fwd = np.nonzero(gap < 0.04)
    if len(i_back) == 0:
        return route
    best = int(np.argmax(i_back + j_fwd))     # the pair farthest from the via point
    i, j = v - 1 - int(i_back[best]), v + 1 + int(j_fwd[best])

    cum = cumulative_miles(pts)
    removed = float(cum[j] - cum[i])
    if removed < 0.5 or removed > 0.3 * cum[-1]:
        return route
    share = removed / float(cum[-1])
    kept = np.vstack((pts[: i + 1], pts[j:]))
    return RawRoute(
        points=[(float(a), float(b)) for a, b in kept],
        distance_miles=route.distance_miles * (1 - share),
        duration_hours=route.duration_hours * (1 - share),
        name=route.name,
    )


def _overlap(a: RawRoute, b: RawRoute) -> bool:
    """Two routes are 'the same' when length and midpoint nearly match."""
    mid_a, mid_b = a.points[len(a.points) // 2], b.points[len(b.points) // 2]
    close = float(haversine_miles(mid_a[0], mid_a[1], mid_b[0], mid_b[1])) < max(5.0, a.distance_miles * 0.02)
    return close and abs(a.distance_miles - b.distance_miles) < a.distance_miles * 0.02


def fetch_routes(start: tuple[float, float], finish: tuple[float, float], wanted: int = 3) -> list[RawRoute]:
    """Up to `wanted` different routes.

    OSRM often returns fewer alternatives than asked for on long trips. When
    that happens, extra options are made by routing through a point on either
    side of the direct line. At most three routing calls are made.
    """
    if settings.FAKE_PROVIDERS:
        return _fake_routes(start, finish, wanted)

    routes = _osrm([start, finish], alternatives=wanted)[:wanted]
    for side in (1.0, -1.0):
        if len(routes) >= wanted:
            break
        try:
            via = _detour_point(start, finish, side)
            extra = trim_spur(_osrm([start, via, finish], alternatives=0)[0], via)
        except ProviderError:
            continue
        if not any(_overlap(extra, r) for r in routes):
            routes.append(extra)
    return routes


# ---- Weather ---------------------------------------------------------------

HOURLY_FIELDS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"


def fetch_weather(cells: list[tuple[float, float]], start: datetime, hours: int) -> dict:
    """Hourly forecast for each (lat, lon) cell, starting at `start` (UTC, on the hour).

    Returns {"wind": [[...]], "gust": ..., "rain": ..., "snow": ..., "temp": ...}
    where each value is a list per cell, each `hours` long. Units: mph, inches
    per hour, Fahrenheit. Cells are sent in batches, so a whole trip needs only
    a handful of requests.
    """
    if settings.FAKE_PROVIDERS:
        return _fake_weather(cells, start, hours)

    end = start + timedelta(hours=hours - 1)
    out = {k: [] for k in ("wind", "gust", "rain", "snow", "temp")}
    size = settings.WEATHER_BATCH_SIZE
    for i in range(0, len(cells), size):
        batch = cells[i : i + size]
        data = _get(
            settings.WEATHER_BASE_URL,
            {
                "latitude": ",".join(f"{lat:.3f}" for lat, _ in batch),
                "longitude": ",".join(f"{lon:.3f}" for _, lon in batch),
                "hourly": HOURLY_FIELDS,
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "temperature_unit": "fahrenheit",
                "timezone": "GMT",
                "start_hour": start.strftime("%Y-%m-%dT%H:00"),
                "end_hour": end.strftime("%Y-%m-%dT%H:00"),
            },
            settings.HTTP_TIMEOUT_SECONDS,
        )
        # One location comes back as an object, several as a list.
        for item in data if isinstance(data, list) else [data]:
            h = item.get("hourly") or {}
            if len(h.get("time", [])) < hours:
                raise ProviderError("The weather service returned an incomplete forecast.")
            clean = lambda key: [float(v or 0.0) for v in h[key][:hours]]  # noqa: E731
            rain, showers = clean("rain"), clean("showers")
            out["wind"].append(clean("wind_speed_10m"))
            out["gust"].append(clean("wind_gusts_10m"))
            out["rain"].append([a + b for a, b in zip(rain, showers)])
            out["snow"].append(clean("snowfall"))
            out["temp"].append(clean("temperature_2m"))
    return out


# ---- Fakes (no network) ----------------------------------------------------

def _fake_routes(start, finish, wanted):
    straight = float(haversine_miles(start[0], start[1], finish[0], finish[1]))
    routes = []
    for n, bend in enumerate([0.0, 0.12, -0.16][:wanted]):
        pts = []
        steps = max(40, int(straight / 2))
        for i in range(steps + 1):
            t = i / steps
            off = math.sin(math.pi * t) * bend
            pts.append((
                start[0] + (finish[0] - start[0]) * t - (finish[1] - start[1]) * off,
                start[1] + (finish[1] - start[1]) * t + (finish[0] - start[0]) * off,
            ))
        miles = straight * (1.15 + abs(bend) * 1.2)
        routes.append(RawRoute(pts, miles, miles / (58 - n * 2), ["I-40", "US-60", "I-70"][n]))
    return routes


def _fake_weather(cells, start, hours):
    """A storm that drifts east across the map: strong wind, rain, then snow up north."""
    out = {k: [] for k in ("wind", "gust", "rain", "snow", "temp")}
    for lat, lon in cells:
        wind, gust, rain, snow, temp = [], [], [], [], []
        for h in range(hours):
            centre_lon = -104 + h * 0.45
            centre_lat = 37.5
            d = math.hypot((lon - centre_lon) * 0.8, lat - centre_lat)
            core = max(0.0, 1 - d / 6.5)
            w = 8 + 52 * core**1.5
            cold = lat > 38.5
            wind.append(round(w, 1)); gust.append(round(w * 1.35, 1))
            rain.append(0.0 if cold else round(0.9 * core**2, 3))
            snow.append(round(2.6 * core**2, 3) if cold else 0.0)
            temp.append(round(55 - (lat - 30) * 2.2 - 12 * core, 1))
        out["wind"].append(wind); out["gust"].append(gust); out["rain"].append(rain)
        out["snow"].append(snow); out["temp"].append(temp)
    return out


def floor_hour(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
