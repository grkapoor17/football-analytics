<script setup lang="ts">
// The top of the page: the season's question answered in a sentence, the leader's photo
// on a card in their kit colour, and their headline numbers.
import { computed, ref, watchEffect } from 'vue'
import type { Outside, Player, Ranking, SeasonMeta } from '../types'
import { ROLE_NAMES, ordinal, pct, photoUrl, shortDate } from '../format'
import { NEUTRAL_CARD, kitColour } from '../kit'
import PlayerPhoto from './PlayerPhoto.vue'

const props = defineProps<{
  meta: SeasonMeta
  ranking: Ranking
  players: Player[]
  outsideWinner: Outside | null
  generatedAt: string
}>()
const emit = defineEmits<{ open: [id: number] }>()

const byModel = computed(() => [...props.players].sort((a, b) => a.model_rank - b.model_rank))
const byVote = computed(() => [...props.players].sort((a, b) => a.projected_rank - b.projected_rank))
const leader = computed(() => (props.ranking === 'model' ? byModel.value[0] : byVote.value[0]))
const modelTop = computed(() => byModel.value[0])
const voteTop = computed(() => byVote.value[0])
const winner = computed(() => props.players.find((p) => p.real_rank === 1) ?? null)

const question = computed(() => {
  const y = props.meta.award_year
  if (props.meta.live) {
    return props.ranking === 'model' ? `Who's leading the ${y} Ballon d'Or race?` : `Who would the jury pick for the ${y} Ballon d'Or today?`
  }
  return props.ranking === 'model' ? `Who deserved the ${y} Ballon d'Or?` : `Who did the jury's habits point to in ${y}?`
})

// The answer as segments, so names can be bold without v-html
type Seg = { t: string; b?: boolean }
const answer = computed<Seg[]>(() => {
  const m = modelTop.value, v = voteTop.value, w = winner.value, ow = props.outsideWinner
  const same = m.player_id === v.player_id
  if (props.meta.live) {
    if (props.ranking === 'model') {
      return same
        ? [{ t: m.player, b: true }, { t: ` tops the merit ranking on ${m.score.toFixed(1)} and leads the jury forecast too.` }]
        : [{ t: m.player, b: true }, { t: ` tops the merit ranking on ${m.score.toFixed(1)}. The jury forecast has ` }, { t: v.player, b: true }, { t: ' first.' }]
    }
    return [{ t: v.player, b: true }, { t: `, with ${pct(v.projected_share, 1)} of the jury's points. The merit ranking has him ${ordinal(v.model_rank)}.` }]
  }
  const lead = props.ranking === 'model' ? m : v
  const how = props.ranking === 'model' ? `The merit ranking picks ` : `The jury forecast has `
  const detail = props.ranking === 'model' ? ` (score ${m.score.toFixed(1)})` : ` first (${pct(v.projected_share, 1)} of points)`
  if (w && w.player_id === lead.player_id) {
    return [{ t: how }, { t: lead.player, b: true }, { t: `${detail}, and the jury agreed.` }]
  }
  const segs: Seg[] = [{ t: how }, { t: lead.player, b: true }, { t: `${detail}. ` }]
  if (w) {
    const rank = props.ranking === 'model' ? w.model_rank : w.projected_rank
    segs.push({ t: 'The jury chose ' }, { t: w.player, b: true }, { t: `, ${ordinal(rank)} here.` })
  } else if (ow) {
    segs.push({ t: 'The jury chose ' }, { t: ow.player, b: true }, { t: `, who played outside the top-5 leagues (${ow.club}).` })
  }
  return segs
})

const stats = computed(() => {
  const p = leader.value
  return [
    props.ranking === 'model'
      ? { label: 'Merit score', value: p.score.toFixed(1) }
      : { label: 'Share of jury points', value: pct(p.projected_share, 1) },
    { label: 'Goals', value: String(p.goals) },
    { label: 'Assists', value: String(p.assists) },
    p.rating ? { label: 'Avg rating', value: p.rating.toFixed(2) } : { label: 'Minutes', value: p.minutes.toLocaleString('en-GB') },
  ]
})

const bg = ref(NEUTRAL_CARD)
watchEffect(async () => {
  const p = leader.value
  if (!p.photo) { bg.value = NEUTRAL_CARD; return }
  const id = p.player_id
  const c = await kitColour(photoUrl(id))
  if (leader.value.player_id === id) bg.value = c
})
</script>

<template>
  <section class="card" :style="{ background: bg }" aria-labelledby="answer-q">
    <div class="text">
      <p id="answer-q" class="q">{{ question }}</p>
      <p class="a">
        <template v-for="(s, i) in answer" :key="i"><strong v-if="s.b">{{ s.t }}</strong><template v-else>{{ s.t }}</template></template>
      </p>
      <dl class="stats">
        <div v-for="s in stats" :key="s.label">
          <dt>{{ s.label }}</dt>
          <dd class="num">{{ s.value }}</dd>
        </div>
      </dl>
      <p class="foot">
        <button class="link" @click="emit('open', leader.player_id)">See {{ leader.player }}'s breakdown</button>
        <span v-if="meta.live"> · {{ pct(meta.season_progress) }} of the league season played · data as of {{ shortDate(generatedAt) }}</span>
        <span v-else-if="ranking === 'projected'"> · past forecasts have seen the result</span>
      </p>
    </div>
    <div class="who">
      <PlayerPhoto :id="leader.player_id" :name="leader.player" :photo="leader.photo" :size="148" />
      <div>
        <p class="name">{{ leader.player }}</p>
        <p class="team">{{ leader.team }} · {{ ROLE_NAMES[leader.role] }}</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.card {
  --on: #fff;
  --on-2: rgba(255, 255, 255, 0.74);
  color: var(--on);
  border-radius: 20px;
  padding: 28px 32px;
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 24px 40px;
  align-items: center;
  transition: background 0.4s;
}
.q { margin: 0 0 8px; color: var(--on-2); font-size: 15px; font-weight: 500; }
.a { margin: 0; font-size: 26px; line-height: 1.3; font-weight: 450; max-width: 640px; text-wrap: pretty; }
.a strong { font-weight: 750; }
.stats { display: flex; flex-wrap: wrap; gap: 12px 36px; margin: 24px 0 0; }
.stats div { display: flex; flex-direction: column-reverse; }
.stats dt { color: var(--on-2); font-size: 13px; }
.stats dd { margin: 0; font-size: 32px; font-weight: 700; line-height: 1.1; }
.foot { margin: 20px 0 0; font-size: 13px; color: var(--on-2); }
.link { border: 0; background: none; padding: 0; color: var(--on); font-weight: 600; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; }
.link:focus-visible { outline: 2px solid var(--on); outline-offset: 2px; border-radius: 2px; }
.who { display: flex; flex-direction: column; align-items: center; text-align: center; min-width: 180px; }
.who :deep(.photo) { box-shadow: 0 0 0 4px rgba(255, 255, 255, 0.18); background: #fff; }
.name { margin: 12px 0 0; font-weight: 700; font-size: 17px; }
.team { margin: 2px 0 0; color: var(--on-2); font-size: 13px; }
@media (max-width: 720px) {
  .card { grid-template-columns: 1fr; padding: 22px 20px; }
  .who { order: -1; flex-direction: row; text-align: left; gap: 14px; min-width: 0; }
  .who :deep(.photo) { width: 72px !important; height: 72px !important; }
  .who .name { margin: 0; }
  .a { font-size: 21px; }
  .stats dd { font-size: 26px; }
}
</style>
