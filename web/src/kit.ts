// The answer card takes its colour from the leader's shirt: sample the bottom of the
// headshot (the photos are same-origin copies, so the canvas can read them), keep the
// most common saturated hue, and darken it far enough that white text reads on it.
// White or grey kits (Real Madrid) have no hue to take, and yellow ones go olive when
// darkened, so both get the neutral card.

export const NEUTRAL_CARD = '#1f1e1c'

const cache = new Map<string, Promise<string>>()

export function kitColour(src: string): Promise<string> {
  let p = cache.get(src)
  if (!p) {
    p = sample(src).catch(() => NEUTRAL_CARD)
    cache.set(src, p)
  }
  return p
}

async function sample(src: string): Promise<string> {
  const img = new Image()
  img.src = src
  await img.decode()
  const n = 32
  const canvas = document.createElement('canvas')
  canvas.width = n
  canvas.height = n
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return NEUTRAL_CARD
  ctx.drawImage(img, 0, 0, n, n)
  // the bottom 4 rows, left and right thirds only: the shirt's shoulders. The middle is the
  // neck, whose skin tone would otherwise win.
  const y0 = n - 4
  const px = ctx.getImageData(0, y0, n, 4).data

  // 12 hue buckets of 30°; each keeps a count and summed hue / saturation
  const buckets = Array.from({ length: 12 }, () => ({ count: 0, h: 0, s: 0 }))
  let total = 0
  for (let i = 0; i < px.length; i += 4) {
    const x = (i / 4) % n
    if (x >= n * 0.32 && x < n * 0.68) continue
    const [h, s, l] = hsl(px[i], px[i + 1], px[i + 2])
    total++
    // white, grey, black, and the pale blue-grey of a shaded white kit: not a kit colour
    if (s < 0.3 || l < 0.06 || l > 0.9 || (l > 0.8 && s < 0.5)) continue
    const b = buckets[Math.floor(h / 30) % 12]
    b.count++
    b.h += h
    b.s += s
  }
  const best = buckets.reduce((a, b) => (b.count > a.count ? b : a))
  if (best.count < total * 0.25) return NEUTRAL_CARD
  const h = best.h / best.count
  if (h >= 35 && h < 75) return NEUTRAL_CARD // yellow darkened for white text turns olive
  const s = Math.min(0.62, best.s / best.count)
  return `hsl(${h.toFixed(0)} ${(s * 100).toFixed(0)}% 22%)`
}

function hsl(r: number, g: number, b: number): [number, number, number] {
  r /= 255; g /= 255; b /= 255
  const max = Math.max(r, g, b), min = Math.min(r, g, b)
  const l = (max + min) / 2
  if (max === min) return [0, 0, l]
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  let h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [h * 60, s, l]
}
