<script setup lang="ts">
// A player's breakdown: an overview, then one tab per part of the model score showing the
// sum with his own numbers and what's behind it, and the full match log. The detail file
// (data/players/<season>/<id>.json) loads when the breakdown opens.
import { computed, ref, watch } from 'vue'
import type { EventRow, History, MatchFilter, Player, PlayerFile, TeamRow } from '../types'
import { COMPETITION_SHORT, PARTS, ROLE_NAMES, ROLE_PLURAL, ordinal, partPoints, pct, roundName, shortDay, stageName } from '../format'
import MatchLog from './MatchLog.vue'
import PlayerPhoto from './PlayerPhoto.vue'
import RankChart from './RankChart.vue'
import StatPercentiles from './StatPercentiles.vue'

const props = defineProps<{ player: Player; history: History | null }>()
const points = computed(() => partPoints(props.player))
const peers = computed(() => ROLE_PLURAL[props.player.role])
const keeper = computed(() => props.player.role === 'GK')

// --- the detail file, cached per player-season ---------------------------------------------
const cache = new Map<string, Promise<PlayerFile>>()
function load(season: number, id: number): Promise<PlayerFile> {
  const key = `${season}/${id}`
  let p = cache.get(key)
  if (!p) {
    p = fetch(`${import.meta.env.BASE_URL}data/players/${key}.json`).then((r) => {
      if (!r.ok) throw new Error(`${r.status}`)
      return r.json() as Promise<PlayerFile>
    })
    p.catch(() => cache.delete(key))
    cache.set(key, p)
  }
  return p
}
const file = ref<PlayerFile | null>(null)
const failed = ref(false)
watch(() => [props.player.season, props.player.player_id] as const, async ([s, id]) => {
  file.value = null
  failed.value = false
  try {
    const f = await load(s, id)
    if (props.player.player_id === id) file.value = f
  } catch {
    failed.value = true
  }
}, { immediate: true })

// --- tabs --------------------------------------------------------------------------------
type Tab = 'overview' | (typeof PARTS)[number]['key'] | 'matches'
const TABS: { key: Tab; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  ...PARTS.map((p) => ({ key: p.key as Tab, label: p.label })),
  { key: 'matches', label: 'Matches' },
]
// ?player=<id>&tab=<tab> opens a tab directly, and the URL follows the open tab
const fromUrl = (() => {
  const q = new URLSearchParams(location.search)
  const t = q.get('tab')
  return Number(q.get('player')) === props.player.player_id && TABS.some((x) => x.key === t) ? (t as Tab) : null
})()
const tab = ref<Tab>(fromUrl ?? 'overview')
const matchFilter = ref<MatchFilter>('all')
watch(tab, (t) => {
  const q = new URLSearchParams(location.search)
  if (t === 'overview') q.delete('tab')
  else q.set('tab', t)
  window.history.replaceState(null, '', `?${q}`)
})
const uid = `pd-${Math.random().toString(36).slice(2, 8)}`
function go(t: Tab, filter: MatchFilter = 'all') {
  tab.value = t
  matchFilter.value = filter
}
function onTabKey(ev: KeyboardEvent) {
  const i = TABS.findIndex((t) => t.key === tab.value)
  const j = ev.key === 'ArrowRight' ? i + 1 : ev.key === 'ArrowLeft' ? i - 1 : -1
  if (j < 0 || j >= TABS.length) return
  tab.value = TABS[j].key
  ;(document.getElementById(`${uid}-tab-${TABS[j].key}`) as HTMLButtonElement | null)?.focus()
}
const partNo = (key: string) => PARTS.findIndex((p) => p.key === key) + 1

// --- overview -----------------------------------------------------------------------------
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
const honours = computed(() => {
  const p = props.player
  const out: string[] = []
  if (p.won_league) out.push('League champion')
  const ucl = uclStage(p.ucl_stage)
  if (ucl) out.push(ucl === 'won it' ? 'Champions League winner' : `Champions League: ${ucl}`)
  if (p.tournament) out.push(`${p.tournament} with ${p.national_team}: ${intlStage.value}, ${p.intl_goals ?? 0} goals + ${p.intl_assists ?? 0} assists`)
  return out
})
const intlStage = computed(() => {
  const st = stageName(props.player.intl_stage, 'intl')
  return st === 'won' ? 'won it' : st
})
const line = computed(() => props.history?.players[String(props.player.player_id)] ?? null)

// --- part helpers -------------------------------------------------------------------------
const f2 = (x: number | null | undefined) => (x ?? 0).toFixed(2)
function uclStage(stage: number | null): string | null {
  if (!stage) return null
  const s = stageName(stage, 'ucl')
  if (s === 'won') return 'won it'
  if (s === 'league phase' && props.player.season < 2024) return 'group stage'
  return s
}
const decisive = computed<EventRow[]>(() =>
  (file.value?.events ?? []).filter((e) => e.kind === 'winner' || e.kind === 'equaliser' || e.kind === 'shootout_save'))
const cards = computed<EventRow[]>(() =>
  (file.value?.events ?? []).filter((e) => e.kind === 'yellow' || e.kind === 'second_yellow' || e.kind === 'red'))
// in-match penalty saves count for club matches (player_season.pen_saved); tournament shootouts are events
const penSaves = computed(() => (keeper.value ? (file.value?.matches ?? []).filter((m) => !m.is_international && (m.pen_saved ?? 0) > 0) : []))
function eventText(e: EventRow): string {
  if (e.kind === 'winner') return e.is_scorer ? 'Winning goal' : 'Assisted the winner'
  if (e.kind === 'equaliser') return e.is_scorer ? 'Late equaliser' : 'Assisted the equaliser'
  if (e.kind === 'shootout_save') return 'Shootout save'
  if (e.kind === 'yellow') return 'Yellow card'
  if (e.kind === 'second_yellow') return 'Second yellow (sent off)'
  return 'Straight red'
}
function teamHonours(t: TeamRow): number {
  return (t.ucl_winner ? 1 : 0) + (t.league_champion ? 0.6 : 0)
}
const defensive = computed(() => ['CB', 'FB', 'GK'].includes(props.player.role))
</script>

<template>
  <div class="detail">
    <div class="head">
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

    <div class="tabs" role="tablist" aria-label="Breakdown" @keydown="onTabKey">
      <button v-for="t in TABS" :id="`${uid}-tab-${t.key}`" :key="t.key" role="tab" :aria-selected="tab === t.key"
              :aria-controls="`${uid}-panel`" :tabindex="tab === t.key ? 0 : -1" :class="{ on: tab === t.key }" @click="go(t.key)">
        <span v-if="partNo(t.key) > 0" class="swatch" :style="{ background: `var(--part-${partNo(t.key)})` }" aria-hidden="true"></span>{{ t.label }}
      </button>
    </div>

    <div :id="`${uid}-panel`" role="tabpanel" :aria-labelledby="`${uid}-tab-${tab}`" class="panel">
      <!-- overview -->
      <div v-if="tab === 'overview'" class="grid">
        <div>
          <h3>Model score {{ player.score.toFixed(1) }}</h3>
          <table class="parts">
            <caption class="sr-only">Model score parts: the part's value from 0 to 1, times its weight, gives its points. Select a part for its breakdown.</caption>
            <thead><tr><th scope="col">Part</th><th scope="col" class="r">0–1</th><th scope="col" class="r">Points</th></tr></thead>
            <tbody>
              <tr v-for="(part, i) in PARTS" :key="part.key">
                <th scope="row">
                  <button class="part-link" @click="go(part.key)">
                    <span class="swatch" :style="{ background: `var(--part-${i + 1})` }" aria-hidden="true"></span>
                    {{ part.label }} <span class="muted">× {{ part.weight }}</span> <span class="chev" aria-hidden="true">›</span>
                  </button>
                </th>
                <td class="r num">{{ (player[part.key] ?? 0).toFixed(2) }}</td>
                <td class="r num">{{ points[i].toFixed(1) }}</td>
              </tr>
            </tbody>
          </table>
          <p class="muted small">Select a part to see what's behind it.</p>
        </div>
        <div>
          <h3>Season</h3>
          <dl class="tiles">
            <div v-for="t in tiles" :key="t.label" class="tile">
              <dt>{{ t.label }}</dt>
              <dd class="num">{{ t.value }}</dd>
              <dd v-if="t.sub" class="sub muted">{{ t.sub }}</dd>
            </div>
          </dl>
          <p class="muted small tiles-note">Club matches.<template v-if="player.tournament"> {{ player.tournament }} games are in the match log.</template></p>
          <ul class="facts">
            <li>Projected vote {{ ordinal(player.projected_rank) }}: {{ pct(player.projected_share, 1) }} of jury points</li>
            <li v-if="player.real_rank">Real result {{ ordinal(player.real_rank) }}: {{ pct(player.real_points_share ?? 0, 1) }} of points</li>
            <li v-for="h in honours" :key="h">{{ h }}</li>
          </ul>
          <button class="link" @click="go('matches')">Every match ›</button>
        </div>
        <div v-if="history" class="wide">
          <h3>Rank over time</h3>
          <RankChart v-if="line && history.dates.length >= 2" :dates="history.dates" :model="line.model" :projected="line.projected" />
          <p v-else class="muted small">Daily snapshots started on {{ history.dates[0] ?? 'the first run' }}; the chart appears once there are two days.</p>
        </div>
      </div>

      <template v-else>
        <p v-if="failed" class="muted">Couldn't load this player's details.</p>
        <p v-else-if="!file" class="muted">Loading…</p>

        <!-- season performance -->
        <div v-else-if="tab === 'season_performance'">
          <div class="sum" style="--c: var(--part-1)">
            <p class="eq num">
              <span>{{ f2(player.perf_pct) }}<small>average percentile</small></span> ×
              <span>{{ f2(player.availability) }}<small>availability</small></span> =
              <span class="res">{{ f2(player.season_performance) }}</span> ×&nbsp;25 =
              <strong>{{ points[0].toFixed(1) }} points</strong>
            </p>
            <p class="muted small">
              Average percentile across his {{ file.stats.length }} stats, compared with {{ peers }} with 900+ minutes.
              Availability: {{ player.minutes.toLocaleString('en-GB') }} of {{ player.possible_minutes.toLocaleString('en-GB') }}
              possible minutes, with full credit from 90%.
            </p>
          </div>
          <StatPercentiles :stats="file.stats" which="season" :peers="peers" color="var(--part-1)" />
          <button class="link" @click="go('matches')">Every match ›</button>
        </div>

        <!-- big matches -->
        <div v-else-if="tab === 'big_match'">
          <div class="sum" style="--c: var(--part-2)">
            <p v-if="player.big_pct != null" class="eq num">
              <span>{{ f2(player.big_pct) }}<small>big-match percentile</small></span> ×
              <span>{{ f2(Math.min(1, player.big_minutes_w / 540)) }}<small>{{ Math.round(player.big_minutes_w) }} of 540 weighted min</small></span> =
              <span class="res">{{ f2(player.big_match) }}</span> ×&nbsp;20 =
              <strong>{{ points[1].toFixed(1) }} points</strong>
            </p>
            <p v-else class="eq">Under 180 weighted big-match minutes, so no big-match percentile: <strong>0 points</strong>.</p>
            <p class="muted small">
              {{ player.big_apps }} big matches<template v-if="player.big_intl_apps">, {{ player.big_intl_apps }} of them for
              {{ player.national_team ?? 'his country' }}</template>. Champions League and national-team tournament knockouts count
              ×1.1 (round of 16) up to ×2 (final); league and Champions League games against teams in the top quarter of their
              league ×1. Full weight from 540 weighted minutes (six full big matches).
            </p>
          </div>
          <StatPercentiles v-if="player.big_pct != null" :stats="file.stats" which="big" :peers="peers" color="var(--part-2)" />
          <h3>The big matches</h3>
          <MatchLog :matches="file.matches" :events="file.events" filter="big" :show-filters="false" :keeper="keeper" />
        </div>

        <!-- decisive moments -->
        <div v-else-if="tab === 'decisive_moments'">
          <div class="sum" style="--c: var(--part-3)">
            <p class="eq num">
              <span>{{ player.decisive_pts.toFixed(2) }}<small>decisive points</small></span> →
              <span class="res">{{ f2(player.decisive_moments) }}<small>{{ ordinal(Math.round(player.decisive_moments * 100)) }} percentile</small></span> ×&nbsp;10 =
              <strong>{{ points[2].toFixed(1) }} points</strong>
            </p>
            <p class="muted small">
              The percentile is among {{ peers }}. A winning goal is worth 1, a late equaliser 0.6; ×1.5 from the 80th minute,
              ×2 in Champions League and national-team tournament knockouts, ×3 in a final; setting one up earns half.<template v-if="keeper"> Keepers also get
              1 per penalty saved and 0.5 × stage per shootout save.</template>
            </p>
          </div>
          <table v-if="decisive.length || penSaves.length" class="events">
            <caption class="sr-only">Decisive moments and the points each earned</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Match</th><th scope="col">Moment</th><th scope="col" class="r">Points</th></tr></thead>
            <tbody>
              <tr v-for="(e, i) in decisive" :key="`e${i}`">
                <td class="num muted nowrap">{{ e.match_date ? shortDay(e.match_date) : '' }}</td>
                <td>{{ e.is_home ? 'vs' : 'at' }} <strong>{{ e.opponent }}</strong> <span class="muted">{{ e.team_goals }}–{{ e.team_conceded }} · {{ COMPETITION_SHORT[e.competition ?? ''] ?? e.competition }} {{ roundName(e.round) }}</span></td>
                <td>{{ eventText(e) }}<span v-if="e.minute != null && e.kind !== 'shootout_save'" class="muted">, {{ e.minute }}'</span></td>
                <td class="r num">{{ (e.pts ?? 0).toFixed(2) }}</td>
              </tr>
              <tr v-for="m in penSaves" :key="`p${m.fixture_id}`">
                <td class="num muted nowrap">{{ shortDay(m.match_date) }}</td>
                <td>{{ m.is_home ? 'vs' : 'at' }} <strong>{{ m.opponent }}</strong> <span class="muted">{{ m.team_goals }}–{{ m.team_conceded }}</span></td>
                <td>Penalty saved{{ (m.pen_saved ?? 0) > 1 ? ` ×${m.pen_saved}` : '' }}</td>
                <td class="r num">{{ (m.pen_saved ?? 0).toFixed(2) }}</td>
              </tr>
            </tbody>
            <tfoot><tr><th scope="row" colspan="3">Total</th><td class="r num">{{ player.decisive_pts.toFixed(2) }}</td></tr></tfoot>
          </table>
          <p v-else class="muted">No winners, late equalisers or saves that decided a match this season.</p>
        </div>

        <!-- team and honours -->
        <div v-else-if="tab === 'team_honours'">
          <div class="sum" style="--c: var(--part-4)">
            <p class="eq num">
              0.7 × <span>{{ f2(player.team_component) }}<small>team</small></span> ×
              <span>{{ f2(player.availability) }}<small>availability</small></span> + 0.3 ×
              <span>{{ f2(player.output_pct) }}<small>share percentile</small></span> =
              <span class="res">{{ f2(player.team_honours) }}</span> ×&nbsp;35 =
              <strong>{{ points[3].toFixed(1) }} points</strong>
            </p>
            <p class="muted small">
              Team = 0.45 × honours + 0.30 × how far in the Champions League
              + 0.25 × league strength (points per game, percentile across the top-5 leagues), weighted by his minutes at each club.
              Honours: Champions League 1, league title 0.6, a tournament win (World Cup 1, Euros or Copa América 0.8, Africa Cup
              of Nations or Asian Cup 0.6), added up and divided by 1.6 (so the double = 1), capped at 1.
              Share: his {{ defensive ? 'tackles, interceptions and blocks were' : 'goals + assists were' }}
              {{ pct(player.output_share ?? 0) }} of his team's {{ defensive ? 'defensive actions' : 'goals' }} in the matches he played.
            </p>
          </div>
          <div class="teams">
            <div v-for="t in file.teams" :key="t.team_id" class="team">
              <h3>{{ t.team }} <span class="muted small">{{ t.minutes.toLocaleString('en-GB') }} min in {{ t.apps }} apps</span></h3>
              <dl>
                <div v-if="t.competition">
                  <dt>{{ t.competition }}</dt>
                  <dd>
                    <strong class="num">{{ ordinal(t.league_rank ?? 0) }}</strong> of {{ t.league_teams }},
                    <span class="num">{{ t.points }}</span> pts from {{ t.played }}
                    <span v-if="t.league_champion" class="badge">Champions</span>
                    <span v-else-if="!t.complete" class="muted"> · season in progress</span>
                  </dd>
                </div>
                <div>
                  <dt>Champions League</dt>
                  <dd>
                    <template v-if="uclStage(t.ucl_stage)">{{ uclStage(t.ucl_stage) }}</template><span v-else class="muted">not in it</span>
                    <span v-if="t.ucl_winner" class="badge">Winners</span>
                  </dd>
                </div>
                <div><dt>League strength</dt><dd class="num">{{ ordinal(Math.round((t.strength ?? 0) * 100)) }} percentile</dd></div>
                <div><dt>Honours value</dt><dd class="num">{{ f2(teamHonours(t)) }}</dd></div>
              </dl>
            </div>
            <div v-if="player.tournament" class="team">
              <h3>{{ player.national_team }} <span class="muted small">{{ player.tournament }}</span></h3>
              <dl>
                <div><dt>Reached</dt><dd>{{ intlStage }} <span v-if="player.won_intl" class="badge">Winners</span></dd></div>
                <div><dt>Goals + assists</dt><dd class="num">{{ player.intl_goals ?? 0 }} + {{ player.intl_assists ?? 0 }}</dd></div>
                <div><dt>Honours value</dt><dd class="num">+{{ f2(player.intl_honour) }}</dd></div>
              </dl>
            </div>
          </div>
          <p class="muted small">
            A tournament win adds to the club honours above. Its knockout games also count as big matches and its winning goals
            as decisive moments; its group games, minutes and per-90s don't count for season performance. Domestic cups aren't
            in the data yet.
          </p>
        </div>

        <!-- fair play -->
        <div v-else-if="tab === 'fair_play'">
          <div class="sum" style="--c: var(--part-5)">
            <p class="eq num">
              1 − 0.3 × <span>{{ player.straight_reds }}<small>straight reds</small></span> − 0.1 ×
              <span>{{ player.second_yellows }}<small>second yellows</small></span> =
              <span class="res">{{ f2(player.fair_play) }}</span> ×&nbsp;10 =
              <strong>{{ points[4].toFixed(1) }} points</strong>
            </p>
            <p class="muted small">
              Fair play stands in for the award's "class and fair play" criterion: everyone starts on full marks and loses them
              for being sent off. Single yellow cards don't count; he had {{ player.yellows }}.
            </p>
          </div>
          <table v-if="cards.length" class="events">
            <caption class="sr-only">Cards</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Match</th><th scope="col">Card</th></tr></thead>
            <tbody>
              <tr v-for="(e, i) in cards" :key="i">
                <td class="num muted nowrap">{{ e.match_date ? shortDay(e.match_date) : '' }}</td>
                <td>{{ e.is_home ? 'vs' : 'at' }} <strong>{{ e.opponent ?? 'unknown' }}</strong> <span class="muted">{{ COMPETITION_SHORT[e.competition ?? ''] ?? e.competition }}</span></td>
                <td><span class="card" :class="e.kind === 'yellow' ? 'y' : 'r'" aria-hidden="true"></span>{{ eventText(e) }}<span v-if="e.minute != null" class="muted">, {{ e.minute }}'</span></td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted">No cards this season.</p>
        </div>

        <!-- matches -->
        <div v-else-if="tab === 'matches'">
          <MatchLog :matches="file.matches" :events="file.events" :filter="matchFilter" :keeper="keeper" />
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.detail { padding-top: 8px; }
.head { display: flex; align-items: center; gap: 16px; }
.head p { margin: 0; }
.head .name { font-size: 20px; font-weight: 650; line-height: 1.2; }
.head .ranks { margin-top: 4px; font-size: 14px; }
.tabs { display: flex; gap: 4px; margin: 16px 0 12px; overflow-x: auto; border-bottom: 1px solid var(--grid); }
.tabs button { border: 0; background: none; padding: 8px 12px; font-size: 13px; color: var(--ink-2); cursor: pointer; white-space: nowrap;
  border-bottom: 2px solid transparent; margin-bottom: -1px; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink-1); font-weight: 600; border-bottom-color: var(--ink-1); }
.tabs button:focus-visible { outline: 2px solid var(--series-jury); outline-offset: -2px; border-radius: 4px; }
.swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; flex: none; }
.grid { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(220px, 1fr); gap: 16px 40px; }
.wide { grid-column: 1 / -1; }
h3 { font-size: 13px; font-weight: 600; margin: 12px 0 8px; color: var(--ink-2); }
.parts { border-collapse: collapse; width: 100%; font-size: 14px; }
.parts th, .parts td { padding: 2px 0; border: 0; text-align: left; font-weight: 400; }
.parts thead th { font-size: 12px; color: var(--ink-3); }
.part-link { border: 0; background: none; padding: 3px 6px 3px 0; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; text-align: left; border-radius: 6px; }
.part-link:hover { text-decoration: underline; text-underline-offset: 3px; }
.part-link:focus-visible { outline: 2px solid var(--series-jury); outline-offset: 2px; }
.chev { color: var(--ink-3); }
.r { text-align: right !important; width: 64px; }
.small { font-size: 12px; margin: 8px 0 0; }
.tiles { margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; display: flex; flex-direction: column; }
.tile dt { order: 1; font-size: 12px; color: var(--ink-3); }
.tile dd { margin: 0; font-size: 24px; font-weight: 700; line-height: 1.15; }
.tile .sub { order: 2; font-size: 11px; font-weight: 400; line-height: 1.3; }
.facts { margin: 12px 0 8px; padding-left: 18px; font-size: 14px; }
.tiles-note { margin: 6px 0 0; }
.facts li { margin: 2px 0; }
.link { border: 0; background: none; padding: 0; margin-top: 8px; font-weight: 600; cursor: pointer; color: var(--ink-1); font-size: 14px; }
.link:hover { text-decoration: underline; text-underline-offset: 3px; }
/* the part's sum, with his numbers */
.sum { border-left: 3px solid var(--c); background: var(--surface); border-radius: 0 12px 12px 0; padding: 12px 16px; margin-bottom: 16px; }
.eq { margin: 0; font-size: 16px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 8px; }
.eq span { display: inline-flex; flex-direction: column; align-items: center; font-weight: 700; font-size: 18px; }
.eq small { font-weight: 400; font-size: 11px; color: var(--ink-3); }
.eq .res { padding: 0 6px; border-radius: 6px; background: var(--wash); }
.eq strong { font-size: 18px; }
.events { width: 100%; border-collapse: collapse; font-size: 13px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
.events th, .events td { padding: 7px 10px; border-bottom: 1px solid var(--grid); text-align: left; font-weight: 400; }
.events thead th { font-size: 12px; color: var(--ink-3); }
.events tfoot th, .events tfoot td { border-bottom: 0; font-weight: 600; }
.nowrap { white-space: nowrap; }
.teams { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; }
.team { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 4px 16px 12px; }
.team dl { margin: 0; font-size: 14px; }
.team dl div { display: flex; gap: 12px; padding: 3px 0; }
.team dt { color: var(--ink-3); width: 130px; flex: none; }
.team dd { margin: 0; }
.badge { display: inline-block; margin-left: 6px; font-size: 11px; font-weight: 700; padding: 1px 7px; border-radius: 999px; background: var(--part-4); color: #0b0b0b; }
.card { width: 8px; height: 11px; border-radius: 1.5px; display: inline-block; margin-right: 6px; vertical-align: -1px; }
.card.y { background: #fab219; }
.card.r { background: #d03b3b; }
@media (max-width: 720px) { .grid { grid-template-columns: 1fr; } }
</style>
