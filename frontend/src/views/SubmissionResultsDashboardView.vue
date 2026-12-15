<template>
  <div class="container-fluid py-3">
    <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
      <div>
        <h1 v-if="isCogdat" class="mb-1">Submission #{{ submissionId }} results (COGDAT)</h1>
        <template v-else-if="!loading">
        <h1 class="mb-1">
          Results — Submission #{{ submissionId }}<span v-if="username"> ({{ username }})</span><span v-if="submissionTypeLabel"> · {{ submissionTypeLabel }}</span>
          <span v-if="isRingTrial" class="badge bg-warning text-dark ring-trial-pill" title="Inter-laboratory proficiency-testing specimens, excluded from cohort statistics">Ring trial</span>
        </h1>
        <p v-if="username" class="crumb-line text-muted small mb-2">
          GenSurv+ &nbsp;›&nbsp; <strong>{{ username }}</strong> &nbsp;›&nbsp; submission #{{ submissionId }}
          <template v-if="currentSubmissionRow"> &nbsp;·&nbsp; {{ sampleCountFor(currentSubmissionRow) }} samples &nbsp;·&nbsp; uploaded {{ formatDate(currentSubmissionRow.created_at) }}</template>
        </p>
        <div v-if="mySubmissions.length > 1" class="sub-switcher d-flex align-items-center gap-2 mb-2">
          <select v-model.number="switcherSubmissionId" class="form-select form-select-sm w-auto" @change="goToSubmission">
            <option v-for="s in mySubmissions" :key="s.submission_id" :value="s.submission_id">
              Submission #{{ s.submission_id }} — {{ formatDate(s.created_at) }} ({{ sampleCountFor(s) }} samples)
            </option>
          </select>
          <span class="text-muted small">Switch between your own submissions</span>
        </div>
        <p class="lead mb-1">Explore each sample's pipeline status and results, from Bactopia's own QC summary.</p>
        <p class="mb-1">
          The analysis was done using
          <a href="https://github.com/vcepeda/AMRGenSurv" target="_blank" rel="noopener noreferrer">AMRGenSurv</a>.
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
            <li v-for="stage in legendStageOrder" :key="stage">
              <strong>{{ stageLabel(stage) }}:</strong> {{ stageDescription(stage) }}
            </li>
          </ul>
        </details>
        </template>
      </div>
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <ResultsLoadingBar v-else-if="loading" />

    <section v-else-if="isCogdat" class="card shadow-sm overflow-hidden cogdat-card">
      <h2 class="card-header h6 py-3 mb-0">Samples in submission #{{ submissionId }}</h2>
      <div class="table-responsive">
        <table class="table align-middle mb-0 cogdat-results">
          <caption class="caption-top px-3 small text-muted">Pango lineage identifies the specific lineage or sublineage. Variant family shows its broader group, so different Omicron sublineages share the same family name.</caption>
          <thead>
            <tr>
              <th scope="col" class="cogdat-number">#</th>
              <th scope="col" class="cogdat-lineage">Pango lineage</th>
              <th scope="col">Variant family</th>
              <th scope="col">Read QC</th>
              <th scope="col" class="cogdat-external-heading">External IDs</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="sample in samples" :key="sample.sample_number">
              <td>{{ sample.sample_number }}</td>
              <td>{{ sample.lineage || "—" }}</td>
              <td>{{ sample.variant ? (sample.lineage ? `${sample.variant} (${sample.lineage})` : sample.variant) : "—" }}</td>
              <td class="cogdat-fastqc">
                <a
                  v-if="sample.fastqc.report_url"
                  :href="sample.fastqc.report_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >QC report</a>
                <span v-else class="text-muted small">Unavailable</span>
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
      <div v-if="submissionTypeLabel === 'Gensurv'" class="card mb-3 shadow-sm epi-teaser-card">
        <div class="card-body d-flex justify-content-between align-items-center gap-3 flex-wrap">
          <div>
            <div class="fw-semibold mb-1">Looking across this submission — other submissions, or other users?</div>
            <div class="text-muted small">
              Cluster detection, resistance mechanism, plasmid spread and virulence convergence across
              submissions and users live on Epidemiology — scoped to "My submissions" or "All users" there.
            </div>
          </div>
          <RouterLink to="/epidemiology" class="btn btn-primary btn-sm flex-shrink-0">
            Open Epidemiology view →
          </RouterLink>
        </div>
      </div>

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

      <ul class="nav nav-tabs mb-3">
        <li class="nav-item">
          <button class="nav-link" :class="{ active: activeTab === 'samples' }" type="button" @click="setTab('samples')">Samples</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{ active: activeTab === 'heatmap' }" type="button" @click="setTab('heatmap')">Resistance heatmap</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{ active: activeTab === 'clustering' }" type="button" @click="setTab('clustering')">Clustering</button>
        </li>
      </ul>

      <div v-show="activeTab === 'samples'">
        <div class="filters-bar">
          <select v-model="filterSpecies" class="form-select form-select-sm">
            <option value="">All species</option>
            <option v-for="opt in speciesOptions" :key="opt" :value="opt">{{ opt }}</option>
          </select>
          <select v-model="filterSt" class="form-select form-select-sm">
            <option value="">All sequence types</option>
            <option v-for="opt in stOptions" :key="opt" :value="opt">ST{{ opt }}</option>
          </select>
          <select v-model="filterTier" class="form-select form-select-sm">
            <option value="">All quality tiers</option>
            <option v-for="opt in tierOptions" :key="opt" :value="opt">{{ opt }}</option>
          </select>
          <div class="quick-toggle btn-group btn-group-sm" role="group">
            <button
              type="button"
              class="btn"
              :class="filterBucket === '' ? 'btn-secondary' : 'btn-outline-secondary'"
              @click="filterBucket = ''"
            >
              All samples
            </button>
            <button
              type="button"
              class="btn"
              :class="filterBucket === 'Carbapenemase' ? 'btn-secondary' : 'btn-outline-secondary'"
              @click="filterBucket = filterBucket === 'Carbapenemase' ? '' : 'Carbapenemase'"
            >
              Carbapenemase
            </button>
            <button
              type="button"
              class="btn"
              :class="filterBucket === 'ESBL' ? 'btn-secondary' : 'btn-outline-secondary'"
              @click="filterBucket = filterBucket === 'ESBL' ? '' : 'ESBL'"
            >
              ESBL
            </button>
          </div>
          <input
            v-model="searchText"
            type="search"
            class="form-control form-control-sm"
            placeholder="Search sample ID"
          >
        </div>
        <div class="table-responsive">
        <table class="table table-bordered align-middle">
          <thead class="table-light">
            <tr>
              <th class="sortable-th" @click="toggleSort('sample_id')">Sample{{ sortIndicator('sample_id') }}</th>
              <th class="sortable-th" @click="toggleSort('species')">Species · ST{{ sortIndicator('species') }}</th>
              <th>Key resistance</th>
              <th>Typing</th>
              <th class="sortable-th" @click="toggleSort('contigs')">Assembly{{ sortIndicator('contigs') }}</th>
              <th>Sequencing Technology</th>
              <th class="sortable-th" @click="toggleSort('quality')">Quality{{ sortIndicator('quality') }}</th>
              <th>Actions</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="sample in sortedSamples" :key="sample.sample_id">
            <tr>
              <td>
                <RouterLink :to="sampleReportRoute(sample.sample_id)" title="View this sample's full analysis report">
                  {{ sample.sample_id }}
                </RouterLink>
              </td>
              <td>{{ speciesLabel(sample) }}</td>
              <td>
                <div v-if="sample.key_resistance?.genes?.length" class="kr-pills">
                  <span
                    v-for="g in sample.key_resistance.genes"
                    :key="g.gene"
                    class="badge kr-pill"
                    :class="krBucketClass(g.bucket)"
                  >
                    {{ g.bucket }} · {{ g.gene }}
                  </span>
                </div>
                <div v-else class="text-muted small fst-italic">No carbapenemase / ESBL / colistin / 16S genes</div>
                <div v-if="sample.key_resistance?.total" class="text-muted small">
                  {{ sample.key_resistance.total }} gene{{ sample.key_resistance.total === 1 ? "" : "s" }} in total
                </div>
              </td>
              <td>
                <template v-if="sample.typing?.kind === 'kleborate'">
                  <span v-if="sample.typing.resistance_score || sample.typing.virulence_score">
                    Resistance score {{ sample.typing.resistance_score ?? "—" }} · Virulence score {{ sample.typing.virulence_score ?? "—" }}
                  </span>
                  <br v-if="sample.typing.resistance_score || sample.typing.virulence_score">
                  <span v-if="sample.typing.k_locus || sample.typing.o_locus" class="text-muted small">
                    K-locus {{ sample.typing.k_locus || "—" }} · O-locus {{ sample.typing.o_locus || "—" }}
                  </span>
                </template>
                <template v-else-if="sample.typing?.kind === 'ecoli_group'">
                  <span v-if="sample.typing.phylogroup">Phylogroup {{ sample.typing.phylogroup }}</span>
                  <br v-if="sample.typing.phylogroup">
                  <span v-if="sample.typing.serotype" class="text-muted small">Serotype {{ sample.typing.serotype }}</span>
                </template>
                <span v-else class="text-muted">—</span>
              </td>
              <td>{{ assemblyLabel(sample.assembly) }}</td>
              <td>{{ sample.sequencing_technology || "—" }}</td>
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
                <span v-if="sample.coverage" class="text-muted small ms-1">{{ Number(sample.coverage).toFixed(2) }}×</span>
                <div v-if="sample.rank === 'exclude' && sample.reason" class="small text-danger mt-1">
                  {{ sample.reason }}
                </div>
              </td>
              <td class="row-actions">
                <RouterLink
                  :to="sampleReportRoute(sample.sample_id)"
                  class="report-cta"
                  title="View this sample's full analysis report"
                >
                  View full report →
                </RouterLink>
                <span class="sep">·</span>
                <RouterLink
                  :to="sampleResultsRoute(sample.sample_id)"
                  title="Browse this sample's full result tree"
                >
                  Files
                </RouterLink>
                <span class="sep">·</span>
                <a
                  v-if="sample.download?.available"
                  :href="downloadUrl(sample.sample_id, sample.download.filename)"
                  title="Download zipped results"
                >
                  ZIP
                </a>
                <span v-else class="text-muted small" :title="`Not generated yet: ${sample.download?.filename}`">
                  ZIP
                </span>
              </td>
              <td>
                <button
                  type="button"
                  class="expand-btn"
                  @click="toggleSample(sample.sample_id)"
                  :title="isSampleExpanded(sample.sample_id) ? 'Hide details' : 'Show genes and plasmids'"
                >
                  {{ isSampleExpanded(sample.sample_id) ? "▾" : "▸" }}
                </button>
              </td>
            </tr>
            <tr v-show="isSampleExpanded(sample.sample_id)">
              <td colspan="9">
                <div class="expand-grid">
                  <div>
                    <div class="expand-h">Tool outputs</div>
                    <div class="tool-badges">
                      <template v-for="stage in toolOutputStages" :key="stage">
                        <template v-if="stage === 'merlin'">
                          <RouterLink
                            v-for="t in sample.stages?.merlin?.tools || []"
                            :key="t.name"
                            :to="sampleResultsRoute(sample.sample_id, t.path)"
                            class="badge text-bg-light border text-dark text-decoration-none"
                            title="Jump to this tool's results"
                          >
                            {{ t.name }}
                          </RouterLink>
                        </template>
                        <RouterLink
                          v-else-if="sample.stages?.[stage]?.available"
                          :to="sampleResultsRoute(sample.sample_id, sample.stages[stage].path)"
                          class="badge text-bg-light border text-dark text-decoration-none"
                          title="Jump to this stage's results"
                        >
                          {{ stageLabel(stage) }}{{ sample.stages[stage].tool ? `: ${sample.stages[stage].tool}` : "" }}
                        </RouterLink>
                      </template>
                    </div>
                  </div>
                  <div>
                    <div class="expand-h">
                      {{ sample.key_resistance?.total || 0 }} gene{{ (sample.key_resistance?.total || 0) === 1 ? "" : "s" }}, grouped by drug class
                    </div>
                    <div v-if="sample.genes_by_class?.length">
                      <div v-for="group in sample.genes_by_class" :key="group.class" class="class-group">
                        <span class="cg-name">{{ group.class }}:</span>
                        <span class="cg-genes">{{ group.genes.join(", ") }}</span>
                      </div>
                    </div>
                    <div v-else class="text-muted small fst-italic">No AMR genes detected.</div>
                  </div>
                  <div>
                    <div class="expand-h">Plasmids</div>
                    <div v-if="sample.plasmids?.length">
                      <div v-for="group in sample.plasmids" :key="group.plasmid" class="plasmid-row">
                        <span class="pl-name">{{ group.plasmid }}</span> — {{ group.genes.join(", ") }}
                      </div>
                    </div>
                    <div v-else class="text-muted small fst-italic">No plasmid-associated AMR genes detected.</div>
                  </div>
                  <div>
                    <div class="expand-h">Assembly</div>
                    <div>
                      {{ sample.assembly?.n50 != null ? `N50 ${sample.assembly.n50.toLocaleString()} bp` : "N50 —" }}
                    </div>
                    <div class="text-muted small">
                      {{ sample.circularity ? `${sample.circularity.circular}/${sample.circularity.total} contigs circular` : "Circularity: N/A (short-read assembly)" }}
                    </div>
                  </div>
                  <div>
                    <div class="expand-h">Why {{ sample.rank || "this tier" }}</div>
                    <div class="text-muted small">{{ sample.reason || "No note from Bactopia for this sample." }}</div>
                  </div>
                </div>
              </td>
            </tr>
            </template>
            <tr v-if="!samples.length">
              <td colspan="9" class="text-center text-muted">
                No samples found for this submission yet.
              </td>
            </tr>
            <tr v-else-if="!filteredSamples.length">
              <td colspan="9" class="text-center text-muted">
                No samples match these filters.
              </td>
            </tr>
          </tbody>
        </table>
        </div>
      </div>

      <div v-show="activeTab === 'heatmap'">
        <div v-if="heatmap.loading" class="text-muted">Loading…</div>
        <div v-else-if="heatmap.error" class="alert alert-danger">{{ heatmap.error }}</div>
        <div v-else-if="!heatmap.species.length" class="text-muted">No AMR genotype data to summarize yet.</div>
        <div v-else class="table-responsive heatmap-table-wrap">
          <p class="text-muted small">Each cell shows how many of this submission's finished samples (by species) carry a gene for that drug class.</p>
          <table class="table table-bordered align-middle heatmap-table">
            <thead class="table-light">
              <tr>
                <th>Species</th>
                <th v-for="cls in heatmap.classes" :key="cls">{{ cls }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="species in heatmap.species" :key="species">
                <td>{{ species }}</td>
                <td
                  v-for="cls in heatmap.classes"
                  :key="cls"
                  class="text-center heatmap-cell"
                  :style="heatmapCellStyle(heatmap.cellLookup[species]?.[cls]?.percent)"
                  :title="heatmapCellTitle(species, cls)"
                >
                  {{ heatmap.cellLookup[species]?.[cls]?.percent ?? 0 }}%
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-show="activeTab === 'clustering'">
        <div v-if="clustering.loading" class="text-muted">Loading…</div>
        <div v-else-if="clustering.error" class="alert alert-danger">{{ clustering.error }}</div>
        <div v-else-if="!clustering.clusters.length" class="text-muted">No near-neighbour clusters (&le;20 SNPs) among this submission's finished samples.</div>
        <div v-else class="table-responsive">
          <p class="text-muted small">Groups of finished samples within 20 core-genome SNPs of each other, from snippy_st. Members outside this submission (if any) are included for context.</p>
          <table class="table table-bordered align-middle">
            <thead class="table-light">
              <tr>
                <th>Group</th>
                <th>Species</th>
                <th>Cluster size</th>
                <th>Members in this submission</th>
                <th>All members</th>
                <th>Nearest SNP distance</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(cluster, index) in clustering.clusters" :key="index">
                <td>{{ cluster.group || "—" }}</td>
                <td>{{ cluster.species || "—" }}</td>
                <td class="text-center">{{ cluster.cluster_size }}</td>
                <td>{{ cluster.members_in_submission.join(", ") || "—" }}</td>
                <td>{{ cluster.all_members.join(", ") }}</td>
                <td class="text-center">{{ cluster.nearest_snps ?? "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import apiClient from "@/api/client";
import ResultsLoadingBar from "@/components/ResultsLoadingBar.vue";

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
const router = useRouter();
const submissionId = computed(() => Number(route.params.submissionId));
const submissionType = ref("");
const isRingTrial = ref(false);
const isCogdat = computed(() => submissionType.value === "cogdat");
const copyStatus = ref("");

const activeTab = ref("samples");
const heatmap = ref({ loading: false, error: "", species: [], classes: [], cellLookup: {} });
const clustering = ref({ loading: false, error: "", clusters: [] });

function setTab(tab) {
  activeTab.value = tab;
  if (tab === "heatmap" && !heatmap.value.species.length && !heatmap.value.loading) {
    fetchHeatmap();
  }
  if (tab === "clustering" && !clustering.value.clusters.length && !clustering.value.loading) {
    fetchClustering();
  }
}

async function fetchHeatmap() {
  heatmap.value = { ...heatmap.value, loading: true, error: "" };
  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/results/resistance-heatmap/`);
    const cellLookup = {};
    for (const cell of res.data?.cells || []) {
      cellLookup[cell.species] ??= {};
      cellLookup[cell.species][cell.class] = cell;
    }
    heatmap.value = {
      loading: false,
      error: "",
      species: res.data?.species || [],
      classes: res.data?.classes || [],
      cellLookup,
    };
  } catch (e) {
    heatmap.value = { loading: false, error: e?.response?.data?.detail || "Failed to load the resistance heatmap.", species: [], classes: [], cellLookup: {} };
  }
}

async function fetchClustering() {
  clustering.value = { ...clustering.value, loading: true, error: "" };
  try {
    const res = await apiClient.get(`/api/submissions/${submissionId.value}/results/clustering/`);
    clustering.value = { loading: false, error: "", clusters: res.data?.clusters || [] };
  } catch (e) {
    clustering.value = { loading: false, error: e?.response?.data?.detail || "Failed to load clustering.", clusters: [] };
  }
}

function heatmapCellStyle(percent) {
  const p = percent ?? 0;
  return {
    background: `color-mix(in srgb, var(--num-aqua) ${p}%, white)`,
    color: p >= 55 ? "white" : "inherit",
    fontWeight: p > 0 ? 600 : 400,
  };
}

function heatmapCellTitle(species, cls) {
  const cell = heatmap.value.cellLookup[species]?.[cls];
  if (!cell) return `${species} · ${cls}: 0%`;
  return `${species} · ${cls}: ${cell.n}/${cell.total} (${cell.percent}%)`;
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
const legendStageOrder = computed(() => stageOrder.value.filter((s) => s !== "gather" && s !== "snippy_st"));
// Gather/Snippy/Assembler/Annotator aren't shown as per-sample tool badges
// anywhere on this dashboard (Gather/Snippy dropped entirely, Assembler/
// Annotator live on the report page instead) - everything else still shows
// as a "Tool outputs" badge in the row-expand.
const TOOL_OUTPUT_HIDDEN_STAGES = new Set(["gather", "snippy_st", "assembler", "annotator"]);
const toolOutputStages = computed(() => stageOrder.value.filter((s) => !TOOL_OUTPUT_HIDDEN_STAGES.has(s)));
const samples = ref([]);
const summary = ref({ total: 0, succeeded: 0, failed: 0, pending: 0 });
const expandedMerlin = ref({});

const mySubmissions = ref([]);
const switcherSubmissionId = ref(null);

const currentSubmissionRow = computed(() =>
  mySubmissions.value.find((s) => s.submission_id === submissionId.value)
);
const username = computed(() => currentSubmissionRow.value?.username || "");

function sampleCountFor(row) {
  return Object.keys(row.fastq?.grouped || {}).length;
}

function formatDate(isoString) {
  return (isoString || "").slice(0, 10);
}

function goToSubmission() {
  if (switcherSubmissionId.value === submissionId.value) return;
  router.push({ name: "submission_results_dashboard", params: { submissionId: switcherSubmissionId.value } });
}

async function fetchMySubmissions() {
  try {
    const res = await apiClient.get("/api/dashboard/?scope=mine");
    mySubmissions.value = res.data || [];
  } catch (e) {
    mySubmissions.value = [];
  }
}

const filterSpecies = ref("");
const filterSt = ref("");
const filterTier = ref("");
const filterBucket = ref("");
const searchText = ref("");

const speciesOptions = computed(() => [...new Set(samples.value.map((s) => s.species).filter(Boolean))].sort());
const stOptions = computed(() => [...new Set(samples.value.map((s) => s.sequence_type).filter(Boolean))].sort());
const tierOptions = computed(() => [...new Set(samples.value.map((s) => s.rank).filter(Boolean))]);

const filteredSamples = computed(() => {
  const search = searchText.value.trim().toLowerCase();
  return samples.value.filter((sample) => {
    if (filterSpecies.value && sample.species !== filterSpecies.value) return false;
    if (filterSt.value && sample.sequence_type !== filterSt.value) return false;
    if (filterTier.value && sample.rank !== filterTier.value) return false;
    if (filterBucket.value) {
      const buckets = sample.key_resistance?.genes?.map((g) => g.bucket) || [];
      if (!buckets.includes(filterBucket.value)) return false;
    }
    if (search && !sample.sample_id.toLowerCase().includes(search)) return false;
    return true;
  });
});

const sortKey = ref(null);
const sortDir = ref("asc");

function toggleSort(key) {
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === "asc" ? "desc" : "asc";
  } else {
    sortKey.value = key;
    sortDir.value = "asc";
  }
}

function sortIndicator(key) {
  if (sortKey.value !== key) return "";
  return sortDir.value === "asc" ? " ▲" : " ▼";
}

const QUALITY_SORT_ORDER = { gold: 0, silver: 1, bronze: 2, exclude: 3 };

function sortValue(sample, key) {
  switch (key) {
    case "sample_id":
      return sample.sample_id || "";
    case "species":
      return sample.species || "";
    case "contigs":
      return sample.assembly?.contigs ?? Number.POSITIVE_INFINITY;
    case "quality":
      return sample.rank != null ? QUALITY_SORT_ORDER[sample.rank] ?? 99 : 98;
    default:
      return "";
  }
}

const sortedSamples = computed(() => {
  if (!sortKey.value) return filteredSamples.value;
  const list = [...filteredSamples.value];
  list.sort((a, b) => {
    const av = sortValue(a, sortKey.value);
    const bv = sortValue(b, sortKey.value);
    if (av < bv) return sortDir.value === "asc" ? -1 : 1;
    if (av > bv) return sortDir.value === "asc" ? 1 : -1;
    return 0;
  });
  return list;
});

function isMerlinExpanded(sampleId) {
  return !!expandedMerlin.value[sampleId];
}

function toggleMerlin(sampleId) {
  expandedMerlin.value = {
    ...expandedMerlin.value,
    [sampleId]: !expandedMerlin.value[sampleId],
  };
}

const expandedSamples = ref({});

function isSampleExpanded(sampleId) {
  return !!expandedSamples.value[sampleId];
}

function toggleSample(sampleId) {
  expandedSamples.value = {
    ...expandedSamples.value,
    [sampleId]: !expandedSamples.value[sampleId],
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

function sampleReportRoute(sampleId) {
  return {
    name: "submission_sample_report",
    params: { submissionId: submissionId.value, sampleId },
  };
}

function assemblyLabel(assembly) {
  if (!assembly) return "—";
  const contigs = assembly.contigs != null ? `${assembly.contigs} ctgs` : "—";
  const size = assembly.total_length_mb != null ? `${assembly.total_length_mb} Mb` : "—";
  return `${contigs} · ${size}`;
}

function speciesLabel(sample) {
  if (!sample.species) return "—";
  return sample.sequence_type ? `${sample.species} · ST${sample.sequence_type}` : sample.species;
}

const KR_BUCKET_CLASSES = {
  "Carbapenemase": "kr-carbapenemase",
  "ESBL": "kr-esbl",
  "Colistin (mcr)": "kr-colistin",
  "Aminoglycoside (16S)": "kr-agly16s",
};

function krBucketClass(bucket) {
  return KR_BUCKET_CLASSES[bucket] || "kr-other";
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
    isRingTrial.value = Boolean(res.data?.is_ring_trial);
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

switcherSubmissionId.value = submissionId.value;
onMounted(() => {
  fetchDashboard();
  fetchMySubmissions();
});
</script>

<style scoped>
.epi-teaser-card {
  border-left: 3px solid var(--num-rose);
}

.ring-trial-pill {
  font-size: 0.6rem;
  vertical-align: middle;
  margin-left: 0.5em;
}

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

.kr-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.3rem;
  max-width: 220px;
}

.kr-pill {
  font-weight: 600;
  font-size: 0.72rem;
  white-space: nowrap;
}

.kr-carbapenemase {
  background: var(--num-rose);
  color: #fff;
}

.kr-esbl {
  background: var(--num-gold);
  color: var(--num-slate-dark);
}

.kr-colistin {
  background: var(--num-slate-dark);
  color: #fff;
}

.kr-agly16s {
  background: var(--num-aqua);
  color: var(--num-slate-dark);
}

.kr-other {
  background: color-mix(in srgb, var(--num-slate) 16%, white);
  color: var(--num-slate-dark);
}

.merlin-toggle {
  text-decoration: none;
  line-height: 1;
}

.stage-legend summary {
  cursor: pointer;
  color: #0d6efd;
}

.stage-legend li {
  margin-bottom: 0.15rem;
}

.filters-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.filters-bar select {
  max-width: 11rem;
}

.filters-bar input[type="search"] {
  max-width: 16rem;
}

.quick-toggle {
  white-space: nowrap;
}

.sortable-th {
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
}

.report-cta {
  font-size: 0.85rem;
  font-weight: 600;
  white-space: nowrap;
}

.row-actions {
  white-space: nowrap;
}

.row-actions .sep {
  color: #6c757d;
  margin: 0 0.3rem;
}

.expand-btn {
  background: none;
  border: none;
  color: #6c757d;
  font-size: 1rem;
  line-height: 1;
  padding: 0.1rem 0.4rem;
}

.expand-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 1.25rem;
  padding: 0.5rem 0.25rem;
}

.tool-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
}

.expand-h {
  font-size: 0.7rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: #6c757d;
  margin-bottom: 0.4rem;
}

.class-group {
  font-size: 0.82rem;
  margin-bottom: 0.3rem;
}

.class-group .cg-name {
  font-weight: 600;
}

.class-group .cg-genes {
  color: #6c757d;
}

.plasmid-row {
  font-size: 0.82rem;
  margin-bottom: 0.3rem;
}

.plasmid-row .pl-name {
  font-weight: 600;
}

.heatmap-table th,
.heatmap-table td {
  white-space: nowrap;
}

.heatmap-cell {
  font-variant-numeric: tabular-nums;
  transition: background 0.1s;
}

/* Columns past Fosfomycin can overflow this table; macOS/Chrome's overlay
   scrollbar stays invisible until the user scrolls, so there's otherwise no
   hint more columns exist. Styling the scrollbar switches Chrome to an
   always-rendered one instead of the OS overlay style. */
.heatmap-table-wrap {
  scrollbar-width: thin;
}

.heatmap-table-wrap::-webkit-scrollbar {
  height: 8px;
}

.heatmap-table-wrap::-webkit-scrollbar-thumb {
  background: #c6cbd1;
  border-radius: 4px;
}
</style>
