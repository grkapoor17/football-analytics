<script setup lang="ts">
import { computed } from 'vue'
import type { History, Player } from '../types'
import { PARTS, ROLE_NAMES, ROLE_PLURAL, ordinal, partPoints, pct, stageName } from '../format'
import RankChart from './RankChart.vue'
import PlayerPhoto from './PlayerPhoto.vue'

const props = defineProps<{ player: Player; history: History | null }>()
const points = computed(() => partPoints(props.player))

const honours = computed(() => {
  const p = props.player
  const out: string[] = []
  if (p.won_league) out.push('League champion')
  const ucl = stageName(p.ucl_stage, 'ucl')
  if (ucl) out.push(ucl === 'won' ? 'Champions League winner' : `Champions League: ${ucl}`)
  if (p.tournament) {
    const st = stageName(p.intl_stage, 'intl')
    out.push(`${p.tournament} with ${p.national_team}: ${st === 'won' ? 'won it' : st}` +
      `, ${p.intl_goals ?? 0} goals + ${p.intl_assists ?? 0} assists`)
  }
  return out
})
const tiles = computed(() => {
  const p = props.player
  const t = [
    { label: 'Goals', value: String(p.goals) },
    { label: 'Assists', value: String(p.assists) },
    { label: 'Minutes', value: p.minutes.toLocaleString('en-GB'), sub: `${p.apps} apps` },
  ]
  if (p.rating) t.push({ label: 'Avg rating', value: p.rating.toFixed(2) })
  if (p.winning_goals || p.equalisers) t.push({ label: 'Decisive goals', value: String(p.winning_goals + p.equalisers), sub: `${p.winning_goals} winners · ${p.equalisers} equalisers` })
  if (p.shootout_stops) t.push({ label: 'Shootout saves', value: String(p.shootout_stops) })
  return t
})
const line = computed(() => props.history?.players[String(props.player.player_id)] ?? null)
</script>

<template>
  <div class="detail">
    <div class="head wide">
      <PlayerPhoto :id="player.player_id" :name="player.player" :photo="player.photo" :size="88" />
      <div>
        <p class="name">{{ player.player }}</p>
        <p class="muted">{{ player.team }} · {{ ROLE_NAMES[player.role] }}</p>
        <p class="ranks secondary">
          Model <strong class="num">{{ ordinal(player.model_rank) }}</strong> ·
          projected vote <strong class="num">{{ ordinal(player.projected_rank) }}</strong>
          <template v-if="player.real_rank"> · real <strong class="num">{{ ordinal(player.real_rank) }}</strong></template>
        </p>
      </div>
    </div>
    <div class="col">
      <h3>Model score {{ player.score.toFixed(1) }}</h3>
      <table class="parts">
        <caption class="sr-only">Model score parts: the part's value from 0 to 1, times its weight, gives its points.</caption>
        <thead><tr><th scope="col">Part</th><th scope="col" class="r">0–1</th><th scope="col" class="r">Points</th></tr></thead>
        <tbody>
          <tr v-for="(part, i) in PARTS" :key="part.key">
            <th scope="row">
              <span class="swatch" :style="{ background: `var(--part-${i + 1})` }" aria-hidden="true"></span>
              {{ part.label }} <span class="muted">× {{ part.weight }}</span>
            </th>
            <td class="r num">{{ (player[part.key] ?? 0).toFixed(2) }}</td>
            <td class="r num">{{ points[i].toFixed(1) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="muted small">
        Performance parts are percentiles among {{ ROLE_PLURAL[player.role] }} with 900+ minutes.
        Season performance is scaled by availability.
      </p>
    </div>

    <div class="col">
      <h3>Season</h3>
      <dl class="tiles">
        <div v-for="t in tiles" :key="t.label" class="tile">
          <dt>{{ t.label }}</dt>
          <dd class="num">{{ t.value }}</dd>
          <dd v-if="t.sub" class="sub muted">{{ t.sub }}</dd>
        </div>
      </dl>
      <ul class="facts">
        <li>Projected vote {{ ordinal(player.projected_rank) }}: {{ pct(player.projected_share, 1) }} of jury points</li>
        <li v-if="player.real_rank">Real result {{ ordinal(player.real_rank) }}: {{ pct(player.real_points_share ?? 0, 1) }} of points</li>
        <li v-for="h in honours" :key="h">{{ h }}</li>
      </ul>
    </div>

    <div v-if="history" class="col wide">
      <h3>Rank over time</h3>
      <RankChart v-if="line && history.dates.length >= 2" :dates="history.dates" :model="line.model" :projected="line.projected" />
      <p v-else class="muted small">
        Daily snapshots started on {{ history.dates[0] ?? 'the first run' }}; the chart appears once there are two days.
      </p>
    </div>
  </div>
</template>

<style scoped>
.detail { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(220px, 1fr); gap: 16px 40px; padding-top: 8px; }
.wide { grid-column: 1 / -1; }
.head { display: flex; align-items: center; gap: 16px; padding-top: 8px; }
.head p { margin: 0; }
.head .name { font-size: 20px; font-weight: 650; line-height: 1.2; }
.head .ranks { margin-top: 4px; font-size: 14px; }
h3 { font-size: 13px; font-weight: 600; margin: 8px 0; color: var(--ink-2); }
.parts { border-collapse: collapse; width: 100%; font-size: 14px; }
.parts th, .parts td { padding: 3px 0; border: 0; text-align: left; font-weight: 400; }
.parts thead th { font-size: 12px; color: var(--ink-3); }
.r { text-align: right !important; width: 64px; }
.swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; margin-right: 6px; vertical-align: -1px; }
.small { font-size: 12px; margin: 8px 0 0; }
.tiles { margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; display: flex; flex-direction: column; }
.tile dt { order: 1; font-size: 12px; color: var(--ink-3); }
.tile dd { margin: 0; font-size: 24px; font-weight: 700; line-height: 1.15; }
.tile .sub { order: 2; font-size: 11px; font-weight: 400; line-height: 1.3; }
.facts { margin: 12px 0 0; padding-left: 18px; font-size: 14px; }
.facts li { margin: 2px 0; }
@media (max-width: 720px) { .detail { grid-template-columns: 1fr; } }
</style>
