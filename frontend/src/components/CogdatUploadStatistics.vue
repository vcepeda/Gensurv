<template>
  <section class="mb-4">
    <p v-if="loading" role="status">Loading COGDAT statistics…</p>
    <div v-else-if="error" class="alert alert-danger">
      {{ error }} <button class="btn btn-sm btn-outline-danger" @click="load">Retry</button>
    </div>
    <div v-else-if="stats" class="row g-3 mb-3">
      <div v-for="tile in tiles" :key="tile.label" class="col-md-4">
        <div class="card text-center p-3 h-100">
          <h3>{{ tile.value }}</h3>{{ tile.label }}
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import apiClient from "@/api/client";

const props = defineProps({ active: Boolean });
const stats = ref(null);
const loading = ref(false);
const error = ref("");
let disposed = false;
const tiles = computed(() => [
  { label: "Submissions", value: stats.value?.total_submissions || 0 },
  { label: "Unique samples", value: stats.value?.unique_samples || 0 },
  { label: "Sequencing files", value: stats.value?.sequencing_files || 0 },
]);

async function load() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const response = await apiClient.get("/api/statistics/global/", { params: { type: "cogdat" } });
    if (!disposed) stats.value = response.data;
  } catch {
    error.value = "Could not load COGDAT upload statistics.";
  } finally {
    loading.value = false;
  }
}
watch(() => props.active, active => {
  if (!active) return;
  if (!stats.value && !error.value) load();
});
onMounted(() => {
  if (props.active) load();
});
onBeforeUnmount(() => {
  disposed = true;
});
</script>

<style scoped>
.card { border-radius: 0.9rem; overflow: hidden; }
</style>
