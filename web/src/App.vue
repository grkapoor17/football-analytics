<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { History, Index, Ranking, Season } from './types'
import { ordinal, shortDate } from './format'
import BallotSlip from './components/BallotSlip.vue'
import LeaderboardTable from './components/LeaderboardTable.vue'

const DATA = `${import.meta.env.BASE_URL}data`

const index = ref<Index | null>(null)
const season = ref<Season | null>(null)
const rankHistory = ref<History | null>(null)
const selected = ref<number | null>(null)
const ranking = ref<Ranking>('model')
const openId = ref<number | null>(null) // the player whose breakdown is open

// the filter strip sticks to the top; once it has, it gets a rule and a small title (opacity only, no layout change)
const sentinel = ref<HTMLElement | null>(null)
const stuck = ref(false)
let io: IntersectionObserver | null = null
onMounted(() => {
  if (!sentinel.value) return
  io = new IntersectionObserver(([e]) => { stuck.value = !e.isIntersecting })
  io.observe(sentinel.value)
})
onBeforeUnmount(() => io?.disconnect())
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
  if (Number.isFinite(pl) && pl > 0) openId.value = pl
  return Number.isFinite(s) && s > 0 ? s : null
}
function writeUrl() {
  if (!index.value || selected.value == null) return
  const q = new URLSearchParams()
  if (selected.value !== index.value.live_season) q.set('season', String(selected.value))
  if (ranking.value === 'projected') q.set('rank', 'projected')
  if (openId.value != null) q.set('player', String(openId.value))
  // the breakdown owns &tab=; keep it while the same player stays open
  const now = new URLSearchParams(location.search)
  if (openId.value != null && now.get('player') === String(openId.value) && now.get('tab')) q.set('tab', now.get('tab') as string)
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

watch(selected, async (s, before) => {
  if (s == null) return
  if (before != null) openId.value = null // a new season closes the breakdown (a ?player= link keeps it on load)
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
watch([ranking, openId], writeUrl)

// from the answer card or a card: open that player's row and bring it into view
async function openPlayer(id: number) {
  openId.value = id
  await nextTick()
  document.getElementById(`row-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const meta = computed(() => index.value?.seasons.find((s) => s.season === selected.value) ?? null)
const outsideWinner = computed(() => season.value?.outside_pool.find((o) => o.real_rank === 1) ?? null)
</script>

<template>
  <div class="page">
    <!-- the masthead scrolls away; only the thin filter strip below it sticks, and it never changes height
         (a bar that shrinks as it sticks moves the page under the reader and makes slow scrolling judder) -->
    <div class="masthead">
      <p class="site">jury.football</p>
      <h1 v-if="meta" class="cond">Ballon d'Or {{ meta.award_year }}, the ballot</h1>
    </div>
    <div ref="sentinel" class="sentinel" aria-hidden="true"></div>
    <header class="bar" :class="{ stuck }">
      <p v-if="meta" class="mini cond" aria-hidden="true">Ballon d'Or {{ meta.award_year }}</p>
      <div class="controls" role="group" aria-label="Filters">
        <label class="field">
          <span class="sr-only">Season</span>
          <select v-model.number="selected" :disabled="!index">
            <option v-for="s in index?.seasons ?? []" :key="s.season" :value="s.season">
              {{ s.award_year }} award, {{ s.label }} season{{ s.live ? ' (live)' : '' }}
            </option>
          </select>
        </label>
        <!-- ballot tick boxes, one choice: order the page by either ranking -->
        <div class="ticks" role="radiogroup" aria-label="Order by">
          <button role="radio" :aria-checked="ranking === 'model'" :class="{ on: ranking === 'model' }" @click="ranking = 'model'" title="Who should win, on the award's criteria">
            <span class="box" aria-hidden="true"><span v-if="ranking === 'model'" class="pen">✓</span></span>Merit ranking
          </button>
          <button role="radio" :aria-checked="ranking === 'projected'" :class="{ on: ranking === 'projected' }" @click="ranking = 'projected'" title="Who the jury will probably pick">
            <span class="box" aria-hidden="true"><span v-if="ranking === 'projected'" class="pen">✓</span></span>Jury forecast
          </button>
        </div>
      </div>
    </header>

    <p v-if="error" class="error" role="alert">Couldn't load the leaderboard ({{ error }}).</p>

    <main v-if="season && meta" :class="{ dim: loading }" :aria-busy="loading">
      <BallotSlip :meta="meta" :ranking="ranking" :players="season.players" :outside-winner="outsideWinner"
                  :generated-at="season.generated_at" @open="openPlayer" />

      <section class="ranking" aria-labelledby="full-ranking">
        <h2 id="full-ranking" class="cond">Full {{ ranking === 'model' ? 'merit ranking' : 'jury forecast' }}</h2>
        <!-- how to read the ballot: the two rankings, side by side, as printed notes -->
        <div class="explain">
          <p><strong>Merit ranking</strong>, printed. Who deserves it. Every player is scored out of 100 on the award's own
            criteria, and compared with players in the same position, so a defender is judged against defenders.</p>
          <p><strong class="pen">Jury forecast</strong>, in pen. Who the jury will probably pick, based on how it really voted
            in {{ index?.model?.trained_on ?? 'past awards' }}. Voters reward goals and big tournaments more than the criteria say.</p>
        </div>
        <p class="lede muted">
          The interesting part is where the two disagree.
          <template v-if="meta.live"> Mid-season no trophies are decided yet, so the team part barely separates players.</template>
          <template v-else> For past seasons the jury forecast has already seen the result, so it looks better here than it would
            have live.</template>
        </p>
        <LeaderboardTable v-model:open="openId" :players="season.players" :ranking="ranking" :has-result="meta.has_result"
                          :history="meta.live ? rankHistory : null" />
      </section>

      <div v-if="season.outside_pool.length" class="outside">
        <h2>In the real top 30 but outside our player pool</h2>
        <p class="muted">Both rankings cover the top-5 leagues and the Champions League, with at least 900 minutes.</p>
        <ul>
          <li v-for="o in season.outside_pool" :key="o.real_rank">
            <span class="num cond">{{ ordinal(o.real_rank) }}</span> {{ o.player }} <span class="muted">({{ o.club }})</span>
          </li>
        </ul>
      </div>
    </main>

    <footer class="muted">
      Data and photos: API-Football, top-5 leagues + Champions League + domestic cups + World Cup / Euros / Copa América / Africa Cup of
      Nations / Asian Cup.
      Rebuilt every night.<template v-if="index"> Last build {{ shortDate(index.generated_at) }}.</template>
    </footer>
  </div>
</template>

<style scoped>
.page { max-width: 1120px; margin: 0 auto; padding: 12px 24px 64px; }
.sentinel { height: 1px; }
.masthead { padding: 18px 0 6px; }
/* sticky filters: season and ranking stay in reach down the whole table. Fixed height: nothing inside changes size when it sticks */
.bar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 28px;
  position: sticky; top: 0; z-index: 20; margin: 0 -24px 22px; padding: 10px 24px;
  background: var(--page); transition: box-shadow 0.2s; }
.bar.stuck { box-shadow: 0 2px 0 var(--ink-1); }
.mini { margin: 0; font-size: 24px; line-height: 1; opacity: 0; visibility: hidden; transition: opacity 0.2s, visibility 0.2s; }
.bar.stuck .mini { opacity: 1; visibility: visible; }
.controls { margin-left: auto; }
@media (max-width: 720px) { .mini { display: none; } }
.site { margin: 0 0 6px; font-weight: 800; font-stretch: 75%; font-size: 15px; color: var(--ink-3); }
h1 { margin: 0; font-size: 60px; font-weight: 850; font-stretch: 66%; line-height: 0.95; letter-spacing: -0.01em; }
h2 { font-size: 36px; font-weight: 850; font-stretch: 66%; line-height: 1; margin: 0 0 10px; }
.controls { display: flex; flex-wrap: wrap; gap: 10px 22px; align-items: center; }
.field { display: flex; gap: 8px; align-items: center; font-size: 14px; }
select { background: transparent; border: 0; border-bottom: 1.5px solid var(--ink-1); border-radius: 0; padding: 5px 4px 5px 0; cursor: pointer; }
.ticks { display: inline-flex; gap: 18px; }
.ticks button { border: 0; background: none; padding: 4px 0; cursor: pointer; color: var(--ink-1); display: inline-flex; align-items: center; gap: 8px; font-size: 14px; }
.ticks button.on { font-weight: 650; }
.box { width: 20px; height: 20px; border: 1.5px solid var(--ink-1); background: var(--surface); position: relative; flex: none; }
.box .pen { position: absolute; left: 1px; top: -11px; font-size: 27px; line-height: 1; }
.ticks button:focus-visible, select:focus-visible { outline: 2px solid var(--pen); outline-offset: 3px; }
.ranking { margin-top: 48px; }
.explain { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 40px; margin: 0 0 8px; font-size: 14px; max-width: 980px; }
.explain p { margin: 0; color: var(--ink-2); }
.explain strong { color: var(--ink-1); }
.explain strong.pen { font-size: 17px; color: var(--pen); }
.lede { max-width: 820px; margin: 0 0 18px; font-size: 13px; }
@media (max-width: 720px) {
  .explain { grid-template-columns: 1fr; }
  h1 { font-size: 40px; }
  .masthead { padding-top: 12px; }
}
.dim { opacity: 0.5; transition: opacity 0.15s; }
.error { color: var(--ink-1); background: var(--surface); border-left: 3px solid var(--delta-down); padding: 10px 12px; }
.outside { margin-top: 36px; }
.outside h2 { font-size: 26px; }
.outside ul { list-style: none; padding: 0; margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px 24px; }
.outside .cond { font-size: 17px; }
footer { margin-top: 48px; font-size: 13px; border-top: 2px dashed var(--axis); padding-top: 16px; }
</style>
