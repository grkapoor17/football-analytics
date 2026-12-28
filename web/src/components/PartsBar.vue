<script setup lang="ts">
// The model score as one thin segmented bar on a 0-100 track: each part's points
// (weight x part), in slot order. Values live in the row detail (the table view).
import { computed } from 'vue'
import type { Player } from '../types'
import { PARTS, partPoints } from '../format'

const props = defineProps<{ player: Player }>()
const points = computed(() => partPoints(props.player))
const label = computed(
  () => `Score ${props.player.score.toFixed(1)} of 100: ` +
    PARTS.map((p, i) => `${p.label} ${points.value[i].toFixed(1)}`).join(', '),
)
</script>

<template>
  <div class="track" role="img" :aria-label="label">
    <div class="bar" :style="{ width: `${player.score}%` }">
      <span v-for="(pts, i) in points" v-show="pts > 0" :key="i" class="seg"
            :style="{ flexGrow: pts, background: `var(--part-${i + 1})` }"></span>
    </div>
  </div>
</template>

<style scoped>
.track { width: 100%; }
/* 2px surface gaps between parts; the whole bar has fully rounded ends */
.bar { display: flex; gap: 2px; height: 8px; border-radius: 999px; overflow: hidden; }
.seg { display: block; height: 100%; flex-basis: 0; min-width: 0; }
</style>
