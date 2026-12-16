"""Build the full answer: routes, checkpoints with weather risk, a recommendation and the heatmap."""
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from . import risk
from .geo import cumulative_miles
from .providers import RawRoute, fetch_routes, fetch_weather, floor_hour

HEATMAP_HOURS = 49  # hours 0..48 from departure


def _cell(lat: float, lon: float, step: float) -> tuple[float, float]:
    """Snap a point to the weather grid so nearby points share one forecast."""
    return (round(round(lat / step) * step, 3), round(round(lon / step) * step, 3))


def _checkpoints(route: RawRoute, interval: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points every `interval` miles along the route, plus the finish.

    Returns (miles, lat, lon). Mile marks are scaled to the router's distance,
    because straight-line sums between shape points run a little short.
    """
    pts = np.asarray(route.points, dtype=np.float64)
    cum = cumulative_miles(pts)
    scale = route.distance_miles / cum[-1] if cum[-1] > 0 else 1.0
    cum = cum * scale
    miles = np.arange(0.0, route.distance_miles, interval)
    if route.distance_miles - miles[-1] > interval * 0.25:
        miles = np.append(miles, route.distance_miles)
    else:
        miles[-1] = route.distance_miles  # avoid a tiny last segment
    return miles, np.interp(miles, cum, pts[:, 0]), np.interp(miles, cum, pts[:, 1])


def _simplify(points: list[tuple[float, float]], max_points: int) -> list[list[float]]:
    step = max(1, math.ceil(len(points) / max_points))
    kept = points[::step]
    if kept[-1] != points[-1]:
        kept.append(points[-1])
    return [[round(lat, 5), round(lon, 5)] for lat, lon in kept]


def _grid_step(longest_miles: float) -> float:
    """Size of a weather grid cell in degrees.

    The free weather service counts every location as one request, so the
    number of cells per trip has to stay small. Short trips get a fine grid,
    long trips a coarser one.
    """
    return min(settings.MAX_GRID_DEGREES, max(settings.MIN_GRID_DEGREES, round(longest_miles / 1500, 2)))


def _heat_cells(routes: list[RawRoute], step: float) -> list[tuple[float, float]]:
    """Grid cells under every route plus one cell to the north and south."""
    cells = set()
    for route in routes:
        pts = np.asarray(route.points)
        for lat, lon in pts[:: max(1, len(pts) // 600)]:
            base = _cell(lat, lon, step)
            for d_lat in (-step, 0.0, step):
                cells.add((round(base[0] + d_lat, 3), base[1]))
    return sorted(cells)


def _weather_for(cells: list[tuple[float, float]], epoch: datetime, hours: int) -> dict:
    """Forecast for every cell, hour by hour from `epoch` (the current hour).

    Each cell's forecast is cached for 30 minutes, so repeat searches, and
    searches with a different departure time, cost few or no weather requests.
    """
    fields = ("wind", "gust", "rain", "snow", "temp")
    stamp = epoch.strftime("%Y%m%d%H")
    keys = {cell: f"wx:{stamp}:{cell[0]}:{cell[1]}" for cell in cells}
    cached = cache.get_many(keys.values())
    have = {cell: cached[key] for cell, key in keys.items() if key in cached and len(cached[key]["wind"]) >= hours}
    missing = [cell for cell in cells if cell not in have]

    calls = 0
    if missing:
        # Ask for at least three days, so later searches can reuse the answer.
        span = max(hours, settings.MIN_CACHED_FORECAST_HOURS)
        size = settings.WEATHER_BATCH_SIZE
        batches = [missing[i : i + size] for i in range(0, len(missing), size)]
        with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
            parts = list(pool.map(lambda b: fetch_weather(b, epoch, span), batches))
        calls = len(batches)
        fresh = {}
        for batch, part in zip(batches, parts):
            for i, cell in enumerate(batch):
                have[cell] = {k: part[k][i] for k in fields}
                fresh[keys[cell]] = have[cell]
        cache.set_many(fresh, timeout=30 * 60)

    merged = {k: [have[cell][k] for cell in cells] for k in fields}
    return merged | {"calls": calls, "fetched_cells": len(missing)}


def _rank_key(r: dict) -> tuple:
    # The assignment's order: fewest Severe miles, fewest High miles, lowest
    # average risk, shortest time. "No Travel" is worse than Severe, so it is
    # compared first.
    return (r["no_travel_miles"], r["severe_miles"], r["high_miles"], r["average_risk"], r["duration_hours"])


def _why(best: dict, others: list[dict]) -> list[str]:
    reasons = []
    for other in others:
        name = other["name"]
        if best["no_travel_miles"] != other["no_travel_miles"]:
            reasons.append(f"{other['no_travel_miles'] - best['no_travel_miles']:.0f} fewer No Travel miles than {name}.")
        elif best["severe_miles"] != other["severe_miles"]:
            reasons.append(f"{other['severe_miles'] - best['severe_miles']:.0f} fewer Severe miles than {name}.")
        elif best["high_miles"] != other["high_miles"]:
            reasons.append(f"{other['high_miles'] - best['high_miles']:.0f} fewer High-risk miles than {name}.")
        elif best["average_risk"] != other["average_risk"]:
            reasons.append(f"Lower average risk than {name} ({best['average_risk']:.2f} vs {other['average_risk']:.2f}).")
        else:
            minutes = (other["duration_hours"] - best["duration_hours"]) * 60
            reasons.append(f"Same weather risk as {name}, and {minutes:.0f} minutes faster.")
    return reasons


def plan(origin: dict, destination: dict, departure: datetime, load_lbs: float, interval: int) -> dict:
    raw = fetch_routes((origin["lat"], origin["lon"]), (destination["lat"], destination["lon"]), wanted=3)
    longest_hours = max(r.duration_hours for r in raw)
    longest_miles = max(r.distance_miles for r in raw)

    start_hour = floor_hour(departure)
    hours = min(settings.MAX_FORECAST_HOURS, max(HEATMAP_HOURS, math.ceil(longest_hours) + 2))
    # Forecasts are fetched from the current hour, so they can be shared
    # between searches. `lead` is how many hours from now the trip starts.
    epoch = floor_hour(timezone.now())
    lead = max(0, round((start_hour - epoch).total_seconds() / 3600))

    # Checkpoints and the heatmap share one weather grid, then we ask once.
    step = _grid_step(longest_miles)
    per_route = []
    for route in raw:
        miles, lats, lons = _checkpoints(route, float(interval))
        per_route.append((route, miles, lats, lons))
    heat_cells = _heat_cells(raw, step)
    cp_cells = {_cell(lat, lon, step) for _, _, lats, lons in per_route for lat, lon in zip(lats, lons)}
    all_cells = sorted(cp_cells | set(heat_cells))
    index = {cell: i for i, cell in enumerate(all_cells)}
    weather = _weather_for(all_cells, epoch, lead + hours)
    cp_step = heat_step = step

    def reading(cell, hour):
        i, h = index[cell], lead + min(max(hour, 0), hours - 1)
        return weather["wind"][i][h], weather["gust"][i][h], weather["rain"][i][h], weather["snow"][i][h], weather["temp"][i][h]

    routes = []
    for n, (route, miles, lats, lons) in enumerate(per_route):
        checkpoints, levels = [], []
        for mile, lat, lon in zip(miles, lats, lons):
            eta = departure + timedelta(hours=route.duration_hours * mile / route.distance_miles)
            hour = round((eta - start_hour).total_seconds() / 3600)
            wind, gust, rain, snow, temp = reading(_cell(lat, lon, cp_step), hour)
            a = risk.assess(wind, rain, snow, load_lbs)
            levels.append(a.level)
            checkpoints.append({
                "mile": round(float(mile), 1), "lat": round(float(lat), 5), "lon": round(float(lon), 5),
                "eta": eta.isoformat(), "level": a.level, "label": a.label, "reason": a.reason,
                "wind_mph": round(wind, 1), "gust_mph": round(gust, 1),
                "rain_in_hr": round(rain, 2), "snow_in_hr": round(snow, 2), "temp_f": round(temp),
                "beyond_forecast": hour >= hours,
            })

        # A stretch between two checkpoints takes the worse of its two ends.
        seg_miles = np.diff(miles)
        seg_levels = np.maximum(levels[:-1], levels[1:])
        by_level = [float(seg_miles[seg_levels == lvl].sum()) for lvl in range(5)]
        routes.append({
            "id": n,
            "name": route.name or f"Route {n + 1}",
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_hours, 2),
            "arrival": (departure + timedelta(hours=route.duration_hours)).isoformat(),
            "geometry": _simplify(route.points, settings.MAX_ROUTE_POINTS),
            "checkpoints": checkpoints,
            "miles_by_level": {risk.LEVEL_NAMES[lvl]: round(by_level[lvl], 1) for lvl in range(5)},
            "no_travel_miles": round(by_level[risk.NO_TRAVEL], 1),
            "severe_miles": round(by_level[risk.SEVERE], 1),
            "high_miles": round(by_level[risk.HIGH], 1),
            "average_risk": round(float((seg_miles * seg_levels).sum() / seg_miles.sum()), 3),
            "max_level": int(max(levels)),
            "max_label": risk.LEVEL_NAMES[int(max(levels))],
        })

    # Give routes without a road name a letter, so the cards read well.
    for r in routes:
        r["name"] = f"Route {'ABC'[r['id']]}" + (f" via {r['name']}" if not r["name"].startswith("Route ") else "")

    ranked = sorted(routes, key=_rank_key)
    for position, r in enumerate(ranked, start=1):
        r["rank"] = position
        r["recommended"] = position == 1
    best = ranked[0]
    warning = None
    if best["no_travel_miles"] > 0:
        warning = "Every route crosses No Travel conditions at this departure time. Consider leaving later."

    # Heatmap: one risk digit per hour for each grid cell.
    heat_levels = []
    for cell in heat_cells:
        i = index[cell]
        heat_levels.append("".join(
            str(risk.assess(weather["wind"][i][h], weather["rain"][i][h], weather["snow"][i][h], load_lbs).level)
            for h in range(lead, lead + HEATMAP_HOURS)
        ))

    return {
        "origin": origin,
        "destination": destination,
        "departure": departure.isoformat(),
        "load_lbs": load_lbs,
        "interval_miles": interval,
        "routes": sorted(routes, key=lambda r: r["id"]),
        "recommendation": {
            "route_id": best["id"],
            "name": best["name"],
            "reasons": _why(best, ranked[1:]) or ["It is the only route found."],
            "warning": warning,
        },
        "heatmap": {
            "start": start_hour.isoformat(),
            "hours": HEATMAP_HOURS,
            "grid_degrees": heat_step,
            "points": [[lat, lon] for lat, lon in heat_cells],
            "levels": heat_levels,
        },
        "meta": {
            "routes_found": len(routes),
            "weather_cells": len(all_cells),
            "weather_requests": weather["calls"],
            "weather_cells_fetched": weather["fetched_cells"],
            "grid_degrees": step,
            "forecast_hours": hours,
        },
    }
