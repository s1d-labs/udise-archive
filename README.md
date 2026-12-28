# udise-archive

Family for the old DISE / UDISE school statistics, 2012-13 to 2021-22, by state and district.
Source: the open API behind https://dashboard.udiseplus.gov.in/udiseplus-archive/ (no login, no token, no captcha).

- One queue item = one report, one year, one state (all districts). The setup lists them live: 77 reports, 10 years, up to 38 state codes; 25,084 items.
- The task posts `getTabularData`, keeps the raw answer (gzip) in the bucket (`raw/<report code>/<year>/<state code>.json.gz`) and stores one record with the rows.
- An answer of one row of only nulls means "no data" (the record has `n_rows` 0). Years before 2012-13 (2005-06 to 2011-12) are not served by this dashboard.
- Rows have `location_name` (district name) but no district code. District codes come from `getMasterData GET_DISTRICT`; add them with the parser.
- Column names differ between reports (`location_name`, `locn_name`).
- Speed: 1 call per 2 seconds for each runner. Set it on scrape.s1d.me (Speed).

Local test: `python crawl.py --local 114 13 09` (report 114, year id 13 = 2012-13, state 09). Tests: `pytest`. Seed a small test: `SEED_LIMIT=5`.
