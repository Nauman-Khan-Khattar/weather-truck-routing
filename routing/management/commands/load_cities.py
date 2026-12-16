"""Load the bundled US cities file. Run once: python manage.py load_cities"""
import csv
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from routing.models import City
from routing.services.geo import normalise_city


class Command(BaseCommand):
    help = "Load US cities from data/us_cities.csv"

    def handle(self, *args, **opts):
        grouped = defaultdict(list)
        with open(Path(settings.BASE_DIR) / "data" / "us_cities.csv", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                key = (normalise_city(row["CITY"]), row["STATE_CODE"].strip().upper())
                grouped[key].append((row["CITY"].strip(), float(row["LATITUDE"]), float(row["LONGITUDE"])))
        City.objects.all().delete()
        City.objects.bulk_create(
            [
                City(
                    name=name, state=state, display=rows[0][0],
                    lat=sum(r[1] for r in rows) / len(rows), lon=sum(r[2] for r in rows) / len(rows),
                )
                for (name, state), rows in grouped.items()
            ],
            batch_size=2000,
        )
        if opts.get("verbosity", 1):
            self.stdout.write(self.style.SUCCESS(f"Loaded {len(grouped)} cities."))
