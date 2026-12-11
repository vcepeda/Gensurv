"""
Reads the FastQC output written by cogdat_fastqc_task.sh (queue_cogdat_fastqc)
for one COGDAT sample, so the results dashboard can show read QC alongside
the lineage/GISAID/ENA data that already comes from the CogdatSampleId roster.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from django.conf import settings

_READ_SUFFIX = (".fastq.gz", ".fq.gz", ".fastq", ".fq")


def _fastqc_base_name(sample_id: str) -> str:
    for suffix in _READ_SUFFIX:
        if sample_id.lower().endswith(suffix):
            return sample_id[: -len(suffix)]
    return sample_id


def _media_relative_url(path: Path) -> str | None:
    try:
        relative = path.resolve().relative_to(Path(settings.MEDIA_ROOT).resolve())
    except ValueError:
        return None
    return settings.MEDIA_URL + str(relative)


def _parse_summary(summary_text: str) -> dict:
    pass_count = warn_count = fail_count = 0
    for line in summary_text.splitlines():
        flag = line.split("\t", 1)[0].strip().upper() if line else ""
        if flag == "PASS":
            pass_count += 1
        elif flag == "WARN":
            warn_count += 1
        elif flag == "FAIL":
            fail_count += 1
    overall = "fail" if fail_count else "warn" if warn_count else "pass"
    return {"overall": overall, "modules_pass": pass_count, "modules_warn": warn_count, "modules_fail": fail_count}


def _parse_basic_statistics(data_text: str) -> dict:
    stats = {}
    in_basic_stats = False
    for line in data_text.splitlines():
        if line.startswith(">>Basic Statistics"):
            in_basic_stats = True
            continue
        if line.startswith(">>END_MODULE"):
            if in_basic_stats:
                break
            continue
        if in_basic_stats and line.startswith("#"):
            continue
        if in_basic_stats and "\t" in line:
            key, value = line.split("\t", 1)
            stats[key.strip()] = value.strip()
    return {
        "total_sequences": stats.get("Total Sequences"),
        "percent_gc": stats.get("%GC"),
        "mean_length": stats.get("Mean Length"),
    }


def fastqc_report_url(result_directory: str, sample_id: str) -> str | None:
    """
    Media-relative URL to the FastQC HTML report for one sample, or None if
    it doesn't exist. The results dashboard just links out to this report
    rather than rendering a verdict in-page (FastQC's pass/warn/fail modules
    are tuned for short Illumina reads and are misleading for COGDAT's
    long-read data - see fastqc_summary_for_sample's module categorization
    if that ever needs to be shown again).
    """
    base = _fastqc_base_name(sample_id)
    html_path = Path(result_directory) / f"{base}_fastqc.html"
    return _media_relative_url(html_path) if html_path.exists() else None


def fastqc_summary_for_sample(result_directory: str, sample_id: str) -> dict | None:
    """
    Parses the {base}_fastqc.zip FastQC wrote for this sample into a small
    summary dict, plus a media-relative URL to the full HTML report. Returns
    None if the zip is missing or unreadable (e.g. an older/partial run) -
    the caller should treat that the same as "no QC data available yet".
    """
    base = _fastqc_base_name(sample_id)
    result_dir = Path(result_directory)
    zip_path = result_dir / f"{base}_fastqc.zip"
    html_path = result_dir / f"{base}_fastqc.html"

    try:
        with zipfile.ZipFile(zip_path) as zf:
            summary_text = zf.read(f"{base}_fastqc/summary.txt").decode("utf-8", errors="replace")
            data_text = zf.read(f"{base}_fastqc/fastqc_data.txt").decode("utf-8", errors="replace")
    except (FileNotFoundError, KeyError, zipfile.BadZipFile, OSError):
        return None

    summary = _parse_summary(summary_text)
    summary.update(_parse_basic_statistics(data_text))
    summary["report_url"] = _media_relative_url(html_path) if html_path.exists() else None
    return summary
