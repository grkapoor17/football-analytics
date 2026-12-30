<script setup lang="ts">
// A player's breakdown: an overview, then one tab per part of the model score showing the
// sum with his own numbers and what's behind it, and the full match log. The detail file
// (data/players/<season>/<id>.json) loads when the breakdown opens.
import { computed, ref, watch } from 'vue'
import type { EventRow, History, MatchFilter, Player, PlayerFile, TeamRow } from '../types'
import { COMPETITION_SHORT, PARTS, ROLE_NAMES, ROLE_PLURAL, cupStage, ordinal, partPoints, pct, roundName, shortDay, stageName } from '../format'
import MatchLog from './MatchLog.vue'
import PlayerPhoto from './PlayerPhoto.vue'
import RankChart from './RankChart.vue'
import StatPercentiles from './StatPercentiles.vue'
import PartSummary from './PartSummary.vue'
import { bigVerdict, decisiveVerdict, fairVerdict, seasonVerdict, teamVerdict } from '../explain'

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
  if (p.winning_goals || p.equalisers) t.push({ label: 'Decisive goals', value: String(p.winning_goals + p.equalisers), sub: `${p.winning_goals} winners, ${p.equalisers} equalisers` })
  if (p.shootout_stops) t.push({ label: 'Shootout saves', value: String(p.shootout_stops) })
  return t
})
const honours = computed(() => {
  const p = props.player
  const out: string[] = []
  if (p.won_league) out.push('League champion')
  if (p.cup_won) out.push(`${p.cup_won} winner`)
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
// in-match penalty saves count for league + UCL matches (player_season.pen_saved); cup and tournament shootouts are events
const penSaves = computed(() => (keeper.value ? (file.value?.matches ?? []).filter((m) => !m.is_international && !m.is_cup && (m.pen_saved ?? 0) > 0) : []))
function eventText(e: EventRow): string {
  if (e.kind === 'winner') return e.is_scorer ? 'Winning goal' : 'Assisted the winner'
  if (e.kind === 'equaliser') return e.is_scorer ? 'Late equaliser' : 'Assisted the equaliser'
  if (e.kind === 'shootout_save') return 'Shootout save'
  if (e.kind === 'yellow') return 'Yellow card'
  if (e.kind === 'second_yellow') return 'Second yellow (sent off)'
  return 'Straight red'
}
function teamHonours(t: TeamRow): number {
  return (t.ucl_winner ? 1 : 0) + (t.league_champion ? 0.6 : 0) + (t.cup_winner ? 0.2 : 0)
}
const defensive = computed(() => ['CB', 'FB', 'GK'].includes(props.player.role))
const verdicts = computed(() => {
  const p = props.player, f = file.value
  if (!f) return null
  return { season: seasonVerdict(p, f), big: bigVerdict(p), decisive: decisiveVerdict(p, f), team: teamVerdict(p, f), fair: fairVerdict(p) }
})
</script>

<template>
  <div class="detail">
    <div class="head">
      <PlayerPhoto :id="player.player_id" :name="player.player" :photo="player.photo" :size="88" />
      <div>
        <p class="name cond">{{ player.player }}</p>
        <p class="muted">{{ player.team }}, {{ ROLE_NAMES[player.role].charAt(0).toLowerCase() + ROLE_NAMES[player.role].slice(1) }}</p>
        <p class="ranks secondary">
          Merit <strong class="num cond">{{ ordinal(player.model_rank) }}</strong>,
          jury forecast <strong class="num pen">{{ ordinal(player.projected_rank) }}</strong>
          <template v-if="player.real_rank">, real result <strong class="num cond">{{ ordinal(player.real_rank) }}</strong></template>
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
          <h3>Merit score <span class="cond big num">{{ player.score.toFixed(1) }}</span></h3>
          <table class="parts">
            <caption class="sr-only">Merit score parts: the points he earned out of the most each part can give. Select a part for its breakdown.</caption>
            <thead><tr><th scope="col">Part</th><th scope="col"><span class="sr-only">Share of the part's points</span></th><th scope="col" class="r">Points</th></tr></thead>
            <tbody>
              <tr v-for="(part, i) in PARTS" :key="part.key">
                <th scope="row">
                  <button class="part-link" @click="go(part.key)">
                    <span class="swatch" :style="{ background: `var(--part-${i + 1})` }" aria-hidden="true"></span>
                    {{ part.label }} <span class="chev" aria-hidden="true">›</span>
                  </button>
                </th>
                <td class="bar-cell" aria-hidden="true">
                  <span class="mini"><span :style="{ width: `${Math.max(1, (points[i] / part.weight) * 100)}%`, background: `var(--part-${i + 1})` }"></span></span>
                </td>
                <td class="r num nowrap"><strong>{{ points[i].toFixed(1) }}</strong> <span class="muted">/ {{ part.weight }}</span></td>
              </tr>
            </tbody>
          </table>
          <p class="muted small">Points out of the most each part can give. Select a part to see what's behind it.</p>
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
          <p class="muted small tiles-note">League and Champions League matches. Cup<template v-if="player.tournament"> and {{ player.tournament }}</template> games are in the match log.</p>
          <ul class="facts">
            <li>Jury forecast <span class="pen">{{ ordinal(player.projected_rank) }}</span>: {{ pct(player.projected_share, 1) }} of jury points</li>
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
        <p v-else-if="!file || !verdicts" class="muted">Loading…</p>

        <!-- season performance -->
        <div v-else-if="tab === 'season_performance'">
          <PartSummary :n="1" label="Season performance" :points="points[0]" :max="25" :verdict="verdicts.season">
            <p class="eq num">
              <span>{{ f2(player.perf_pct) }}<small>stats (average)</small></span> ×
              <span>{{ f2(player.availability) }}<small>minutes played</small></span> =
              <span class="res">{{ f2(player.season_performance) }}</span> ×&nbsp;25 =
              <strong>{{ points[0].toFixed(1) }} points</strong>
            </p>
            <ul>
              <li>Each of his {{ file.stats.length }} stats is compared with {{ peers }} who've played 900+ minutes: 0 means the
                lowest of them, 1 the highest. The stats are below.</li>
              <li>The average is multiplied by how much he played: {{ player.minutes.toLocaleString('en-GB') }} of
                {{ player.possible_minutes.toLocaleString('en-GB') }} possible minutes, with full credit from 90%.</li>
              <li>Worth up to 25 of the 100 points.</li>
            </ul>
          </PartSummary>
          <StatPercentiles :stats="file.stats" which="season" :peers="peers" color="var(--part-1)" />
          <button class="link" @click="go('matches')">Every match ›</button>
        </div>

        <!-- big matches -->
        <div v-else-if="tab === 'big_match'">
          <PartSummary :n="2" label="Big matches" :points="points[1]" :max="20" :verdict="verdicts.big">
            <p v-if="player.big_pct != null" class="eq num">
              <span>{{ f2(player.big_pct) }}<small>big-match stats (average)</small></span> ×
              <span>{{ f2(Math.min(1, player.big_minutes_w / 540)) }}<small>how many big matches</small></span> =
              <span class="res">{{ f2(player.big_match) }}</span> ×&nbsp;20 =
              <strong>{{ points[1].toFixed(1) }} points</strong>
            </p>
            <ul>
              <li>Big matches: Champions League and national-team tournament knockouts, domestic cup semi-finals and finals, plus
                any club game against a team in the top quarter of its league.</li>
              <li>Later rounds count more: round of 16 ×1.1, quarter-final ×1.3, semi-final ×1.6, final ×2. Domestic cups a notch
                less: semi-final ×1.3, final ×1.6.</li>
              <li>The same stats as season performance, in those games only, compared with {{ peers }}.</li>
              <li>Full weight after about six full big matches; fewer and it's scaled down, under two and it scores nothing.</li>
              <li>Worth up to 20 of the 100 points.</li>
            </ul>
          </PartSummary>
          <StatPercentiles v-if="player.big_pct != null" :stats="file.stats" which="big" :peers="peers" color="var(--part-2)" />
          <h3>The big matches</h3>
          <MatchLog :matches="file.matches" :events="file.events" filter="big" :show-filters="false" :keeper="keeper" />
        </div>

        <!-- decisive moments -->
        <div v-else-if="tab === 'decisive_moments'">
          <PartSummary :n="3" label="Decisive moments" :points="points[2]" :max="10" :verdict="verdicts.decisive">
            <p class="eq num">
              <span>{{ player.decisive_pts.toFixed(2) }}<small>decisive points</small></span> →
              <span class="res">{{ f2(player.decisive_moments) }}<small>ranked against {{ peers }}</small></span> ×&nbsp;10 =
              <strong>{{ points[2].toFixed(1) }} points</strong>
            </p>
            <ul>
              <li>A winning goal is worth 1 point, a late equaliser 0.6.</li>
              <li>From the 80th minute ×1.5; in Champions League and tournament knockouts ×2; in a final ×3. In domestic cups: semi-final
                ×1.5, final ×2, and earlier rounds only count against top-flight sides.</li>
              <li>Setting one up earns half.<template v-if="keeper"> Keepers also get 1 per penalty saved, and half a knockout's
                worth per shootout save.</template></li>
              <li>His points are then ranked against {{ peers }}: 1 means the most of anyone. Worth up to 10 of the 100 points.</li>
            </ul>
          </PartSummary>
          <table v-if="decisive.length || penSaves.length" class="events">
            <caption class="sr-only">Decisive moments and the points each earned</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Match</th><th scope="col">Moment</th><th scope="col" class="r">Points</th></tr></thead>
            <tbody>
              <tr v-for="(e, i) in decisive" :key="`e${i}`">
                <td class="num muted nowrap">{{ e.match_date ? shortDay(e.match_date) : '' }}</td>
                <td>{{ e.is_home ? 'vs' : 'at' }} <strong>{{ e.opponent }}</strong> <span class="muted">{{ e.team_goals }}–{{ e.team_conceded }}, {{ COMPETITION_SHORT[e.competition ?? ''] ?? e.competition }} {{ roundName(e.round) }}</span></td>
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
          <PartSummary :n="4" label="Team and honours" :points="points[3]" :max="35" :verdict="verdicts.team">
            <p class="eq num">
              0.7 × <span>{{ f2(player.team_component) }}<small>team's season</small></span> ×
              <span>{{ f2(player.availability) }}<small>minutes played</small></span> + 0.3 ×
              <span>{{ f2(player.output_pct) }}<small>his share, ranked</small></span> =
              <span class="res">{{ f2(player.team_honours) }}</span> ×&nbsp;35 =
              <strong>{{ points[3].toFixed(1) }} points</strong>
            </p>
            <ul>
              <li>70% is his team's season, scaled by how much he played. Trophies count most: Champions League 1, league title
                0.6, domestic cup 0.2, World Cup 1, Euros or Copa América 0.8, Africa Cup of Nations or Asian Cup 0.6 (added up, with the double
                as the maximum). Then how far his team went in the Champions League, and how strong it was in its league.</li>
              <li>30% is his share of what his team did when he played ({{ defensive ? 'tackles, interceptions and blocks' :
                'goals plus assists against its goals' }}), ranked against {{ peers }}.</li>
              <li>Worth up to 35 of the 100 points, the biggest part, as in the award's own criteria.</li>
            </ul>
          </PartSummary>
          <div class="teams">
            <div v-for="t in file.teams" :key="t.team_id" class="team">
              <h3>{{ t.team }} <span class="muted small">{{ t.minutes.toLocaleString('en-GB') }} min in {{ t.apps }} apps</span></h3>
              <dl>
                <div v-if="t.competition">
                  <dt>{{ t.competition }}</dt>
                  <dd>
                    <strong class="num">{{ ordinal(t.league_rank ?? 0) }}</strong> of {{ t.league_teams }},
                    <span class="num">{{ t.points }}</span> points from {{ t.played }} games<span v-if="!t.league_champion && !t.complete"
                      class="muted">, season in progress</span>
                    <span v-if="t.league_champion" class="badge">Champions</span>
                  </dd>
                </div>
                <div>
                  <dt>Champions League</dt>
                  <dd>
                    <template v-if="uclStage(t.ucl_stage)">{{ uclStage(t.ucl_stage) }}</template><span v-else class="muted">not in it</span>
                    <span v-if="t.ucl_winner" class="badge">Winners</span>
                  </dd>
                </div>
                <div v-if="t.cup_competition">
                  <dt>{{ t.cup_competition }}</dt>
                  <dd>{{ cupStage(t.cup_round, t.cup_winner) }} <span v-if="t.cup_winner" class="badge">Winners</span></dd>
                </div>
                <div><dt>Points per game</dt><dd>{{ (t.strength ?? 0) >= 0.995 ? 'the best of all top-5 league teams'
                  : `better than ${Math.round((t.strength ?? 0) * 100)}% of top-5 league teams` }}</dd></div>
                <div><dt>Trophy value</dt><dd class="num">{{ f2(teamHonours(t)) }}</dd></div>
              </dl>
            </div>
            <div v-if="player.tournament" class="team">
              <h3>{{ player.national_team }} <span class="muted small">{{ player.tournament }}</span></h3>
              <dl>
                <div><dt>Reached</dt><dd>{{ intlStage }} <span v-if="player.won_intl" class="badge">Winners</span></dd></div>
                <div><dt>Goals + assists</dt><dd class="num">{{ player.intl_goals ?? 0 }} + {{ player.intl_assists ?? 0 }}</dd></div>
                <div><dt>Trophy value</dt><dd class="num">+{{ f2(player.intl_honour) }}</dd></div>
              </dl>
            </div>
          </div>
          <p class="muted small">
            Cups and tournaments count where the award's criteria point: winning one adds to the honours above, their knockout
            games count as big matches, and their winning goals as decisive moments. Their minutes and per-90s don't count for
            season performance, minutes played or his share of the team's output: those stay league and Champions League.
          </p>
        </div>

        <!-- fair play -->
        <div v-else-if="tab === 'fair_play'">
          <PartSummary :n="5" label="Fair play" :points="points[4]" :max="10" :verdict="verdicts.fair">
            <p class="eq num">
              1 − 0.3 × <span>{{ player.straight_reds }}<small>straight reds</small></span> − 0.1 ×
              <span>{{ player.second_yellows }}<small>second yellows</small></span> =
              <span class="res">{{ f2(player.fair_play) }}</span> ×&nbsp;10 =
              <strong>{{ points[4].toFixed(1) }} points</strong>
            </p>
            <ul>
              <li>Stands in for the award's "class and fair play" criterion.</li>
              <li>Everyone starts with full marks. A straight red costs 3 points, a second yellow 1. Single yellows don't count.</li>
              <li>Worth up to 10 of the 100 points.</li>
            </ul>
          </PartSummary>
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
.head .name { font-size: 30px; line-height: 1.05; }
.head .ranks { margin-top: 4px; font-size: 14px; }
.head .ranks .cond { font-size: 17px; }
.head .ranks .pen { font-size: 17px; }
.facts .pen { font-size: 16px; }
.tabs { display: flex; gap: 4px; margin: 16px 0 12px; overflow-x: auto; border-bottom: 1px solid var(--grid); }
.tabs button { border: 0; background: none; padding: 8px 12px; font-size: 13px; color: var(--ink-2); cursor: pointer; white-space: nowrap;
  border-bottom: 2px solid transparent; margin-bottom: -1px; display: inline-flex; align-items: center; gap: 6px; }
.tabs button.on { color: var(--ink-1); font-weight: 650; border-bottom: 3px solid var(--ink-1); }
.tabs button:focus-visible { outline: 2px solid var(--pen); outline-offset: -2px; }
.swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; flex: none; }
.grid { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(220px, 1fr); gap: 16px 40px; }
.wide { grid-column: 1 / -1; }
h3 { font-size: 14px; font-weight: 650; margin: 14px 0 8px; color: var(--ink-1); }
h3 .big { font-size: 22px; margin-left: 4px; }
.parts { border-collapse: collapse; width: 100%; font-size: 14px; }
.parts th, .parts td { padding: 2px 0; border: 0; text-align: left; font-weight: 400; }
.parts thead th { font-size: 12px; color: var(--ink-3); }
.part-link { border: 0; background: none; padding: 3px 6px 3px 0; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; text-align: left; border-radius: 6px; }
.part-link:hover { text-decoration: underline; text-underline-offset: 3px; }
.part-link:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }
.chev { color: var(--ink-3); }
.bar-cell { width: 40%; padding: 0 12px !important; }
.mini { display: block; height: 6px; border-radius: 999px; background: var(--track); overflow: hidden; }
.mini span { display: block; height: 100%; border-radius: 999px; }
.r { text-align: right !important; width: 84px; }
.small { font-size: 12px; margin: 8px 0 0; }
.tiles { margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }
.tile { background: var(--surface); border: 1.5px solid var(--ink-3); padding: 8px 12px; display: flex; flex-direction: column; }
.tile dt { order: 1; font-size: 12px; color: var(--ink-3); }
.tile dd { margin: 0; font-size: 28px; font-weight: 800; font-stretch: 72%; line-height: 1.1; }
.tile .sub { order: 2; font-size: 11px; font-weight: 400; font-stretch: 100%; line-height: 1.3; }
.facts { margin: 12px 0 8px; padding-left: 18px; font-size: 14px; }
.tiles-note { margin: 6px 0 0; }
.facts li { margin: 2px 0; }
.link { border: 0; background: none; padding: 0; margin-top: 8px; font-weight: 600; cursor: pointer; color: var(--ink-1); font-size: 14px; }
.link:hover { text-decoration: underline; text-underline-offset: 3px; }
/* the sums inside "How it's scored" */
.eq { margin: 0; font-size: 16px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 8px; }
.eq span { display: inline-flex; flex-direction: column; align-items: center; font-weight: 700; font-size: 18px; }
.eq small { font-weight: 400; font-size: 11px; color: var(--ink-3); }
.eq .res { padding: 0 6px; border: 1.5px solid var(--ink-3); }
.eq strong { font-size: 18px; }
.events { width: 100%; border-collapse: collapse; font-size: 13px; background: var(--surface); border-top: 2px solid var(--ink-1); }
.events th, .events td { padding: 7px 10px; border-bottom: 1px solid var(--grid); text-align: left; font-weight: 400; }
.events thead th { font-size: 12px; color: var(--ink-3); }
.events tfoot th, .events tfoot td { border-bottom: 0; font-weight: 600; }
.nowrap { white-space: nowrap; }
.teams { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; }
.team { background: var(--surface); border-top: 2px solid var(--ink-1); padding: 4px 16px 12px; }
.team dl { margin: 0; font-size: 14px; }
.team dl div { display: flex; gap: 12px; padding: 3px 0; }
.team dt { color: var(--ink-3); width: 130px; flex: none; }
.team dd { margin: 0; }
.badge { display: inline-block; margin-left: 6px; font-size: 12px; font-weight: 800; font-stretch: 80%; padding: 0 6px; border: 1.5px solid var(--gold); color: var(--gold); border-radius: 2px; transform: rotate(-3deg); }
.card { width: 8px; height: 11px; border-radius: 1.5px; display: inline-block; margin-right: 6px; vertical-align: -1px; }
.card.y { background: #fab219; }
.card.r { background: #d03b3b; }
/* minmax(0, 1fr), not 1fr: a plain 1fr track grows to its widest child (the rank chart starts at 560px) */
@media (max-width: 720px) { .grid { grid-template-columns: minmax(0, 1fr); } }
/* phone: a smaller head, the tabs as wrapping chips (a sideways-scrolling strip hid most of them), three tiles a row */
@media (max-width: 600px) {
  .head { gap: 12px; }
  .head :deep(.photo) { width: 60px !important; height: 60px !important; }
  .head .name { font-size: 24px; }
  .head .ranks { font-size: 13px; }
  .tabs { flex-wrap: wrap; gap: 6px; overflow: visible; border-bottom: 0; margin: 14px 0 10px; }
  .tabs button { border: 1.5px solid var(--ink-3); background: var(--surface); margin: 0; padding: 4px 9px; font-size: 12.5px; }
  .tabs button.on { background: var(--ink-1); color: var(--page); border: 1.5px solid var(--ink-1); }
  .tiles { grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); }
}
</style>
