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
