#!/usr/bin/env bash
# Build the Vue leaderboard and upload it to the site bucket: index.html, assets/ and the
# icons. data/ and img/ belong to the publish Lambda and are never touched here.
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
# iCloud (the repo is on the Desktop) leaves "name 2.ext" copies next to files: never upload them
aws s3 sync web/dist/assets "s3://$BUCKET/assets" --profile football --delete --exclude "* 2.*" \
  --cache-control "public, max-age=31536000, immutable"
# icons: fixed names, so a day's cache (a new icon shows up by the next day at the latest)
aws s3 sync web/dist/icons "s3://$BUCKET/icons" --profile football --exclude "* 2.*" --cache-control "public, max-age=86400"
# self-hosted fonts: the names don't change with the file, so a day's cache rather than a year's
aws s3 sync web/dist/fonts "s3://$BUCKET/fonts" --profile football --delete --exclude "*" --include "*.woff2" --exclude "* 2.*" \
  --content-type "font/woff2" --cache-control "public, max-age=86400"
aws s3 cp web/dist/favicon.ico "s3://$BUCKET/favicon.ico" --profile football --cache-control "public, max-age=86400"
# link-preview image (og:image); its URL carries ?v= like the icons, so bump that when the card changes
aws s3 cp web/dist/og.png "s3://$BUCKET/og.png" --profile football --content-type "image/png" --cache-control "public, max-age=86400"
aws s3 cp web/dist/index.html "s3://$BUCKET/index.html" --profile football \
  --cache-control "no-cache" --content-type "text/html; charset=utf-8"
aws cloudfront create-invalidation --profile football --distribution-id "$DIST_ID" \
  --paths /index.html / /icons/* /favicon.ico /og.png --query 'Invalidation.Id' --output text >/dev/null
echo "deployed -> $("$TF" -chdir=infra/aws output -raw site_url)"
