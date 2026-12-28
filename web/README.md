# Leaderboard site (milestone 10)

Vue 3 + TypeScript + Vite. A static page that reads `data/*.json`, which the
`football-publish` Lambda writes into the site bucket after every successful Databricks job
(`footdata/publish.py`, from `gold.leaderboard`).

```sh
cd web
npm ci
# Desktop is iCloud-synced and evicts node_modules: keep the deps in a .nosync folder.
# (npm replaces a pre-made symlink with a real folder, so move it after installing.)
rm -rf node_modules.nosync && mv node_modules node_modules.nosync && ln -s node_modules.nosync node_modules
# local data: the same files the Lambda writes, from the live gold tables
(cd .. && PYTHONPATH=. .venv.nosync/bin/python -m footdata.publish --out web/public/data)
npm run dev
```

Deploy (after `terraform apply` has created the bucket and CloudFront): `scripts/deploy_site.sh`.

Links: `?season=2023` (2024 award), `&rank=projected`, `&player=<API id>` opens a player.

Layout: `src/App.vue` (season picker, ranking toggle, page text), `components/LeaderboardTable.vue`
(the table), `PartsBar.vue` (model score as five segments), `PlayerDetail.vue` (breakdown,
facts, rank over time), `RankChart.vue`. Colours are the dataviz reference palette in
`src/style.css`, light and dark.
