# data.theeventhorizon.news

Data site for The Event Horizon (trackers and tools; the newsletter itself lives on Substack): hub page, the prediction markets legislation tracker at `/legislation/`, and the state-by-state legality map at `/legality/`.

- Bill records live in `legislation/data.json` (`bills` and `watch` arrays). Edit that file to update the tracker; the homepage counts read from it too.
- Hosted on GitHub Pages from `main`, custom domain in `CNAME`.

## Daily LegiScan update

`.github/workflows/legiscan.yml` runs `scripts/update_legiscan.py` every morning (needs the `LEGISCAN_API_KEY` Actions secret).

- Bills already on the tracker get their status, stage, last action, committee and LegiScan/legislature links refreshed. Summaries, policy types, categories and editor's notes are never touched.
- New bills matching the terms in `scripts/legiscan_config.json` go to `scripts/legiscan_review.json` and a GitHub issue; nothing new is published until someone adds it to `data.json`.
- `scripts/legiscan_state.json` stores change hashes so unchanged bills cost no API calls.
- Run by hand: Actions tab → "Daily LegiScan update" → Run workflow.

## Bill fields worth knowing

- `im` impact: `market` (decides whether/how platforms operate), `targeted` (who can trade, which contracts, ads/age), `incidental` (mention in a broader bill), `unrated` (auto-added, needs a rating).
- `es` for enacted bills: `in_effect`, `later` (with `e` effective date), `blocked` (court order).
- `xl`: extra LegiScan ids for companion or carried-over versions of the same bill.

## Domain layout

- `www.theeventhorizon.news` is the Substack newsletter (custom domain; Substack requires the www subdomain and redirects the bare domain there). Porkbun: A @ → Substack IP, CNAME www → target.substack-custom-domains.com.
- `data.theeventhorizon.news` is this repo. New non-newsletter projects go in their own folder here (e.g. `/legislation/`), not on a new subdomain.
- Porkbun DNS: `data` CNAME → `dustingouker.github.io`.

## Legality map

`/legality/` maps each state's status for prediction markets (sports contracts), sports betting, online casinos and sweepstakes casinos. Statuses, notes and sources live in `legality/data.json` under `states` (one entry per state per category: `s` status key, `n` note, `u` source URL); status labels are under `cats`. It is edited by hand (no daily job), so bump `updated` when you change it. The prediction markets panel links to `/legislation/<state>/` when the tracker has bills there. Add `#embed-sports-betting` (or another category hash) to lock an embed to one map with tabs hidden.

## Litigation tracker (`/litigation/`)

- `litigation/data.json` is edited by hand. Each case's `dk` list holds its dockets: `{"ct": "scotus" | CourtListener court id, "no": docket number}`.
- `.github/workflows/dockets.yml` runs `scripts/update_dockets.py` daily at 5:47 AM Pacific. It reads the Supreme Court's docket JSON and CourtListener (needs the `COURTLISTENER_TOKEN` Actions secret), adds docket links (`url`) and the latest docket activity date (`da`), and opens an issue listing new entries with likely orders starred. It never changes status text.
- Legal status on the litigation tracker comes from `legality/data.json` (`pm`), so both maps always agree.
