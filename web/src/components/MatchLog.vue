<script setup lang="ts">
// Every match the model counted, newest first, with what happened in it: big-match weight,
// decisive moments and cards. Filter chips narrow it; a part's tab can fix the filter.
import { computed, ref, watch } from 'vue'
import type { EventRow, MatchFilter, MatchRow } from '../types'
import { COMPETITION_SHORT, roundName, shortDay } from '../format'

const props = withDefaults(defineProps<{
  matches: MatchRow[]; events: EventRow[]; filter?: MatchFilter; showFilters?: boolean; keeper?: boolean
}>(), { filter: 'all', showFilters: true, keeper: false })

const active = ref<MatchFilter>(props.filter)
watch(() => props.filter, (f) => { active.value = f })

const byFixture = computed(() => {
  const m = new Map<number, EventRow[]>()
  for (const e of props.events) {
    const list = m.get(e.fixture_id) ?? []
    list.push(e)
    m.set(e.fixture_id, list)
  }
  return m
})
const isDecisive = (e: EventRow) => e.kind === 'winner' || e.kind === 'equaliser' || e.kind === 'shootout_save'
const isCard = (e: EventRow) => e.kind === 'yellow' || e.kind === 'second_yellow' || e.kind === 'red'

function keep(m: MatchRow, f: MatchFilter): boolean {
  const ev = byFixture.value.get(m.fixture_id) ?? []
  if (f === 'big') return m.big_w > 0
  if (f === 'decisive') return ev.some(isDecisive) || (props.keeper && !m.is_international && !m.is_cup && (m.pen_saved ?? 0) > 0)
  if (f === 'cards') return ev.some(isCard)
  return true
}
const counts = computed(() => ({
  all: props.matches.length,
  big: props.matches.filter((m) => keep(m, 'big')).length,
  decisive: props.matches.filter((m) => keep(m, 'decisive')).length,
  cards: props.matches.filter((m) => keep(m, 'cards')).length,
}))
const rows = computed(() => props.matches.filter((m) => keep(m, active.value)).slice().reverse())

const FILTERS: { key: MatchFilter; label: string }[] = [
  { key: 'all', label: 'All matches' }, { key: 'big', label: 'Big matches' },
  { key: 'decisive', label: 'Decisive' }, { key: 'cards', label: 'Cards' },
]

function score(m: MatchRow): string {
  const pens = m.won_shootout == null ? '' : m.won_shootout ? ' (won on pens)' : ' (lost on pens)'
  return `${m.team_goals}–${m.team_conceded}${pens}`
}
function bigLabel(w: number): string {
  return w > 1 ? `Big match ×${w.toFixed(1)}` : 'Big match'
}
interface Tag { text: string; kind: 'decisive' | 'yellow' | 'red' | 'big' }
function tags(m: MatchRow): Tag[] {
  const out: Tag[] = []
  if (m.big_w > 0) out.push({ text: bigLabel(m.big_w), kind: 'big' })
  for (const e of byFixture.value.get(m.fixture_id) ?? []) {
    const at = e.minute != null ? ` ${e.minute}'` : ''
    if (e.kind === 'winner') out.push({ text: `${e.is_scorer ? 'Winning goal' : 'Assisted the winner'}${at}`, kind: 'decisive' })
    else if (e.kind === 'equaliser') out.push({ text: `${e.is_scorer ? 'Equaliser' : 'Assisted the equaliser'}${at}`, kind: 'decisive' })
    else if (e.kind === 'shootout_save') out.push({ text: 'Shootout save', kind: 'decisive' })
    else if (e.kind === 'yellow') out.push({ text: `Yellow${at}`, kind: 'yellow' })
    else if (e.kind === 'second_yellow') out.push({ text: `Second yellow${at}`, kind: 'red' })
    else if (e.kind === 'red') out.push({ text: `Red card${at}`, kind: 'red' })
  }
  if (props.keeper && !m.is_international && !m.is_cup && (m.pen_saved ?? 0) > 0) out.push({ text: `Penalty saved${(m.pen_saved ?? 0) > 1 ? ` ×${m.pen_saved}` : ''}`, kind: 'decisive' })
  return out
}
</script>

<template>
  <div class="log">
    <div v-if="showFilters" class="chips" role="group" aria-label="Show">
      <button v-for="f in FILTERS" :key="f.key" :class="{ on: active === f.key }" :aria-pressed="active === f.key"
              :disabled="counts[f.key] === 0" @click="active = f.key">
        {{ f.label }} <span class="n num">{{ counts[f.key] }}</span>
      </button>
    </div>
    <div class="wrap">
      <table>
        <caption class="sr-only">Matches, newest first</caption>
        <thead>
          <tr>
            <th scope="col">Date</th><th scope="col">Match</th><th scope="col">Score</th>
            <th scope="col" class="r">Min</th>
            <th v-if="keeper" scope="col" class="r">Saves</th>
            <template v-else><th scope="col" class="r">G</th><th scope="col" class="r">A</th></template>
            <th scope="col" class="r">Rating</th><th scope="col">What happened</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in rows" :key="m.fixture_id">
            <td class="date num muted">{{ shortDay(m.match_date) }}</td>
            <td class="match">
              <span>{{ m.is_home ? 'vs' : 'at' }} <strong>{{ m.opponent }}</strong></span>
              <span class="muted sub"><template v-if="m.is_international">{{ m.team }} · </template>{{ COMPETITION_SHORT[m.competition] ?? m.competition }} · {{ roundName(m.round) }}</span>
            </td>
            <td class="score num"><span class="res" :class="m.result" :aria-label="{ W: 'Won', D: 'Drew', L: 'Lost' }[m.result]">{{ m.result }}</span>{{ score(m) }}</td>
            <td class="r num">{{ m.minutes }}<span v-if="m.substitute" class="muted" title="came off the bench">*</span></td>
            <td v-if="keeper" class="r num">{{ m.saves ?? '–' }}</td>
            <template v-else>
              <td class="r num" :class="{ strong: (m.goals ?? 0) > 0 }">{{ m.goals ?? 0 }}</td>
              <td class="r num" :class="{ strong: (m.assists ?? 0) > 0 }">{{ m.assists ?? 0 }}</td>
            </template>
            <td class="r num">{{ m.rating != null ? m.rating.toFixed(1) : '–' }}</td>
            <td>
              <div class="tags">
                <span v-for="(t, i) in tags(m)" :key="i" class="tag" :class="t.kind">
                  <span v-if="t.kind === 'yellow' || t.kind === 'red'" class="card" aria-hidden="true"></span>{{ t.text }}
                </span>
              </div>
            </td>
          </tr>
          <tr v-if="!rows.length"><td :colspan="keeper ? 7 : 8" class="muted empty">No matches.</td></tr>
        </tbody>
      </table>
    </div>
    <p class="muted foot">* came off the bench. Big matches: Champions League and national-team tournament knockouts (weighted by round), and league or Champions League games against teams in the top quarter of their league.</p>
  </div>
</template>

<style scoped>
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.chips button { border: 1px solid var(--border); background: var(--surface); border-radius: 999px; padding: 4px 12px; font-size: 13px; cursor: pointer; color: var(--ink-2); }
.chips button.on { background: var(--ink-1); color: var(--page); border-color: var(--ink-1); }
.chips button:disabled { opacity: 0.45; cursor: default; }
.chips .n { margin-left: 4px; opacity: 0.75; }
.wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; max-height: 440px; overflow-y: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { position: sticky; top: 0; background: var(--surface); text-align: left; font-weight: 500; font-size: 12px; color: var(--ink-3); padding: 8px 10px; border-bottom: 1px solid var(--grid); white-space: nowrap; }
td { padding: 7px 10px; border-bottom: 1px solid var(--grid); vertical-align: middle; }
tbody tr:last-child td { border-bottom: 0; }
.r { text-align: right; }
.date { white-space: nowrap; }
.match { display: flex; flex-direction: column; min-width: 160px; }
.match strong { font-weight: 600; }
.sub { font-size: 12px; }
.score { white-space: nowrap; }
.res { display: inline-block; width: 18px; text-align: center; font-weight: 700; font-size: 11px; border-radius: 4px; margin-right: 6px; padding: 1px 0; color: #fff; }
.res.W { background: var(--delta-up); }
.res.D { background: var(--ink-3); }
.res.L { background: var(--delta-down); }
.strong { font-weight: 700; }
.tags { display: flex; flex-wrap: wrap; gap: 4px; min-width: 180px; }
.tag { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--border); color: var(--ink-2); white-space: nowrap; }
.tag.decisive { border-color: var(--part-3); color: var(--ink-1); }
.tag.big { border-color: var(--part-2); }
.card { width: 7px; height: 10px; border-radius: 1.5px; display: inline-block; }
.tag.yellow .card { background: #fab219; }
.tag.red .card { background: #d03b3b; }
.empty { text-align: center; padding: 16px; }
.foot { font-size: 12px; margin: 6px 0 0; }
</style>
