// Plain-English verdicts for each part of a player's model score: one lead sentence, then a
// line or two of detail. Built from the same numbers the "How it's scored" sums use, by
// fixed rules (no AI), so every number in a sentence comes straight from the data.
// Pure functions, so they're checked against every leaderboard player (see the PR).

import type { EventRow, MatchRow, Player, PlayerFile, StatRow, TeamRow } from './types'
import { ROLE_PLURAL, STAT_LABELS, cupStage, ordinal, stageName } from './format'

export type Seg = { t: string; b?: boolean }
export interface Verdict { lead: Seg[]; detail: string[] }

const pc = (x: number) => Math.round(x * 100)
const count = (k: number, one: string, many = `${one}s`) => `${k} ${k === 1 ? one : many}`

export function joinList(items: string[]): string {
  if (items.length <= 1) return items.join('')
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`
}

/** "ahead of 94% of strikers"; "the best of all strikers" / "the lowest of all" at the ends. */
function ahead(x: number, peers: string): Seg[] {
  if (x >= 0.995) return [{ t: `the best of all ${peers}`, b: true }]
  if (x < 0.005) return [{ t: `the lowest of all ${peers}`, b: true }]
  return [{ t: 'ahead of ' }, { t: `${pc(x)}% of ${peers}`, b: true }]
}
const aheadShort = (x: number) => (x >= 0.995 ? 'the best of all' : x < 0.005 ? 'the lowest of all' : `ahead of ${pc(x)}%`)
const label = (s: StatRow) => (STAT_LABELS[s.stat] ?? s.stat).toLowerCase()

export function seasonVerdict(p: Player, f: PlayerFile): Verdict {
  const peers = ROLE_PLURAL[p.role]
  const lead: Seg[] = [{ t: `On average across his ${count(f.stats.length, 'stat')}, he's ` }, ...ahead(p.perf_pct, peers), { t: '.' }]
  const played = p.possible_minutes ? Math.min(1, p.minutes / p.possible_minutes) : 1
  const detail = [
    p.availability >= 0.999
      ? `He played ${pc(played)}% of the minutes he could have: enough for full credit (it takes 90%).`
      : `He played ${(played * 100).toFixed(1)}% of the minutes he could have, so he keeps ${pc(p.availability)}% of this part (full credit takes 90%).`,
  ]
  const ranked = f.stats.filter((s) => s.pr != null).sort((a, b) => (b.pr as number) - (a.pr as number))
  if (ranked.length >= 2) {
    const best = ranked[0], worst = ranked[ranked.length - 1]
    detail.push(`Best: ${label(best)} (${aheadShort(best.pr as number)}). Weakest: ${label(worst)} (${aheadShort(worst.pr as number)}).`)
  }
  return { lead, detail }
}

export function bigVerdict(p: Player): Verdict {
  const peers = ROLE_PLURAL[p.role]
  const games = (p.big_minutes_w / 90).toFixed(1)
  if (p.big_pct == null) {
    return {
      lead: [{ t: 'Not enough big-match minutes to score this part yet.' }],
      detail: [`${count(p.big_apps, 'big match', 'big matches')} so far, about ${games} full games' worth. It takes two full games to score.`],
    }
  }
  const intl = p.big_intl_apps ? ` (${p.big_intl_apps} for ${p.national_team ?? 'his country'})` : ''
  return {
    lead: [{ t: `Across ${count(p.big_apps, 'big match', 'big matches')}${intl}, he's ` }, ...ahead(p.big_pct, peers), { t: '.' }],
    // only say something about minutes when they cut the score: six full games' worth counts in full
    detail: p.big_minutes_w >= 540
      ? []
      : [`He has played about ${games} full games' worth so far. It takes six to count in full, so he keeps ${pc(p.big_minutes_w / 540)}% of this part.`],
  }
}

export function decisiveVerdict(p: Player, f: PlayerFile): Verdict {
  const peers = ROLE_PLURAL[p.role]
  const ev = (k: EventRow['kind'], scorer?: boolean) =>
    f.events.filter((e) => e.kind === k && (scorer == null || Boolean(e.is_scorer) === scorer)).length
  const penSaves = p.role === 'GK' ? clubPenSaves(f.matches) : 0
  const parts: [number, string, string][] = [
    [ev('winner', true), 'winning goal', 'winning goals'],
    [ev('winner', false), 'assist for a winner', 'assists for winners'],
    [ev('equaliser', true), 'late equaliser', 'late equalisers'],
    [ev('equaliser', false), 'assist for an equaliser', 'assists for equalisers'],
    [ev('shootout_save'), 'shootout save', 'shootout saves'],
    [penSaves, 'penalty save', 'penalty saves'],
  ]
  const total = parts.reduce((s, [k]) => s + k, 0)
  if (total === 0) {
    return { lead: [{ t: 'No match-deciding moments this season.' }], detail: ['No winning goals, late equalisers or shootout saves, so this part scores nothing.'] }
  }
  const items = parts.filter(([k]) => k > 0).map(([k, one, many]) => count(k, one, many))
  return {
    lead: [{ t: count(total, 'match-deciding moment'), b: true }, { t: `: ${joinList(items)}.` }],
    detail: [p.decisive_moments >= 0.995 ? `That's the most decisive points among ${peers}.` : `That's more decisive points than ${pc(p.decisive_moments)}% of ${peers}.`],
  }
}

export function clubPenSaves(matches: MatchRow[]): number {
  return matches.filter((m) => !m.is_international && !m.is_cup).reduce((s, m) => s + (m.pen_saved ?? 0), 0)
}

const WITH_THE = new Set(['Premier League', 'Bundesliga', 'World Cup', 'Euros', 'Copa America', 'Africa Cup of Nations', 'Asian Cup',
  'FA Cup', 'Copa del Rey', 'Coppa Italia', 'DFB-Pokal', 'Coupe de France'])
const titleName = (c: string) => (WITH_THE.has(c) ? `the ${c === 'Copa America' ? 'Copa América' : c}` : c)

function uclPhrase(stage: number | null, season: number): string {
  const s = stage ? stageName(stage, 'ucl') : null
  if (!s) return 'not in the Champions League'
  if (s === 'won') return 'Champions League winners'
  return `Champions League: ${s === 'league phase' && season < 2024 ? 'group stage' : s}`
}

export function teamVerdict(p: Player, f: PlayerFile): Verdict {
  const peers = ROLE_PLURAL[p.role]
  const won: string[] = []
  for (const t of f.teams) if (t.league_champion && t.competition) won.push(titleName(t.competition))
  for (const t of f.teams) if (t.cup_winner && t.cup_competition) won.push(titleName(t.cup_competition))
  if (f.teams.some((t) => t.ucl_winner)) won.push('the Champions League')
  if (p.intl_won) won.push(titleName(p.intl_won))
  const inProgress = f.teams.some((t) => t.complete === false)
  const lead: Seg[] = won.length
    ? [{ t: 'Won ' }, { t: joinList(won), b: true }, { t: '.' }]
    : [{ t: inProgress ? 'No trophies decided yet this season.' : 'No trophies this season.' }]
  const detail: string[] = []
  const main: TeamRow | undefined = f.teams[0]
  if (main?.competition && main.league_rank) {
    const cup = main.cup_competition && !main.cup_winner ? `; ${main.cup_competition}: ${cupStage(main.cup_round, false)}` : ''
    detail.push(`${main.team}: ${ordinal(main.league_rank)} in ${titleName(main.competition)}${main.complete ? '' : ' so far'}; ${uclPhrase(main.ucl_stage, p.season)}${cup}.`)
  }
  const defensive = ['CB', 'FB', 'GK'].includes(p.role)
  const what = defensive ? 'tackles, interceptions and blocks were' : 'goals plus assists equalled'
  const of = defensive ? "the team's" : "the team's goals"
  const rank = p.output_pct >= 0.995 ? `the highest share among ${peers}` : `more than ${pc(p.output_pct)}% of ${peers}`
  detail.push(`His ${what} ${pc(p.output_share ?? 0)}% of ${of} in the games he played: ${rank}.`)
  return { lead, detail }
}

export function fairVerdict(p: Player): Verdict {
  const cards = [
    p.straight_reds ? count(p.straight_reds, 'straight red') : '',
    p.second_yellows ? count(p.second_yellows, 'second yellow') : '',
  ].filter(Boolean)
  const lost = Math.round(10 * (1 - p.fair_play) * 10) / 10
  return {
    lead: cards.length
      ? [{ t: joinList(cards), b: true }, { t: `: ${lost} of 10 points lost.` }]
      : [{ t: 'No red cards', b: true }, { t: ': full marks.' }],
    detail: [`Single yellow cards don't count (he had ${p.yellows}).`],
  }
}
