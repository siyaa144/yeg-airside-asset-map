"""Print a data quality report in the terminal.

    python manage.py check_quality
    python manage.py check_quality --fail-on-error   # exit code 1 if any errors (for CI)
"""

from django.core.management.base import BaseCommand, CommandError

from assets.quality import ERROR, run_checks, summarize


class Command(BaseCommand):
    help = "Run data quality checks on all assets"

    def add_arguments(self, parser):
        parser.add_argument("--fail-on-error", action="store_true")
        parser.add_argument("--show", type=int, default=5, help="Examples to list per check")

    def handle(self, *args, **options):
        issues = run_checks()
        summary = summarize(issues)
        if not issues:
            self.stdout.write(self.style.SUCCESS("No data quality issues found."))
            return

        for check, info in summary.items():
            self.stdout.write(f"\n[{info['severity'].upper()}] {info['label']}: {info['count']}")
            examples = [i for i in issues if i.check == check][: options["show"]]
            for issue in examples:
                self.stdout.write(f"    {issue.asset.asset_id:<15} {issue.message}")

        errors = sum(1 for i in issues if i.severity == ERROR)
        self.stdout.write(f"\nTotal: {len(issues)} issues ({errors} errors)")
        if options["fail_on_error"] and errors:
            raise CommandError(f"{errors} data quality errors")
