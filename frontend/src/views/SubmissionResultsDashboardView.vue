<template>
  <div class="container-fluid py-3">
    <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
      <div>
        <h1 v-if="isCogdat" class="mb-1">Submission #{{ submissionId }} results (COGDAT)</h1>
        <template v-else-if="!loading">
        <h1 class="mb-1">Submission {{ submissionId }} Results Dashboard<span v-if="submissionTypeLabel"> ({{ submissionTypeLabel }})</span></h1>
        <p class="lead mb-1">Explore each sample's pipeline status and results, from Bactopia's own QC summary.</p>
        <p class="mb-1">
          The analysis was done using
          <a href="https://bactopia.io/full-guide" target="_blank" rel="noopener noreferrer">bactopia.io</a>.
        </p>
        <ul class="qc-legend list-unstyled small text-muted mb-0">
          <li><span class="badge text-bg-warning">gold</span> Coverage &ge;100x, Quality &ge;Q30, Read length &ge;95bp, Contigs &lt;100</li>
          <li><span class="badge text-bg-light border">silver</span> Coverage &ge;50x, Quality &ge;Q20, Read length &ge;75bp, Contigs &lt;200</li>
          <li><span class="badge text-bg-secondary">bronze</span> Coverage &ge;20x, Quality &ge;Q12, Read length &ge;49bp, Contigs &lt;500</li>
          <li><span class="badge text-bg-danger">exclude</span> It failed to meet the bronze cutoffs or another rigorous quality control check. Please see the reason for exclusion next to the "exclude" label on the sample.</li>
        </ul>
        <details class="stage-legend small text-muted mt-1">
          <summary>What do Gather / QC / Assembler / ... mean?</summary>
          <ul class="list-unstyled mb-0 mt-1">
            <li v-for="stage in stageOrder" :key="stage">
              <strong>{{ stageLabel(stage) }}:</strong> {{ stageDescription(stage) }}
            </li>
          </ul>
        </details>
        </template>
      </div>
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <div v-else-if="loading" class="text-muted">Loading…</div>

    <section v-else-if="isCogdat" class="card shadow-sm overflow-hidden cogdat-card">
      <h2 class="card-header h6 py-3 mb-0">Samples in submission #{{ submissionId }}</h2>
      <div class="table-responsive">
        <table class="table align-middle mb-0 cogdat-results">
          <thead>
            <tr>
              <th scope="col" class="cogdat-number">#</th>
              <th scope="col" class="cogdat-lineage">Lineage</th>
              <th scope="col">Variant</th>
              <th scope="col">Read QC</th>
              <th scope="col" class="cogdat-external-heading">External IDs</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="sample in samples" :key="sample.sample_number">
              <td>{{ sample.sample_number }}</td>
              <td>{{ sample.lineage || "—" }}</td>
              <td>{{ sample.variant || "—" }}</td>
              <td class="cogdat-fastqc">
                <span
                  v-if="sample.fastqc.status === 'finished'"
                  class="badge rounded-pill"
                  :class="fastqcBadgeClass(sample.fastqc)"
                  :title="`${sample.fastqc.modules_pass} pass / ${sample.fastqc.modules_warn} warn / ${sample.fastqc.modules_fail} fail modules (long-read data routinely fails FastQC's per-base-quality/content checks - that alone isn't a red flag), ${sample.fastqc.total_sequences} reads, ${sample.fastqc.percent_gc}% GC, mean length ${sample.fastqc.mean_length}bp`"
                >{{ sample.fastqc.modules_pass }}/{{ sample.fastqc.modules_pass + sample.fastqc.modules_warn + sample.fastqc.modules_fail }} pass</span>
                <a
                  v-if="sample.fastqc.report_url"
                  :href="sample.fastqc.report_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="ms-1 small"
                >report</a>
                <span
                  v-else-if="sample.fastqc.status === 'error'"
                  class="badge rounded-pill text-bg-danger"
                  :title="sample.fastqc.error_message || 'FastQC failed on this read file.'"
                >Error</span>
                <span v-else class="text-muted small">{{ sample.fastqc.status === 'processing' ? 'Running…' : 'Pending' }}</span>
              </td>
              <td class="cogdat-external">
                <template v-if="sample.ena_accessions.length">
                  <a
                    v-for="accession in sample.ena_accessions"
                    :key="accession"
                    :href="`https://www.ebi.ac.uk/ena/browser/view/${encodeURIComponent(accession)}`"
                    class="cogdat-ena rounded-pill px-2 my-1"
                  >ENA {{ accession }}</a>
                </template>
                <span v-else class="text-muted">Not deposited</span>
                <div v-if="sample.gisaid_id" class="cogdat-gisaid rounded-pill px-2 my-1">
                  <span>GISAID {{ sample.gisaid_id }}</span>
                  <span class="gisaid-info" tabindex="0" aria-label="GISAID access information">
                    ⓘ
                    <span role="tooltip" class="gisaid-tooltip">Results are available on gisaid.org for registered users.</span>
                  </span>
                  <button
                    type="button"
                    class="btn btn-sm py-0"
                    :aria-label="`Copy GISAID ID for sample ${sample.sample_number}`"
                    title="Copy GISAID ID"
                    @click="copyGisaid(sample)"
                  ><i class="bi bi-copy" aria-hidden="true"></i></button>
                </div>
                <div v-else class="text-muted">Not on GISAID</div>
              </td>
            </tr>
            <tr v-if="!samples.length">
              <td colspan="5" class="text-center text-muted">No samples available.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div role="status" class="visually-hidden">{{ copyStatus }}</div>
    </section>

    <template v-else>
      <div class="card mb-3 shadow-sm">
        <div class="card-body">
          <div class="row text-center g-3">
            <div class="col-6 col-md-3">
              <div class="fw-bold fs-4">{{ summary.total }}</div>
              <div class="text-muted">Total samples</div>
            </div>
            <div class="col-6 col-md-3">
              <div class="fw-bold fs-4 text-success">{{ summary.succeeded }}</div>
              <div class="text-muted">Successful</div>
            </div>
            <div class="col-6 col-md-3">
              <div class="fw-bold fs-4 text-danger">{{ summary.failed }}</div>
              <div class="text-muted">Failed</div>
            </div>
            <div class="col-6 col-md-3">
              <div class="fw-bold fs-4 text-secondary">{{ summary.pending }}</div>
              <div class="text-muted">Pending</div>
            </div>
          </div>
        </div>
      </div>

      <div class="table-responsive">
        <table class="table table-bordered align-middle">
          <thead class="table-light">
            <tr>
              <th class="expand-column"><span class="visually-hidden">Expand</span></th>
              <th>Sample ID</th>
              <th>Species</th>
              <th>Sequencing Technology</th>
              <th v-for="stage in stageOrder" :key="stage">{{ stageLabel(stage) }}</th>
              <th>Status</th>
              <th>Tree</th>
              <th>ZIP</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="sample in samples" :key="sample.sample_id">
            <tr :class="{ 'table-active': isSampleExpanded(sample.sample_id) }">
              <td class="text-center">
                <button
                  class="btn btn-sm btn-link p-0 expand-button"
                  type="button"
                  :aria-expanded="isSampleExpanded(sample.sample_id) ? 'true' : 'false'"
                  :aria-label="`${isSampleExpanded(sample.sample_id) ? 'Collapse' : 'Expand'} ${sample.sample_id} analyses`"
                  @click="toggleSample(sample.sample_id)"
                >
                  {{ isSampleExpanded(sample.sample_id) ? "▾" : "▸" }}
                </button>
              </td>
              <td>
                <a :href="`/dashboard#submission-${submissionId}`" title="View submission in Dashboard">
                  {{ sample.sample_id }}
                </a>
              </td>
              <td>{{ sample.species || "—" }}</td>
              <td>{{ sample.sequencing_technology || "—" }}</td>
              <td v-for="stage in stageOrder" :key="stage" class="text-center merlin-cell">
                <template v-if="stage === 'merlin'">
                  <div v-if="sample.stages.merlin?.tools?.length" class="merlin-tools">
                    <RouterLink
                      v-for="t in sample.stages.merlin.tools"
                      :key="t.name"
                      :to="sampleResultsRoute(sample.sample_id, t.path)"
                      class="badge text-bg-light border text-dark text-decoration-none"
                      title="Jump to this tool's results"
                    >
                      {{ t.name }}
                    </RouterLink>
                  </div>
                  <span v-else class="text-muted">&mdash;</span>
                </template>
                <template v-else>
                  <RouterLink
                    v-if="sample.stages[stage]?.available"
                    :to="sampleResultsRoute(sample.sample_id, sample.stages[stage].path)"
                    class="badge text-bg-light border text-dark text-decoration-none"
                    title="Jump to this stage's results"
                  >
                    {{ sample.stages[stage].tool || "✓" }}
                  </RouterLink>
                  <span v-else class="text-muted">&mdash;</span>
                </template>
              </td>

              
              <td>
                <span
                  v-if="sample.rank"
                  class="badge"
                  :class="rankBadgeClass(sample.rank)"
                  :title="sample.reason || ''"
                >
                  {{ sample.rank }}
                </span>
                <span v-else class="badge text-bg-secondary">pending</span>
                <div v-if="sample.rank === 'exclude' && sample.reason" class="small text-danger mt-1">
                  {{ sample.reason }}
                </div>
              </td>
              <td class="text-center">
                <RouterLink
                  :to="sampleResultsRoute(sample.sample_id)"
                  title="Browse this sample's full result tree"
                >
                  <i class="fas fa-sitemap"></i>
                </RouterLink>
              </td>
              <td class="text-center">
                <a
                  v-if="sample.download?.available"
                  :href="downloadUrl(sample.sample_id, sample.download.filename)"
                  title="Download zipped results"
                >
                  <i class="fas fa-download"></i>
                </a>
                <span v-else class="text-muted small" :title="`Not generated yet: ${sample.download?.filename}`">
                  {{ sample.download?.filename }}
                </span>
              </td>
            </tr>
            <tr v-if="isSampleExpanded(sample.sample_id)" class="analysis-detail-row">
              <td :colspan="stageOrder.length + 7">
                <div class="analysis-panel">
                  <div v-if="analysisState[sample.sample_id]?.loading" class="text-muted py-2">Loading analyses…</div>
                  <div v-else-if="analysisState[sample.sample_id]?.error" class="alert alert-danger mb-0">
                    {{ analysisState[sample.sample_id].error }}
                  </div>
                  <div v-else class="analysis-list">
                    <section
                      v-for="analysis in analysisState[sample.sample_id]?.analyses || []"
                      :key="analysis.key"
                      class="analysis-section"
                    >
                      <button
                        class="analysis-heading"
                        type="button"
                        :aria-expanded="isAnalysisExpanded(sample.sample_id, analysis.key) ? 'true' : 'false'"
                        @click="toggleAnalysis(sample.sample_id, analysis.key)"
                      >
                        <span class="analysis-caret">{{ isAnalysisExpanded(sample.sample_id, analysis.key) ? "▾" : "▸" }}</span>
                        <strong>{{ analysis.title }}</strong>
                        <code>{{ analysis.folder }}</code>
                        <span class="ms-auto text-muted small">
                          {{ analysis.status === "not_run" ? "Not run" : `${analysis.rows.length} result row${analysis.rows.length === 1 ? "" : "s"}` }}
                        </span>
                      </button>
                      <div v-if="isAnalysisExpanded(sample.sample_id, analysis.key)" class="analysis-body">
                        <p v-if="analysis.status === 'not_run'" class="text-muted fst-italic mb-0">Not run</p>
                        <p v-else-if="!analysis.rows.length" class="text-muted mb-0">No matching results.</p>
                        <div v-else class="analysis-table-scroll">
                          <table class="table table-sm mb-0 analysis-table">
                            <thead><tr><th v-for="column in analysis.columns" :key="column">{{ column }}</th></tr></thead>
                            <tbody>
                              <tr v-for="(row, rowIndex) in analysis.rows" :key="rowIndex">
                                <td v-for="(value, columnIndex) in row" :key="columnIndex">{{ value || "—" }}</td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </div>
                    </section>
                  </div>
                </div>
              </td>
            </tr>
            </template>
            <tr v-if="!samples.length">
              <td :colspan="stageOrder.length + 7" class="text-center text-muted">
                No samples found for this submission yet.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from "vue";
import { useRoute } from "vue-router";
import apiClient from "@/api/client";

const STAGE_LABELS = {
  gather: "Gather",
  qc: "QC",
  gtdbtk: "GTDB-Tk",
  assembler: "Assembler",
  annotator: "Annotator",
  sketcher: "Sketcher",
  snippy_st: "Snippy",
  mlst: "MLST",
  plasmid_mge: "Plasmid MGE",
};

const RANK_BADGE_CLASSES = {
  gold: "text-bg-warning",
  silver: "text-bg-light border",
  bronze: "text-bg-secondary",
  exclude: "text-bg-danger",
};

// Kept in sync with STAGE_DESCRIPTIONS in ResultTreeNode.vue
const STAGE_DESCRIPTIONS = {
  gather: "Collects all the raw sequencing data in one place, downloading samples from ENA/SRA or NCBI as needed.",
  qc: "Performs quality control on the raw reads, assessing and filtering out poor-quality data.",
  gtdbtk: "Assigns a standardized bacterial species classification.",
  assembler: "Assembles the quality-controlled reads into contigs.",
  annotator: "Annotates the assembled contigs, identifying genes, proteins, rRNA, and tRNA.",
  sketcher: "Creates genomic sketches of the contigs and queries reference databases for rapid taxonomic classification.",
  snippy_st: "Compares related isolates using core-genome variants.",
  mlst: "Determines the sequence type of the assembly by scanning it against PubMLST typing schemes.",
  plasmid_mge: "Reports resistance genes found on plasmids and mobile genetic elements.",
};

const route = useRoute();
const submissionId = computed(() => Number(route.params.submissionId));
const submissionType = ref("");
const isCogdat = computed(() => submissionType.value === "cogdat");
const copyStatus = ref("");

// Colored by how many of FastQC's 10 modules actually failed, not just
// whether any did - long-read (ONT/Nanopore) data routinely fails FastQC's
// per-base-quality/content/GC checks regardless of real quality (they're
// tuned for short Illumina reads), so "overall: fail" on its own made every
// COGDAT sample look broken. A minority of failing modules reads as a
// caution, not an alarm.
function fastqcBadgeClass(fastqc) {
  const total = fastqc.modules_pass + fastqc.modules_warn + fastqc.modules_fail;
  if (!total || fastqc.modules_fail === 0 && fastqc.modules_warn === 0) return "text-bg-success";
  if (fastqc.modules_fail / total > 0.5) return "text-bg-danger";
  return "text-bg-warning";
}

async function copyGisaid(sample) {
  try {
    await navigator.clipboard.writeText(sample.gisaid_id);
    copyStatus.value = `Copied GISAID ID for sample ${sample.sample_number}.`;
  } catch {
    copyStatus.value = "Could not copy. Select the GISAID ID and copy it manually.";
  }
}
const submissionTypeLabel = computed(() => ({
  gensurv: "Gensurv",
  bacteria: "Gensurv",
  "num-sar_norovirus": "NUM-SAR",
  "num-sar_bacteria": "NUM-SAR",
  "num-sar_virus": "NUM-SAR",
  cogdat: "COGDAT",
}[submissionType.value] || submissionType.value));

const loading = ref(false);
const error = ref("");
const stageOrder = ref([]);
const samples = ref([]);
const summary = ref({ total: 0, succeeded: 0, failed: 0, pending: 0 });
const expandedMerlin = ref({});
const expandedSamples = ref({});
const analysisState = ref({});
const expandedAnalyses = ref({});

function isSampleExpanded(sampleId) {
  return !!expandedSamples.value[sampleId];
}

async function toggleSample(sampleId) {
  expandedSamples.value = { ...expandedSamples.value, [sampleId]: !isSampleExpanded(sampleId) };
  if (expandedSamples.value[sampleId] && !analysisState.value[sampleId]) {
    await fetchAnalyses(sampleId);
  }
}

async function fetchAnalyses(sampleId) {
  analysisState.value = { ...analysisState.value, [sampleId]: { loading: true, error: "", analyses: [] } };
  try {
    const res = await apiClient.get(
      `/api/submissions/${submissionId.value}/samples/${encodeURIComponent(sampleId)}/analyses/`
    );
    analysisState.value = {
      ...analysisState.value,
      [sampleId]: { loading: false, error: "", analyses: res.data?.analyses || [] },
    };
  } catch (e) {
    analysisState.value = {
      ...analysisState.value,
      [sampleId]: { loading: false, error: e?.response?.data?.detail || "Failed to load analyses.", analyses: [] },
    };
  }
}

function analysisExpansionKey(sampleId, analysisKey) {
  return `${sampleId}::${analysisKey}`;
}

function isAnalysisExpanded(sampleId, analysisKey) {
  return !!expandedAnalyses.value[analysisExpansionKey(sampleId, analysisKey)];
}

function toggleAnalysis(sampleId, analysisKey) {
  const key = analysisExpansionKey(sampleId, analysisKey);
  expandedAnalyses.value = { ...expandedAnalyses.value, [key]: !expandedAnalyses.value[key] };
}

function isMerlinExpanded(sampleId) {
  return !!expandedMerlin.value[sampleId];
}

function toggleMerlin(sampleId) {
  expandedMerlin.value = {
    ...expandedMerlin.value,
    [sampleId]: !expandedMerlin.value[sampleId],
  };
}

function stageLabel(stage) {
  return STAGE_LABELS[stage] || stage;
}

function stageDescription(stage) {
  return STAGE_DESCRIPTIONS[stage] || "";
}

function rankBadgeClass(rank) {
  return RANK_BADGE_CLASSES[rank] || "text-bg-secondary";
}

function sampleResultsRoute(sampleId, highlightPath) {
  return {
    name: "submission_sample_result_files",
    params: { submissionId: submissionId.value, sampleId },
    query: highlightPath ? { highlight: highlightPath } : undefined,
  };
}

function downloadUrl(sampleId, filename) {
  const params = new URLSearchParams({ path: filename });
  return `/api/submissions/${submissionId.value}/samples/${encodeURIComponent(sampleId)}/result-file/?${params.toString()}`;
}

async function fetchDashboard() {
  loading.value = true;
  error.value = "";

  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/results/dashboard/`);
    submissionType.value = res.data?.submission_type || "";
    stageOrder.value = res.data?.stage_order || [];
    samples.value = res.data?.samples || [];
    summary.value = {
      total: res.data?.total || 0,
      succeeded: res.data?.succeeded || 0,
      failed: res.data?.failed || 0,
      pending: res.data?.pending || 0,
    };
  } catch (e) {
    error.value = e?.response?.data?.detail || "Failed to load results dashboard.";
  } finally {
    loading.value = false;
  }
}

onMounted(fetchDashboard);
</script>

<style scoped>
.cogdat-card {
  max-width: 1296px;
  margin-inline: auto;
  border-color: #dfe6ee;
  border-radius: 0.9rem;
}

.cogdat-card .card-header {
  background: #f8fafc;
  border-bottom-color: #e4eaf1;
}

.cogdat-results th {
  background: var(--num-slate);
  color: white;
  font-size: 0.85rem;
  font-weight: 600;
}

.cogdat-results .cogdat-number { width: 10%; }
.cogdat-results .cogdat-lineage { width: 25%; }
.cogdat-results td {
  padding-block: 0.55rem;
  border-color: #edf1f5;
}

.cogdat-results .cogdat-external {
  background: color-mix(in srgb, var(--num-aqua) 6%, white);
}

.cogdat-ena {
  display: table;
  background: color-mix(in srgb, var(--num-aqua) 22%, white);
  color: var(--num-slate-dark);
  font-weight: 600;
}

.cogdat-gisaid {
  display: table;
  background: #fff6d8;
  color: var(--num-slate-dark);
  font-weight: 600;
}

.gisaid-info {
  display: inline-block;
  margin-left: 0.4rem;
  cursor: help;
}

.gisaid-tooltip {
  display: none;
  position: absolute;
  z-index: 3;
  max-width: 260px;
  padding: 0.5rem 0.75rem;
  border-radius: 0.5rem;
  background: var(--num-slate);
  color: white;
  font-size: 0.85rem;
  font-weight: 400;
  white-space: normal;
}

.gisaid-info:hover .gisaid-tooltip,
.gisaid-info:focus .gisaid-tooltip {
  display: block;
}
.qc-legend li {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  margin-bottom: 0.15rem;
}

.merlin-cell {
  max-width: 140px;
}

.merlin-toggle {
  text-decoration: none;
  line-height: 1;
}

.merlin-tools {
  max-width: 220px;
  margin-left: auto;
  margin-right: auto;
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  justify-content: center;
}

.stage-legend summary {
  cursor: pointer;
  color: #0d6efd;
}

.stage-legend li {
  margin-bottom: 0.15rem;
}

.expand-column {
  width: 2.5rem;
}

.expand-button {
  color: #495057;
  font-size: 1.1rem;
  text-decoration: none;
}

.analysis-detail-row > td {
  background: #f8f9fa;
  padding: 0;
}

.analysis-panel {
  padding: 0.5rem 1rem 1rem 2.75rem;
}

.analysis-section {
  border-bottom: 1px solid #dee2e6;
}

.analysis-heading {
  align-items: center;
  background: transparent;
  border: 0;
  color: inherit;
  display: flex;
  gap: 0.6rem;
  padding: 0.65rem 0.25rem;
  text-align: left;
  width: 100%;
}

.analysis-heading code {
  background: white;
  border: 1px solid #dee2e6;
  border-radius: 0.25rem;
  color: #6c757d;
  font-size: 0.72rem;
  padding: 0.1rem 0.3rem;
}

.analysis-caret {
  color: #6c757d;
  width: 0.75rem;
}

.analysis-body {
  padding: 0 0.25rem 0.8rem 1.6rem;
}

.analysis-table-scroll {
  max-width: 100%;
  overflow-x: auto;
}

.analysis-table {
  min-width: max-content;
}

.analysis-table th,
.analysis-table td {
  max-width: 34rem;
  white-space: normal;
  word-break: break-word;
}
</style>
