from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from routing.services import risk
from routing.services.planner import _rank_key
from routing.services.providers import ProviderError, RawRoute, trim_spur


class RiskRuleTests(SimpleTestCase):
    def test_wind_thresholds(self):
        cases = [(24.9, risk.LOW), (25, risk.MODERATE), (34.9, risk.MODERATE), (35, risk.HIGH),
                 (44.9, risk.HIGH), (45, risk.SEVERE), (54.9, risk.SEVERE), (55, risk.NO_TRAVEL)]
        for mph, level in cases:
            self.assertEqual(risk.wind_level(mph), level, mph)

    def test_rain_thresholds(self):
        cases = [(0.09, risk.LOW), (0.10, risk.MODERATE), (0.25, risk.HIGH), (0.50, risk.SEVERE),
                 (1.00, risk.SEVERE), (1.01, risk.NO_TRAVEL)]
        for inches, level in cases:
            self.assertEqual(risk.rain_level(inches), level, inches)

    def test_snow_thresholds(self):
        cases = [(0.4, risk.LOW), (0.5, risk.MODERATE), (1.0, risk.HIGH), (2.0, risk.SEVERE),
                 (3.0, risk.SEVERE), (3.1, risk.NO_TRAVEL)]
        for inches, level in cases:
            self.assertEqual(risk.snow_level(inches), level, inches)

    def test_load_rule_no_travel_at_55_for_any_load(self):
        self.assertEqual(risk.assess(55, 0, 0, load_lbs=0).level, risk.NO_TRAVEL)

    def test_load_rule_45_to_54_over_30000_lb(self):
        self.assertEqual(risk.assess(50, 0, 0, load_lbs=30_001).level, risk.NO_TRAVEL)
        self.assertEqual(risk.assess(50, 0, 0, load_lbs=30_000).level, risk.SEVERE)

    def test_load_rule_35_to_44_over_40000_lb(self):
        self.assertEqual(risk.assess(40, 0, 0, load_lbs=40_001).level, risk.SEVERE)
        self.assertEqual(risk.assess(40, 0, 0, load_lbs=40_000).level, risk.HIGH)

    def test_worst_condition_wins_and_is_named(self):
        a = risk.assess(wind_mph=10, rain_in=0.3, snow_in=2.5, load_lbs=20_000)
        self.assertEqual(a.level, risk.SEVERE)
        self.assertIn("Snow", a.reason)


class RankingTests(SimpleTestCase):
    def route(self, **kw):
        base = {"no_travel_miles": 0, "severe_miles": 0, "high_miles": 0, "average_risk": 0.5, "duration_hours": 10}
        return base | kw

    def test_order_of_preferences(self):
        fewer_severe = self.route(severe_miles=10, high_miles=200, duration_hours=14)
        more_severe = self.route(severe_miles=20, high_miles=0, duration_hours=9)
        self.assertLess(_rank_key(fewer_severe), _rank_key(more_severe))

        fewer_high = self.route(high_miles=5, average_risk=1.5)
        more_high = self.route(high_miles=50, average_risk=0.2)
        self.assertLess(_rank_key(fewer_high), _rank_key(more_high))

        calmer = self.route(average_risk=0.2, duration_hours=12)
        rougher = self.route(average_risk=0.4, duration_hours=9)
        self.assertLess(_rank_key(calmer), _rank_key(rougher))

        faster = self.route(duration_hours=9)
        slower = self.route(duration_hours=10)
        self.assertLess(_rank_key(faster), _rank_key(slower))

    def test_no_travel_is_worse_than_severe(self):
        self.assertLess(_rank_key(self.route(severe_miles=300)), _rank_key(self.route(no_travel_miles=10)))


class SpurTests(SimpleTestCase):
    def line(self, a, b, n):
        return [(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in range(n)]

    def test_out_and_back_stub_is_removed(self):
        west, junction, east, via = (39.0, -100.0), (39.0, -98.0), (39.0, -96.0), (38.7, -98.0)
        pts = (self.line(west, junction, 200) + self.line(junction, via, 60) + [via]
               + self.line(via, junction, 60) + self.line(junction, east, 200) + [east])
        route = RawRoute(points=pts, distance_miles=260.0, duration_hours=4.0, name="")
        trimmed = trim_spur(route, via)
        # About 41 of the 257 straight-line miles were the stub.
        self.assertAlmostEqual(trimmed.distance_miles, 260 * (215.3 / 256.7), delta=3)
        self.assertLess(trimmed.duration_hours, 3.5)
        self.assertGreater(min(lat for lat, _ in trimmed.points), 38.95)  # the dip south is gone
        self.assertEqual(trimmed.points[0], pts[0])
        self.assertEqual(trimmed.points[-1], pts[-1])

    def test_route_without_a_stub_is_unchanged(self):
        pts = self.line((39.0, -100.0), (38.5, -98.0), 200) + self.line((38.5, -98.0), (39.0, -96.0), 200)
        route = RawRoute(points=pts, distance_miles=230.0, duration_hours=3.5, name="")
        self.assertEqual(trim_spur(route, (38.5, -98.0)), route)


@override_settings(FAKE_PROVIDERS=True)
class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_cities", verbosity=0)

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.body = {
            "origin": "Denver, CO", "destination": "Kansas City, MO",
            "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
            "load_lbs": 42000, "interval_miles": 25,
        }

    def test_plan_returns_three_routes_with_one_recommended(self):
        r = self.client.post("/api/plan/", self.body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual(len(data["routes"]), 3)
        self.assertEqual(sum(route["recommended"] for route in data["routes"]), 1)
        best = next(route for route in data["routes"] if route["recommended"])
        self.assertEqual(best["id"], data["recommendation"]["route_id"])
        self.assertEqual(best["rank"], 1)
        self.assertTrue(data["recommendation"]["reasons"])

    def test_checkpoints_follow_the_interval_and_etas_increase(self):
        for interval in (10, 25, 50):
            cache.clear()
            data = self.client.post("/api/plan/", self.body | {"interval_miles": interval}, format="json").json()
            for route in data["routes"]:
                cps = route["checkpoints"]
                self.assertEqual(cps[0]["mile"], 0)
                self.assertAlmostEqual(cps[-1]["mile"], route["distance_miles"], delta=0.2)
                self.assertEqual(cps[1]["mile"], interval)
                self.assertEqual([c["eta"] for c in cps], sorted(c["eta"] for c in cps))
                # Miles in each risk band add up to the trip.
                self.assertAlmostEqual(sum(route["miles_by_level"].values()), route["distance_miles"], delta=0.5)

    def test_heatmap_has_49_hours_per_cell(self):
        heat = self.client.post("/api/plan/", self.body, format="json").json()["heatmap"]
        self.assertEqual(heat["hours"], 49)
        self.assertEqual(len(heat["points"]), len(heat["levels"]))
        self.assertTrue(all(len(levels) == 49 and set(levels) <= set("01234") for levels in heat["levels"]))

    def test_heavier_load_is_never_safer(self):
        light = self.client.post("/api/plan/", self.body | {"load_lbs": 10000}, format="json").json()
        cache.clear()
        heavy = self.client.post("/api/plan/", self.body | {"load_lbs": 45000}, format="json").json()
        for a, b in zip(light["routes"], heavy["routes"]):
            self.assertLessEqual(a["average_risk"], b["average_risk"])

    def test_bad_input(self):
        r = self.client.post("/api/plan/", self.body | {"origin": "Atlantis"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/plan/", self.body | {"interval_miles": 30}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/plan/", self.body | {"departure": "2020-01-01T00:00:00Z"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/plan/", self.body | {"destination": "Denver, CO"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_provider_failure_is_a_502(self):
        with patch("routing.services.planner.fetch_routes", side_effect=ProviderError("down")):
            r = self.client.post("/api/plan/", self.body, format="json")
        self.assertEqual(r.status_code, 502)

    def test_city_search(self):
        r = self.client.get("/api/cities/", {"q": "Kansas City, M"})
        self.assertEqual(r.json()["results"], ["Kansas City, MO"])
