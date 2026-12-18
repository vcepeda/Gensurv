<template>
  <div class="container-fluid submissions-page">
    <div v-if="!authStore.isAuthenticated" class="text-center py-5">
      <h2>Login Required</h2>
      <p class="lead">
        To view results please <RouterLink to="/login">login</RouterLink> to your account.
      </p>
    </div>

    <template v-else>
      <div class="mb-4">
        <h1 class="text-center mb-2">Results</h1>
        <p class="lead text-center mb-2">
          Every submitted job, its service, and its pipeline status in one place.
        </p>
        <div class="d-flex gap-3 align-items-center flex-wrap mt-3">
          <select v-model="typeFilter" class="form-select form-select-sm w-auto">
            <option value="all">All types</option>
            <option value="Gensurv">Gensurv</option>
            <option value="NUM-SAR">NUM-SAR</option>
            <option value="COGDAT">COGDAT</option>
          </select>
          <div class="form-check">
            <input class="form-check-input" type="checkbox" id="own-only-filter" v-model="ownOnlyFilter" />
            <label class="form-check-label" for="own-only-filter">My submissions only</label>
          </div>
        </div>

      </div>

      <div v-if="typeFilter !== 'COGDAT'" class="card shadow-sm epi-teaser-card mb-4">
        <div class="card-body d-flex justify-content-between align-items-center gap-3 flex-wrap">
          <div>
            <div class="fw-semibold mb-1">Looking across submissions, or across users?</div>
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

      <div class="card shadow-sm dashboard-card">
        <div class="card-header d-flex justify-content-between align-items-center">
          <span class="fw-semibold">Jobs</span>
          <button class="btn btn-outline-secondary btn-sm" @click="fetchRows" :disabled="loading">Refresh</button>
        </div>

        <div class="card-body">
          <div v-if="error" class="alert alert-danger">{{ error }}</div>

          <div v-if="!loading && rows.length === 0" class="text-center py-5">
            <h5 class="text-muted mb-0">
              {{ selectedScope === "others" ? "No other submissions available" : "No submissions available" }}
            </h5>
          </div>

          <div v-else class="table-responsive compact-table-wrap">
            <table class="table table-sm table-hover align-middle compact-table">
              <thead class="table-light sticky-header">
                <tr>
                  <th>Submission Type</th>
                  <th>Submission</th>
                  <th>Submitted</th>
                  <th>Status</th>
                  <th>Samples Passed</th>
                  <th class="actions-col">Actions</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in filteredRows" :key="row.submission_id" :class="{ 'own-row': row.is_own }">
                  <td>
                    <span class="badge" :class="submissionTypeBadgeClass(row)">{{ submissionTypeLabel(row) }}</span>
                    <span v-if="row.is_ring_trial" class="badge bg-warning text-dark ring-trial-pill" title="Inter-laboratory proficiency-testing specimens, excluded from cohort statistics">Ring trial</span>
                  </td>
                    <td class="fw-semibold" :title="row.username">
                      #{{ row.submission_id }}
                      <span v-if="row.is_own" class="badge text-bg-primary you-pill">YOU</span>
                    </td>
                  <td>
                    <div class="created-date">{{ formatDateParts(row.created_at).date }}</div>
                    <div class="created-time">{{ formatDateParts(row.created_at).time }}</div>
                  </td>
                  <td>
                    <span class="badge" :class="statusBadgeClass(row)">{{ statusLabel(row) }}</span>
                  </td>
                  <td>
                    <RouterLink
                      v-if="row.qc?.total > 0"
                      :to="{ name: resultsRouteName(row), params: { submissionId: row.submission_id } }"
                      class="badge text-decoration-none"
                      :class="qcBadgeClass(row.qc)"
                      :title="qcBadgeTitle(row)"
                    >
                      {{ row.qc.succeeded }}/{{ row.qc.total }} {{ isNorovirusRow(row) ? "analysed" : "passed" }}
                    </RouterLink>
                    <span v-else class="text-muted">&mdash;</span>
                  </td>
                  <td class="actions-col">
                    <RouterLink
                      class="btn btn-primary btn-sm results-button"
                      :class="{ disabled: !hasCompletedStatus(row) }"
                      :to="{ name: resultsRouteName(row), params: { submissionId: row.submission_id } }"
                      :aria-disabled="!hasCompletedStatus(row)"
                      :title="!hasCompletedStatus(row) ? 'Results pending' : 'View Results'"
                      @click="!hasCompletedStatus(row) && $event.preventDefault()"
                    >
                      <span class="results-button-size" aria-hidden="true">Results pending</span>
                      <span>{{ hasCompletedStatus(row) ? 'View Results' : 'Results pending' }}</span>
                    </RouterLink>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <ResultsLoadingBar v-if="loading" />
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from "vue";
import apiClient from "@/api/client";
import ResultsLoadingBar from "@/components/ResultsLoadingBar.vue";
import { useAuthStore } from "@/stores/auth";

const authStore = useAuthStore();

const rows = ref([]);
const typeFilter = ref("all");
const ownOnlyFilter = ref(false);

const filteredRows = computed(() => {
  return rows.value.filter((row) => {
    if (ownOnlyFilter.value && !row.is_own) return false;
    if (typeFilter.value !== "all" && submissionTypeLabel(row) !== typeFilter.value) return false;
    return true;
  });
});

const loading = ref(false);
const error = ref("");
const selectedScope = ref("all");

const SUBMISSION_TYPE_BADGES = {
  gensurv: { label: "Gensurv", class: "bg-num-aqua-20 text-dark" },
  bacteria: { label: "Gensurv", class: "bg-num-aqua-20 text-dark" },
  "num-sar_norovirus": { label: "NUM-SAR", class: "bg-num-rose-20 text-dark" },
  cogdat: { label: "COGDAT", class: "bg-num-gold-20 text-dark" },
};

function submissionTypeLabel(row) {
  return SUBMISSION_TYPE_BADGES[row.submission_type]?.label || row.submission_type || "Gensurv";
}

function submissionTypeBadgeClass(row) {
  return SUBMISSION_TYPE_BADGES[row.submission_type]?.class || "text-bg-primary";
}

function formatDateParts(iso) {
  if (!iso) return { date: "", time: "" };
  const d = new Date(iso);
  return { date: d.toLocaleDateString(), time: d.toLocaleTimeString() };
}

function sampleStatuses(row) {
  return Object.values(row.analysis?.statuses || {});
}

function hasCompletedStatus(row) {
  return sampleStatuses(row).some((status) => status === "completed" || status === "finished");
}

function resultsRouteName(row) {
  // The Bactopia-shaped per-submission dashboard determines pass/fail from
  // load_bactopia_report(), which never has norovirus sample ids - it would
  // render an empty, useless table even once linked. Norovirus submissions
  // have their own results page instead.
  return row.submission_type === "num-sar_norovirus" ? "submission_results" : "submission_results_dashboard";
}

function statusLabel(row) {
  const statuses = sampleStatuses(row);
  if (statuses.length === 0) return "Pending";
  // "error" is a terminal outcome too (e.g. a corrupted upload FastQC/Bactopia
  // couldn't process) - without counting it here, a submission where every
  // sample has finished or errored out (nothing left running) would show
  // "In Progress" forever instead of "Completed".
  const terminalCount = statuses.filter((s) => s === "finished" || s === "completed" || s === "error").length;
  if (terminalCount === statuses.length) return "Completed";
  if (terminalCount > 0) return "In Progress";
  return "Pending";
}

function statusBadgeClass(row) {
  const label = statusLabel(row);
  if (label === "Completed") return "text-bg-primary";
  if (label === "In Progress") return "text-bg-warning";
  return "text-bg-secondary";
}

function qcBadgeClass(qc) {
  if (!qc || qc.total === 0) return "bg-num-slate-40 text-dark";
  if (qc.failed > 0) {
    const failRate = qc.failed / qc.total;
    return failRate > 0.5 ? "bg-num-rose-40 text-dark" : "bg-num-gold-40 text-dark";
  }
  if (qc.pending > 0) return qc.succeeded > 0 ? "bg-num-gold-40 text-dark" : "bg-num-slate-40 text-dark";
  return "bg-num-aqua-40 text-dark";
}

function isNorovirusRow(row) {
  // Also covers COGDAT: neither type has a Bactopia-report row for its
  // samples, so "N/M analysed" (AnalysisResult.status-based) replaces the
  // Bactopia pass/fail wording for both, not just norovirus.
  return row.submission_type === "num-sar_norovirus" || row.submission_type === "cogdat";
}

function qcBadgeTitle(row) {
  if (isNorovirusRow(row)) {
    // No Bactopia-report pass/fail concept applies here - "succeeded" means
    // "AnalysisResult reports this sample as finished", not a QC judgment.
    return `${row.qc.succeeded} of ${row.qc.total} sample(s) analysed`;
  }
  return row.qc.failed > 0 ? `${row.qc.failed} sample(s) failed QC` : "All samples passed QC";
}

async function fetchRows() {
  if (loading.value) return;
  error.value = "";
  loading.value = true;

  try {
    const params = {};
    if (!authStore.isSuperuser) {
      params.scope = selectedScope.value;
    }
    const res = await apiClient.get("/api/dashboard/", { timeout: 15000, params });
    rows.value = Array.isArray(res.data) ? res.data : [];
  } catch (e) {
    error.value = e?.response?.data?.detail || "Failed to load results.";
  } finally {
    loading.value = false;
  }
}

onMounted(fetchRows);
watch(selectedScope, fetchRows);
</script>

<style scoped>
.results-button {
  display: inline-grid;
  place-items: center;
  flex-shrink: 0;
  white-space: nowrap;
}

.results-button > span {
  grid-area: 1 / 1;
}

.results-button-size {
  visibility: hidden;
}

.own-row td:first-child {
  border-left: 4px solid var(--num-aqua);
}

.you-pill {
  font-size: 0.6rem;
  padding: 0.15em 0.4em;
  vertical-align: middle;
  letter-spacing: 0.03em;
}

.ring-trial-pill {
  font-size: 0.65rem;
  margin-left: 0.35em;
  vertical-align: middle;
}

.submissions-page {
  padding: 1rem 0 2rem;
}

.scope-toggle-wrap {
  display: flex;
  justify-content: center;
  margin-top: 0.75rem;
}

.epi-teaser-card {
  border: 1px solid #dfe6ee;
  border-left: 3px solid var(--num-rose);
  border-radius: 0.9rem;
}

.dashboard-card {
  border: 1px solid #dfe6ee;
  border-radius: 0.9rem;
}

.dashboard-card .card-header {
  background: #f8fafc;
  border-bottom: 1px solid #e4eaf1;
}

.compact-table-wrap {
  border: 1px solid #e4e9ef;
  border-radius: 0.5rem;
  overflow: hidden;
}

.compact-table {
  min-width: 760px;
  margin-bottom: 0;
}

.compact-table :deep(thead th) {
  border-bottom: 1px solid #dde6ef;
  background: var(--num-slate);
  color: #ffffff;
  font-weight: 600;
  font-size: 0.85rem;
}

.compact-table :deep(tbody td) {
  padding-top: 0.55rem;
  padding-bottom: 0.55rem;
  border-color: #edf1f5;
}

.sticky-header th {
  position: sticky;
  top: 0;
  z-index: 2;
  white-space: nowrap;
  background: var(--num-slate);
}

.created-date {
  font-weight: 500;
  line-height: 1.2;
}

.created-time {
  font-size: 0.82rem;
  color: #6c757d;
  line-height: 1.2;
}

.actions-col {
  min-width: 140px;
}

.actions-col .btn {
  border-radius: 0.5rem;
  font-weight: 600;
}

</style>
