<script setup lang="ts">
// The top of a part's tab: its points out of the most it can give, as a bar; a plain
// verdict; and the sum behind it folded away under "How it's scored".
import type { Verdict } from '../explain'

defineProps<{ n: number; label: string; points: number; max: number; verdict: Verdict }>()
</script>

<template>
  <section class="ps" :style="{ '--c': `var(--part-${n})` }">
    <div class="top">
      <h3>{{ label }}</h3>
      <span class="pts num"><strong>{{ points.toFixed(1) }}</strong> of {{ max }} points</span>
    </div>
    <div class="track" role="img" :aria-label="`${points.toFixed(1)} of ${max} points`">
      <span class="fill" :style="{ width: `${Math.max(1, (points / max) * 100)}%` }"></span>
    </div>
    <p class="lead">
      <template v-for="(s, i) in verdict.lead" :key="i"><strong v-if="s.b">{{ s.t }}</strong><template v-else>{{ s.t }}</template></template>
    </p>
    <p v-for="(d, i) in verdict.detail" :key="i" class="detail secondary">{{ d }}</p>
    <details class="how">
      <summary>How it's scored</summary>
      <div class="how-body"><slot /></div>
    </details>
  </section>
</template>

<style scoped>
.ps { margin-bottom: 18px; }
.top { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; flex-wrap: wrap; }
h3 { margin: 0; font-size: 26px; font-weight: 850; font-stretch: 70%; line-height: 1; color: var(--ink-1); }
.pts { font-size: 14px; color: var(--ink-2); }
.pts strong { font-size: 24px; font-weight: 800; font-stretch: 72%; color: var(--ink-1); }
.track { height: 8px; border-radius: 999px; background: var(--track); overflow: hidden; margin: 8px 0 12px; max-width: 520px; }
.fill { display: block; height: 100%; background: var(--c); border-radius: 999px; }
.lead { margin: 0 0 4px; font-size: 16px; line-height: 1.45; max-width: 760px; }
.lead strong { font-weight: 700; }
.detail { margin: 2px 0; font-size: 14px; max-width: 760px; }
.how { margin-top: 10px; }
.how summary { cursor: pointer; font-size: 13px; font-weight: 600; color: var(--ink-2); width: fit-content; }
.how summary:hover { color: var(--ink-1); }
.how summary:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }
.how-body { margin-top: 10px; border-left: 3px solid var(--c); background: var(--surface); padding: 12px 16px; }
.how-body :deep(ul) { margin: 8px 0 0; padding-left: 18px; font-size: 13px; color: var(--ink-2); }
.how-body :deep(li) { margin: 3px 0; }
</style>
