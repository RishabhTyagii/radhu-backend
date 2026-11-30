from django.core.management.base import BaseCommand
from django.db import transaction
from stock.models import DailyEntry


class Command(BaseCommand):
    help = (
        "Rearrange historical Auto Tyre production entries: "
        "map old Packing (quantity) -> A (production_tyre), "
        "keeping all_curing, second_grade (B), third_grade (C), lose_tyre (Loose), and quantity (Total Packing) intact."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Actually write changes to the database. Without --apply, runs as a dry-run.",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        qs = DailyEntry.objects.filter(entry_type="production").order_by("date", "id")
        total = qs.count()
        to_update = []

        for entry in qs:
            if entry.production_tyre != entry.quantity:
                to_update.append((entry, entry.production_tyre, entry.quantity))

        self.stdout.write(f"Total production entries scanned: {total}")
        self.stdout.write(f"Entries where A (production_tyre) != Packing (quantity): {len(to_update)}")

        for entry, old_a, new_a in to_update[:15]:
            self.stdout.write(
                f"  ID={entry.id} | {entry.date} | {entry.tyre_item} | "
                f"Curing={entry.all_curing} | A: {old_a} -> {new_a} | "
                f"B={entry.second_grade} | C={entry.third_grade} | "
                f"Loose={entry.lose_tyre} | TotalPacking={entry.quantity}"
            )

        if len(to_update) > 15:
            self.stdout.write(f"  ... and {len(to_update) - 15} more rows.")

        if not apply_changes:
            self.stdout.write(self.style.WARNING("DRY RUN ONLY — no database changes written. Pass --apply to execute."))
            return

        with transaction.atomic():
            for entry, _, new_a in to_update:
                entry.production_tyre = new_a
                entry.save(update_fields=["production_tyre"])

        self.stdout.write(self.style.SUCCESS(f"Successfully updated {len(to_update)} production entries."))
