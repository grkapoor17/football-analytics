# Project 2: Referee and foul analytics

**Status:** idea / backlog (written up 2026-12-06)
**Feasibility:** high. The data is mostly free, and the hard part is making the comparisons fair.

## Questions

- Which teams win or concede the most fouls, cards and penalties, **once style and strength are accounted for**?
- How much do referees favour home teams, per referee and per league?
- Do some teams do unusually well or badly with particular referees?
- What changed after VAR came in, and how many penalties does each referee give?
- **Natural experiment:** COVID empty stadiums in 2020-21. How much of the home bias comes from the crowd?

## Metrics (first draft)

| Metric | Why |
|---|---|
| Cards per foul (not raw cards) | Shows how strict a referee is, separate from how many fouls the match had |
| Fouls per 100 opponent possessions | Teams with less of the ball foul more, so raw foul counts mislead |
| Home minus away gap in fouls, cards and penalties, per referee | The core home-bias measure |
| Penalties won per 100 touches in the opponent's box | Penalties given, adjusted for how much a team attacks |
| Referee × team residual | What actually happened vs. what a model predicts from the teams' styles and the match's stakes |

## Method

- Model each match: cards or fouls predicted from the two teams' styles (possession, pressing intensity), the strength gap (Elo), how much the match matters,
  and home/away, with **random effects per referee**. A referee's bias is then their random effect, with an uncertainty range.
- Shrink small samples toward the average (few matches → wide ranges → no headline claims).
- Check the COVID-era results against published research on crowd-less home advantage.

## Data sources

| Source | What | Cost |
|---|---|---|
| football-data.co.uk | Match CSVs for the top leagues going back decades: fouls, cards, corners, shots. Referee name for England. | Free |
| API-Football (shared with project 3) | Referee per fixture for every league, match stats, events (cards with minutes) | Already being paid for in project 3 |
| worldfootball.net / Transfermarkt | Referee assignments for older seasons outside England | Free (check their terms) |
| Club Elo | Team strength | Free |

## Cost

About $0. It reuses project 3's DuckDB layer and API-Football data.

## Rough plan (1 to 2 weekends for a first version)

1. Load football-data.co.uk for the top 5 leagues, 2010-11 onward, into the shared DuckDB
2. Descriptive dashboard: home/away gaps per referee and cards per foul
3. Adjusted model with per-referee random effects, plus the COVID-era comparison
4. Write-up post (fits the personal-site series)
