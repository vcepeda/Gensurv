# COGDAT FastQC/QC automation — closure summary

**Status: closed, 2026-12-10.** COGDAT is frozen/archived — the user
confirmed directly that no new uploads are expected. Every COGDAT fastq
file that will ever exist in this system has already been processed. This
doc is the final record of what was built and decided, not a pointer to
ongoing work.

## What was built

- `queue_cogdat_fastqc` (management command): finds COGDAT fastq files with
  no finished/in-flight `AnalysisResult`, submits a Slurm array job running
  FastQC on each (one task per file), chunked to stay under Slurm's
  `MaxArraySize=1001`, with a `--concurrency` throttle. Dry-run by default.
- `record_cogdat_fastqc_result`: called by each Slurm array task
  (`cogdat_fastqc_task.sh`) to write the outcome (`finished`/`error`) back
  onto the sample's `AnalysisResult` row.
- A fix to `SubmissionResultsDashboardAPIView`'s COGDAT branch: fastq uploads
  are named by raw ENA run accession (e.g. `ERR11500644.fastq.gz`), not by
  the `CogdatSampleId` roster's own `sample_id` format — added an
  ENA-accession-indexed fallback match.
- `docs/cogdat-fastqc.service` / `.timer`: systemd unit templates for
  recurring automatic queueing. **Written but intentionally never
  installed** — with COGDAT frozen there's nothing new to catch, so a
  recurring timer would just be an unused moving part.

All of the above is merged into `main` (`feature/cogdat-fastqc-automation`,
`feature/cogdat-fastqc-dashboard-results`).

## Server-safety validation (before the real run)

Investigated Slurm limits on this host before queueing the real backlog,
prompted by the user's concern about the shared production host (same
machine runs the live site; single-node Slurm "cluster", no cgroup
enforcement, `TaskPlugin=task/none`). Found `MaxArraySize=1001` (fixed by
chunking) and ran a stepped concurrency stress test on fresh, untouched
slices of real COGDAT files, monitoring host load and live site response
time throughout:

| Concurrency | Files | Peak load (1-min) | Site response |
|---|---|---|---|
| 8 | 50 | ~2.8 | unaffected (~18-40ms baseline) |
| 20 | 50 | ~8.3 | unaffected |
| 40 | 50 | ~39 | unaffected, recovered fully |
| 80 | 50 | ~39.6 (same as 40 — I/O-bound, not core-bound) | unaffected |

No measurable site impact at any tested level. Concurrency 20 was used for
the real full-backlog run as a comfortable, validated choice (not the
practical ceiling, which plateaus around 40).

## Full backlog run result

Ran `queue_cogdat_fastqc --concurrency 20 --apply` (plus earlier individual/
stress-test batches) across the entire COGDAT backlog. Final tally across
**all 1,747** COGDAT fastq files ever uploaded:

- **1,735 finished**
- **12 errors** — all confirmed genuine via Slurm job logs, not automation
  bugs:

  | Submission | Sample | Cause |
  |---|---|---|
  | 31 | `ERR11483177.fastq.gz` | truncated fastq (`SequenceFormatException: Ran out of data mid-entry`) |
  | 32 | `ERR11550703.fastq.gz` | truncated fastq |
  | 36 | `ERR12035170.fastq.gz`, `ERR12035328.fastq.gz` | truncated fastq |
  | 37 | `ERR11502050`, `ERR11505327`, `ERR11517263`, `ERR11866449`, `ERR12015067` | mix of truncated fastq / corrupt gzip stream |
  | 38 | `ERR11896814`, `ERR12014224`, `ERR12014263` | mix of truncated fastq / corrupt gzip (`ZipException: Not in GZIP format`) |

  (`ERR12015067.fastq.gz` happens to exist under both submission 37, where
  it errors, and submission 38, where it succeeds — same filename reused
  across different submissions, tracked as separate rows; not a conflict.)

Confirmed via direct file inspection these are genuine raw Oxford Nanopore
reads (not assemblies): standard fastq structure, per-read UUID in the
header (`@ERR11508729.1 9a1e796d-...`, ONT's own basecaller read-ID format),
variable read lengths (~175bp–11,000bp, mean ~700-900bp) — not Illumina
(fixed-length, 75-300bp).

## Dashboard display — what shipped and why

Went through several iterations before settling:

1. First added a Read QC column with a Pass/Warn/Fail badge based on
   FastQC's 10-module summary. **Wrong call on reflection**: ~all COGDAT
   samples fail the same 4 modules (`Per base sequence quality`, `Per base
   sequence content`, `Per sequence GC content`, `Overrepresented
   sequences`) regardless of real quality, because those checks are tuned
   for short Illumina reads and routinely fail on long ONT reads. Made
   every sample look broken.
2. Tried re-weighting the badge (color by % of modules failing, excluding
   the 4 structurally-expected ones) - a real improvement, but still
   rendering a verdict FastQC isn't the right tool to render for this data.
   Possible specimen type (nasal swabs, unconfirmed - no such field exists
   in the COGDAT metadata) was raised as a second reason low-looking
   numbers don't necessarily mean a problem.
3. **Final decision**: the results page's own pattern elsewhere is
   "lightweight pointer + link out" (lineage/variant shown inline, ENA/
   GISAID as outbound links) — not an in-house analysis verdict. Cut the
   Read QC column down to a plain `QC report` link to the FastQC HTML,
   same spirit as the ENA/GISAID links beside it. No badge, no ratio, no
   claim rendered in-page.

Also fixed a real, pre-existing bug found along the way: the Results list's
`statusLabel()` (`frontend/src/views/ResultsView.vue`) only counted
`"finished"` as a terminal sample status, never `"error"` - so any COGDAT
submission with a genuinely-corrupted file (several exist, see table above)
could never show "Completed," stuck at "In Progress" forever even with
nothing left running. Fixed to treat `error` as terminal too.

This work (badge simplification + the status-label fix) is on
`fix/cogdat-results-status-display`, **not yet merged into `main`** as of
this writing - merge it to make the plain-link dashboard and the
"Completed" status fix live.

## Supplementary: nanoq QC data

Bactopia's own ONT QC step uses `nanoq`, not FastQC, for Nanopore reads
(`AMRGenSurv/modules/local/bactopia/qc/main.nf`) - its defaults
(`ont_minqual=0`, `ont_minlength=1000`) don't even gate on quality score,
only read length. Ran `nanoq -i <file> -s -j` (summary-only, non-destructive)
once across all 1,747 files for reference - same 1,735/12 split as FastQC,
same 12 files failing for the same reason (truncated/corrupt data).

Output: one `<accession>_nanoq.json` per sample, written next to the
existing FastQC output in `/mnt/storage/ahcepev1/Gensurv_data/media/
cogdat_fastqc/submission_<id>/`. **Not wired into the dashboard** - decided
against adding a second QC tool's numbers to the page for the same reason
the FastQC badge was cut: the page doesn't need to render a QC verdict at
all. The data is just sitting there if ever needed later.

## What was deliberately not done

- Systemd timer for new uploads - nothing new will arrive.
- Any UI surfacing of nanoq data - decided unnecessary.
- Automating anything beyond FastQC/nanoq for COGDAT - COGDAT's actual
  genomic analysis (lineage, variant calling) happens externally at
  cogdat.de; GenSurv only ever needed read-level QC for these uploads, per
  the user's own scoping early in this effort.
