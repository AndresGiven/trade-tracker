# Trade tracker

A free website that collects disclosed trades by Congress, fund managers, company insiders and 5%+ owners, and updates itself on GitHub.

- `run.py` collects everything and rebuilds `site/data`. `.github/workflows/update.yml` runs it Monday to Saturday at 11:41 UTC and publishes `site/`.
- Exit code 3 means the site was rebuilt but a source is stale or failed. The run is then marked failed, so GitHub emails the owner.
- `state/` (kept on the `state` branch) holds SEC filings already read. `cache/` can be deleted at any time.

## Run it yourself

    pip install -r requirements.txt
    python run.py                                 # about 20 minutes, longer the first time
    python -m http.server -d site                 # then open http://localhost:8000
    python -m unittest discover tests

The SEC asks automated visitors for a contact address: set `SEC_CONTACT`, as a repository secret on GitHub.

## Sources

| What | From |
|---|---|
| Congress | Hugging Face `austin-starks/congressional-stock-trades`, plus the newest House reports read from the House Clerk |
| Trump and the administration | Open Cabinet (`tbrown034/open-cabinet`, MIT, Trevor Brown), read from Office of Government Ethics reports |
| Fund holdings | Hugging Face `ZipLime/institutional-portfolio-13f` |
| Insiders, 13D and 13G | SEC EDGAR daily index and quarterly bulk files |
| Prices | Yahoo Finance |
| Short interest, contracts, lobbying | FINRA, USAspending.gov, lda.gov |

The Senate's own site refuses automated visits, so Senate trades depend on the Hugging Face dataset.
`static_data/tracked_managers.csv` lists the managers followed closely; `gap` is the tested yearly edge through December 22, 2026.
US law (5 U.S.C. 13107) bars commercial use of the Congress and administration reports.
