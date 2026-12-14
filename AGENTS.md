# jev-radar

## The field-news Worker

What no command in this tree can show about the Worker `field-news`, which serves the page built by
`python3 -m radar.cli field-news` (docs/specs/field-news.md, docs/specs/news-brush.md):

- The owner created it in the Cloudflare dashboard on 2026-12-14. It answers at
  `https://field-news.ivymee.workers.dev/`.
- Cloudflare Access guards it, attached by the owner on 2026-12-14: scope All traffic, policy
  "Cloudflare account" / Allow, a 24-hour session. No path through the dashboard is recorded, as the
  dashboard changes.
- Zero Trust is on for the account, with the login at `throbbing-tooth-ef3a.cloudflareaccess.com`.
- What shows it: a request without signing in answers 302 to the Access login.
- CI's `CLOUDFLARE_API_TOKEN` is the API token `jev-radar-deploy`. To deploy the Worker it needs
  Account > Workers Scripts > Edit, which the owner added on 2026-12-14; run 49229526822 then deployed.
