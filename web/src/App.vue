<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { History, Index, Ranking, Season } from './types'
import { ordinal, pct, shortDate } from './format'
import LeaderboardTable from './components/LeaderboardTable.vue'

const DATA = `${import.meta.env.BASE_URL}data`

const index = ref<Index | null>(null)
const season = ref<Season | null>(null)
const rankHistory = ref<History | null>(null)
const selected = ref<number | null>(null)
const ranking = ref<Ranking>('model')
const initialPlayer = ref<number | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

async function getJson<T>(name: string): Promise<T> {
  const r = await fetch(`${DATA}/${name}`)
  if (!r.ok) throw new Error(`${name}: ${r.status}`)
  return r.json() as Promise<T>
}

// ?season=2023&rank=projected, so a view can be linked
function readUrl() {
  const q = new URLSearchParams(location.search)
  const s = Number(q.get('season'))
  if (q.get('rank') === 'projected') ranking.value = 'projected'
  const pl = Number(q.get('player'))
  if (Number.isFinite(pl) && pl > 0) initialPlayer.value = pl
  return Number.isFinite(s) && s > 0 ? s : null
}
function writeUrl() {
  if (!index.value || selected.value == null) return
  const q = new URLSearchParams()
  if (selected.value !== index.value.live_season) q.set('season', String(selected.value))
  if (ranking.value === 'projected') q.set('rank', 'projected')
  const s = q.toString()
  window.history.replaceState(null, '', s ? `?${s}` : location.pathname)
}

onMounted(async () => {
  try {
    index.value = await getJson<Index>('index.json')
    const wanted = readUrl()
    const ok = index.value.seasons.some((s) => s.season === wanted)
    selected.value = ok ? wanted : index.value.live_season
    rankHistory.value = await getJson<History>('history.json').catch(() => null)
  } catch (e) {
    error.value = String(e)
  }
})

watch(selected, async (s) => {
  if (s == null) return
  loading.value = true // the previous season stays on screen, dimmed, until the new one lands
  try {
    season.value = await getJson<Season>(`season-${s}.json`)
    error.value = null
  } catch (e) {
    error.value = String(e)
  } finally {
    loading.value = false
  }
  writeUrl()
})
watch(ranking, writeUrl)

const meta = computed(() => index.value?.seasons.find((s) => s.season === selected.value) ?? null)
const winner = computed(() => season.value?.players.find((p) => p.real_rank === 1) ?? null)
const outsideWinner = computed(() => season.value?.outside_pool.find((o) => o.real_rank === 1) ?? null)
</script>

<template>
  <div class="page">
    <header>
      <p class="eyebrow muted">Ballon d'Or race</p>
      <h1 v-if="meta">
        {{ meta.award_year }} Ballon d'Or
        <span class="secondary">· {{ meta.label }} season</span>
      </h1>
      <p class="lede secondary">
        Two rankings side by side. The <strong>model ranking</strong> scores players on the official criteria and
        judges each position against its peers. The <strong>projected vote</strong> is who the jury is likely to pick, learned
        from how it voted in {{ index?.model?.trained_on ?? 'past awards' }}. The interesting part is where they disagree.
      </p>
    </header>

    <div class="controls" role="group" aria-label="Filters">
      <label class="field">
        <span class="muted">Season</span>
        <select v-model.number="selected" :disabled="!index">
          <option v-for="s in index?.seasons ?? []" :key="s.season" :value="s.season">
            {{ s.award_year }} award ({{ s.label }}){{ s.live ? ' · live' : '' }}
          </option>
        </select>
      </label>
      <div class="toggle" role="radiogroup" aria-label="Order by">
        <button role="radio" :aria-checked="ranking === 'model'" :class="{ on: ranking === 'model' }" @click="ranking = 'model'">
          <span class="key" style="background: var(--series-model)" aria-hidden="true"></span>Model ranking
        </button>
        <button role="radio" :aria-checked="ranking === 'projected'" :class="{ on: ranking === 'projected' }" @click="ranking = 'projected'">
          <span class="key" style="background: var(--series-jury)" aria-hidden="true"></span>Projected vote
        </button>
      </div>
    </div>

    <p v-if="error" class="error" role="alert">Couldn't load the leaderboard ({{ error }}).</p>

    <section v-if="season && meta" :class="{ dim: loading }" :aria-busy="loading">
      <p v-if="meta.live" class="status secondary">
        Live: {{ pct(meta.season_progress) }} of the league season played. Data as of {{ shortDate(season.generated_at) }}.
        Mid-season, the honours part barely separates players, because no titles have been decided yet.
      </p>
      <p v-else-if="winner" class="status secondary">
        Won by <strong>{{ winner.player }}</strong>. Model ranking {{ ordinal(winner.model_rank) }}, projected vote
        {{ ordinal(winner.projected_rank) }}. Past seasons' projections come from the final model, so they've seen
        the result (see the backtest in the repo for honest numbers).
      </p>
      <p v-else-if="outsideWinner" class="status secondary">
        Won by <strong>{{ outsideWinner.player }}</strong> ({{ outsideWinner.club }}), who is outside the model (top-5 leagues only).
      </p>

      <LeaderboardTable :players="season.players" :ranking="ranking" :has-result="meta.has_result"
                        :history="meta.live ? rankHistory : null" :initial-open="initialPlayer" />

      <div v-if="season.outside_pool.length" class="outside">
        <h2>In the real top 30 but not in the model</h2>
        <p class="muted">The model covers the top-5 leagues and the Champions League, with at least 900 minutes.</p>
        <ul>
          <li v-for="o in season.outside_pool" :key="o.real_rank">
            <span class="num">{{ ordinal(o.real_rank) }}</span> {{ o.player }} <span class="muted">· {{ o.club }}</span>
          </li>
        </ul>
      </div>
    </section>

    <footer class="muted">
      Data: API-Football, top-5 leagues + Champions League + World Cup / Euros / Copa América.
      Rebuilt every night.<template v-if="index"> Last build {{ shortDate(index.generated_at) }}.</template>
    </footer>
  </div>
</template>

<style scoped>
.page { max-width: 1120px; margin: 0 auto; padding: 32px 20px 64px; }
.eyebrow { margin: 0 0 4px; font-size: 13px; letter-spacing: 0.02em; }
h1 { margin: 0 0 12px; font-size: 28px; font-weight: 650; line-height: 1.2; }
h2 { font-size: 16px; margin: 0 0 4px; }
.lede { max-width: 760px; margin: 0 0 24px; }
.controls { display: flex; flex-wrap: wrap; gap: 12px 20px; align-items: center; margin-bottom: 16px; }
.field { display: flex; gap: 8px; align-items: center; font-size: 14px; }
select { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; }
.toggle { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; background: var(--surface); }
.toggle button { border: 0; background: none; border-radius: 999px; padding: 6px 14px; cursor: pointer; color: var(--ink-2); display: inline-flex; align-items: center; gap: 8px; }
.toggle button.on { background: var(--wash); color: var(--ink-1); font-weight: 600; }
.toggle button:focus-visible, select:focus-visible { outline: 2px solid var(--series-jury); outline-offset: 2px; }
.key { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.status { margin: 0 0 12px; font-size: 14px; max-width: 860px; }
.dim { opacity: 0.5; transition: opacity 0.15s; }
.error { color: var(--ink-1); background: var(--wash); padding: 10px 12px; border-radius: 8px; }
.outside { margin-top: 32px; }
.outside ul { list-style: none; padding: 0; margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px 24px; }
footer { margin-top: 48px; font-size: 13px; border-top: 1px solid var(--grid); padding-top: 16px; }
</style>
