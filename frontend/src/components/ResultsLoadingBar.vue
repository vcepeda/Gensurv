<template>
  <div class="py-2" role="status" aria-live="polite">
    <p class="small text-muted mb-2">{{ label }}</p>
    <div class="results-loading-track" role="progressbar" :aria-label="label">
      <div class="results-loading-indicator"></div>
    </div>
  </div>
</template>

<script setup>
defineProps({ label: { type: String, default: "Loading results…" } });
</script>

<style scoped>
.results-loading-track {
  height: 0.5rem;
  overflow: hidden;
  border-radius: 999px;
  background: #e9ecef;
}
.results-loading-indicator {
  width: 35%;
  height: 100%;
  border-radius: inherit;
  background: var(--num-aqua, #42d1b8);
  animation: results-loading 1.4s ease-in-out infinite;
}
@keyframes results-loading {
  from { transform: translateX(-100%); }
  to { transform: translateX(286%); }
}
@media (prefers-reduced-motion: reduce) {
  .results-loading-indicator { animation: none; width: 100%; opacity: 0.65; }
}
</style>
