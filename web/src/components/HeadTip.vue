<script lang="ts">
// A column title with a short hint. The native title attribute only shows after a still hover and never on a
// phone, so this shows on hover (where there is one), on keyboard focus, and on tap. One hint open at a time.
import { ref } from 'vue'

const current = ref<number | null>(null)
let seq = 0
if (typeof document !== 'undefined') document.addEventListener('click', () => { current.value = null })
</script>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ label: string; tip: string; align?: 'left' | 'right' }>()
const id = ++seq
const open = computed(() => current.value === id)
const side = computed(() => props.align ?? 'left')
function toggle() { current.value = open.value ? null : id }
</script>

<template>
  <span class="ht" :class="side">
    <button type="button" class="btn" :aria-expanded="open" :aria-describedby="`ht-${id}`" @click.stop="toggle">{{ label }}</button>
    <span :id="`ht-${id}`" role="tooltip" class="tip" :class="{ show: open }">{{ tip }}</span>
  </span>
</template>

<style scoped>
.ht { position: relative; display: inline-block; }
.btn { border: 0; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-align: inherit;
  text-decoration: underline dotted var(--axis); text-underline-offset: 3px; }
.btn:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }
.tip { display: none; position: absolute; top: calc(100% + 8px); z-index: 30; width: 230px; padding: 8px 10px;
  background: var(--surface); border: 1.5px solid var(--ink-1); box-shadow: var(--shadow);
  font-size: 12.5px; line-height: 1.4; font-weight: 400; color: var(--ink-1); white-space: normal; text-align: left; }
.left .tip { left: 0; }
.right .tip { right: 0; }
.tip.show, .btn:focus-visible + .tip { display: block; }
@media (hover: hover) { .ht:hover .tip { display: block; } }
</style>
