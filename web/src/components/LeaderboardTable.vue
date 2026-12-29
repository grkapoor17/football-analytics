<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { History, Player, Ranking } from '../types'
import { PARTS, ROLE_NAMES, pct } from '../format'
import PartsBar from './PartsBar.vue'
import PlayerPhoto from './PlayerPhoto.vue'
import PlayerDetail from './PlayerDetail.vue'

const props = defineProps<{
  players: Player[]; ranking: Ranking; hasResult: boolean; history: History | null
}>()
// which player's breakdown is open: owned by the page, so the cards above can open one
const open = defineModel<number | null>('open', { default: null })

const SHOWN = 30
const showAll = ref(false)
watch(() => props.players, () => { showAll.value = false })

const rankOf = (p: Player) => (props.ranking === 'model' ? p.model_rank : p.projected_rank)
const otherOf = (p: Player) => (props.ranking === 'model' ? p.projected_rank : p.model_rank)

const sorted = computed(() =>
  [...props.players]
    .filter((p) => rankOf(p) <= 50 || p.real_rank != null)
    .sort((a, b) => rankOf(a) - rankOf(b) || a.player.localeCompare(b.player)),
)
const rows = computed(() => (showAll.value ? sorted.value : sorted.value.slice(0, SHOWN)))
// an open player below the fold (a link, or a card) expands the list to show him
watch([open, sorted], () => {
  if (open.value != null && sorted.value.findIndex((p) => p.player_id === open.value) >= SHOWN) showAll.value = true
}, { immediate: true })
const maxShare = computed(() => Math.max(...props.players.map((p) => p.projected_share), 0.0001))
const otherName = computed(() => (props.ranking === 'model' ? 'Jury forecast' : 'Merit ranking'))
const cols = computed(() => (props.hasResult ? 7 : 6))

// How the other ranking differs: positive = the other ranking puts him lower.
function gapText(p: Player): string {
  const d = otherOf(p) - rankOf(p)
  if (Math.abs(d) < 3) return ''
  return d > 0 ? `↓${d}` : `↑${-d}`
}
function gapClass(p: Player): string {
  const d = otherOf(p) - rankOf(p)
  return Math.abs(d) < 3 ? '' : d > 0 ? 'down' : 'up'
}
function gapLabel(p: Player): string {
  const d = otherOf(p) - rankOf(p)
  if (Math.abs(d) < 3) return 'about the same'
  return `${Math.abs(d)} places ${d > 0 ? 'lower' : 'higher'}`
}
</script>

<template>
  <div class="legend" aria-label="Merit score parts">
    <span class="muted">Merit score, out of 100:</span>
    <span v-for="(part, i) in PARTS" :key="part.key" class="item">
      <span class="swatch" :style="{ background: `var(--part-${i + 1})` }" aria-hidden="true"></span>{{ part.label }}
      <span class="muted">({{ part.weight }})</span>
    </span>
  </div>

  <div class="wrap">
    <table>
      <caption class="sr-only">
        Players ordered by the {{ ranking === 'model' ? 'merit ranking' : 'jury forecast' }}. Select a player for the breakdown.
      </caption>
      <thead>
        <tr>
          <th scope="col" class="rank">#</th>
          <th scope="col">Player</th>
          <th scope="col" class="other" :title="`Rank in the ${otherName.toLowerCase()} ranking, and how far it moves`">{{ otherName }}</th>
          <th scope="col" class="score" title="Out of 100. The bar's colours are the five parts in the key above.">Merit score</th>
          <th scope="col" class="share hide-sm" title="The share of all the jury's points we expect him to get. Hundreds of players get votes, so even the leader's share is small.">Forecast share of votes</th>
          <th v-if="hasResult" scope="col" class="real" title="Where he actually finished in the vote">Real</th>
          <th scope="col" class="ga hide-sm" title="Club goals + assists this season">Goals + assists</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="p in rows" :key="p.player_id">
          <tr :id="`row-${p.player_id}`" :class="{ open: open === p.player_id }">
            <td class="rank num">{{ rankOf(p) }}</td>
            <td class="name">
              <button :aria-expanded="open === p.player_id" :aria-controls="`detail-${p.player_id}`"
                      @click="open = open === p.player_id ? null : p.player_id">
                <PlayerPhoto :id="p.player_id" :name="p.player" :photo="p.photo" :size="40" />
                <span class="who">
                  <span class="player">{{ p.player }}</span>
                  <span class="meta muted">{{ p.team }} · {{ ROLE_NAMES[p.role] }}</span>
                </span>
              </button>
            </td>
            <td class="other num">
              {{ otherOf(p) }}
              <span class="gap" :class="gapClass(p)" :aria-label="gapLabel(p)">{{ gapText(p) }}</span>
            </td>
            <td class="score">
              <div class="score-cell">
                <span class="num value">{{ p.score.toFixed(1) }}</span>
                <PartsBar :player="p" />
              </div>
            </td>
            <td class="share hide-sm">
              <div class="share-cell">
                <span class="share-bar" :style="{ width: `${Math.max(2, (p.projected_share / maxShare) * 120)}px` }" aria-hidden="true"></span>
                <span class="num value">{{ pct(p.projected_share, 1) }}</span>
              </div>
            </td>
            <td v-if="hasResult" class="real num">{{ p.real_rank ?? '–' }}</td>
            <td class="ga num hide-sm">{{ p.goals }} + {{ p.assists }}</td>
          </tr>
          <tr v-if="open === p.player_id" :id="`detail-${p.player_id}`" class="detail-row">
            <td :colspan="cols"><PlayerDetail :player="p" :history="history" /></td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
  <button v-if="sorted.length > SHOWN" class="more" @click="showAll = !showAll">
    {{ showAll ? `Show top ${SHOWN}` : `Show all ${sorted.length}` }}
  </button>
  <p class="note muted">
    <span class="up">↑</span> / <span class="down">↓</span> next to a rank: how many places higher or lower the
    {{ otherName.toLowerCase() }} puts him (shown from 3 places). Forecast share: the share of all the jury's points we
    expect him to get. Hover a column title for more.
  </p>
</template>

<style scoped>
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 13px; margin-bottom: 8px; align-items: center; }
.item { display: inline-flex; align-items: center; gap: 6px; }
.swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
.wrap { background: var(--surface); border: 1px solid var(--border); border-radius: 16px; overflow-x: auto; }
tr { scroll-margin-top: 88px; } /* clear the sticky filter bar */
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 500; font-size: 12px; color: var(--ink-3); padding: 10px 12px; border-bottom: 1px solid var(--grid); white-space: nowrap; }
td { padding: 10px 12px; border-bottom: 1px solid var(--grid); vertical-align: middle; }
tbody tr:not(.detail-row):hover td { background: var(--wash); }
tbody tr:last-child td { border-bottom: 0; }
tr.open td { background: var(--wash); border-bottom-color: transparent; }
.rank { width: 44px; text-align: right; font-weight: 700; }
th.rank { text-align: right; }
.name button { border: 0; background: none; padding: 0; text-align: left; cursor: pointer; display: flex; align-items: center; gap: 12px; }
.who { display: flex; flex-direction: column; min-width: 0; }
.name button:hover .player { text-decoration: underline; text-underline-offset: 3px; }
.name button:focus-visible { outline: 2px solid var(--series-jury); outline-offset: 2px; border-radius: 4px; }
.player { font-weight: 600; }
.meta { font-size: 13px; }
.other { width: 120px; white-space: nowrap; }
.gap { font-size: 11px; font-weight: 600; margin-left: 3px; vertical-align: 1px; }
.gap.up { color: var(--delta-up); }
.gap.down { color: var(--delta-down); }
.score { width: 260px; }
.score-cell, .share-cell { display: flex; align-items: center; gap: 10px; }
.score-cell .value { width: 34px; text-align: right; flex: none; }
.share { width: 210px; }
.share-cell .share-bar { height: 8px; background: var(--series-jury); border-radius: 0 4px 4px 0; flex: none; }
.real { width: 56px; text-align: right; }
.ga { width: 110px; white-space: nowrap; }
.detail-row td { background: var(--wash); padding: 4px 16px 20px 56px; }
td.rank { font-size: 15px; }
.more { margin-top: 12px; border: 1px solid var(--border); background: var(--surface); border-radius: 999px; padding: 6px 14px; cursor: pointer; }
.note { font-size: 13px; margin-top: 8px; }
.note .up { color: var(--delta-up); font-weight: 600; }
.note .down { color: var(--delta-down); font-weight: 600; }
th[title] { text-decoration: underline dotted var(--axis); text-underline-offset: 3px; cursor: help; }
@media (max-width: 720px) {
  .hide-sm { display: none; }
  .score { width: 160px; }
  .detail-row td { padding-left: 16px; }
  .name button { gap: 8px; }
}
</style>
