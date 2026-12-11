import json
import re
from functools import lru_cache
from pathlib import Path


# Alias source: https://github.com/cov-lineages/pango-designation
# WHO names: https://www.who.int/activities/tracking-SARS-CoV-2-variants
VARIANT_ROOTS = {
    "B.1.1.7": "Alpha",
    "B.1.351": "Beta",
    "P.1": "Gamma",
    "B.1.617.2": "Delta",
    "B.1.1.529": "Omicron",
}


@lru_cache(maxsize=1)
def _aliases():
    path = Path(__file__).resolve().parent.parent / "config" / "pango_alias_key.json"
    return json.loads(path.read_text(encoding="utf-8"))


def variant_for_lineage(lineage, visited=frozenset()):
    lineage = (lineage or "").strip().upper()
    if not re.fullmatch(r"[A-Z]+(?:\.[0-9]+)*", lineage) or lineage in visited:
        return ""
    for root, name in VARIANT_ROOTS.items():
        if lineage == root or lineage.startswith(root + "."):
            return name
    prefix, _, suffix = lineage.partition(".")
    parent = _aliases().get(prefix)
    visited = visited | {lineage}
    if isinstance(parent, list):
        # A recombinant receives a family name only when all parents agree.
        names = {variant_for_lineage(value.rstrip("*"), visited) for value in parent}
        return names.pop() if len(names) == 1 else ""
    if parent:
        expanded = parent + ("." + suffix if suffix else "")
        return variant_for_lineage(expanded, visited)
    return ""
