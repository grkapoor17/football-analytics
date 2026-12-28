<script setup lang="ts">
// A round headshot from the site's own copy (img/players/<id>.png, see footdata/publish.py),
// or the player's initials when there's no photo or it fails to load. Decorative: the
// name is always printed next to it, so alt is empty.
import { computed, ref, watch } from 'vue'

const props = withDefaults(defineProps<{ id: number; name: string; photo?: boolean; size?: number }>(), {
  photo: false, size: 36,
})
const failed = ref(false)
watch(() => props.id, () => { failed.value = false })

const src = computed(() => `${import.meta.env.BASE_URL}img/players/${props.id}.png`)
const initials = computed(() => {
  const parts = props.name.split(/\s+/).filter(Boolean)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
})
</script>

<template>
  <span class="photo" :style="{ width: `${size}px`, height: `${size}px`, fontSize: `${Math.round(size * 0.36)}px` }" aria-hidden="true">
    <img v-if="photo && !failed" :src="src" alt="" :width="size" :height="size" loading="lazy" decoding="async" @error="failed = true" />
    <span v-else class="initials">{{ initials }}</span>
  </span>
</template>

<style scoped>
.photo { flex: none; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%;
  overflow: hidden; background: var(--wash); box-shadow: inset 0 0 0 1px var(--border); }
img { width: 100%; height: 100%; object-fit: cover; display: block; }
.initials { color: var(--ink-2); font-weight: 600; letter-spacing: 0.02em; }
</style>
