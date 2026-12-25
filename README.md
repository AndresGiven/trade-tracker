# Trade tracker

A free website that collects disclosed trades by Congress, fund managers, company insiders and 5%+ owners, and updates itself on GitHub.

- `run.py` collects everything and rebuilds `site/data`. `.github/workflows/update.yml` runs it Monday to Saturday once a day (GitHub is asked at several times from 05:41 UTC, because it often starts late), and publishes `site/`.
- Exit code 3 means the site was rebuilt but a source is stale or failed. The run is then marked failed, so GitHub emails the owner.
- `state/` (kept on the `state` branch) holds SEC filings already read. `cache/` can be deleted at any time.

## Run it yourself

    pip install -r requirements.txt
    python run.py                                 # one to two hours, longer the first time
    python -m http.server -d site                 # then open http://localhost:8000
    python -m unittest discover tests

The SEC asks automated visitors for a contact address: set `SEC_CONTACT`, as a repository secret on GitHub.

## Alerts

`tracker/signals.py` looks for unusual patterns, such as several people with strong records buying the same stock, and tests every kind of
alert on the past (the site's Report card). After each daily update `tracker/notify.py` opens an issue that mentions the repository's owner, and GitHub emails it.

## Connection for AI assistants

`mcp/` is a small read-only lookup program (an MCP server) that lets Claude, ChatGPT, Gemini and others answer questions from the tracker's data. It runs on Cloudflare's free plan and needs no keys.
It reads only the small files that `tracker/ai.py` publishes in `site/data/ai` after each update, so it never needs updating itself.
Cloudflare is linked to this repository with `mcp` as the root directory, and publishes every change to `main`. To test: `cd mcp && npm install && npm test`.

## Trump's posts

`tracker/posts.py` keeps every Truth Social post in `state/posts`, also after it is deleted. `tracker/companies.py` finds the companies he names: add a name there if one is missed.
What videos say and pictures show is read a little on each run, newest first, so the first full pass takes a few weeks.

## Nothing is thrown away

- The `state` branch holds what the tracker read itself. Each run adds a commit, so earlier copies stay.
- `tracker/archive.py` runs every day and attaches the original files from every source to this repository's releases (`archive-...`). Files are only ever added.
- For a second copy with an S3-compatible company (Backblaze B2, Cloudflare R2), add the repository secrets `S3_ENDPOINT`, `S3_BUCKET`, `S3_KEY_ID` and `S3_SECRET`.

## Sources

| What | From |
|---|---|
| Congress | Hugging Face `austin-starks/congressional-stock-trades`, plus the newest House reports read from the House Clerk |
| Trump and the administration | Open Cabinet (`tbrown034/open-cabinet`, MIT, Trevor Brown), read from Office of Government Ethics reports |
| Trump's posts | Trump's Truth (`trumpstruth.org`, Defending Democracy Together); likes and backup from CNN's archive |
| Fund holdings | Hugging Face `ZipLime/institutional-portfolio-13f` |
| Insiders, 13D and 13G | SEC EDGAR daily index and quarterly bulk files |
| Prices | Yahoo Finance |
| Short interest, contracts, lobbying | FINRA, USAspending.gov, lda.gov |

The Senate's own site refuses automated visits, so Senate trades depend on the Hugging Face dataset.
`static_data/tracked_managers.csv` lists the managers followed closely; `gap` is the tested yearly edge through December 22, 2026.
US law (5 U.S.C. 13107) restricts commercial use of the Congress and administration reports, except by news and communications media for the general public. How far that exception reaches is a gray area.
