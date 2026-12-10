#!/bin/bash
# One Slurm array task: run FastQC on a single COGDAT fastq file, then record
# the outcome via record_cogdat_fastqc_result. Submitted by the
# queue_cogdat_fastqc management command - not meant to be run by hand.
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=00:30:00

set -uo pipefail

FASTQC_BIN="/home/ahcepev1/.local/share/mamba/envs/gensurv/bin/fastqc"
PYTHON_BIN="/home/ahcepev1/.local/share/mamba/envs/gensurv/bin/python"
MANAGE_PY="/mnt/storage/ahcepev1/backups/Gensurv/backend/manage.py"
MANIFEST="$1"

LINE=$(sed -n "${SLURM_ARRAY_TASK_ID}p" "$MANIFEST")
if [ -z "$LINE" ]; then
    echo "No manifest line for array task ${SLURM_ARRAY_TASK_ID}" >&2
    exit 1
fi

SUBMISSION_ID=$(printf '%s' "$LINE" | cut -f1)
SAMPLE_ID=$(printf '%s' "$LINE" | cut -f2)
INPUT_PATH=$(printf '%s' "$LINE" | cut -f3)
OUTPUT_DIR=$(printf '%s' "$LINE" | cut -f4)

mkdir -p "$OUTPUT_DIR"

if "$FASTQC_BIN" "$INPUT_PATH" --outdir "$OUTPUT_DIR"; then
    "$PYTHON_BIN" "$MANAGE_PY" record_cogdat_fastqc_result \
        --submission-id "$SUBMISSION_ID" --sample-id "$SAMPLE_ID" \
        --result-dir "$OUTPUT_DIR" --status finished
else
    "$PYTHON_BIN" "$MANAGE_PY" record_cogdat_fastqc_result \
        --submission-id "$SUBMISSION_ID" --sample-id "$SAMPLE_ID" \
        --result-dir "$OUTPUT_DIR" --status error
fi
