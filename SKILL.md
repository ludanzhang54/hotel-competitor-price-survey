---
name: hotel-competitor-price-survey
description: Build a competitor rate board for a hotel from prices collected on any channel (one CSV per run). Use when asked for a rate shopping board, competitor price survey, comp-set price comparison, or to collect Ctrip rates for a hotel list.
---

# Hotel Competitor Price Survey

Turns competitor prices into one board: where you stand, what changed since the last run, trend chart, calendar, daily table.
Repository layout: `scripts/make_board.py` (board), `scripts/to_pdf.py`, `connectors/ctrip/` (collector), `docs/`.

## Rules (do not change them on your own)

- The price is each hotel's lowest bookable price (any room type or rate plan); no filters by room type, cancellation or breakfast.
- One channel per board. One currency. Same search conditions every run (1 room, 1 night, 1 adult). Fix input validation errors before reporting comparisons. Call out coverage warnings, including early-stopped collections.
- Keep every run as its own file in `archive/`; never overwrite. The board compares the latest run with the previous full run: `.partial.csv` (from `--dates` or `--probe`), `.incomplete.csv` (stopped early) and `.partial.incomplete.csv` runs are never used as the baseline.
- Price summaries use the median, never the mean. The one gap figure is per stay date: (your price ÷ that day's comp-set median − 1) × 100, shown as a whole percent (0% within ±0.5%). Rank uses each hotel's average daily rank. Occupancy comes from your own `occupancy.csv`; it is not collected and is not the market's occupancy.
- `soldout` and `no_price` are different. Never fill a gap or reuse an old price.
- Price above 2.5x the hotel's own median, or above 10,000 on a CNY (Ctrip) board (other currencies: optional `--cap`) = flagged as an unusually high price, possibly a suite or other high-price room type (a rule, not a confirmed room type): shown with a dotted underline, left out of medians, ranks, changes and chart. Classify each run independently against that hotel's prices from the same run. The 2.5x rule needs at least 10 prices (at or under the cap, if one is set) for that hotel in the run; for the latest run and for the previous run the board names the hotels that fall below it.
- Never compare sold-out rates across different stay dates (nearer dates have had longer to sell). Only compare hotels on the same date.
- Never show one "X% above/below the comp set" figure for a whole period. A median taken across days lands between weekday and weekend price levels and can point the wrong way. Compare you with the comp set per stay date, and summarise a period only as a count of days higher / lower.
- The board shows data only. Do not add generated conclusions.
- On a verification page: stop. Never bypass, rotate IPs or retry in a loop. Never take or store passwords; the user logs in.
- Hotel names must match exactly (Chinese and English names are both checked; the same hotel found twice counts once, by hotel id). If several different hotels match, list them with their ids and ask; the user then picks with `--city` or `--pick "name=hotel_id"`. Never invent a name or ID. Hotels with the same name get the city added to their archive name.

## Board display rules (do not change them on your own)

- No analysis text, no auto-written conclusions. Notes explain definitions only.
- Calendar: 5 colour tiers only, zero is the axis, no "equal" tier, chosen on the unrounded gap (+20% or more; +10% up to +20%; 0% up to +10%; below 0% down to −10%; below −10%), plus sold out. Never split finer. Red means above the comp set, not bad. The calendar is the only place a normal price gets a background colour; the daily table does not. Without a home hotel there is no "you" calendar: each day shows the median of all hotels, in one neutral colour.
- In the daily table prices are always black; a high-price room type gets a grey dotted underline, no change figure, and is left out of the chart and medians. Sold out = light red with the price quoted in the previous full run (a quote, not a confirmed sale); the change figure is blank when there is no comparable previous price; no price = light grey.
- Trend lines (sparklines and the main chart) share one vertical axis, sit at real dates, and are drawn only between consecutive days: a missing day leaves a gap. Rank is written N/M, never an average like 1.9; M counts only hotels that were compared with a rival on at least one same day, and a hotel never compared shows —. Equal prices share a daily rank, and a tie for cheapest counts for every hotel in it. Each hotel shows how many days it was ranked and how many valid prices it has.
- With a home hotel, the comp-set median of a day excludes you; without one, the median is over all hotels and one valid price is enough to show it (ranks still need two); show how many hotels had a usable price when coverage is short. "Days until stay" is counted from the collection date (the `captured_at` column, else the run file name); if neither is valid the table is hidden. The next 7 days are the collection date and the 6 days after it; stay dates before it are not counted.
- The daily table header and date column stay pinned; never wrap the table in an overflow container.
- Words: "You" (the hotel name only in the footer) and "competitors" or "comp set"; no currency symbol, "flat", "baseline" or "index" on the page; say what the price is "among the hotels on this list", never the whole city.
- This data has no occupancy or revenue, so never present a price gap as a market-share gap or derive RevPAR.
- Keep to the existing font-size scale. Explain each definition once, in the footer.

## Steps

1. Ask which hotels. The built-in collector is for Ctrip. If the user asks for a different channel or an extra one, do it for them in this task (adapt the collector or build the CSV in the DATA_FORMAT format), keep one channel per board, and check that site's terms first. For Ctrip: read `docs/CHANNELS.md` section 2 and tell the user about the account notice and not running too often.
2. Collect with `connectors/ctrip/` (resolve, login, collect). A CSV from another source in the format of `docs/DATA_FORMAT.md` also works.
3. Build: `python scripts/make_board.py --data-dir <project> --home "<your hotel>"`. Without `--home` (and without `home.txt`) the board is an equal-weight scan of all hotels: no your-price sections, and the calendar shows each day's median of all hotels.
4. Optional: add `occupancy.csv` and `events.csv`; refresh chosen dates with `connectors/ctrip/ctrip_collect.py --dates` (saved as a `.partial.csv` run: its board shows only those dates, and later full runs skip it when comparing with the previous run); PDF with `scripts/to_pdf.py`.
5. Report what the board shows. If the user wants analysis, do it separately and say so.
