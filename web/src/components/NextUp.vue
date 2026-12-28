<script setup lang="ts">
// Ranks 2-5 of the chosen ranking as photo cards; a card opens that player in the table.
import { computed } from 'vue'
import type { Player, Ranking } from '../types'
import { pct } from '../format'
import PartsBar from './PartsBar.vue'
import PlayerPhoto from './PlayerPhoto.vue'

const props = defineProps<{ players: Player[]; ranking: Ranking }>()
const emit = defineEmits<{ open: [id: number] }>()

const rankOf = (p: Player) => (props.ranking === 'model' ? p.model_rank : p.projected_rank)
const cards = computed(() => [...props.players].sort((a, b) => rankOf(a) - rankOf(b)).slice(1, 5))
</script>

<template>
  <ol class="next" aria-label="Next four">
    <li v-for="p in cards" :key="p.player_id">
      <button class="card" @click="emit('open', p.player_id)">
        <span class="rank num">{{ rankOf(p) }}</span>
        <PlayerPhoto :id="p.player_id" :name="p.player" :photo="p.photo" :size="56" />
        <span class="who">
          <span class="name">{{ p.player }}</span>
          <span class="team muted">{{ p.team }}</span>
        </span>
        <span class="metric">
          <template v-if="ranking === 'model'">
            <span class="value num">{{ p.score.toFixed(1) }}</span>
            <PartsBar :player="p" />
          </template>
          <template v-else>
            <span class="value num">{{ pct(p.projected_share, 1) }}</span>
            <span class="muted small">of jury points</span>
          </template>
        </span>
        <span class="ga muted num">{{ p.goals }} goals · {{ p.assists }} assists</span>
      </button>
    </li>
  </ol>
</template>

<style scoped>
.next { list-style: none; padding: 0; margin: 16px 0 0; display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.card {
  width: 100%; height: 100%; text-align: left; cursor: pointer;
  display: grid; grid-template-columns: auto 1fr; grid-template-areas: "photo who" "metric metric" "ga ga";
  gap: 12px; align-items: center; position: relative;
  background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 16px;
  transition: border-color 0.15s, transform 0.15s;
}
.card:hover { border-color: var(--axis); transform: translateY(-1px); }
.card:focus-visible { outline: 2px solid var(--series-jury); outline-offset: 2px; }
.rank { position: absolute; top: 10px; right: 14px; font-size: 22px; font-weight: 750; color: var(--ink-3); }
.card :deep(.photo) { grid-area: photo; }
.who { grid-area: who; display: flex; flex-direction: column; min-width: 0; padding-right: 24px; }
.name { font-weight: 700; line-height: 1.25; }
.team { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.metric { grid-area: metric; display: flex; align-items: center; gap: 10px; }
.value { font-size: 22px; font-weight: 700; flex: none; }
.small { font-size: 13px; }
.ga { grid-area: ga; font-size: 13px; }
@media (max-width: 900px) { .next { grid-template-columns: repeat(2, 1fr); } }
</style>
