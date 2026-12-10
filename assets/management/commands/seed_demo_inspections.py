"""Fill in SIMULATED condition / inspection data so the inspection features can be demoed.

OpenStreetMap has no inspection records, so without this every asset is "never
inspected". Every asset this command touches gets ``attributes["demo_inspection"] = True``
so simulated values can always be told apart from real ones, and `--clear` removes them.

    python manage.py seed_demo_inspections            # seed (repeatable: fixed random seed)
    python manage.py seed_demo_inspections --clear    # remove simulated values
"""

import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand

from assets.models import Asset, Condition, Source


class Command(BaseCommand):
    help = "Add simulated condition/inspection values to OSM assets (clearly flagged)"

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=2401)
        parser.add_argument("--clear", action="store_true")

    def handle(self, *args, **options):
        assets = Asset.objects.filter(source=Source.OSM)

        if options["clear"]:
            cleared = 0
            for asset in assets:
                if asset.attributes.pop("demo_inspection", None):
                    asset.condition = Condition.UNKNOWN
                    asset.last_inspected = None
                    asset.save()
                    cleared += 1
            self.stdout.write(self.style.SUCCESS(f"Cleared simulated data from {cleared} assets"))
            return

        rng = random.Random(options["seed"])
        today = date.today()
        seeded = 0
        for asset in assets:
            if rng.random() < 0.2:  # ~20% stay "never inspected"
                continue
            asset.condition = rng.choices(
                [Condition.GOOD, Condition.FAIR, Condition.POOR], weights=[6, 3, 1]
            )[0]
            # Mostly within the last year, some overdue (up to ~2.5 years ago)
            asset.last_inspected = today - timedelta(days=rng.randint(5, 900))
            asset.attributes["demo_inspection"] = True
            asset.save()
            seeded += 1
        self.stdout.write(
            self.style.SUCCESS(f"Seeded SIMULATED inspection data on {seeded} assets")
        )
