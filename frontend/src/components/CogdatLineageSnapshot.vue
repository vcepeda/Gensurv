<template>
  <section class="card mb-4">
    <h2 class="card-header h5 mb-0">SARS-CoV-2 lineages by collection month</h2>
    <div class="card-body">
      <p v-if="loading" role="status">Loading lineage chart…</p>
      <p v-else-if="error" role="status" class="text-muted">
        {{ error }}
        <button v-if="retryable" class="btn btn-sm btn-outline-secondary" @click="load">Retry</button>
      </p>
      <div v-show="figure && !loading && !error" ref="chart" class="lineage-chart"></div>
    </div>
  </section>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as PlotlyModule from "plotly.js-dist-min";
import apiClient from "@/api/client";

const props = defineProps({ active: Boolean });
const Plotly = PlotlyModule.default || PlotlyModule;
const chart = ref(null);
const figure = ref(null);
const error = ref("");
const loading = ref(false);
const retryable = ref(false);
let observer;
let disposed = false;

async function render() {
  await nextTick();
  if (!props.active || !figure.value || !chart.value || disposed) return;
  await Plotly.react(chart.value, figure.value.data, figure.value.layout, {
    staticPlot: true, responsive: true, displayModeBar: false,
  });
}
async function load() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const response = await apiClient.get("/api/statistics/global/", { params: { type: "cogdat-lineage-snapshot" } });
    if (!disposed) figure.value = response.data;
  } catch (failure) {
    retryable.value = failure?.response?.status !== 404;
    error.value = retryable.value ? "Could not load the lineage chart." : "The lineage chart has not been published yet.";
  } finally {
    loading.value = false;
    await render();
  }
}
watch(() => props.active, active => {
  if (!active) return;
  if (!figure.value && !error.value) load();
  else render();
});
onMounted(() => {
  observer = new ResizeObserver(() => {
    if (props.active && figure.value && chart.value) Plotly.Plots.resize(chart.value);
  });
  observer.observe(chart.value);
  if (props.active) load();
});
onBeforeUnmount(() => {
  disposed = true;
  observer?.disconnect();
  if (chart.value) Plotly.purge(chart.value);
});
</script>

<style scoped>
.lineage-chart { min-height: 720px; width: 100%; }
.card { border-radius: 0.9rem; overflow: hidden; }
.card-header { background: #f8fafc; color: var(--num-slate); }
@media (max-width: 600px) {
  .lineage-chart { min-height: 1000px; }
}
</style>
