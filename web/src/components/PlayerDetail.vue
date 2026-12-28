<script setup lang="ts">
import { computed } from 'vue'
import type { History, Player } from '../types'
import { PARTS, ROLE_NAMES, ordinal, partPoints, pct, stageName } from '../format'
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
        Performance parts are percentiles among {{ ROLE_NAMES[player.role].toLowerCase() }}s with 900+ minutes.
        Season performance is scaled by availability.
      </p>
    </div>

    <div class="col">
      <h3>Season</h3>
      <dl>
        <div><dt>Minutes</dt><dd class="num">{{ player.minutes.toLocaleString('en-GB') }} in {{ player.apps }} apps</dd></div>
        <div><dt>Goals + assists</dt><dd class="num">{{ player.goals }} + {{ player.assists }}</dd></div>
        <div v-if="player.winning_goals || player.equalisers">
          <dt>Decisive goals</dt><dd class="num">{{ player.winning_goals }} winners, {{ player.equalisers }} equalisers</dd>
        </div>
        <div v-if="player.shootout_stops"><dt>Shootout saves</dt><dd class="num">{{ player.shootout_stops }}</dd></div>
        <div v-if="player.rating"><dt>Average rating</dt><dd class="num">{{ player.rating.toFixed(2) }}</dd></div>
        <div><dt>Projected vote</dt><dd>{{ ordinal(player.projected_rank) }}, {{ pct(player.projected_share, 1) }} of jury points</dd></div>
        <div v-if="player.real_rank"><dt>Real result</dt><dd>{{ ordinal(player.real_rank) }}, {{ pct(player.real_points_share ?? 0, 1) }} of points</dd></div>
      </dl>
      <ul v-if="honours.length" class="honours">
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
dl { margin: 0; font-size: 14px; }
dl div { display: flex; gap: 12px; padding: 3px 0; }
dt { color: var(--ink-3); width: 128px; flex: none; }
dd { margin: 0; }
.honours { margin: 8px 0 0; padding-left: 18px; font-size: 14px; }
@media (max-width: 720px) { .detail { grid-template-columns: 1fr; } }
</style>
