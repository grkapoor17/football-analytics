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

// the stat sets in 05_ballon_dor.sql (stat_sets)
export const STAT_LABELS: Record<string, string> = {
  npg_90: 'Non-penalty goals', ast_90: 'Assists', shots_on_90: 'Shots on target', key_passes_90: 'Key passes',
  dribbles_90: 'Dribbles completed', fouls_drawn_90: 'Fouls won', passes_90: 'Passes', passes_acc_90: 'Accurate passes',
  tkl_int_90: 'Tackles + interceptions', blocks_90: 'Blocks', duels_won_90: 'Duels won', dribbled_past_90: 'Times dribbled past',
  team_conceded_90: 'Team goals conceded', saves_90: 'Saves', conceded_90: 'Goals conceded', goals_prevented_90: 'Goals prevented',
  clean_sheet_rate: 'Clean sheets', pen_saved: 'Penalties saved', rating: 'Average rating',
}

export function statValue(stat: string, v: number | null): string {
  if (v == null) return '–'
  if (stat === 'clean_sheet_rate') return pct(v)
  if (stat === 'pen_saved') return String(Math.round(v))
  if (stat === 'rating') return v.toFixed(2)
  if (stat === 'passes_90' || stat === 'passes_acc_90') return v.toFixed(1)
  return v.toFixed(2)
}

export function roundName(round: string | null): string {
  if (!round) return ''
  const md = round.match(/^Regular Season - (\d+)$/)
  if (md) return `Matchday ${md[1]}`
  const lp = round.match(/^League Stage - (\d+)$/)
  if (lp) return `League phase ${lp[1]}`
  const gs = round.match(/^Group Stage - (\d+)$/)
  if (gs) return `Group stage ${gs[1]}`
  if (round === '8th Finals') return 'Round of 16'
  if (round === 'Play-offs') return 'Knockout play-off'
  return round
}

export const COMPETITION_SHORT: Record<string, string> = {
  'Premier League': 'PL', 'La Liga': 'LaLiga', 'Serie A': 'Serie A', Bundesliga: 'Bundesliga', 'Ligue 1': 'Ligue 1',
  'Champions League': 'UCL', 'UEFA Champions League': 'UCL',
  'World Cup': 'World Cup', Euros: 'Euros', 'Copa America': 'Copa América', 'Africa Cup of Nations': 'AFCON', 'Asian Cup': 'Asian Cup',
  'FA Cup': 'FA Cup', 'Copa del Rey': 'Copa del Rey', 'Coppa Italia': 'Coppa Italia', 'DFB-Pokal': 'DFB-Pokal', 'Coupe de France': 'Coupe de France',
}

/** How far a club went in its domestic cup: "won it", "lost the final", "semi-finals", "3rd round". */
export function cupStage(round: string | null, winner: boolean | null): string | null {
  if (!round) return null
  if (winner) return 'won it'
  if (round === 'Final') return 'lost the final'
  const r = round.replace(/ Round$/, ' round')
  return r.charAt(0).toLowerCase() + r.slice(1)
}

export function shortDay(iso: string): string {
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
}
