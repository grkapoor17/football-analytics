// Shapes of the JSON files footdata/publish.py writes (data/*.json).

export interface SeasonMeta {
  season: number
  label: string // "2026-27"
  award_year: number
  live: boolean
  has_result: boolean
  season_progress: number // share of league fixtures played, 1 once the season is over
}

export interface Index {
  generated_at: string
  live_season: number
  model: { trained_on: string; fitted_at: string } | null
  seasons: SeasonMeta[]
}

export interface Player {
  season: number
  player_id: number
  player: string
  team: string
  role: 'GK' | 'CB' | 'FB' | 'DM/CM' | 'AM/W' | 'ST'
  model_rank: number
  projected_rank: number
  gap: number
  score: number
  season_performance: number
  big_match: number
  decisive_moments: number
  team_honours: number
  fair_play: number
  projected_share: number
  minutes: number
  apps: number
  goals: number
  assists: number
  winning_goals: number
  equalisers: number
  shootout_stops: number
  rating: number | null
  won_league: boolean
  won_ucl: boolean
  won_cup: boolean
  cup_won: string | null // the domestic cup he won (FA Cup, Copa del Rey, ...)
  ucl_stage: number
  tournament: string | null
  national_team: string | null
  intl_stage: number | null
  won_intl: boolean
  intl_goals: number | null
  intl_assists: number | null
  real_rank: number | null
  real_points_share: number | null
  photo?: boolean // a headshot is stored at img/players/<player_id>.png
  // the inputs behind each part (05_ballon_dor.sql)
  availability: number
  possible_minutes: number
  perf_pct: number // average percentile across the position's stat set
  big_pct: number | null // the same in big matches (null under 180 weighted big minutes)
  big_minutes_w: number
  big_apps: number
  decisive_pts: number
  pen_saved: number
  team_component: number
  output_share: number | null
  output_pct: number
  straight_reds: number
  second_yellows: number
  yellows: number
  intl_honour: number // what a tournament win added to honours (World Cup 1, Euros / Copa 0.8, AFCON / Asian Cup 0.6)
  intl_won: string | null
  big_intl_apps: number // big matches that were tournament knockouts
}

// data/players/<season>/<player_id>.json: the breakdown, loaded when a row opens
export interface StatRow {
  stat: string
  sign: 1 | -1 // -1: lower is better
  v: number | null
  pr: number | null
  big_v: number | null
  big_pr: number | null
  big_eligible: boolean
}

export interface MatchRow {
  fixture_id: number
  match_date: string
  competition: string
  league_id: number
  round: string
  team: string
  opponent: string
  is_home: boolean
  team_goals: number
  team_conceded: number
  result: 'W' | 'D' | 'L'
  won_shootout: boolean | null
  minutes: number
  substitute: boolean
  goals: number | null
  assists: number | null
  rating: number | null
  shots_on: number | null
  key_passes: number | null
  dribbles_succ: number | null
  tkl_int: number
  saves: number | null
  pen_saved: number | null
  big_w: number // 0 = not a big match; 1 = top-quarter opponent; up to 2 = a Champions League or tournament final
  is_international: boolean
  is_cup: boolean // a domestic cup match
}

export type EventKind = 'winner' | 'equaliser' | 'shootout_save' | 'yellow' | 'second_yellow' | 'red'

export interface EventRow {
  fixture_id: number
  kind: EventKind
  is_scorer: boolean | null
  minute: number | null
  stage_w: number | null
  pts: number | null
  match_date: string | null
  competition: string | null
  round: string | null
  opponent: string | null
  is_home: boolean | null
  team_goals: number | null
  team_conceded: number | null
}

export interface TeamRow {
  team_id: number
  team: string
  minutes: number
  apps: number
  competition: string | null
  league_rank: number | null
  league_teams: number | null
  played: number | null
  points: number | null
  complete: boolean | null
  league_champion: boolean | null
  strength: number | null
  ucl_stage: number | null
  ucl_winner: boolean | null
  cup_competition: string | null
  cup_round: string | null // the last round the club played in the cup
  cup_winner: boolean | null
}

export interface PlayerFile {
  season: number
  player_id: number
  stats: StatRow[]
  matches: MatchRow[]
  events: EventRow[]
  teams: TeamRow[]
}

export interface Outside {
  real_rank: number
  player: string
  club: string
  position: string
  real_points_share: number
}

export interface Season extends SeasonMeta {
  generated_at: string
  players: Player[]
  outside_pool: Outside[]
}

export interface History {
  season: number
  dates: string[]
  players: Record<string, { player: string; model: (number | null)[]; projected: (number | null)[] }>
}

export type Ranking = 'model' | 'projected'

export type MatchFilter = 'all' | 'big' | 'decisive' | 'cards'
