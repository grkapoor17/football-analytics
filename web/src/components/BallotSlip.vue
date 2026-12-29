<script setup lang="ts">
// The top of the page as a ballot slip: the season's answer in a sentence, then the top five
// of the chosen ranking. The merit ranking is printed; the jury forecast is written over it in
// pen (a ring where it agrees, the place it moves him to where it doesn't). The other ranking's
// top five that miss this list are written in by hand underneath. A row opens that player.
import { computed } from 'vue'
import type { Outside, Player, Ranking, SeasonMeta } from '../types'
import { ROLE_NAMES, ordinal, pct, shortDate } from '../format'
import PartsBar from './PartsBar.vue'
import PlayerPhoto from './PlayerPhoto.vue'

const props = defineProps<{
  meta: SeasonMeta
  ranking: Ranking
  players: Player[]
  outsideWinner: Outside | null
  generatedAt: string
}>()
const emit = defineEmits<{ open: [id: number] }>()

const merit = computed(() => props.ranking === 'model')
const rankOf = (p: Player) => (merit.value ? p.model_rank : p.projected_rank)
const otherOf = (p: Player) => (merit.value ? p.projected_rank : p.model_rank)
const byModel = computed(() => [...props.players].sort((a, b) => a.model_rank - b.model_rank))
const byVote = computed(() => [...props.players].sort((a, b) => a.projected_rank - b.projected_rank))
const top = computed(() => (merit.value ? byModel.value : byVote.value).slice(0, 5))
const leader = computed(() => top.value[0])
const winner = computed(() => props.players.find((p) => p.real_rank === 1) ?? null)
// the other ranking's top five that this list leaves out
const writeIns = computed(() => (merit.value ? byVote.value : byModel.value).slice(0, 5).filter((p) => rankOf(p) > 5))

const question = computed(() => {
  const y = props.meta.award_year
  if (props.meta.live) {
    return merit.value ? `Who's leading the ${y} Ballon d'Or race?` : `Who would the jury pick for the ${y} Ballon d'Or today?`
  }
  return merit.value ? `Who deserved the ${y} Ballon d'Or?` : `Who did the jury's habits point to in ${y}?`
})

// the answer as segments, so names can be bold without v-html
type Seg = { t: string; b?: boolean }
const answer = computed<Seg[]>(() => {
  const m = byModel.value[0], v = byVote.value[0], w = winner.value, ow = props.outsideWinner
  const same = m.player_id === v.player_id
  if (props.meta.live) {
    if (merit.value) {
      return same
        ? [{ t: m.player, b: true }, { t: ` tops the merit ranking on ${m.score.toFixed(1)} and leads the jury forecast too.` }]
        : [{ t: m.player, b: true }, { t: ` tops the merit ranking on ${m.score.toFixed(1)}. The jury forecast has ` }, { t: v.player, b: true }, { t: ' first.' }]
    }
    return [{ t: v.player, b: true }, { t: `, with ${pct(v.projected_share, 1)} of the jury's points. The merit ranking has him ${ordinal(v.model_rank)}.` }]
  }
  const lead = merit.value ? m : v
  const how = merit.value ? 'The merit ranking picks ' : 'The jury forecast has '
  const detail = merit.value ? ` (score ${m.score.toFixed(1)})` : ` first (${pct(v.projected_share, 1)} of points)`
  if (w && w.player_id === lead.player_id) return [{ t: how }, { t: lead.player, b: true }, { t: `${detail}, and the jury agreed.` }]
  const segs: Seg[] = [{ t: how }, { t: lead.player, b: true }, { t: `${detail}. ` }]
  if (w) segs.push({ t: 'The jury chose ' }, { t: w.player, b: true }, { t: `, ${ordinal(rankOf(w))} here.` })
  else if (ow) segs.push({ t: 'The jury chose ' }, { t: ow.player, b: true }, { t: `, who played outside the top-5 leagues (${ow.club}).` })
  return segs
})

const sub = computed(() => {
  if (props.meta.live) return `${pct(props.meta.season_progress)} of the league season played, so no trophies are decided yet.`
  return merit.value ? 'The full season, trophies included.' : 'Past forecasts have already seen the result, so they look better than they would have live.'
})

const role = (p: Player) => { const r = ROLE_NAMES[p.role]; return r.charAt(0).toLowerCase() + r.slice(1) }
function leadLine(p: Player): string {
  const bits = [`${p.goals} ${p.goals === 1 ? 'goal' : 'goals'}`, `${p.assists} ${p.assists === 1 ? 'assist' : 'assists'}`]
  if (p.rating) bits.push(`${p.rating.toFixed(2)} average rating`)
  return bits.join(', ')
}
// the pen note beside a jury rank: how far the jury moves him from his merit place
function moved(p: Player): string {
  const d = p.projected_rank - p.model_rank
  if (d === 0) return ''
  return d > 0 ? `↓ ${d} lower` : `↑ ${-d} higher`
}
</script>

<template>
  <section class="ballot" aria-labelledby="ballot-q">
    <div class="head">
      <div>
        <p id="ballot-q" class="q">{{ question }}</p>
        <h2 class="a">
          <template v-for="(s, i) in answer" :key="i"><strong v-if="s.b">{{ s.t }}</strong><template v-else>{{ s.t }}</template></template>
        </h2>
        <p class="sub">{{ sub }}</p>
      </div>
      <p class="key">
        <span><b>Printed:</b> who deserves it, on the award's criteria</span>
        <span><b class="pen">In pen:</b> where the jury will probably put him</span>
      </p>
    </div>

    <div class="cols" aria-hidden="true">
      <span>Rank</span><span>Player</span><span class="r">Merit score</span><span class="bar-col">Made up of</span>
      <span class="c">{{ merit ? 'Jury forecast' : 'Share of jury points' }}</span>
    </div>
    <ol class="rows">
      <li v-for="(p, i) in top" :key="p.player_id">
        <button class="row" :class="{ lead: i === 0 }" @click="emit('open', p.player_id)">
          <span class="rank" :class="merit ? 'cond' : 'pen hand-box'">{{ rankOf(p) }}</span>
          <span class="who">
            <PlayerPhoto :id="p.player_id" :name="p.player" :photo="p.photo" :size="i === 0 ? 72 : 46" />
            <span class="txt">
              <span class="name cond">{{ p.player }}</span>
              <span class="club">{{ p.team }}, {{ role(p) }}</span>
              <span v-if="i === 0" class="line">{{ leadLine(p) }}</span>
            </span>
            <span v-if="winner && winner.player_id === p.player_id" class="stamp">Won the vote</span>
          </span>
          <span class="score">
            <span class="cond num">{{ p.score.toFixed(1) }}</span>
            <span v-if="!merit" class="merit-rank">merit {{ ordinal(p.model_rank) }}</span>
          </span>
          <span class="bar-col"><span class="bar" :style="{ width: '170px' }"><PartsBar :player="p" /></span></span>
          <span class="jury">
            <template v-if="merit">
              <span class="mark">
                <span class="pen n">{{ otherOf(p) }}</span>
                <svg v-if="!moved(p)" class="ring" width="58" height="48" viewBox="0 0 58 48" aria-hidden="true">
                  <path d="M30 4C13 3 3 13 4 25c1 12 13 19 27 18 14-1 23-10 22-21C52 10 41 3 27 6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
                </svg>
              </span>
              <span v-if="moved(p)" class="pen note">{{ moved(p) }}</span>
              <span class="sr-only">{{ moved(p) ? `, ${moved(p).slice(2)} than his merit place` : ', the same as his merit place' }}</span>
            </template>
            <span v-else class="pen n share">{{ pct(p.projected_share, 1) }}</span>
          </span>
        </button>
      </li>
    </ol>

    <div v-if="writeIns.length" class="writein">
      <p class="lbl">{{ merit ? "The jury's top five, not on the printed list" : 'The merit top five, not on this list' }}</p>
      <p :class="merit ? 'pen names' : 'names printed'">
        <button v-for="p in writeIns" :key="p.player_id" @click="emit('open', p.player_id)">
          {{ p.player }}
          <small>({{ merit ? `jury ${p.projected_rank}, merit ${p.model_rank}` : `merit ${p.model_rank}, jury ${p.projected_rank}` }})</small>
        </button>
      </p>
    </div>

    <div class="perf" aria-hidden="true"></div>
    <div class="stub">
      <span>Counted {{ shortDate(generatedAt) }}</span>
      <button class="link" @click="emit('open', leader.player_id)">See {{ leader.player }}'s breakdown</button>
    </div>
  </section>
</template>

<style scoped>
.ballot { background: var(--surface); box-shadow: var(--shadow); }
.head { display: grid; grid-template-columns: 1fr auto; gap: 16px 32px; padding: 24px 32px 18px; border-bottom: 2px solid var(--ink-1); }
.q { margin: 0 0 6px; font-size: 14px; color: var(--ink-3); }
.a { margin: 0; font-size: 25px; line-height: 1.22; font-weight: 500; max-width: 34ch; text-wrap: pretty; }
.a strong { font-weight: 750; }
.sub { margin: 8px 0 0; font-size: 14px; color: var(--ink-3); max-width: 62ch; }
.key { margin: 0; align-self: end; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; font-size: 13px; color: var(--ink-3); text-align: right; }
.key b { color: var(--ink-1); font-weight: 700; }
.key b.pen { color: var(--pen); font-size: 16px; }

.cols, .row { display: grid; grid-template-columns: 64px minmax(0, 1fr) 132px 190px 130px; align-items: center; }
.cols { padding: 10px 32px 6px; font-size: 12px; color: var(--ink-3); border-bottom: 1px solid var(--grid); }
.r { text-align: right; padding-right: 22px; }
.c { text-align: center; }
.rows { list-style: none; margin: 0; padding: 0; }
.rows li { border-bottom: 1px solid var(--grid); }
.row { width: 100%; border: 0; background: none; padding: 14px 32px; text-align: left; cursor: pointer; }
.row:hover { background: var(--wash); }
.row:hover .name { text-decoration: underline; text-decoration-thickness: 2px; text-underline-offset: 4px; }
.row:focus-visible { outline: 2px solid var(--pen); outline-offset: -2px; }

.rank { width: 44px; height: 44px; border: 2px solid var(--ink-1); display: grid; place-items: center; font-size: 26px; line-height: 1; }
.rank.hand-box { border-color: var(--pen); border-width: 1.5px; font-size: 28px; }
.lead .rank { width: 52px; height: 52px; font-size: 32px; }
.lead .rank.cond { background: var(--gold); border-color: var(--gold); color: var(--on-gold); }
.who { display: flex; align-items: center; gap: 14px; min-width: 0; }
.txt { display: flex; flex-direction: column; min-width: 0; }
.name { font-size: 26px; line-height: 1.05; }
.lead .name { font-size: 38px; }
.club { font-size: 13px; color: var(--ink-3); margin-top: 3px; }
.line { font-size: 14px; margin-top: 4px; color: var(--ink-1); }
.stamp { flex: none; margin-left: 6px; border: 2px solid var(--gold); color: var(--gold); font-weight: 800; font-stretch: 80%; font-size: 13px;
  padding: 2px 8px; transform: rotate(-4deg); border-radius: 3px; }
.score { text-align: right; padding-right: 22px; display: flex; flex-direction: column; align-items: flex-end; }
.score .cond { font-size: 28px; line-height: 1; }
.lead .score .cond { font-size: 36px; }
.merit-rank { font-size: 12px; color: var(--ink-3); margin-top: 3px; white-space: nowrap; }
.bar { display: block; }
.jury { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 52px; color: var(--pen); }
.mark { position: relative; display: grid; place-items: center; }
.n { font-size: 30px; line-height: 1; position: relative; }
.share { font-size: 26px; }
.ring { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -54%); overflow: visible; }
.note { font-size: 15px; line-height: 1; margin-top: 3px; font-weight: 400; }

.writein { padding: 10px 32px 14px; }
.lbl { margin: 0 0 2px; font-size: 12px; color: var(--ink-3); }
.names { margin: 0; display: flex; flex-wrap: wrap; gap: 0 28px; }
.names button { border: 0; background: none; padding: 0; cursor: pointer; color: inherit; font: inherit; text-align: left; }
.names button:hover { text-decoration: underline; text-underline-offset: 4px; }
.pen.names { font-size: 22px; line-height: 1.4; font-weight: 400; }
.pen.names small { font-size: 16px; font-weight: 400; }
.printed { font-weight: 750; font-stretch: 78%; font-size: 19px; }
.printed small { font-weight: 400; font-stretch: 100%; font-size: 13px; color: var(--ink-3); }
.perf { border-top: 2px dashed var(--ink-3); opacity: 0.5; margin: 0 16px; }
.stub { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding: 12px 32px 16px; font-size: 13px; color: var(--ink-3); }
.link { border: 0; background: none; padding: 0; cursor: pointer; color: var(--ink-1); font-weight: 650; font-size: 13px;
  text-decoration: underline; text-underline-offset: 3px; }
.link:focus-visible, .names button:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }

@media (max-width: 860px) {
  .cols, .row { grid-template-columns: 48px minmax(0, 1fr) 70px 76px; }
  .bar-col { display: none; }
  .r, .score { padding-right: 8px; }
}
@media (max-width: 600px) {
  .head { grid-template-columns: 1fr; padding: 18px 18px 14px; }
  .key { align-items: flex-start; text-align: left; }
  .a { font-size: 21px; }
  .cols { padding: 8px 18px 6px; }
  .row { padding: 12px 18px; grid-template-columns: 40px minmax(0, 1fr) 54px 58px; }
  .who { gap: 10px; }
  .who :deep(.photo) { display: none; }
  .rank { width: 34px; height: 34px; font-size: 20px; }
  .lead .rank { width: 38px; height: 38px; font-size: 24px; }
  .name { font-size: 20px; }
  .lead .name { font-size: 26px; }
  .score .cond { font-size: 21px; }
  .lead .score .cond { font-size: 24px; }
  .n { font-size: 24px; }
  .share { font-size: 19px; }
  .merit-rank { font-size: 11px; }
  .row { grid-template-columns: 40px minmax(0, 1fr) 60px 58px; }
  .note { font-size: 13px; white-space: nowrap; }
  .ring { width: 46px; height: 38px; }
  .stamp { display: none; }
  .writein, .stub { padding-left: 18px; padding-right: 18px; }
  .pen.names { font-size: 19px; }
}
</style>
