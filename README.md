# Engineering Job Tracker

A starter public-feed tracker for engineering jobs in the US, with a preference for California. No API key or third-party AI subscription required. No private resume or credentials should be added to this public repository.

## GitHub 部署
1. Create a public repository `engineering-job-tracker` and initialize with README.
2. Use GitHub Desktop to clone it. Copy the contents of this folder (including hidden `.github`) into the cloned folder. On Mac use Cmd+Shift+. to show hidden folders, or `cp -R /path/to/extracted/engineering-job-tracker/. /path/to/cloned/repo/`. Commit and push the files. Alternatively upload visible files and directories on GitHub.com; create `.github/workflows/update.yml` separately using Add file > Create new file and paste the included workflow.
3. Settings > Pages > Build and deployment > Source: GitHub Actions.
4. Actions > Daily job update > Run workflow > Run workflow. If disabled, enable Actions first. If history push is denied, check repository Actions permissions and branch rules.
5. When both update and deploy jobs are green, open Settings > Pages > Visit site. The schedule runs around 08:08 America/New_York each day (can be delayed). Public scheduled workflows may be disabled after 60 days without repository activity.

## Local test
`python3 -m unittest discover -v`, then `python3 tracker.py` (Internet required). To view the dashboard locally: `python3 -m http.server 8000 --directory site` and open `http://localhost:8000`.

## Coverage and limitations
- 12 initial ATS board identifiers sourced from public job pages; live API connectivity is not verified in the authoring environment. Each run reports success/failure. No Workday or LinkedIn scraper. Applied Materials, Lam, KLA, Tesla, Micron, ASML, etc. are not automatically included yet; add supported public sources after checking company permissions and API docs.
- `sources.json` configures Greenhouse, Lever, Ashby. `tracker.py` defines keywords and heuristic screening. Unknown experience/visa eligibility and 3+ years mentions are flagged for manual review, not verified eligibility; explicit negative sponsorship wording is excluded when detected. No guarantee of perfect matching or citizenship screening. No employer sponsorship history lookup. No graduation-date parsing or deadline checking. Only US locations identified by text are included; some cities without state can be missed.
- Date first found is UTC; not the posting date. Greenhouse update date is separate. Lever dates are not inferred. Results are deduplicated by source company/job ID, saved to `data/history.json`. Current results include older open jobs and today's new ones. Source failure preserves previously seen active results marked stale. Initial run marks all discovered jobs as new. All-source failure stops deployment. The dashboard and its historical records are public; no application statuses are stored. It does not send email or apply for jobs.
- Official references: https://docs.greenhouse.io/job-board.html ; https://github.com/lever/postings-api ; https://developers.ashbyhq.com/docs/public-job-posting-api ; https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages .
