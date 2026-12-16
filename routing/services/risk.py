"""Weather risk rules from the assignment, in one place.

Levels are ordered numbers so they can be compared and averaged:
0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel.
"""
from dataclasses import dataclass

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]

# Lower bound of each level above Low. A reading on a boundary takes the
# higher level, e.g. exactly 25 mph is Moderate, as the table's "25-34" says.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_PER_HR = (0.10, 0.25, 0.50)   # No Travel is strictly above 1.00
SNOW_IN_PER_HR = (0.5, 1.0, 2.0)      # No Travel is strictly above 3.0
RAIN_NO_TRAVEL_ABOVE = 1.00
SNOW_NO_TRAVEL_ABOVE = 3.0


def wind_level(mph: float) -> int:
    return sum(mph >= bound for bound in WIND_MPH)


def rain_level(inches_per_hour: float) -> int:
    if inches_per_hour > RAIN_NO_TRAVEL_ABOVE:
        return NO_TRAVEL
    return sum(inches_per_hour >= bound for bound in RAIN_IN_PER_HR)


def snow_level(inches_per_hour: float) -> int:
    if inches_per_hour > SNOW_NO_TRAVEL_ABOVE:
        return NO_TRAVEL
    return sum(inches_per_hour >= bound for bound in SNOW_IN_PER_HR)


@dataclass(frozen=True)
class Assessment:
    level: int
    wind: int
    rain: int
    snow: int
    reason: str

    @property
    def label(self) -> str:
        return LEVEL_NAMES[self.level]


def assess(wind_mph: float, rain_in: float, snow_in: float, load_lbs: float) -> Assessment:
    """Classify one place at one hour for a truck carrying `load_lbs`."""
    wind, rain, snow = wind_level(wind_mph), rain_level(rain_in), snow_level(snow_in)

    # Load rules: a heavy load makes strong wind more dangerous.
    wind_with_load, load_note = wind, ""
    if 45 <= wind_mph < 55 and load_lbs > 30_000:
        wind_with_load, load_note = NO_TRAVEL, " with a load over 30,000 lb"
    elif 35 <= wind_mph < 45 and load_lbs > 40_000:
        wind_with_load, load_note = SEVERE, " with a load over 40,000 lb"

    level = max(wind_with_load, rain, snow)
    if level == LOW:
        reason = "Calm conditions"
    elif level == wind_with_load and wind_with_load >= max(rain, snow):
        reason = f"Wind {wind_mph:.0f} mph{load_note}"
    elif level == snow and snow >= rain:
        reason = f"Snow {snow_in:.2f} in/hr"
    else:
        reason = f"Rain {rain_in:.2f} in/hr"
    return Assessment(level=level, wind=wind_with_load, rain=rain, snow=snow, reason=reason)
