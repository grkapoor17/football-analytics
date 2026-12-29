<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { History, Index, Ranking, Season } from './types'
import { ordinal, shortDate } from './format'
import AnswerCard from './components/AnswerCard.vue'
import LeaderboardTable from './components/LeaderboardTable.vue'
import NextUp from './components/NextUp.vue'

const DATA = `${import.meta.env.BASE_URL}data`

const index = ref<Index | null>(null)
const season = ref<Season | null>(null)
const rankHistory = ref<History | null>(null)
const selected = ref<number | null>(null)
const ranking = ref<Ranking>('model')
const openId = ref<number | null>(null) // the player whose breakdown is open

// the filter bar sticks to the top; once it has, it gets a hairline and a smaller title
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
    <div ref="sentinel" class="sentinel" aria-hidden="true"></div>
    <header class="bar" :class="{ stuck }">
      <div class="title">
        <p class="eyebrow">Ballon d'Or race</p>
        <h1 v-if="meta">{{ meta.award_year }} Ballon d'Or <span class="muted">· {{ meta.label }} season</span></h1>
      </div>
      <div class="controls" role="group" aria-label="Filters">
        <label class="field">
          <span class="sr-only">Season</span>
          <select v-model.number="selected" :disabled="!index">
            <option v-for="s in index?.seasons ?? []" :key="s.season" :value="s.season">
              {{ s.award_year }} award ({{ s.label }}){{ s.live ? ' · live' : '' }}
            </option>
          </select>
        </label>
        <div class="toggle" role="radiogroup" aria-label="Order by">
          <button role="radio" :aria-checked="ranking === 'model'" :class="{ on: ranking === 'model' }" @click="ranking = 'model'" title="Who should win, on the award's criteria">
            <span class="key" style="background: var(--series-model)" aria-hidden="true"></span>Merit ranking
          </button>
          <button role="radio" :aria-checked="ranking === 'projected'" :class="{ on: ranking === 'projected' }" @click="ranking = 'projected'" title="Who the jury will probably pick">
            <span class="key" style="background: var(--series-jury)" aria-hidden="true"></span>Jury forecast
          </button>
        </div>
      </div>
    </header>

    <p v-if="error" class="error" role="alert">Couldn't load the leaderboard ({{ error }}).</p>

    <main v-if="season && meta" :class="{ dim: loading }" :aria-busy="loading">
      <AnswerCard :meta="meta" :ranking="ranking" :players="season.players" :outside-winner="outsideWinner"
                  :generated-at="season.generated_at" @open="openPlayer" />
      <NextUp :players="season.players" :ranking="ranking" @open="openPlayer" />

      <section class="ranking" aria-labelledby="full-ranking">
        <h2 id="full-ranking">Full {{ ranking === 'model' ? 'merit ranking' : 'jury forecast' }}</h2>
        <div class="explain">
          <div class="box">
            <p class="box-title"><span class="key" style="background: var(--series-model)" aria-hidden="true"></span>Merit ranking</p>
            <p>Who <strong>deserves</strong> it. Every player is scored out of 100 on the award's own criteria, and compared with
              players in the same position, so a defender is judged against defenders.</p>
          </div>
          <div class="box">
            <p class="box-title"><span class="key" style="background: var(--series-jury)" aria-hidden="true"></span>Jury forecast</p>
            <p>Who the jury will <strong>probably pick</strong>, based on how it really voted in
              {{ index?.model?.trained_on ?? 'past awards' }}. Voters reward goals and big tournaments more than the criteria say.</p>
          </div>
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
            <span class="num">{{ ordinal(o.real_rank) }}</span> {{ o.player }} <span class="muted">· {{ o.club }}</span>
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
.page { max-width: 1120px; margin: 0 auto; padding: 12px 20px 64px; }
.sentinel { height: 1px; }
/* sticky filters: season and ranking stay in reach down the whole table */
.bar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px 24px;
  position: sticky; top: 0; z-index: 20; margin: 0 -20px 20px; padding: 12px 20px;
  background: color-mix(in srgb, var(--page) 90%, transparent); backdrop-filter: saturate(1.4) blur(10px);
  transition: box-shadow 0.2s, padding 0.2s; }
.bar.stuck { box-shadow: 0 1px 0 var(--grid); padding-top: 8px; padding-bottom: 8px; align-items: center; }
.bar.stuck .eyebrow { display: none; }
.bar.stuck h1 { font-size: 17px; }
@media (max-width: 720px) { .bar.stuck .title { display: none; } }
.eyebrow { margin: 0 0 2px; font-size: 13px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; color: var(--series-jury); }
h1 { margin: 0; font-size: 24px; font-weight: 750; line-height: 1.2; }
h1 .muted { font-weight: 500; }
h2 { font-size: 18px; font-weight: 700; margin: 0 0 4px; }
.controls { display: flex; flex-wrap: wrap; gap: 10px 12px; align-items: center; }
.field { display: flex; gap: 8px; align-items: center; font-size: 14px; }
select { background: var(--surface); border: 1px solid var(--border); border-radius: 999px; padding: 7px 12px; }
.toggle { display: inline-flex; border: 1px solid var(--border); border-radius: 999px; padding: 3px; background: var(--surface); }
.toggle button { border: 0; background: none; border-radius: 999px; padding: 6px 14px; cursor: pointer; color: var(--ink-2); display: inline-flex; align-items: center; gap: 8px; font-size: 14px; }
.toggle button.on { background: var(--ink-1); color: var(--page); font-weight: 600; }
.toggle button:focus-visible, select:focus-visible { outline: 2px solid var(--series-jury); outline-offset: 2px; }
.key { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.toggle button.on .key { box-shadow: 0 0 0 2px var(--page); }
.ranking { margin-top: 40px; }
.explain { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 8px 0 10px; }
.box { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 12px 16px; font-size: 14px; }
.box p { margin: 0; }
.box-title { font-weight: 700; display: flex; align-items: center; gap: 8px; margin-bottom: 4px !important; }
.lede { max-width: 820px; margin: 0 0 16px; font-size: 13px; }
@media (max-width: 720px) { .explain { grid-template-columns: 1fr; } }
.dim { opacity: 0.5; transition: opacity 0.15s; }
.error { color: var(--ink-1); background: var(--wash); padding: 10px 12px; border-radius: 8px; }
.outside { margin-top: 32px; }
.outside ul { list-style: none; padding: 0; margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px 24px; }
footer { margin-top: 48px; font-size: 13px; border-top: 1px solid var(--grid); padding-top: 16px; }
</style>
