# Hotel Competitor Price Survey (Rate Board)

**An open-source competitor rate board for hotels, built around Ctrip.** Give it prices (collected with the Ctrip collector included here, or your own CSV), and it draws one
clear board: where you stand against your competitors today, what changed since the last run, a price trend chart,
a calendar and a daily table. It shows data only. It does not write conclusions for you.

![board](examples/sample_project/rate_board.png)

## Install the skill

Extract the full ZIP. Copy the folder that contains SKILL.md, scripts/ and docs/ into your tool's skills directory. Keep these files together because the entry point uses paths relative to this folder. For Codex, use the name from the SKILL.md header for the installed folder. You can also open the full extracted project and ask your assistant to follow SKILL.md from that folder.

## What price is this?

**Each hotel's lowest bookable price for the stay date** (the "from" price a channel shows), under the same search
conditions every run: 1 room, 1 night, 1 adult. It is the cheapest option across all room types and rate plans.
It does **not** filter by room type, cancellation policy or breakfast. Do not mix it with prices collected under other conditions.

## Read this first: Trip.com is not Ctrip

If your hotel is **outside China** and many of your guests are **from mainland China**, they mostly book on
**Ctrip (the Chinese-language site and app)**, not on Trip.com. The two can differ in inventory, currency and price
(how much differs depends on the hotel, so check your own property). Many commercial rate-shopping services find
Ctrip hard to cover because Ctrip limits automated access. Ask your vendor whether the Ctrip Chinese site is
included. This repository has a Ctrip collector for exactly this gap. See `docs/CHANNELS.md`. (The collector needs each hotel's name as Ctrip's Chinese site spells it. Search your hotel on the Ctrip Chinese site, or paste the English name into `ctrip_resolve.py`, which tries the English name too.)

## What it does

- **Where you stand now**: your median price (with the number of days it is based on), days you are cheapest, days sold out
- **What changed since the previous run**: by hotel, rises, drops, newly sold out, reopened
- **Position of each hotel**: rank (by average daily rank; only hotels compared with a rival on the same day are ranked), valid price days, price range, trend, median price
- **Price structure**: on how many days you are higher or lower than the comp set, weekday vs weekend and by how far ahead the stay date is
- **Trend chart, calendar and daily table**, ready to print or save as PDF
- Optional: your occupancy next to the prices, city events marked on the chart, and a collector option to refresh only selected dates (saved as a partial run: its board shows only those dates, and the next full run is still compared with the previous full run; runs that stopped early are never used as the baseline either). A hand-made CSV with only some dates should be named `.partial.csv`, otherwise the board warns about the days it does not cover

Design choices: one channel per board, median not mean, you compared with the comp set only on the same stay date, sold out and no price kept apart,
high-price room types kept out of the medians, no gap filling, no auto-written conclusions.

## Quick start (2 minutes, no account needed)

```bash
pip install playwright && playwright install chromium     # only needed for PDF/screenshots
python scripts/make_board.py --data-dir examples/sample_project
# open examples/sample_project/rate_board.html in your browser
python scripts/to_pdf.py --data-dir examples/sample_project   # optional PDF
```

With your own data, put one CSV per run in `my_project/archive/` using the format in `docs/DATA_FORMAT.md`. A name such as `run_2026-11-25_090000.csv` works. The Ctrip collector appends microseconds, for example `run_2026-11-25_090000_123456.csv`. Keep `my_project` outside this repository folder, or it may get committed by mistake. Then run

```bash
python scripts/make_board.py --data-dir my_project --home "Your Hotel"
```

Use the full hotel name or a unique exact short name from `hotels.csv`. If the name is ambiguous, the command lists candidates so you can choose the right hotel.

`--home` is optional. Without it (and without a saved `home.txt`) the board is an equal-weight scan of all hotels: the your-price sections are left out and the calendar shows each day's median of all hotels.

A few definitions: the gap for one stay date is (your price ÷ that day's comp-set median − 1) × 100. Rank uses each hotel's average daily rank. The optional occupancy column comes from your own `occupancy.csv`; it is not collected and is not the market's occupancy.

## Where do the prices come from?

**Ctrip (mainland site)** through the built-in collector in `connectors/ctrip/` (author-tested).
The board reads a simple CSV (`docs/DATA_FORMAT.md`), so you can also import prices from another source yourself,
but only the Ctrip collector is built in and tested. Use one channel per board and the same search conditions every run.
Details and the reasons are in `docs/CHANNELS.md`.

**Want another channel, or more than one?** Just say so in your task when you run the skill (for example, "collect Trip.com instead" or "add Agoda"). Your AI assistant can adapt the collector or build the CSV for that channel. The built-in collector is for Ctrip; for other channels, check the site's terms first.

## Risks, in plain words

Collecting prices automatically may be restricted by the platform's terms, and platforms may limit or block
accounts that search too often. You decide what to collect and how often, and you are responsible for following
the terms of any site you use. The authors give no warranty (see `LICENSE`).

## Contributing

Pull requests are welcome: fixes when Ctrip changes its page, other connectors, translations, board improvements.
Read `CONTRIBUTING.md`. Questions and ideas: open an issue.

## About the author

**Oriental Horizon Hospitality** helps hotels and the people who run them do better business, in China, Southeast Asia and beyond. The founder has 13 years in hotel revenue management with Hilton, IHG, Accor and Hyatt, and was Director of Revenue at a five-star hotel in Singapore.

**What we do**

- **Consulting**: business diagnosis, pricing and distribution for independent and branded hotels
- **Hands-on coaching**: we work alongside owners and teams until the changes actually work
- **Training**: practical training open to anyone in hospitality, from owners and hotel teams to students, including how to use AI in daily work
- **Open source**: free AI skills for hotels, open for anyone to use and adapt

**Operating track record**: our company took over a four-star hotel in a tier-3 Chinese city and turned an annual loss of about RMB 1.8M into a profit of about RMB 2M the following year. The founder also ran a seaside guesthouse that was the market leader in its local market for five consecutive years.

**Free consultation: tell us your situation and we will tell you honestly whether we can help.**

- LinkedIn: https://www.linkedin.com/in/ludan-zhang54/
- X: https://x.com/HotelAI_Ludan
- Company website: https://orientalhorizon.com.cn
- GitHub: https://github.com/ludanzhang54
- WeChat: Oriental_Horizon
- WhatsApp: +65 86796635
- Email: ludanzhang54@gmail.com
- Podcast: search 《张小姐看酒店生意》 on each platform

## Known limitations

- A full run cut short without the `.incomplete` suffix cannot be detected; the board shows what it has.
- Events outside the stay window still leave an empty Events column on the board.
- A home-hotel day with no price, or a flagged high price, shows a dash in the calendar; the hover text says which.
- Runs that were cut short with `--dates` or `--probe` always carry the note that high prices could not be checked.
- Colours and wording follow the rules in `SKILL.md`; a few labels are not repeated in every section.
- The collector confirms a hotel by checking that the page lists exactly one hotel whose text contains the name, not by hotel id.
- `ctrip_resolve.py` ignores a `--pick` whose name matches no `--names` entry, and a hotel whose name is only a city plus a generic suffix may get an odd short name (edit `hotels.csv`).

## Licence

MIT. Free to use, change and share, including commercially. See `LICENSE`.
