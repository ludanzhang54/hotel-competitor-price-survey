# Data format

The board reads one table. One row is one price observation:
one hotel, on one channel, for one stay date, at one moment.

| Column | Meaning | Example |
|---|---|---|
| `captured_at` | When the price was collected | `2026-11-25 09:30:00` |
| `hotel` | Hotel name, written the same way every run | `Hotel A` |
| `channel` | Where the price was shown | `Ctrip` |
| `stay_date` | Check-in date, one night | `2026-12-01` |
| `price` | The hotel's lowest bookable price that day (any room type, any rate plan). Empty if none | `1280` |
| `currency` | Currency code of the price | `CNY` |
| `status` | `ok`, `soldout`, or `no_price` | `ok` |

## Rules

1. **One channel per board.** Use the same channel, currency, room count, nights and adults for every row.
2. **`soldout` and `no_price` are different.** Use soldout only when the source explicitly reports the hotel sold out. Use no_price when no reliable quote or sold-out confirmation was obtained.
   Never fill either one with an old price.
3. **Keep every run.** Save each collection as its own file. Never overwrite. The board compares the latest run with the previous full run (partial runs and runs that stopped early are skipped).
4. **One currency per board.** Do not mix currencies in one series.
5. **No analysis columns.** The board shows data only. It does not write conclusions.

The Ctrip collector adds an optional `reason` column for `no_price`: `not_exact` (check the hotel name), `no_result` (no result block), `login_page` (sign in again), `error` (collection failed), or `no_price` (no readable quote). It leaves the reason blank for priced and sold-out rows. Older archives need no changes.

Name archive files run_*.csv. The collector writes run_YYYY-MM-DD_HHMMSS_ffffff.csv, including microseconds. A collection that stops early uses a .incomplete.csv suffix so the board can flag it. A `--dates` or `--probe` run uses a .partial.csv suffix (.partial.incomplete.csv if it also stopped early): its board shows only those dates, and a later run is never compared with it as "the previous run". The previous run is always the latest finished full run: files ending .partial.csv, .incomplete.csv or .partial.incomplete.csv are all skipped. The board's own grid is its hotels × its stay dates (a full run is expected to cover every day between its first and last stay date); a window that rolls forward each day is normal and is not reported as missing. Two limits: a sparse file of your own (say one date a week) that is not named .partial.csv is still expected to cover every day, so the board warns about the gaps; name such a file .partial.csv. And a full run that was cut short without the .incomplete suffix (for example, edited by hand) is not detected, because the planned dates are not stored in the archive. Use one row per hotel and stay date. Prices may include commas or currency symbols and must be positive. Only status ok has a price. Leave soldout and no_price blank.

`captured_at` also sets "Days until stay": the board reads it from the first row; if it is empty or not a valid `YYYY-MM-DD HH:MM[:SS]` time, the time in the file name (`run_YYYY-MM-DD_HHMMSS...`) is used, and if there is none that table is hidden. The next 7 days are the collection date and the 6 days after it.

New files require the seven columns in the table above. The optional `reason` column may follow them. For legacy files without status, a positive price means ok and a blank means no_price. If a legacy file omits channel or currency, the board warns and compares it only with files that have matching metadata. Fill these columns before combining the old files with a new archive.

## Project folder layout

```
my_project/
  archive/run_2026-11-25_090000.csv   one file per collection run (the table above)
  hotels.csv                          optional: hotel,short_name  (also acts as the watch list)
  home.txt                            written by the board once you pass --home
  ctrip_hotels.csv, ctrip_state.json  only if you use the Ctrip collector (hotel,hotel_id,city,city_id,label; the label is the unique name written to the archive; the state file is a login session: never share it)
  occupancy.csv                       optional, see below
  events.csv                          optional, see below
  rate_board.html                     the output
```

## Optional inputs (all optional, use what you have)

If a file is missing, that part of the board is simply left out.

**`occupancy.csv`** — your own hotel's occupancy, supplied by you (it is not collected and is not the market's occupancy), shown beside the prices (one column in the daily table, one line in the calendar hover text).

| Column | Example |
|---|---|
| `date` | `2026-12-24` |
| `occupancy` | `83` or `83%` |

**`events.csv`** — city events. Shown as a purple marker on the chart, a dot on the calendar, and an Events column in the daily table.

| Column | Example |
|---|---|
| `date` | `2026-12-31` |
| `event` | `Countdown concert` |
| `end_date` | optional; fills every day from `date` to `end_date` (at most 60 days) |

**Price cap (optional):** `make_board.py --cap 5000` treats any price above that number as a high-price room type. For a Ctrip CNY archive it defaults to 10,000; for other currencies it is off unless you set it, because the right number depends on the currency. Each run uses its own hotel observations for the relative rule. The relative rule applies to a hotel only when it has at least 10 prices in that run (at or under the cap, if one is set): above 2.5 times the hotel's own median. A price flagged this way is "unusually high, possibly a suite or other high-price room type"; it is a rule, not a confirmed room type. The board warns, for the latest and the previous run, which hotels have too few prices for the rule.

**`hotels.csv`** — `hotel,short_name`. When present, only these hotels are drawn, and `short_name` is used in tight spaces.

Runs are ordered by their collection time when every run has one (otherwise by file name), so `run_2` and `run_10` are compared in time order.
