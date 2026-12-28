import type { Player } from './types'

// The model score's five parts: weight x part (0..1) = points out of 100.
// Order = categorical slot order (style.css --part-1..5).
export const PARTS = [
  { key: 'season_performance', label: 'Season performance', weight: 25 },
  { key: 'big_match', label: 'Big matches', weight: 20 },
  { key: 'decisive_moments', label: 'Decisive moments', weight: 10 },
  { key: 'team_honours', label: 'Team and honours', weight: 35 },
  { key: 'fair_play', label: 'Fair play', weight: 10 },
] as const

export function partPoints(p: Player): number[] {
  return PARTS.map((part) => part.weight * (p[part.key] ?? 0))
}

export const ROLE_NAMES: Record<Player['role'], string> = {
  GK: 'Goalkeeper', CB: 'Centre-back', FB: 'Full-back', 'DM/CM': 'Midfielder', 'AM/W': 'Winger / No. 10', ST: 'Striker',
}

// for "percentiles among …" and similar
export const ROLE_PLURAL: Record<Player['role'], string> = {
  GK: 'goalkeepers', CB: 'centre-backs', FB: 'full-backs', 'DM/CM': 'midfielders', 'AM/W': 'wingers and No. 10s', ST: 'strikers',
}

export function photoUrl(id: number): string {
  return `${import.meta.env.BASE_URL}img/players/${id}.png`
}

export function stageName(stage: number | null, competition: 'ucl' | 'intl'): string | null {
  if (stage == null || stage === 0) return null
  if (stage >= 1) return 'won'
  if (stage >= 0.9) return 'lost the final'
  if (stage >= 0.8) return 'semi-final'
  if (stage >= 0.6) return 'quarter-final'
  if (stage >= 0.4) return 'round of 16'
  if (stage >= 0.3) return competition === 'ucl' ? 'knockout play-off' : 'round of 32'
  return competition === 'ucl' ? 'league phase' : 'group stage'
}

export function pct(x: number, digits = 0): string {
  const floor = 10 ** -digits / 100
  if (x > 0 && x < floor) return `<${(floor * 100).toFixed(digits)}%`
  return `${(x * 100).toFixed(digits)}%`
}

export function ordinal(n: number): string {
  const s = ['th', 'st', 'nd', 'rd']
  const v = n % 100
  return n + (s[(v - 20) % 10] || s[v] || s[0])
}

export function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
}
