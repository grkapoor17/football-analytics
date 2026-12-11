# Project 1: AI referee for disputed decisions

**Status:** idea / backlog (written up 2026-12-06)
**Feasibility:** low if the AI watches video, medium if it works from a structured description of each incident (recommended)

## Goal

Make decisions on disputed incidents (handballs, close penalty fouls, DOGSO) consistent and explained:
**situations of the same type get the same decision**, based on the Laws of the Game *and* earlier
decisions from the same season. Every ruling cites the law and the most similar past incidents.

## Why not let the AI watch the video

- **Rights:** broadcast clips are copyrighted. We can analyse them privately but can't host them.
- **Reliability:** current vision models aren't dependable for frame-precise questions such as
  "did the ball touch the arm or the shoulder?" or "was the arm moving toward the ball?". VAR finds these hard even with several camera angles.
- Doing it properly means pose estimation and ball tracking, which is research-grade work and needs tracking data costing thousands of dollars.

## Recommended design: describe the incident, then rule on it

1. **Fill in a checklist for each incident (based on Law 12).** For handball:
   arm position (by the body / extended / above the shoulder), whether the body was made "unnaturally bigger", distance and time to react,
   whether it deflected off the player's own body, whether the arm was moving toward the ball, attacker or defender, whether it led to a goal or chance, inside or outside the box.
   Similar checklists for fouls (point of contact, played the ball first?, careless / reckless / excessive force)
   and DOGSO (distance to goal, direction of play, defenders, control of the ball).
   A person fills it in, or Claude fills it in from still frames plus a match report, with a person checking.
2. **Database of past decisions for the season:** each incident with its checklist, the on-field and VAR decisions,
   and the official verdict where one exists. The Premier League's **Key Match Incidents panel** publishes weekly verdicts with reasons.
   That's the best labelled source.
3. **Ruling engine:** Claude gets the relevant section of the Laws, the incident's checklist, and the k most similar past incidents
   (similarity measured on the checklist fields, so it's easy to explain). It returns: the decision, the reasoning tied to the law, the
   similar past incidents it relied on, and a **consistency flag** when similar past incidents were ruled differently.
4. **Consistency report:** groups of near-identical incidents that got different decisions, by referee, team and week.

## How we measure it (this is what makes it a strong AI-engineering project)

- How often it agrees with the KMI panel's verdicts, compared with how often the on-field/VAR decision agreed with them.
- Ablations: Laws only vs. Laws plus past cases vs. Laws plus past cases plus checklist.
- How often it gives the same answer when run repeatedly on the same incident.

## Data sources

- IFAB Laws of the Game (public PDF)
- Premier League KMI panel verdicts (published weekly from 2023-24 onward)
- Match reports and referee analysis columns, for building incidents from text
- Fixtures and referees from the shared DuckDB layer (project 3 / API-Football)

## Cost

- Claude calls: cents per incident.
- The real cost is **time to build the past-decision database** (about 200 to 400 incidents a season for one league).
- Video: none in the recommended design.

## Rough plan (3 to 6 weeks)

1. Checklists for handball, fouls and DOGSO, plus the Laws loaded and split into sections for retrieval
2. Load the KMI verdicts for 2025-26 and the current season so far
3. Ruling engine plus an evaluation harness checked against KMI
4. Consistency report page
