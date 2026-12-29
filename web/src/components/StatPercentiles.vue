<script setup lang="ts">
// His position's stat set: the value per 90 and its percentile among the same position
// (900+ minutes), as one bar per stat on a 0-100 track. Season or big-match values.
import { computed } from 'vue'
import type { StatRow } from '../types'
import { STAT_LABELS, statValue } from '../format'

const props = defineProps<{ stats: StatRow[]; which: 'season' | 'big'; color: string; peers: string }>()

const ORDER = Object.keys(STAT_LABELS)
const rows = computed(() =>
  [...props.stats]
    .sort((a, b) => ORDER.indexOf(a.stat) - ORDER.indexOf(b.stat))
    .map((s) => {
      const v = props.which === 'season' ? s.v : s.big_v
      const pr = props.which === 'season' ? s.pr : s.big_pr
      const per90 = s.stat.endsWith('_90') ? ' per 90 min' : ''
      return { stat: s.stat, label: (STAT_LABELS[s.stat] ?? s.stat) + per90, lower: s.sign < 0, value: statValue(s.stat, v), pr }
    }),
)
</script>

<template>
  <table class="stats">
    <caption class="sr-only">Each stat's value, and the share of {{ peers }} he's ahead of</caption>
    <thead>
      <tr><th scope="col">Stat</th><th scope="col" class="r">Value</th><th scope="col">Ahead of this share of {{ peers }}</th></tr>
    </thead>
    <tbody>
      <tr v-for="r in rows" :key="r.stat">
        <th scope="row">
          {{ r.label }}<span v-if="r.lower" class="muted small"> (lower is better)</span>
        </th>
        <td class="r num">{{ r.value }}</td>
        <td class="bar-cell">
          <template v-if="r.pr != null">
            <span class="track" aria-hidden="true"><span class="fill" :style="{ width: `${Math.max(2, r.pr * 100)}%`, background: color }"></span></span>
            <span class="num pr">{{ Math.round(r.pr * 100) }}%</span>
          </template>
          <span v-else class="muted small">not ranked</span>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.stats { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td { padding: 5px 0; text-align: left; font-weight: 400; border: 0; }
thead th { font-size: 12px; color: var(--ink-3); }
tbody th { padding-right: 12px; }
.r { text-align: right; padding-right: 16px; white-space: nowrap; }
.bar-cell { display: flex; align-items: center; gap: 10px; min-width: 180px; }
.track { flex: 1; height: 8px; background: var(--track); border-radius: 999px; overflow: hidden; max-width: 280px; }
.fill { display: block; height: 100%; border-radius: 999px; }
.pr { width: 40px; text-align: right; flex: none; }
.small { font-size: 12px; }
</style>
