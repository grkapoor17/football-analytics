# jury.football

The site's own name. Registered at Cloudflare; a Cloudflare Worker (`worker.js`) serves it
by fetching from the CloudFront distribution in `infra/aws/site.tf`, and redirects
`www.jury.football` to `jury.football`. Cloudflare issues and renews the HTTPS certificate.

Why not CloudFront's own custom domain: that needs an ACM certificate, and ACM's KMS calls
are denied by the AWS Projects managed SCP on this account. Lifting it means activating
AWS "advanced features", which is irreversible and removes the account's spend limit.

Set up once in the dashboard (Workers & Pages → Create → Worker `jury-football`, paste
`worker.js`, Deploy; Settings → Domains & Routes → Custom domain `jury.football` and
`www.jury.football`), or `npx wrangler deploy` here after `npx wrangler login`.

Caching stays at CloudFront (5 minutes for data/, a year for hashed assets). Workers free
plan: 100,000 requests a day.
