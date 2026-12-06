<template>
  <div>
    <p v-if="loading" role="status">Loading {{ projectLabel }} statistics…</p>
    <div v-else-if="error" class="alert alert-danger">
      {{ error }} <button class="btn btn-sm btn-outline-danger" @click="load">Retry</button>
    </div>
    <template v-else-if="data">
      <div class="row g-3 mb-4">
        <div v-for="tile in summary" :key="tile.label" class="col-md-4">
          <div class="card text-center p-3 h-100"><h3>{{ tile.value }}</h3>{{ tile.label }}</div>
        </div>
      </div>
      <div class="row">
        <section v-for="chart in charts" :key="chart.key" class="col-12 col-xl-6 mb-4">
          <div class="card h-100">
            <h2 class="card-header h5">{{ chart.title }}</h2>
            <div class="card-body">
              <p v-if="!chart.traces.some(trace => trace.x.length)" class="text-muted">No data available.</p>
              <div v-else :ref="el => setChartElement(chart.key, el)" class="statistics-chart"></div>
            </div>
          </div>
        </section>
      </div>
      <div class="row">
        <section v-for="group in statusGroups" :key="group.title" class="col-md-6 mb-4">
          <div class="card h-100">
            <h2 class="card-header h5">{{ group.title }}</h2>
            <div class="card-body">
              <table class="table"><thead><tr><th>Outcome</th><th>Samples</th></tr></thead>
                <tbody><tr v-for="(count, label) in group.values" :key="label"><td class="text-capitalize">{{ label }}</td><td>{{ count }}</td></tr></tbody>
              </table>
            </div>
          </div>
        </section>
      </div>
      <section v-if="isGensurv" class="card mb-4">
        <h2 class="card-header h5">Susceptibility by antibiotic and species</h2>
        <div class="card-body table-responsive">
          <table class="table">
            <thead><tr><th>Antibiotic</th><th>Species</th><th>Susceptible</th><th>Intermediate</th><th>Resistant</th><th>Unknown</th></tr></thead>
            <tbody><tr v-for="(row, index) in data.susceptibility" :key="index">
              <td>{{ row.antibiotic }}</td><td>{{ row.species }}</td><td>{{ row.S }}</td><td>{{ row.I }}</td><td>{{ row.R }}</td><td>{{ row.Unknown }}</td>
            </tr></tbody>
          </table>
          <p v-if="!data.susceptibility.length" class="text-muted">No linked antibiotic results available.</p>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as PlotlyModule from "plotly.js-dist-min";
import apiClient from "@/api/client";

const props = defineProps({
  active: Boolean,
  submissionType: { type: String, default: "gensurv" },
});
const isGensurv = computed(() => props.submissionType === "gensurv");
const projectLabel = computed(() => isGensurv.value ? "Gensurv" : "NUM-SAR");
const Plotly = PlotlyModule.default || PlotlyModule;
const data = ref(null);
const loading = ref(false);
const error = ref("");
const elements = new Map();
let observer;
let disposed = false;
const summary = computed(() => [
  { label: "Submissions", value: data.value?.total_submissions || 0 },
  { label: "Unique samples", value: data.value?.unique_samples || 0 },
  { label: isGensurv.value ? "Samples with metadata" : "Metadata sample rows",
    value: isGensurv.value ? data.value?.metadata_samples || 0 : data.value?.metadata_rows || 0 },
]);
const statusGroups = computed(() => data.value && isGensurv.value ? [
  { title: "Analysis status", values: data.value.analysis_status_counts },
  { title: "Bactopia QC", values: data.value.qc_counts },
] : []);
const labels = computed(() => isGensurv.value
  ? { "isolate species": "Species distribution" }
  : { species: "Species distribution", subtype: "Subtype distribution", platform: "Sequencing platforms" });
function bar(x, y, name) {
  return { type: "bar", x, y, name, marker: { color: name === "Samples" ? "#485156" : "#42d1b8" } };
}
const charts = computed(() => {
  if (!data.value) return [];
  const stats = data.value;
  const result = [
    { key: "collection", title: "Samples by collection month", traces: [
      bar(stats.collection_months.map(row => row.month), stats.collection_months.map(row => row.samples), "Samples"),
    ] },
  ];
  for (const [field, title] of Object.entries(labels.value)) {
    const rows = stats.distributions[field] || [];
    result.push({ key: field, title, traces: [bar(rows.map(row => row.label), rows.map(row => row.count), "Samples")] });
  }
  return result;
});
function setChartElement(key, element) {
  if (element) elements.set(key, element);
  else elements.delete(key);
}
async function render() {
  await nextTick();
  if (!props.active || disposed) return;
  for (const chart of charts.value) {
    const element = elements.get(chart.key);
    if (!element) continue;
    observer?.observe(element);
    await Plotly.react(element, chart.traces, {
      barmode: "group", margin: { t: 15, r: 15, b: 100, l: 60 },
      xaxis: { type: "category", automargin: true },
      yaxis: { rangemode: "tozero", tickformat: ",d", title: { text: "Count" } },
      legend: { orientation: "h", y: 1.15 },
    }, { responsive: true, displayModeBar: false });
  }
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const response = await apiClient.get("/api/statistics/global/", { params: { type: props.submissionType } });
    if (!disposed) data.value = response.data;
  } catch {
    error.value = `Could not load ${projectLabel.value} statistics.`;
  } finally {
    loading.value = false;
    await render();
  }
}
watch(() => props.active, async active => {
  if (active && !data.value && !loading.value) await load();
  else if (active) await render();
});
onMounted(() => {
  observer = new ResizeObserver(() => {
    if (props.active) for (const element of elements.values()) Plotly.Plots.resize(element);
  });
  if (props.active) load();
});
watch(data, async () => {
  await nextTick();
  for (const element of elements.values()) observer?.observe(element);
}, { flush: "post" });
onBeforeUnmount(() => {
  disposed = true;
  observer?.disconnect();
  for (const element of elements.values()) Plotly.purge(element);
});
</script>

<style scoped>
.statistics-chart { width: 100%; min-height: 360px; }
.card { border-radius: 0.9rem; overflow: hidden; }
.card-header { background: #f8fafc; color: var(--num-slate); }
thead th { background: var(--num-slate); color: white; }
</style>
