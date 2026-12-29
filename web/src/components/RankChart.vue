<script setup lang="ts">
// Rank over time, merit ranking vs jury forecast, for one player. Rank 1 at the top.
// 2px lines, end dots with a surface ring, direct end labels + a legend, and a
// crosshair that snaps to the nearest day with one tooltip for both series.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ordinal, shortDate } from '../format'

const props = defineProps<{ dates: string[]; model: (number | null)[]; projected: (number | null)[] }>()

const el = ref<HTMLDivElement | null>(null)
const width = ref(560)
const H = 180
const M = { top: 14, right: 112, bottom: 26, left: 36 }
let ro: ResizeObserver | null = null
onMounted(() => {
  if (!el.value) return
  ro = new ResizeObserver(([e]) => { width.value = Math.max(280, e.contentRect.width) })
  ro.observe(el.value)
})
onBeforeUnmount(() => ro?.disconnect())

const series = computed(() => [
  { key: 'model', name: 'Merit ranking', color: 'var(--series-model)', values: props.model },
  { key: 'projected', name: 'Jury forecast', color: 'var(--series-jury)', values: props.projected },
])
const worst = computed(() => Math.max(5, ...[...props.model, ...props.projected].filter((v): v is number => v != null)))
const yMax = computed(() => Math.ceil(worst.value / 5) * 5)
const ticks = computed(() => {
  const step = yMax.value <= 10 ? 2 : yMax.value <= 30 ? 5 : 10
  const t = [1]
  for (let v = step; v <= yMax.value; v += step) t.push(v)
  return t
})
const iw = computed(() => width.value - M.left - M.right)
const ih = H - M.top - M.bottom
const x = (i: number) => M.left + (props.dates.length === 1 ? iw.value / 2 : (i / (props.dates.length - 1)) * iw.value)
const y = (r: number) => M.top + ((r - 1) / (yMax.value - 1)) * ih

function path(values: (number | null)[]): string {
  let d = ''
  let pen = false
  values.forEach((v, i) => {
    if (v == null) { pen = false; return }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    pen = true
  })
  return d
}
function last(values: (number | null)[]): { i: number; v: number } | null {
  for (let i = values.length - 1; i >= 0; i--) if (values[i] != null) return { i, v: values[i] as number }
  return null
}
const ends = computed(() => {
  const e = series.value.map((s) => ({ ...s, end: last(s.values) }))
  // labels that would collide: nudge apart, but only by enough to read both
  const [a, b] = e
  if (a.end && b.end) {
    const ya = y(a.end.v), yb = y(b.end.v)
    if (Math.abs(ya - yb) < 14) {
      const mid = (ya + yb) / 2, up = ya <= yb
      return e.map((s, k) => ({ ...s, ly: mid + ((k === 0) === up ? -8 : 8) }))
    }
  }
  return e.map((s) => ({ ...s, ly: s.end ? y(s.end.v) : 0 }))
})

const hover = ref<number | null>(null)
function onMove(ev: PointerEvent) {
  const r = (ev.currentTarget as SVGRectElement).getBoundingClientRect()
  const px = ev.clientX - r.left
  const n = props.dates.length
  hover.value = n === 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((px / r.width) * (n - 1))))
}
function onKey(ev: KeyboardEvent) {
  const n = props.dates.length
  if (ev.key === 'ArrowLeft') hover.value = Math.max(0, (hover.value ?? n) - 1)
  else if (ev.key === 'ArrowRight') hover.value = Math.min(n - 1, (hover.value ?? -1) + 1)
}
const tipLeft = computed(() => (hover.value == null ? 0 : Math.min(x(hover.value) + 12, width.value - 170)))
</script>

<template>
  <div ref="el" class="chart">
    <div class="legend">
      <span v-for="s in series" :key="s.key" class="item">
        <svg width="16" height="8" aria-hidden="true"><line x1="0" y1="4" x2="16" y2="4" :stroke="s.color" stroke-width="2" stroke-linecap="round" /></svg>
        {{ s.name }}
      </span>
    </div>
    <svg :width="width" :height="H" role="img"
         :aria-label="`Rank over time: merit ranking ${model.filter((v) => v != null).length ? ordinal(last(model)?.v ?? 0) : 'n/a'}, jury forecast ${projected.filter((v) => v != null).length ? ordinal(last(projected)?.v ?? 0) : 'n/a'} on the latest day`">
      <g class="grid">
        <line v-for="t in ticks" :key="t" :x1="M.left" :x2="M.left + iw" :y1="y(t)" :y2="y(t)" />
      </g>
      <g class="ticks">
        <text v-for="t in ticks" :key="t" :x="M.left - 8" :y="y(t) + 4" text-anchor="end">{{ t }}</text>
        <text :x="M.left" :y="H - 6">{{ shortDate(dates[0]) }}</text>
        <text v-if="dates.length > 1" :x="M.left + iw" :y="H - 6" text-anchor="end">{{ shortDate(dates[dates.length - 1]) }}</text>
      </g>
      <line v-if="hover != null" class="crosshair" :x1="x(hover)" :x2="x(hover)" :y1="M.top" :y2="M.top + ih" />
      <g v-for="s in ends" :key="s.key">
        <path :d="path(s.values)" fill="none" :stroke="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
        <template v-if="s.end">
          <circle :cx="x(s.end.i)" :cy="y(s.end.v)" r="4" :fill="s.color" stroke="var(--surface)" stroke-width="2" />
          <text class="end" :x="x(s.end.i) + 10" :y="s.ly + 4">{{ s.key === 'model' ? 'Merit' : 'Forecast' }} {{ ordinal(s.end.v) }}</text>
        </template>
      </g>
      <rect :x="M.left - 8" :y="M.top" :width="iw + 16" :height="ih" fill="transparent" tabindex="0"
            aria-label="Use left and right arrow keys to read each day"
            @pointermove="onMove" @pointerleave="hover = null" @keydown="onKey" @blur="hover = null" />
    </svg>
    <div v-if="hover != null" class="tip" :style="{ left: `${tipLeft}px` }" role="status">
      <div class="muted">{{ shortDate(dates[hover]) }}</div>
      <div v-for="s in series" :key="s.key" class="tip-row">
        <svg width="12" height="8" aria-hidden="true"><line x1="0" y1="4" x2="12" y2="4" :stroke="s.color" stroke-width="2" /></svg>
        <strong class="num">{{ s.values[hover] != null ? ordinal(s.values[hover] as number) : '–' }}</strong>
        <span class="secondary">{{ s.name }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chart { position: relative; width: 100%; }
.legend { display: flex; gap: 16px; font-size: 13px; margin-bottom: 4px; color: var(--ink-2); }
.item { display: inline-flex; align-items: center; gap: 6px; }
svg { display: block; overflow: visible; }
.grid line { stroke: var(--grid); stroke-width: 1; }
.ticks text { fill: var(--ink-3); font-size: 11px; font-variant-numeric: tabular-nums; }
.end { fill: var(--ink-2); font-size: 12px; }
.crosshair { stroke: var(--axis); stroke-width: 1; }
rect:focus-visible { outline: 2px solid var(--series-model); }
.tip { position: absolute; top: 28px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font-size: 13px; pointer-events: none; box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08); min-width: 150px; }
.tip-row { display: flex; align-items: center; gap: 8px; }
</style>
