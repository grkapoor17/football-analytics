#!/usr/bin/env bash
# Build the Vue leaderboard and upload it to the site bucket. Only index.html and assets/
# are uploaded: data/*.json belongs to the publish Lambda and is never touched here.
#
#   scripts/deploy_site.sh
set -euo pipefail
cd "$(dirname "$0")/.."
TF="${TERRAFORM:-terraform}"
BUCKET="$("$TF" -chdir=infra/aws output -raw site_bucket)"
DIST_ID="$("$TF" -chdir=infra/aws output -raw site_distribution_id)"

# deps: see web/README.md (installed once, kept out of iCloud)
[ -x web/node_modules/.bin/vite ] || { echo "install the web deps first (web/README.md)"; exit 1; }
(cd web && npm run build)

# hashed file names: cache for a year; then index.html, which points at them, revalidated
aws s3 sync web/dist/assets "s3://$BUCKET/assets" --profile football --delete \
  --cache-control "public, max-age=31536000, immutable"
aws s3 cp web/dist/index.html "s3://$BUCKET/index.html" --profile football \
  --cache-control "no-cache" --content-type "text/html; charset=utf-8"
aws cloudfront create-invalidation --profile football --distribution-id "$DIST_ID" \
  --paths /index.html / --query 'Invalidation.Id' --output text >/dev/null
echo "deployed -> $("$TF" -chdir=infra/aws output -raw site_url)"
