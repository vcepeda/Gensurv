<template>
  <div class="container-fluid py-3 result-browser-page">
    <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
      <div>
        <h1 class="mb-1">Sample {{ sampleId }} Result Files</h1>
        <p class="text-muted mb-1">Submission {{ submissionId }}</p>
        <p class="lead mb-1">Explore the results for the samples in this submission.</p>
        <PipelineAttribution class="mb-0" />
        <details class="stage-legend small text-muted mt-1">
          <summary>What the pipeline steps mean</summary>
          <ul class="list-unstyled mb-0 mt-1">
            <li><strong>gather:</strong> Collects the input read files and records their metadata before analysis begins.</li>
            <li><strong>qc:</strong> Assesses the raw reads and filters out poor-quality data.</li>
            <li><strong>assembler:</strong> Assembles the quality-controlled reads into contigs.</li>
            <li><strong>annotator:</strong> Annotates the assembled contigs, identifying genes, proteins, rRNA and tRNA.</li>
            <li><strong>sketcher:</strong> Builds MinHash sketches of the reads and compares them against RefSeq and GTDB to estimate the sample's closest known genomes.</li>
            <li><strong>gtdbtk:</strong> Assigns a standardised bacterial species classification.</li>
            <li><strong>mlst:</strong> Determines the sequence type of the assembly by scanning it against PubMLST typing schemes.</li>
            <li><strong>amrfinderplus:</strong> Screens the assembly and its proteins for acquired resistance genes and resistance-associated point mutations.</li>
            <li><strong>merlin:</strong> Runs species-specific typing tools chosen from the sample's own species, using the sketcher's distances. Kleborate, ECTyper, ShigaTyper and the other per-species folders under tools/ come from here.</li>
            <li><strong>plasmid_mge:</strong> Reports resistance genes carried on plasmids and other mobile genetic elements. AMRGenSurv's own stage, rather than part of Bactopia.</li>
          </ul>
        </details>
      </div>

      <!-- <RouterLink
        :to="{ name: 'submission_results', params: { submissionId } }"
        class="btn btn-outline-secondary btn-sm"
      >
        Back to Samples
      </RouterLink> -->
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>

    <div class="card h-100 shadow-sm">
      <div class="card-header">Results</div>
      <div class="card-body tree-panel">
        <div v-if="loadingTree" class="text-muted">Loading tree…</div>

        <ul v-else-if="tree.length" class="tree-root">
          <ResultTreeNode
            v-for="node in tree"
            :key="node.path"
            :node="node"
            :highlight-path="highlightPath"
            @select-file="onSelectFile"
            @download-file="onDownloadFile"
          />
        </ul>

        <div v-else class="text-muted">No files found in result folder.</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import apiClient from "@/api/client";
import ResultTreeNode from "@/components/ResultTreeNode.vue";
import PipelineAttribution from "@/components/PipelineAttribution.vue";

const PREVIEWABLE_EXTENSIONS = new Set([".html", ".htm", ".csv", ".tsv", ".txt"]);

const route = useRoute();
const router = useRouter();
const submissionId = computed(() => Number(route.params.submissionId));
const sampleId = computed(() => String(route.params.sampleId || ""));
const highlightPath = computed(() => String(route.query.highlight || ""));

const loadingTree = ref(false);
const error = ref("");

const tree = ref([]);

function extensionOf(path) {
  const idx = path.lastIndexOf(".");
  return idx >= 0 ? path.slice(idx).toLowerCase() : "";
}

function fileEndpoint(path) {
  const params = new URLSearchParams({ path });
  return `/api/submissions/${submissionId.value}/samples/${encodeURIComponent(sampleId.value)}/result-file/?${params.toString()}`;
}

async function fetchTree() {
  loadingTree.value = true;
  error.value = "";

  try {
    const res = await apiClient.get(
      `/api/submissions/${submissionId.value}/samples/${encodeURIComponent(sampleId.value)}/result-files/`
    );
    tree.value = Array.isArray(res.data?.tree) ? res.data.tree : [];
  } catch (e) {
    error.value = e?.response?.data?.detail || "Failed to load result files.";
  } finally {
    loadingTree.value = false;
  }
}

async function onSelectFile(fileNode) {
  const path = fileNode?.path || "";
  if (!path) return;

  const ext = extensionOf(path);
  if (!PREVIEWABLE_EXTENSIONS.has(ext)) {
    window.location.href = fileEndpoint(path);
    return;
  }

  router.push({
    name: "submission_sample_result_file_view",
    params: {
      submissionId: submissionId.value,
      sampleId: sampleId.value,
    },
    query: { path },
  });
}

function onDownloadFile(fileNode) {
  const path = fileNode?.path || "";
  if (!path) return;
  window.location.href = fileEndpoint(path);
}

onMounted(fetchTree);
</script>

<style scoped>
.result-browser-page {
  min-height: 70vh;
}

.stage-legend summary {
  cursor: pointer;
  color: #0d6efd;
}

.stage-legend li {
  margin-bottom: 0.15rem;
}

.tree-panel {
  max-height: 72vh;
  overflow: auto;
}

.tree-root {
  margin: 0;
  padding: 0;
}
</style>
