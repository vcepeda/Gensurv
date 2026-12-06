import colorsys
import csv
import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


def build_figure(paths):
    samples = {}
    for path in paths:
        with Path(path).open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not {"sampleID", "pangolin_recent"}.issubset(reader.fieldnames or []):
                raise CommandError("Each export must contain sampleID and pangolin_recent.")
            for number, row in enumerate(reader, start=2):
                sid = (row.get("sampleID") or "").strip()
                try:
                    month = datetime.strptime(sid.rsplit("_", 1)[-1], "%m-%d-%Y").strftime("%Y-%m")
                except ValueError:
                    raise CommandError(f"Invalid collection date at row {number}. Expected MM-DD-YYYY in sampleID.")
                # Supply exports oldest first: newer assignments replace overlapping samples.
                samples[sid] = (month, (row.get("pangolin_recent") or "").strip() or "Unassigned")
    if not samples:
        raise CommandError("No samples found.")
    counts = defaultdict(Counter)
    for month, lineage in samples.values():
        counts[month][lineage] += 1
    grouped = {}
    for month, lineages in sorted(counts.items()):
        if sum(lineages.values()) < 5:
            continue
        grouped[month] = Counter()
        for lineage, count in lineages.items():
            grouped[month][lineage if count >= 5 else "Other"] += count
    if not grouped:
        raise CommandError("No months meet the minimum of five samples.")
    totals = Counter()
    for month in grouped.values():
        totals.update(month)
    lineages = sorted(set(totals) - {"Other"}, key=lambda value: (-totals[value], value))
    if "Other" in totals:
        lineages.append("Other")
    traces = []
    for index, lineage in enumerate(lineages):
        red, green, blue = colorsys.hls_to_rgb((index * 0.618034) % 1, 0.48, 0.55)
        color = "#a8aeb4" if lineage == "Other" else "#{:02x}{:02x}{:02x}".format(int(red*255), int(green*255), int(blue*255))
        traces.append({
            "type": "bar", "name": lineage, "x": list(grouped),
            "y": [values.get(lineage, 0) for values in grouped.values()],
            "marker": {"color": color},
        })
    return {
        "data": traces,
        "layout": {
            "barmode": "stack", "paper_bgcolor": "white", "plot_bgcolor": "white",
            "font": {"color": "#485156"},
            "margin": {"t": 25, "r": 15, "b": 220, "l": 65},
            "xaxis": {"title": {"text": "Collection month"}, "type": "category", "tickangle": -45},
            "yaxis": {"title": {"text": "Samples"}, "rangemode": "tozero", "tickformat": ",d"},
            "legend": {"orientation": "h", "y": -0.3, "x": 0, "title": {"text": "Lineage"}},
        },
        "displayed_samples": sum(totals.values()),
        "displayed_months": len(grouped),
    }


class Command(BaseCommand):
    help = "Build a saved aggregate Plotly snapshot from COGDAT exports; supply files oldest first."

    def add_arguments(self, parser):
        parser.add_argument("--file", action="append", required=True, help="COGDAT CSV export; repeat for multiple exports.")

    def handle(self, *args, **options):
        try:
            figure = build_figure(options["file"])
        except (OSError, csv.Error) as error:
            raise CommandError(str(error))
        target = Path(settings.MEDIA_ROOT) / "statistics" / "cogdat_lineages.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        # Readers see either the previous snapshot or the complete replacement.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                json.dump(figure, handle, allow_nan=False)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS(
            f"Saved {target}: {figure['displayed_samples']} samples across {figure['displayed_months']} months."
        ))
