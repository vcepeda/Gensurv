<template>
  <div class="container-fluid submissions-page">
    <div v-if="!authStore.isAuthenticated" class="text-center py-5">
      <h2>Login Required</h2>
      <p class="lead">
        To view your dashboard please <RouterLink to="/login">login</RouterLink> to your account.
      </p>
    </div>

    <template v-else>
      <div class="mb-4">
        <h1 class="text-center mb-2">Submissions</h1>
        <p class="lead text-center mb-2">
          View uploaded data, including metadata, antibiotic files, FASTQ files, and their analysis statuses.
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

      <div class="card shadow-sm dashboard-card">
        <div class="card-header d-flex justify-content-between align-items-center">
          <span class="fw-semibold">Submission Details</span>
          <button class="btn bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle btn-sm" @click="fetchRows" :disabled="loading">
            Refresh
          </button>
        </div>

        <div class="card-body">
          <div v-if="error" class="alert alert-danger">{{ error }}</div>

          <div v-if="!loading && enrichedRows.length === 0" class="text-center py-5">
            <h5 class="text-muted mb-3">
              {{ selectedScope === "others" ? "No other submissions available" : "No submissions available" }}
            </h5>
            <div v-if="selectedScope !== 'others'" class="d-flex justify-content-center gap-2 flex-wrap">
              <router-link to="/upload/gensurv" class="btn bg-primary-subtle text-primary-emphasis border border-primary-subtle">Upload Gensurv</router-link>
              <router-link to="/upload/num-sar" class="btn bg-primary-subtle text-primary-emphasis border border-primary-subtle">Upload NUM-SAR</router-link>
              <router-link to="/upload/cogdat" class="btn bg-primary-subtle text-primary-emphasis border border-primary-subtle">Upload COGDAT</router-link>
            </div>
          </div>

          <div v-else class="table-responsive compact-table-wrap">
            <table class="table table-sm table-hover align-middle compact-table">
              <thead class="table-light sticky-header">
                <tr>
                  <th>Institution</th>
                  <th>Submission</th>
                  <th>Submission Type</th>
                  <th>Created</th>
                  <th>Metadata File</th>
                  <th>Samples Passed</th>
                  <th class="actions-col">Actions</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in enrichedRows"
                  :key="row.submission_id"
                  :id="`submission-${row.submission_id}`"
                  :class="{ 'own-row': row.is_own }"
                >
                  <td>
                    <span class="institution-text">{{ row.institution || "-" }}</span>
                  </td>
                    <td>
                      <div class="fw-semibold" :title="row.username">
                        #{{ row.submission_id }}
                        <span v-if="row.is_own" class="badge text-bg-primary you-pill">YOU</span>
                      </div>
                    </td>
                  <td>
                    <span class="badge" :class="submissionTypeBadgeClass(row)">
                      {{ submissionTypeLabel(row) }}
                    </span>
                    <span v-if="row.is_ring_trial" class="badge bg-warning text-dark ring-trial-pill" title="Inter-laboratory proficiency-testing specimens, excluded from cohort statistics">
                      Ring trial
                    </span>
                  </td>

                  <td>
                    <div class="created-date">{{ formatDateParts(row.created_at).date }}</div>
                    <div class="created-time">{{ formatDateParts(row.created_at).time }}</div>
                  </td>

                  <td>
                    <div class="metadata-cell">
                      <div v-if="row.metadata?.files?.cleaned_url" class="metadata-line">
                        <span class="metadata-label">Clean:</span>
                        <a
                          :href="metadataViewerHref(row.metadata.files.cleaned_url, row.metadata.files.cleaned_name)"
                          target="_blank"
                          rel="noopener noreferrer"
                          class="metadata-link"
                        >
                          {{ row.metadata.files.cleaned_name }}
                        </a>
                      </div>
                      <div v-if="row.metadata?.files?.raw_url" class="metadata-line">
                        <span class="metadata-label">Raw:</span>
                        <a
                          :href="metadataViewerHref(row.metadata.files.raw_url, row.metadata.files.raw_name)"
                          target="_blank"
                          rel="noopener noreferrer"
                          class="metadata-link"
                        >
                          {{ row.metadata.files.raw_name }}
                        </a>
                      </div>
                      <span
                        v-if="!row.metadata?.files?.raw_url && !row.metadata?.files?.cleaned_url"
                        class="text-muted"
                      >
                        N/A
                      </span>

                      <div class="metadata-actions">
                        <button
                          v-if="getWarningCount(row.metadata?.warnings) > 0"
                          class="btn bg-warning-subtle text-warning-emphasis border border-warning-subtle btn-sm metadata-chip"
                          type="button"
                          title="Show metadata warnings"
                          aria-label="Show metadata warnings"
                          @click="openWarningModal(row, 'Metadata Warning', row.metadata?.warnings, true)"
                        >
                          Metadata Warning
                        </button>
                        <RouterLink
                          v-if="!isArchiveSubmission(row)"
                          class="btn bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle btn-sm metadata-chip"
                          :to="{ name: 'metadata_statistics', params: { submissionId: row.submission_id } }"
                        >
                          View Statistics
                        </RouterLink>
                      </div>
                    </div>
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

                  <td>
                    <div class="d-flex flex-nowrap gap-2 action-group">
                      <button class="btn bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle btn-sm" @click="openSubmissionDetails(row)">
                        View Submission
                      </button>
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
                      <button
                        v-if="canManageRow(row) && !row.deletion?.requested"
                        class="btn btn-danger btn-sm"
                        @click="requestDeletion(row.submission_id)"
                      >
                        Request Deletion
                      </button>
                      <span v-else-if="canManageRow(row)" class="badge text-bg-secondary deletion-chip">Deletion Requested</span>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="loading" class="text-muted">Loading…</div>
        </div>
      </div>
    </template>

    <div v-if="activeWarning" class="overlay" @click.self="closeWarningModal">
      <div class="overlay-panel warning-modal" role="dialog" aria-modal="true" aria-label="Warning details">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h5 class="mb-0">{{ activeWarning.title }} for #{{ activeWarning.submissionId }}</h5>
          <button class="btn-close" @click="closeWarningModal" aria-label="Close"></button>
        </div>
        <div v-if="activeWarning.showResubmit && activeWarning.canResubmit" class="mb-3">
          <RouterLink
            class="btn bg-warning-subtle text-warning-emphasis border border-warning-subtle btn-sm"
            :to="{
              name: 'resubmit',
              params: { submissionId: activeWarning.submissionId, fileType: 'metadata' },
            }"
            @click="closeWarningModal"
          >
            Resubmit Metadata
          </RouterLink>
        </div>
        <pre class="warning-text">{{ activeWarning.message }}</pre>
      </div>
    </div>

    <div v-if="selectedSubmission" class="overlay side-drawer-wrap" @click.self="closeSubmissionDetails">
      <aside class="overlay-panel side-drawer" role="dialog" aria-modal="true" aria-label="Submission details">
        <div class="drawer-header">
          <div>
            <h4 class="mb-1">Submission #{{ selectedSubmission.submission_id }}</h4>
            <div class="text-muted small">{{ formatDate(selectedSubmission.created_at) }}</div>
          </div>
          <button class="btn-close" @click="closeSubmissionDetails" aria-label="Close"></button>
        </div>

        <section class="drawer-section" v-if="selectedSubmission.submission_type === 'gensurv' || selectedSubmission.submission_type === 'bacteria'">
          <h6>Antibiotics Files</h6>

          <button
            v-if="getWarningCount(selectedSubmission.antibiotics?.warnings) > 0"
            class="btn bg-warning-subtle text-warning-emphasis border border-warning-subtle btn-sm mb-2"
            type="button"
            title="Show antibiotics warnings"
            aria-label="Show antibiotics warnings"
            @click="openWarningModal(selectedSubmission, 'Antibiotics Warning', selectedSubmission.antibiotics?.warnings, false)"
          >
            Antibiotics Warning
          </button>
          <template v-if="selectedSubmission.antibiotics?.files?.length">

            <div
              v-for="f in selectedSubmission.antibiotics.files"
              :key="f.sample_id + (f.raw_url || '')"
              class="small mb-2"
            >
              <div class="fw-semibold">{{ f.sample_id }}</div>
              <div v-if="f.raw_url">
                <a :href="f.raw_url" target="_blank" rel="noopener noreferrer">{{ f.raw_name }}</a>
              </div>
              <div v-if="f.cleaned_url">
                <a :href="f.cleaned_url" target="_blank" rel="noopener noreferrer">{{ f.cleaned_name }}</a>
              </div>
            </div>
          </template>
          <div v-else class="text-muted small">No antibiotics files</div>
        </section>

        <section class="drawer-section">
          <h6>FASTQ Files</h6>
          <button
            v-if="getWarningCount(selectedSubmission.fastq?.extra_warning) > 0"
            class="btn bg-warning-subtle text-warning-emphasis border border-warning-subtle btn-sm mb-2"
            type="button"
            title="Show FASTQ warnings"
            aria-label="Show FASTQ warnings"
            @click="openWarningModal(selectedSubmission, 'FASTQ Warning', selectedSubmission.fastq?.extra_warning, false)"
          >
            FASTQ Warning
          </button>
          <template v-if="selectedSubmission.fastq?.grouped && Object.keys(selectedSubmission.fastq.grouped).length">
            <div v-for="(files, sid) in selectedSubmission.fastq.grouped" :key="sid" class="small mb-2">
              <div class="fw-semibold">{{ sid }}</div>
              <div v-for="f in files" :key="f.url">
                <a :href="f.url" target="_blank" rel="noopener noreferrer">{{ f.name }}</a>
              </div>
            </div>
          </template>
          <div v-else class="text-muted small">No FASTQ files</div>
        </section>
      </aside>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue";
import apiClient from "../api/client/";
import { useAuthStore } from "@/stores/auth";

const rows = ref([]);
const typeFilter = ref("all");
const ownOnlyFilter = ref(false);
const loading = ref(false);
const error = ref("");
const selectedSubmission = ref(null);
const activeWarning = ref(null);
const selectedScope = ref("all");

const authStore = useAuthStore();

function canManageRow(row) {
  return !!row.is_own || authStore.isSuperuser || authStore.isStaff;
}

const enrichedRows = computed(() => {
  return rows.value
    .filter((row) => {
      if (ownOnlyFilter.value && !row.is_own) return false;
      if (typeFilter.value !== "all" && submissionTypeLabel(row) !== typeFilter.value) return false;
      return true;
    })
    .map((row) => {
      return {
        ...row,
      };
    });
});

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString();
}

function formatDateParts(iso) {
  if (!iso) return { date: "", time: "" };
  const d = new Date(iso);
  return {
    date: d.toLocaleDateString(),
    time: d.toLocaleTimeString(),
  };
}

function metadataViewerHref(fileUrl, fileName) {
  const params = new URLSearchParams({
    fileUrl: String(fileUrl || ""),
    fileName: String(fileName || ""),
  });
  return `/metadata-file-view?${params.toString()}`;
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

function hasCompletedStatus(row) {
  const statuses = Object.values(row.analysis?.statuses || {});
  return statuses.some((status) => status === "completed" || status === "finished");
}

function resultsRouteName(row) {
  // The Bactopia-shaped per-submission dashboard (submission_results_dashboard)
  // determines pass/fail from load_bactopia_report(), which never has norovirus
  // sample ids - it would render an empty, useless table even once linked.
  // Norovirus submissions have their own results page instead.
  return row.submission_type === "num-sar_norovirus" ? "submission_results" : "submission_results_dashboard";
}

function isArchiveSubmission(row) {
  return row.institution === "COGDAT (Archive)";
}

const SUBMISSION_TYPE_BADGES = {
  gensurv: { label: "Gensurv", class: "bg-num-aqua-20 text-dark" },
  bacteria: { label: "Gensurv", class: "bg-num-aqua-20 text-dark" }, // legacy value, same meaning as "gensurv"
  "num-sar_norovirus": { label: "NUM-SAR", class: "bg-num-rose-20 text-dark" },
  cogdat: { label: "COGDAT", class: "bg-num-gold-20 text-dark" },
};

function submissionTypeLabel(row) {
  return SUBMISSION_TYPE_BADGES[row.submission_type]?.label || row.submission_type || "Gensurv";
}

function submissionTypeBadgeClass(row) {
  return SUBMISSION_TYPE_BADGES[row.submission_type]?.class || "bg-num-aqua-20 text-dark";
}

function warningToText(rawWarning) {
  if (!rawWarning) return "";
  if (typeof rawWarning === "string") return rawWarning;
  if (Array.isArray(rawWarning)) return rawWarning.map((item) => String(item)).join("\n");
  return JSON.stringify(rawWarning, null, 2);
}

function getWarningCount(rawWarning) {
  const text = warningToText(rawWarning).trim();
  if (!text) return 0;
  return text.split(/\n+/).filter((line) => line.trim().length > 0).length;
}

function openWarningModal(row, title, rawWarning, showResubmit = false) {
  activeWarning.value = {
    title,
    submissionId: row.submission_id,
    message: warningToText(rawWarning) || "No warning details available.",
    showResubmit,
    canResubmit: !!row.metadata?.can_resubmit,
  };
}

function closeWarningModal() {
  activeWarning.value = null;
}

function openSubmissionDetails(row) {
  selectedSubmission.value = row;
}

function closeSubmissionDetails() {
  selectedSubmission.value = null;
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
    if (!Array.isArray(res.data)) {
      error.value = "Unexpected dashboard response.";
    }
  } catch (e) {
    error.value = e?.response?.data?.detail || "Failed to load submissions.";
  } finally {
    loading.value = false;
  }
}

async function requestDeletion(submissionId) {
  if (!confirm("Are you sure you want to request deletion of this submission?")) return;

  try {
    await apiClient.post(`/api/submissions/${submissionId}/request-deletion/`);
    await fetchRows();
  } catch (e) {
    alert(e?.response?.data?.detail || "Deletion request failed.");
  }
}

onMounted(fetchRows);

watch(selectedScope, () => {
  selectedSubmission.value = null;
  fetchRows();
});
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
  min-width: 980px;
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

.compact-table :deep(tbody tr):hover {
  background: #fafcfe;
}

.sticky-header th {
  position: sticky;
  top: 0;
  z-index: 2;
  white-space: nowrap;
  background: var(--num-slate);
}

.metadata-cell {
  display: grid;
  gap: 0.2rem;
}

.metadata-line {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.metadata-label {
  font-size: 0.8rem;
  font-weight: 600;
  color: inherit;
}

.institution-text {
  display: inline-block;
  max-width: 220px;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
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

.metadata-link {
  font-size: 0.8rem;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: inline-block;
}

.metadata-actions {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}

.metadata-chip {
  border-radius: 999px;
  padding: 0.15rem 0.6rem;
  font-size: 0.74rem;
}

.actions-col {
  min-width: 420px;
}

.action-group {
  flex-wrap: nowrap;
  white-space: nowrap;
}

.deletion-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 31px;
  padding: 0.25rem 0.6rem;
  line-height: 1.1;
}

.action-group .btn {
  border-radius: 0.5rem;
  font-weight: 600;
}

.overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.35);
  z-index: 1100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
}

.overlay-panel {
  background: #ffffff;
  border-radius: 0.75rem;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.2);
}

.warning-modal {
  width: min(900px, 96vw);
  max-height: 85vh;
  padding: 1.1rem;
  overflow: auto;
}

.warning-text {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 0.9rem;
}

.side-drawer-wrap {
  justify-content: flex-end;
  padding-right: 0;
}

.side-drawer {
  width: min(620px, 96vw);
  height: 100vh;
  border-radius: 0;
  overflow-y: auto;
  padding: 1.1rem;
  border-left: 1px solid #dfe6ee;
  background: #fcfdff;
}

.drawer-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  border-bottom: 1px solid #e9ecef;
  padding-bottom: 0.75rem;
  margin-bottom: 0.85rem;
}

.drawer-section {
  border-bottom: 1px solid #f1f3f5;
  padding-bottom: 0.9rem;
  margin-bottom: 0.9rem;
}

@media (max-width: 767.98px) {
  .compact-table {
    min-width: 900px;
  }

  .warning-modal {
    width: 100%;
  }
}
</style>
