<template>
  <div class="container-fluid">
    <div class="d-flex justify-content-between align-items-start flex-wrap gap-2">
      <h1>Submission {{ submissionId }} Results</h1>
      <RouterLink
        v-if="!isNorovirus"
        :to="{ name: 'submission_results_dashboard', params: { submissionId } }"
        class="btn btn-outline-primary btn-sm"
      >
        Dashboard View
      </RouterLink>
    </div>
    <p class="lead">Explore the results for the samples in this submission.</p>
    <PipelineAttribution v-if="!isNorovirus" />
    <p v-if="isNorovirus">
      <a href="https://github.com/artic-network/amplicon-nf" target="_blank" rel="noopener noreferrer"
        >amplicon-nf</a
      >
      and
      <a href="https://github.com/the-foxlab/NoroTracer" target="_blank" rel="noopener noreferrer"
        >NoroTracer</a
      >
      run as one chained pipeline: amplicon-nf builds each sample's consensus genome and the QC
      below, and NoroTracer compares that consensus against a fixed CDC Calicivirus Typing Tool
      GenBank panel to find its closest reference genome.
    </p>
    <p v-if="isNorovirus && pipelineRunDateLabel" class="text-muted small">
      Pipeline run: {{ pipelineRunDateLabel }}. A sample submitted after that date won't appear
      here until the next run.
    </p>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>

    <div v-if="!isNorovirus" class="card mb-4">
      <div class="card-header">Samples in Submission {{ submissionId }}</div>

      <div class="card-body">
        <div v-if="loading">Loading…</div>

        <ul v-else class="list-group">
          <li
            v-for="sid in sampleIds"
            :key="sid"
            class="list-group-item d-flex justify-content-between align-items-center"
          >
            <span>Sample {{ sid }}</span>

            <RouterLink
              class="badge bg-primary rounded-pill text-decoration-none"
              :to="{
                name: 'submission_sample_result_files',
                params: { submissionId, sampleId: sid },
              }"
            >
              View Results
            </RouterLink>
          </li>

          <li v-if="!loading && sampleIds.length === 0" class="list-group-item">
            No samples found for this submission yet.
          </li>
        </ul>
      </div>
    </div>

    <template v-if="isNorovirus && !loading">
      <!-- ================= amplicon-nf section ================= -->
      <section class="mb-5">
        <h2 class="h4">Amplicon-nf — consensus QC</h2>

        <div v-if="ampliconError" class="alert alert-danger">{{ ampliconError }}</div>
        <div v-if="ampliconLoading">Loading…</div>

        <div v-else-if="!ampliconSamples.length" class="alert alert-secondary">
          No amplicon results found for this submission.
        </div>

        <template v-else>
          <!-- QC table: one row per sample, selected scheme only -->
          <div class="card mb-4">
            <div class="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
              <span>
                QC summary
                <span class="text-muted ms-2">
                  {{ ampliconSamples.length }} samples
                  <template v-if="schemes.length > 1">· best of {{ schemes.length }} schemes</template>
                  <template v-else>· {{ schemes.length }} scheme</template>
                </span>
              </span>
              <button type="button" class="btn btn-sm btn-outline-secondary" @click="downloadQcCsv">
                Download CSV
              </button>
            </div>
            <div class="card-body table-responsive">
              <table class="table table-sm align-middle mb-0">
                <thead>
                  <tr>
                    <th>Sample</th>
                    <th>Scheme</th>
                    <th class="text-end">Coverage</th>
                    <th class="text-end">Mean depth</th>
                    <th class="text-end">Reads</th>
                    <th class="text-end">Dropouts</th>
                    <th>QC</th>
                    <th>Files</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  <template v-for="s in ampliconSamples" :key="s.sample">
                    <tr>
                      <td class="fw-semibold">{{ s.sample }}</td>
                      <td>
                        {{ bestScheme(s) }}
                        <i v-if="schemes.length > 1"
                           class="bi bi-star-fill text-warning ms-1"
                           title="Scheme shown by default, selected for best coverage — see Compare schemes for the alternative"></i>
                      </td>
                      <td class="text-end">{{ pct(selectedResult(s).post_norm_coverage) }}</td>
                      <td class="text-end">{{ num(selectedResult(s).post_norm_mean_depth) }}</td>
                      <td class="text-end">{{ num(selectedResult(s).total_reads) }}</td>
                      <td class="text-end">{{ selectedResult(s).total_amp_dropouts ?? "—" }}</td>
                      <td>
                        <span class="badge" :class="qcClass(selectedResult(s).qc_result)">
                          {{ (selectedResult(s).qc_result || "unknown").toUpperCase() }}
                        </span>
                      </td>
                      <td class="text-nowrap">
                        <a v-if="selectedResult(s).sample_report" class="btn btn-sm btn-outline-secondary py-0"
                           :href="ampliconFileUrl(`${selectedResult(s).directory}/${selectedResult(s).sample_report}`)" target="_blank">
                          Report
                        </a>
                        <a v-if="selectedResult(s).consensus" class="btn btn-sm btn-outline-secondary py-0 ms-1"
                           :href="ampliconFileUrl(`${selectedResult(s).directory}/${selectedResult(s).consensus}`)">
                          FASTA
                        </a>
                        <a v-if="selectedResult(s).variants" class="btn btn-sm btn-outline-secondary py-0 ms-1"
                           :href="ampliconFileUrl(`${selectedResult(s).directory}/${selectedResult(s).variants}`)">
                          VCF
                        </a>
                      </td>
                      <td class="text-nowrap">
                        <button v-if="Object.keys(s.results).length > 1" type="button"
                                class="btn btn-link btn-sm p-0" @click="toggleAmpliconExpanded(s.sample)">
                          {{ ampliconExpanded.has(s.sample) ? "Hide" : "Compare schemes" }}
                        </button>
                      </td>
                    </tr>
                    <tr v-if="ampliconExpanded.has(s.sample)">
                      <td colspan="9" class="bg-light">
                        <table class="table table-sm mb-0">
                          <thead>
                            <tr>
                              <th>Scheme</th>
                              <th class="text-end">Coverage</th>
                              <th class="text-end">Mean depth</th>
                              <th class="text-end">Reads</th>
                              <th class="text-end">Dropouts</th>
                              <th>QC</th>
                            </tr>
                          </thead>
                          <tbody>
                            <tr v-for="(r, scheme) in s.results" :key="scheme"
                                :class="{ 'fw-semibold': scheme === bestScheme(s) }">
                              <td>
                                {{ scheme }}
                                <span v-if="scheme === bestScheme(s)" class="badge bg-light text-dark border ms-1">
                                  shown above
                                </span>
                              </td>
                              <td class="text-end">{{ pct(r.post_norm_coverage) }}</td>
                              <td class="text-end">{{ num(r.post_norm_mean_depth) }}</td>
                              <td class="text-end">{{ num(r.total_reads) }}</td>
                              <td class="text-end">{{ r.total_amp_dropouts ?? "—" }}</td>
                              <td>
                                <span class="badge" :class="qcClass(r.qc_result)">
                                  {{ (r.qc_result || "unknown").toUpperCase() }}
                                </span>
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>
            <div v-if="schemes.length > 1" class="card-footer text-muted small">
              <i class="bi bi-star-fill text-warning"></i>
              marks why only one scheme shows by default — the scheme with the best coverage for
              that sample. Click "Compare schemes" on a row to see the alternative.
            </div>
          </div>

          <!-- Per-amplicon depth, grouped by scheme, aligned columns -->
          <div v-if="Object.keys(schemeGroups).length" class="card mb-4">
            <div class="card-header">Per-amplicon depth</div>
            <div class="card-body">
              <p class="text-muted small mb-2">
                Selected scheme only. Columns are amplicon numbers, in the same order for every
                sample on that scheme, so a column that's short or hatched for every sample
                points to a primer problem rather than a sample problem.
              </p>
              <div v-for="(groupSamples, scheme) in schemeGroups" :key="scheme" class="mb-4">
                <div class="small text-muted mb-1 d-flex align-items-center flex-wrap gap-2">
                  <code>{{ scheme }}</code>
                  <span class="d-inline-flex align-items-center gap-1">
                    Bar height = mean depth, scaled to that sample's own deepest amplicon
                  </span>
                  <span class="d-inline-flex align-items-center gap-1">
                    <span class="amp-bar-track d-inline-flex align-middle">
                      <span class="amp-bar amp-bar-dropout" style="height: 60%"></span>
                    </span>
                    dropout (below {{ dropoutThreshold }}×)
                  </span>
                </div>
                <div class="table-responsive">
                  <table class="table table-sm amp-heatmap mb-0">
                    <thead>
                      <tr>
                        <th>Sample</th>
                        <th v-for="col in ampliconColumns(groupSamples, scheme)" :key="col" class="text-center"
                            :title="`Amplicon ${col}`">
                          Amp {{ col }}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="s in groupSamples" :key="s.sample">
                        <th class="small fw-normal">{{ s.sample }}</th>
                        <td v-for="a in (s.results[scheme].amplicons || [])" :key="a.amplicon"
                            class="text-center">
                          <span class="amp-bar-track d-inline-flex"
                                :title="`Amplicon ${a.amplicon}: ${a.mean_depth.toFixed(1)}×`">
                            <span class="amp-bar" :class="{ 'amp-bar-dropout': a.mean_depth < dropoutThreshold }"
                                  :style="{ height: ampBarHeight(a.mean_depth, s, scheme) }"></span>
                          </span>
                        </td>
                      </tr>
                      <tr class="amp-summary-row">
                        <th class="text-muted small fst-italic fw-normal">Dropped in</th>
                        <td v-for="col in ampliconColumns(groupSamples, scheme)" :key="col"
                            class="text-center text-muted small">
                          {{ dropoutCount(groupSamples, scheme, col) }}/{{ groupSamples.length }}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>

          <!-- Run-level downloads -->
          <div class="card">
            <div class="card-header">Run reports and combined sequences</div>
            <ul class="list-group list-group-flush">
              <li v-for="(file, scheme) in runReports" :key="scheme"
                  class="list-group-item d-flex justify-content-between align-items-center">
                <span>Full pipeline QC report — <code>{{ scheme }}</code></span>
                <a class="btn btn-sm btn-outline-primary" :href="ampliconFileUrl(file)" target="_blank">
                  Open
                </a>
              </li>
              <li v-for="file in combinedConsensus" :key="file"
                  class="list-group-item d-flex justify-content-between align-items-center">
                <span>Combined consensus FASTA — <code>{{ file }}</code></span>
                <a class="btn btn-sm btn-outline-primary" :href="ampliconFileUrl(file)">Download</a>
              </li>
            </ul>
          </div>
        </template>
      </section>

      <!-- ================= NoroTracer section ================= -->
      <section>
        <h2 class="h4">NoroTracer — closest reference</h2>

        <div v-if="noroError" class="alert alert-danger">{{ noroError }}</div>
        <div v-if="noroLoading">Loading…</div>

        <div v-else-if="!noroSamples.length" class="alert alert-secondary">
          No NoroTracer results found for this submission.
        </div>

        <template v-else>
          <div class="card mb-4">
            <div class="card-header">Closest reference, per sample</div>
            <div class="card-body">
              <p v-for="batch in noroBatchNotes" :key="batch.run" class="text-muted small">
                Analysed together with {{ batch.otherCount }} other
                {{ batch.otherCount === 1 ? "sample" : "samples" }} ({{ batch.total_samples }} in
                total) from submissions {{ batch.submissionsLabel }} in a single NoroTracer run.
              </p>
              <div v-for="s in noroSamples" :key="s.sample" class="mb-4">
                <h6 class="mb-1 d-flex align-items-center flex-wrap gap-2">
                  <span>{{ s.sample }}</span>
                  <span v-if="s.analysed && s.genotype_label?.badge" class="badge text-bg-primary">
                    {{ s.genotype_label.text }}
                  </span>
                  <span v-else-if="s.analysed" class="text-muted fst-italic">
                    {{ s.genotype_label?.text || "genotype unknown" }}
                  </span>
                  <span v-if="s.analysed" class="text-muted">
                    {{ s.matches[0].identity_pct.toFixed(2) }}% identity
                  </span>
                  <span v-if="s.analysed && s.qc_result && s.qc_result !== 'pass'"
                        class="badge" :class="s.qc_result === 'fail' ? 'text-bg-danger' : 'text-bg-warning'">
                    amplicon-nf QC {{ s.qc_result }}
                  </span>
                </h6>

                <div v-if="s.coverage_pct != null" class="d-flex align-items-center gap-2 mb-1" style="max-width: 320px">
                  <div class="flex-fill bg-light rounded" style="height: 6px">
                    <div class="bg-info rounded" :style="{ width: `${Math.min(s.coverage_pct, 100)}%`, height: '6px' }"></div>
                  </div>
                  <span class="text-muted small text-nowrap">amplicon-nf coverage: {{ s.coverage_pct.toFixed(1) }}%</span>
                </div>

                <p v-if="!s.analysed" class="text-muted small fst-italic mb-0">
                  Not analysed by NoroTracer yet.
                </p>

                <template v-else>
                  <p class="text-muted small mb-1">
                    run <code>{{ s.run }}</code> — top {{ s.similarity_topx }} of
                    {{ s.total_references_checked.toLocaleString() }} references checked
                    ·
                    <button type="button" class="btn btn-link btn-sm p-0 align-baseline"
                            @click="toggleNoroExpanded(s.sample)">
                      {{ noroExpanded.has(s.sample) ? "Hide" : "Why this match?" }}
                    </button>
                  </p>

                  <div v-if="noroExpanded.has(s.sample)" class="table-responsive">
                    <table class="table table-sm align-middle mb-0">
                      <thead>
                        <tr>
                          <th>Genotype</th>
                          <th class="text-end">Identity</th>
                          <th>GenBank accession</th>
                          <th>Isolate</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="(m, i) in s.matches" :key="m.genbank_id" :class="{ 'fw-semibold': i === 0 }">
                          <td>{{ m.genotype || "—" }}</td>
                          <td class="text-end">{{ m.identity_pct.toFixed(2) }}%</td>
                          <td>
                            <a :href="`https://www.ncbi.nlm.nih.gov/nuccore/${m.genbank_id}`" target="_blank"
                               rel="noopener noreferrer">
                              {{ m.genbank_id }}
                            </a>
                          </td>
                          <td class="text-muted small">{{ m.definition || "—" }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </template>
              </div>
              <p class="text-muted small mb-1">
                Labels come from the closest match in a fixed CDC GenBank panel, not from running the
                typing tool itself. We apply its identity thresholds: 97.5% and above gives the full
                label (GII.4 Sydney[P16]), 93–97.5% the genotype only (GII.4), below 93% none — just the
                closest match as plain text. Labels use the GenBank panel's notation, not the newer
                alphanumeric system. In "Why this match?", only the top row sets the label; the rest are
                context.
              </p>
              <p class="text-muted small mb-0">
                Identity is only as good as the panel's coverage of circulating strains. Matches so far
                skew to recent non-European isolates, so the panel may be thin on European sequences —
                read these identities with that in mind.
              </p>
            </div>
          </div>

          <div v-if="trees && trees.length" class="card">
            <div class="card-header">
              ORF1 / ORF2 trees
              <span class="badge bg-secondary ms-2">staff only</span>
            </div>
            <ul class="list-group list-group-flush">
              <template v-for="run in trees" :key="run.run">
                <li v-for="(path, orf) in run.files" :key="orf"
                    class="list-group-item d-flex justify-content-between align-items-center">
                  <span>
                    <code>{{ run.run }}</code> — {{ orf.toUpperCase() }} tree
                  </span>
                  <a class="btn btn-sm btn-outline-primary" :href="noroFileUrl(path)">Download</a>
                </li>
              </template>
            </ul>
            <div class="card-footer text-muted small">
              Trees span every sample in a run, including other submissions — staff only until
              visibility is decided.
            </div>
          </div>
        </template>
      </section>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted, computed } from "vue";
import { useRoute } from "vue-router";
import apiClient from "@/api/client";
import PipelineAttribution from "@/components/PipelineAttribution.vue";

const route = useRoute();
const submissionId = computed(() => Number(route.params.submissionId));

const loading = ref(false);
const error = ref("");
const sampleIds = ref([]);
const submissionType = ref("");
const isNorovirus = computed(() => submissionType.value === "num-sar_norovirus");

async function fetchSamples() {
  loading.value = true;
  error.value = "";

  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/samples/`);
    sampleIds.value = res.data?.sample_ids || [];
    submissionType.value = res.data?.submission_type || "";
  } catch (e) {
    error.value =
      e?.response?.data?.detail ||
      "Failed to load samples for this submission.";
  } finally {
    loading.value = false;
  }
}

// --- amplicon-nf state ---
const ampliconLoading = ref(false);
const ampliconError = ref("");
const schemes = ref([]);
const ampliconSamples = ref([]);
const runReports = ref({});
const combinedConsensus = ref([]);
const ampliconRunDate = ref(null);
const ampliconExpanded = ref(new Set());

// amplicon-nf treats a mean depth below 20x as a dropout
const dropoutThreshold = 20;

function ampliconFileUrl(path) {
  return `/api/submissions/${submissionId.value}/amplicon-results/file/?path=${encodeURIComponent(path)}`;
}

function pct(v) {
  return v == null ? "—" : `${Number(v).toFixed(1)}%`;
}

function num(v) {
  return v == null ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: 1 });
}

function qcClass(result) {
  return {
    pass: "bg-success",
    warning: "bg-warning text-dark",
    fail: "bg-danger",
  }[String(result).toLowerCase()] || "bg-secondary";
}

// The scheme with the highest post-normalisation coverage for this sample.
function bestScheme(sample) {
  let best = null;
  let bestCoverage = -Infinity;
  for (const [scheme, r] of Object.entries(sample.results)) {
    const coverage = Number(r.post_norm_coverage ?? -Infinity);
    if (coverage > bestCoverage) {
      bestCoverage = coverage;
      best = scheme;
    }
  }
  return best;
}

function selectedResult(sample) {
  return sample.results[bestScheme(sample)];
}

function toggleAmpliconExpanded(sampleId) {
  const next = new Set(ampliconExpanded.value);
  if (next.has(sampleId)) {
    next.delete(sampleId);
  } else {
    next.add(sampleId);
  }
  ampliconExpanded.value = next;
}

// Samples grouped by their own selected scheme, so each heatmap's amplicon
// columns only ever compare samples run against the same primer scheme.
const schemeGroups = computed(() => {
  const groups = {};
  for (const s of ampliconSamples.value) {
    const scheme = bestScheme(s);
    if (!scheme) continue;
    (groups[scheme] ||= []).push(s);
  }
  return groups;
});

function ampliconColumns(groupSamples, scheme) {
  for (const s of groupSamples) {
    const amplicons = s.results[scheme]?.amplicons || [];
    if (amplicons.length) return amplicons.map((a) => a.amplicon);
  }
  return [];
}

function dropoutCount(groupSamples, scheme, amplicon) {
  let count = 0;
  for (const s of groupSamples) {
    const match = (s.results[scheme]?.amplicons || []).find((a) => a.amplicon === amplicon);
    if (match && match.mean_depth < dropoutThreshold) count++;
  }
  return count;
}

// Scaled against this sample's OWN deepest amplicon on this scheme, not a
// run-wide maximum - depths span ~20x to several thousand, and the question
// a reader has is "is this amplicon weak for this sample," not its
// absolute depth (already in the QC table above).
function ampBarHeight(depth, sample, scheme) {
  const amplicons = sample.results[scheme]?.amplicons || [];
  const max = Math.max(...amplicons.map((a) => a.mean_depth), 1);
  return `${Math.max((depth / max) * 100, depth > 0 ? 8 : 2)}%`;
}

function downloadQcCsv() {
  const header = ["sample", "scheme", "coverage_pct", "mean_depth", "reads", "dropouts", "qc_result"];
  const rows = ampliconSamples.value.map((s) => {
    const r = selectedResult(s);
    return [s.sample, bestScheme(s), r.post_norm_coverage, r.post_norm_mean_depth, r.total_reads, r.total_amp_dropouts, r.qc_result];
  });
  const csv = [header, ...rows].map((row) => row.map((v) => (v == null ? "" : v)).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `submission_${submissionId.value}_amplicon_qc.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

async function fetchAmpliconResults() {
  ampliconLoading.value = true;
  ampliconError.value = "";
  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/amplicon-results/`);
    schemes.value = res.data?.schemes || [];
    ampliconSamples.value = res.data?.samples || [];
    runReports.value = res.data?.run_reports || {};
    combinedConsensus.value = res.data?.combined_consensus || [];
    ampliconRunDate.value = res.data?.run_date || null;
  } catch (e) {
    ampliconError.value =
      e?.response?.data?.detail || "Failed to load amplicon results for this submission.";
  } finally {
    ampliconLoading.value = false;
  }
}

// --- NoroTracer state ---
const noroLoading = ref(false);
const noroError = ref("");
const noroSamples = ref([]);
const noroRunBatches = ref({});
const trees = ref(null);
const noroExpanded = ref(new Set());

function toggleNoroExpanded(sampleId) {
  const next = new Set(noroExpanded.value);
  if (next.has(sampleId)) {
    next.delete(sampleId);
  } else {
    next.add(sampleId);
  }
  noroExpanded.value = next;
}

function noroFileUrl(path) {
  return `/api/submissions/${submissionId.value}/norotracer-results/file/?path=${encodeURIComponent(path)}`;
}

function formatSubmissionList(nums) {
  if (nums.length <= 1) return nums.map((n) => n.toString()).join("");
  return `${nums.slice(0, -1).join(", ")} and ${nums[nums.length - 1]}`;
}

// One line per distinct run this submission's samples were analysed in
// (almost always one), naming the real batch size/submissions from the
// run's own input sheet, not parsed out of the run's directory name.
const noroBatchNotes = computed(() => {
  const analysedSamples = noroSamples.value.filter((s) => s.analysed);
  const runsSeen = new Set(analysedSamples.map((s) => s.run));
  return [...runsSeen]
    .map((run) => {
      const batch = noroRunBatches.value[run];
      if (!batch || !batch.total_samples) return null;
      const ownCount = analysedSamples.filter((s) => s.run === run).length;
      return {
        run,
        total_samples: batch.total_samples,
        otherCount: Math.max(batch.total_samples - ownCount, 0),
        submissionsLabel: formatSubmissionList(batch.submissions),
      };
    })
    .filter(Boolean);
});

const pipelineRunDateLabel = computed(() => {
  const dates = [ampliconRunDate.value, ...noroSamples.value.map((s) => s.run_date)].filter(Boolean);
  if (!dates.length) return null;
  const latest = dates.reduce((a, b) => (a > b ? a : b));
  return new Date(latest).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
});

async function fetchNoroResults() {
  noroLoading.value = true;
  noroError.value = "";
  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/norotracer-results/`);
    noroSamples.value = res.data?.samples || [];
    noroRunBatches.value = res.data?.run_batches || {};
    trees.value = res.data?.trees || null;
  } catch (e) {
    noroError.value =
      e?.response?.data?.detail || "Failed to load NoroTracer results for this submission.";
  } finally {
    noroLoading.value = false;
  }
}

onMounted(async () => {
  await fetchSamples();
  if (isNorovirus.value) {
    fetchAmpliconResults();
    fetchNoroResults();
  }
});
</script>

<style scoped>
.amp-heatmap th,
.amp-heatmap td {
  white-space: nowrap;
  padding-top: 0.15rem;
  padding-bottom: 0.15rem;
}
.amp-bar-track {
  width: 14px;
  height: 20px;
  align-items: flex-end;
  justify-content: center;
  background-color: var(--bs-tertiary-bg, #f1f1f1);
  border-radius: 1px;
  vertical-align: middle;
}
.amp-bar {
  width: 100%;
  min-height: 2px;
  background-color: var(--bs-success, #198754);
  border-radius: 1px 1px 0 0;
}
/* Dropouts carry a hatch pattern as well as colour, since red-on-green is
   the worst pairing for colour-blind readers. */
.amp-bar-dropout {
  background-color: var(--bs-danger, #dc3545);
  background-image: repeating-linear-gradient(
    45deg,
    rgba(255, 255, 255, 0.6) 0,
    rgba(255, 255, 255, 0.6) 2px,
    transparent 2px,
    transparent 5px
  );
}
.amp-summary-row th,
.amp-summary-row td {
  border-top: 2px solid var(--bs-border-color, #dee2e6);
}
</style>
