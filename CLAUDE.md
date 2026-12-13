# Daily Reading: rules for the digest task

The scheduled task that writes `data/entries/YYYY-MM-DD.json` must never
repeat a read. Start from the latest `origin/main` before choosing
candidates. Before committing a new day:

1. **See what has been used.** Run
   `python3 scripts/check_entries.py --seen`
   to list every URL already published (date, normalized URL). Do not pick
   anything on that list, including a different version or mirror of the same
   paper or page (arXiv abs vs pdf, http vs https, trailing slash, tracking
   params all count as the same URL).
2. **Check each candidate.** Run
   `python3 scripts/check_entries.py --check-url <url1> <url2> <url3> <url4>`
   It prints `NEW` or `USED` per URL and exits 1 if any was used. Replace
   every `USED` item with a different read.
3. **Write the day** (`data/entries/<date>.json`) and add it to
   `data/index.json` with `areas` in the same order as the items' `area`.
4. **Validate before committing.** Run `python3 scripts/check_entries.py`.
   It must print `OK`. If it reports errors, fix them; do not commit a
   failing day. If main advances before your push, refresh and revalidate
   against the updated archive; do not force-push. The GitHub Actions
   Pages workflow independently gates publication on passing validation.

Schema (also in README.md): exactly 4 items per day; each item has non-empty
string `title`, `url`, `source`, `area`, `why`, `summary`, `exercise`, and no
other keys; `focus` must equal one item's `title`.

Beyond exact URLs, avoid re-covering the same work under a different link
(e.g. a blog summary of a paper already featured). `--seen` is the list to
scan for that.
