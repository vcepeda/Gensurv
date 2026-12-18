<template>
  <li ref="rootEl" class="tree-node-item" :class="{ 'tree-node-highlighted': isTarget }">
    <template v-if="isDirectory">
      <button class="tree-dir-btn" type="button" @click="expanded = !expanded">
        <span class="tree-caret">{{ expanded ? "▾" : "▸" }}</span>
        <span>{{ node.name }}</span>
        <span
          v-if="description"
          ref="infoIconRef"
          class="tree-info-icon"
          data-bs-toggle="tooltip"
          data-bs-placement="right"
          :title="description"
          @click.stop
        >i</span>
      </button>

      <ul v-if="expanded" class="tree-children">
        <ResultTreeNode
          v-for="child in node.children || []"
          :key="child.path"
          :node="child"
          :highlight-path="highlightPath"
          @select-file="emit('select-file', $event)"
          @download-file="emit('download-file', $event)"
        />
      </ul>
    </template>

    <template v-else>
      <a
        v-if="isPreviewable"
        href="#"
        class="tree-file-link"
        @click.prevent="emit('select-file', node)"
      >
        {{ node.name }}
      </a>
      <span v-else class="tree-file-name">{{ node.name }}</span>
      <i
        class="fas fa-download tree-download-icon"
        role="button"
        title="Download"
        @click.stop="emit('download-file', node)"
      ></i>
    </template>
  </li>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Tooltip } from "bootstrap";

defineOptions({ name: "ResultTreeNode" });

const props = defineProps({
  node: {
    type: Object,
    required: true,
  },
  highlightPath: {
    type: String,
    default: "",
  },
});

const emit = defineEmits(["select-file", "download-file"]);

// Kept in sync with PREVIEWABLE_EXTENSIONS in SubmissionSampleResultFilesView.vue
const PREVIEWABLE_EXTENSIONS = new Set([".html", ".htm", ".csv", ".tsv", ".txt"]);

function extensionOf(name) {
  const idx = name.lastIndexOf(".");
  return idx >= 0 ? name.slice(idx).toLowerCase() : "";
}

// One-sentence descriptions of each pipeline stage, keyed by result folder name, in run
// order. Also surfaced as the "What the pipeline steps mean" glossary on the results tree
// page (SubmissionSampleResultFilesView.vue) - keep both in sync.
// See https://bactopia.io/full-guide
const STAGE_DESCRIPTIONS = {
  gather: "Collects the input read files and records their metadata before analysis begins.",
  qc: "Assesses the raw reads and filters out poor-quality data.",
  assembler: "Assembles the quality-controlled reads into contigs.",
  annotator: "Annotates the assembled contigs, identifying genes, proteins, rRNA and tRNA.",
  sketcher: "Builds MinHash sketches of the reads and compares them against RefSeq and GTDB to estimate the sample's closest known genomes.",
  gtdbtk: "Assigns a standardised bacterial species classification.",
  mlst: "Determines the sequence type of the assembly by scanning it against PubMLST typing schemes.",
  amrfinderplus: "Screens the assembly and its proteins for acquired resistance genes and resistance-associated point mutations.",
  merlin: "Runs species-specific typing tools chosen from the sample's own species, using the sketcher's distances. Kleborate, ECTyper, ShigaTyper and the other per-species folders under tools/ come from here.",
  plasmid_mge: "Reports resistance genes carried on plasmids and other mobile genetic elements. AMRGenSurv's own stage, rather than part of Bactopia.",
};

const isDirectory = computed(() => props.node?.type === "directory");
const isPreviewable = computed(
  () => !isDirectory.value && PREVIEWABLE_EXTENSIONS.has(extensionOf(props.node?.name || ""))
);
const expanded = ref(true);
const description = computed(() => STAGE_DESCRIPTIONS[props.node?.name?.toLowerCase()] || "");
const isTarget = computed(() => !!props.highlightPath && props.node?.path === props.highlightPath);

const infoIconRef = ref(null);
const rootEl = ref(null);
let tooltipInstance = null;

onMounted(() => {
  if (infoIconRef.value) {
    tooltipInstance = new Tooltip(infoIconRef.value);
  }
  if (isTarget.value && rootEl.value) {
    rootEl.value.scrollIntoView({ behavior: "smooth", block: "center" });
  }
});

onBeforeUnmount(() => {
  tooltipInstance?.dispose();
});
</script>

<style scoped>
.tree-node-item {
  list-style: none;
  margin: 0.15rem 0;
}

.tree-node-highlighted > .tree-dir-btn {
  background: #fff3cd;
  border-radius: 0.3rem;
}

.tree-dir-btn {
  display: inline-flex;
  align-items: center;
  background: transparent;
  border: 0;
  padding: 0.2rem 0.3rem;
  cursor: pointer;
  text-align: left;
  color: #1f2937;
}

.tree-info-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1rem;
  height: 1rem;
  margin-left: 0.4rem;
  border: 1px solid #6b7280;
  border-radius: 50%;
  color: #6b7280;
  font-size: 0.65rem;
  font-style: italic;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
  flex-shrink: 0;
}

.tree-caret {
  display: inline-block;
  width: 2rem;
  font-size: 2rem;
  line-height: 1;
  color: #6b7280;
}

.tree-children {
  margin: 0.15rem 0 0.2rem 1rem;
  padding: 0;
}

.tree-file-link {
  display: inline-block;
  padding: 0.2rem 0.3rem;
  color: #1d4ed8;
  text-decoration: none;
}

.tree-file-link:hover {
  text-decoration: underline;
}

.tree-file-name {
  display: inline-block;
  padding: 0.2rem 0.3rem;
  color: #1f2937;
}

.tree-download-icon {
  margin-left: 0.4rem;
  color: #6b7280;
  font-size: 0.8rem;
  cursor: pointer;
}

.tree-download-icon:hover {
  color: #1d4ed8;
}
</style>
