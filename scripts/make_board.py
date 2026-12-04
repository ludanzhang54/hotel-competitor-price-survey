# -*- coding: utf-8 -*-
"""Render the archive of price runs into one board: you vs the comp set.

Usage:
    python make_board.py --data-dir "<project folder>" [--home "your hotel"]

Input  : <project folder>/archive/run_*.csv   (see docs/DATA_FORMAT.md)
Optional: <project folder>/hotels.csv        (hotel, short_name)
Output : <project folder>/rate_board.html

Your hotel only needs to be given once; it is saved to home.txt and reused.
Without one, the board runs as an equal-weight scan of all hotels.
The board shows data only. It never writes conclusions.
"""
import csv
import json
import math
import re
import os
import sys
from html import escape
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.getcwd()
CMP = os.path.join(DATA, "latest_comparison.csv")
HOTELS_CSV = os.path.join(DATA, "hotels.csv")
HOME_TXT = os.path.join(DATA, "home.txt")
OUT = os.path.join(DATA, "rate_board.html")


def set_data_dir(p):
    """Switch the project folder: hotel list, archive and board follow."""
    global DATA, CMP, HOTELS_CSV, HOME_TXT, OUT
    DATA = os.path.abspath(p)
    CMP = os.path.join(DATA, "latest_comparison.csv")
    HOTELS_CSV = os.path.join(DATA, "hotels.csv")
    HOME_TXT = os.path.join(DATA, "home.txt")
    OUT = os.path.join(DATA, "rate_board.html")


WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CAP = None           # optional absolute cap (--cap N): any price above it is a high-price room type. Default: 10000 when the archive currency is CNY (Ctrip), otherwise off
SUITE_RATIO = 2.5    # multiple of the hotel’s own median above which a price is a high-price room type
MIN_DAYS = 10        # with fewer normal-price days than this, the relative rule is not applied (only --cap, if set)

HOME_COLOR = "#2f6fed"
COMP_COLORS = ["#e8710a", "#188038", "#c5221f", "#8a3ffc", "#0f9bb5",
               "#a8742a", "#b80074", "#5c7a00", "#0b6b4f", "#8c2f39"]

SHORT = {}


def load_short():
    """Short names come from the optional short_name column of hotels.csv."""
    SHORT.clear()
    if not os.path.exists(HOTELS_CSV):
        return
    with open(HOTELS_CSV, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            h = (r.get("hotel") or "").strip()
            sn = (r.get("short_name") or "").strip()
            if h:
                SHORT[h] = sn or h


def short(h):
    return SHORT.get(h, h)


def dy(n):
    """'1 day' / '3 days'."""
    return "{} day{}".format(n, "" if n == 1 else "s")


def money(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def med_of(vals):
    """Median. For an even count, the mean of the two middle values."""
    s = sorted(vals)
    n = len(s)
    if not n:
        return None
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


def pct(a, b):
    """How many percent a is above b (positive = above)."""
    if not b:
        return None
    return (a - b) / b * 100


def resolve_home(arg, hotels):
    """Your hotel: command line first, then home.txt. Use the exact full name or a unique exact short name."""
    want = (arg or "").strip()
    if not want and os.path.exists(HOME_TXT):
        want = open(HOME_TXT, encoding="utf-8").read().strip()
    if not want:
        return None
    if want in hotels:
        return want
    matches = [h for h in hotels if short(h) == want]
    if len(matches) == 1:
        return matches[0]
    candidates = matches or [h for h in hotels if want.casefold() in h.casefold()
                             or want.casefold() in short(h).casefold()]
    raise SystemExit(f"Cannot select home hotel '{want}'. Supply an exact hotel name. "
                     f"Candidates: {', '.join(candidates or hotels)}")


def sparkline(vals, offs, color, lo, hi, w=66, h=22, width=1.8):
    """Mini trend line. All hotels share one vertical scale (lo/hi passed in) so a column can be compared.
    offs = each stay date as a number of days from the first date: points sit at their real date,
    and the line is only drawn between consecutive days (a missing day or price breaks it)."""
    pts = [v for v in vals if v is not None]
    if len(pts) < 2 or hi <= lo:
        return '<span class="sp"></span>'
    span = max(offs[-1] - offs[0], 1)
    d, pen, last = "", False, None
    for i, v in enumerate(vals):
        if v is None:
            pen = False
            continue
        if last is not None and offs[i] - last > 1:
            pen = False
        last = offs[i]
        x = (offs[i] - offs[0]) / span * w
        y = (h - 3) - (v - lo) / (hi - lo) * (h - 6)
        d += ("L" if pen else "M") + "{:.1f},{:.1f} ".format(x, y)
        pen = True
    if not d.count("L"):
        return '<span class="sp"></span>'   # no two consecutive days: nothing honest to draw
    return ('<svg class="sp" viewBox="0 0 {} {}" width="{}" height="{}">'
            '<path d="{}" fill="none" stroke="{}" stroke-width="{}" '
            'stroke-linejoin="round" stroke-linecap="round"/></svg>').format(
        w, h, w, h, d.strip(), color, width)


def read_archive(path):
    """Validate a snapshot and return its rows, channel and currency."""
    rows = {}
    channels, currencies = set(), set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        missing = [column for column in ("hotel", "stay_date", "price") if column not in headers]
        if missing:
            raise SystemExit(f"{path}: missing columns: {', '.join(missing)}")
        for n, row in enumerate(reader, 2):
            def value(key):
                return (row.get(key) or "").strip()

            hotel, stay_date = value("hotel"), value("stay_date")
            if not hotel:
                raise SystemExit(f"{path} line {n}: hotel is empty")
            try:
                if date.fromisoformat(stay_date).isoformat() != stay_date:
                    raise ValueError
            except ValueError:
                raise SystemExit(f"{path} line {n}: stay_date must be YYYY-MM-DD") from None
            key = (hotel, stay_date)
            if key in rows:
                raise SystemExit(f"{path} line {n}: duplicate hotel and date: {hotel}, {stay_date}")
            channel, currency = value("channel").casefold(), value("currency").upper()
            if "channel" in headers and not channel:
                raise SystemExit(f"{path} line {n}: channel is empty")
            if "currency" in headers and not re.fullmatch(r"[A-Z]{3}", currency):
                raise SystemExit(f"{path} line {n}: currency must be a three-letter code")
            if channel:
                channels.add(channel)
            if currency:
                currencies.add(currency)

            raw = value("price")
            for ch in ",¥$€£ ":
                raw = raw.replace(ch, "")
            try:
                price = float(raw) if raw else None
                if price is not None and (not math.isfinite(price) or price <= 0):
                    raise ValueError
            except ValueError:
                raise SystemExit(f"{path} line {n}: price must be a positive finite number") from None
            status = value("status").lower()
            if "status" not in headers:
                status = "ok" if price is not None else "no_price"
            if status not in ("ok", "soldout", "no_price") or (status == "ok") != (price is not None):
                raise SystemExit(f"{path} line {n}: 'ok' requires a price; 'soldout' and 'no_price' require a blank price")
            rows[key] = (price, status)

    if not rows:
        raise SystemExit(f"{path}: no observations")
    if len(channels) > 1 or len(currencies) > 1:
        raise SystemExit(f"{path}: mixed channels or currencies; use one channel and one currency per board")
    return rows, next(iter(channels), ""), next(iter(currencies), "")


def archive_stamp(path):
    """Collection time of an archive file as ('YYYY-MM-DD HH:MM', source). The captured_at column is
    used when it is a valid time; otherwise the time in a run_YYYY-MM-DD_HHMMSS file name; otherwise
    ("", "") and everything that depends on the collection date is left out."""
    if not path or not os.path.exists(path):
        return "", ""
    with open(path, encoding="utf-8-sig") as f:
        first = next(csv.DictReader(f), None)
    s = ((first or {}).get("captured_at") or "").strip()[:16]
    try:
        datetime.strptime(s, "%Y-%m-%d %H:%M")
        return s, "column"
    except ValueError:
        pass
    m = re.match(r"run_(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})", os.path.basename(path))
    if m:
        s = "{} {}:{}".format(*m.groups())
        try:
            datetime.strptime(s, "%Y-%m-%d %H:%M")
            return s, "file name"
        except ValueError:
            pass
    return "", ""


def archive_files(arch):
    if not os.path.isdir(arch):
        return []
    names = [f for f in os.listdir(arch) if f.startswith("run_") and f.endswith(".csv")]
    paths = [os.path.join(arch, f) for f in sorted(names, key=lambda f: f.split(".", 1)[0])]
    stamps = [archive_stamp(f)[0] for f in paths]
    if paths and all(stamps):       # order by collection time when every run has one; else by file name
        paths = [p for _, p in sorted(zip(stamps, paths), key=lambda t: (t[0], os.path.basename(t[1])))]
    return paths


def is_partial(path):
    """A --dates or --probe run (only chosen stay dates)."""
    return ".partial." in os.path.basename(path)


def is_incomplete(path):
    """A run that stopped early (.incomplete.csv or .partial.incomplete.csv)."""
    return ".incomplete." in os.path.basename(path)


def previous_file(files):
    """The run before the latest one that can be compared: a finished full run.
    Partial runs and runs that stopped early are skipped, so a full run is never compared with a few dates."""
    for f in reversed(files[:-1]):
        if not is_partial(f) and not is_incomplete(f):
            return f
    return None


def build_comparison(cur, prev):
    """Latest run vs the previous run -> one row per (hotel, stay_date)."""
    rows = []
    for (hotel, stay_date), (price, status) in cur.items():
        old = prev.get((hotel, stay_date), (None, ""))[0]
        diff = round(price - old, 8) if price is not None and old is not None else None
        direction = ""
        if diff is not None:
            direction = "up" if diff > 0 else "down" if diff < 0 else "same"
        rows.append({"hotel": hotel, "stay_date": stay_date, "curr": price, "prev": old,
                     "status": status, "diff": diff, "dir": direction})
    rows.sort(key=lambda r: (r["hotel"], r["stay_date"]))
    return rows


def load_optional(data_dir):
    """Optional inputs. Missing files are fine; the board just leaves those parts out.
    occupancy.csv: date,occupancy      (your own hotel, percent, e.g. 83 or 83%)
    events.csv:    date,event[,end_date]   (city events; end_date makes a range)
    """
    occ, ev = {}, {}
    p = os.path.join(data_dir, "occupancy.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                v = (r.get("occupancy") or "").strip().rstrip("%").strip()
                try:
                    x = float(v)
                except ValueError:
                    continue
                if math.isfinite(x) and 0 <= x <= 100:      # nan, inf or values above 100 are ignored
                    occ[d] = x
    p = os.path.join(data_dir, "events.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                name = (r.get("event") or "").strip()
                e = (r.get("end_date") or "").strip() or d
                if not d or not name:
                    continue
                try:
                    a, b = date.fromisoformat(d), date.fromisoformat(e)
                except ValueError:
                    continue
                k = a
                while k <= b and (k - a).days < 60:
                    ev.setdefault(k.isoformat(), []).append(name)
                    k += timedelta(days=1)
    return occ, ev


def pretty_stamp(s):
    """2026-11-11 14:16 -> Nov 11 14:16"""
    try:
        d, t = s.split(" ")
        y, m, dd = d.split("-")
        return "{} {} {}".format(MON[int(m) - 1], int(dd), t)
    except Exception:
        return s


def gap_text(a, b):
    """How long between two runs, in plain words."""
    try:
        t1 = datetime.strptime(a, "%Y-%m-%d %H:%M")
        t0 = datetime.strptime(b, "%Y-%m-%d %H:%M")
    except Exception:
        return ""
    sec = (t1 - t0).total_seconds()
    if sec <= 0:
        return ""
    hrs = sec / 3600
    if hrs < 1:
        return ("{:.0f} minute{} apart".format(sec / 60, "" if round(sec / 60) == 1 else "s"))
    if hrs < 48:
        return ("{:.0f} hour{} apart".format(hrs, "" if round(hrs) == 1 else "s"))
    return "{:.1f} days apart".format(hrs / 24)


def high_price_dates(snapshot, cap):
    """Classify each observation using only prices from its own hotel and run."""
    by_hotel = {}
    for (hotel, _), (price, _) in snapshot.items():
        if price is not None and (cap is None or price <= cap):
            by_hotel.setdefault(hotel, []).append(price)
    limits = {hotel: med_of(prices) * SUITE_RATIO for hotel, prices in by_hotel.items()
              if len(prices) >= MIN_DAYS}
    return {key for key, (price, _) in snapshot.items()
            if price is not None and ((cap is not None and price > cap)
                                      or (key[0] in limits and price > limits[key[0]]))}


def few_price_hotels(snapshot, cap):
    """Hotels with prices, but fewer than MIN_DAYS of them at or under the cap: the relative rule cannot run."""
    n = {}
    for (hotel, _), (price, _s) in snapshot.items():
        if price is not None and (cap is None or price <= cap):
            n[hotel] = n.get(hotel, 0) + 1
    return [h for h, c in n.items() if 0 < c < MIN_DAYS]


def gap_label(g):
    """One rule for every "vs comp set" figure: whole percent, no sign when it rounds to 0 (|g| <= 0.5).
    Returns (text, class). Colours elsewhere use the unrounded value."""
    if g is None:
        return "—", "thin"
    if abs(g) <= 0.5:
        return "0%", "flat"
    n = int(abs(g) + 0.5)
    return ("+{}%" if g > 0 else "−{}%").format(n), ("pos" if g > 0 else "neg")


def main(home_arg=None):
    load_short()
    arch = os.path.join(DATA, "archive")
    files = archive_files(arch)
    if not files:
        raise SystemExit("No run_*.csv files in " + arch + " (see docs/DATA_FORMAT.md)")
    cur, channel, currency = read_archive(files[-1])
    prev = {}
    prev_file = previous_file(files)
    if prev_file:
        prev, old_channel, old_currency = read_archive(prev_file)
        if (channel, currency) != (old_channel, old_currency):
            raise SystemExit("The latest and previous runs have different or unmatched channel/currency metadata. "
                             "Correct the CSVs or put the runs in separate projects.")
    rows = build_comparison(cur, prev)
    cap = CAP
    if cap is None and currency == "CNY" and channel == "ctrip":
        cap = 10000
    occ, events = load_optional(DATA)

    # only draw hotels on the watch list, when hotels.csv exists
    watch = []
    if os.path.exists(HOTELS_CSV):
        with open(HOTELS_CSV, encoding="utf-8-sig") as f:
            watch = [(r.get("hotel") or "").strip() for r in csv.DictReader(f)]
            watch = [x for x in watch if x]
    if watch:
        rows = [r for r in rows if r["hotel"] in watch]
    if not rows:
        raise SystemExit("None of the hotels in hotels.csv appear in the latest run file. "
                         "Check that the names match the 'hotel' column exactly, or delete hotels.csv.")

    warnings = []
    if not channel or not currency:
        warnings.append("A legacy file omits channel or currency. Verify both before interpreting the prices.")
    if is_incomplete(files[-1]):
        warnings.append("The latest collection stopped early, so it covers only part of the plan.")
    if is_partial(files[-1]):
        warnings.append("This is a partial run (only chosen stay dates), so the board shows only those dates "
                        "and compares them only with the same dates in the previous full run.")
    after = files[files.index(prev_file) + 1:-1] if prev_file else files[:-1]
    if prev_file and any(is_incomplete(f) for f in after):
        warnings.append("A newer run that stopped early was skipped; "
                        "the board compares with the last finished full run.")

    # Expected grid = this run's own hotels x stay dates (a window that rolls forward drops old dates
    # and adds new ones, which is normal and never a warning). Only gaps inside the grid are reported.
    current_pairs = {(r["hotel"], r["stay_date"]) for r in rows}
    current_hotels = {h for h, _ in current_pairs}
    current_dates = sorted({d for _, d in current_pairs})
    expected_hotels = set(watch) if watch else current_hotels | {h for h, _ in prev}
    if is_partial(files[-1]):
        expected_dates = set(current_dates)          # chosen dates only
    else:
        a0, a1 = date.fromisoformat(current_dates[0]), date.fromisoformat(current_dates[-1])
        expected_dates = {(a0 + timedelta(days=k)).isoformat() for k in range((a1 - a0).days + 1)}
    missing = {(h, d) for h in expected_hotels for d in expected_dates} - current_pairs
    if missing:
        warnings.append(f"The latest run has no row for {len(missing)} hotel-date cell(s) of its own "
                        "hotel and date grid. "
                        "Missing observations can change summaries and rankings.")
    no_price_n = sum(1 for r in rows if r["status"] == "no_price")
    if no_price_n:
        warnings.append(f"{no_price_n} hotel-date cell(s) have no price (nothing was read). "
                        "Medians, ranks and counts use only valid prices; each hotel's valid days are shown in the position table.")
    coverage_warn = " ".join(warnings)

    hotels, dates, data = [], [], {}
    for r in rows:
        if r["hotel"] not in hotels:
            hotels.append(r["hotel"])
        if r["stay_date"] not in dates:
            dates.append(r["stay_date"])
        data[(r["hotel"], r["stay_date"])] = r
    dates.sort()

    # --- your hotel ---
    home = resolve_home(home_arg, hotels)
    if home:
        try:
            open(HOME_TXT, "w", encoding="utf-8").write(home)
        except Exception:
            pass
        hotels = [home] + [h for h in hotels if h != home]
    comps = [h for h in hotels if h != home]
    COLORS = ([HOME_COLOR] if home else []) + [
        COMP_COLORS[i % len(COMP_COLORS)] for i in range(len(comps))]
    cidx = {h: COLORS[i] for i, h in enumerate(hotels)}

    # --- two runs: timestamps and the previous run cell by cell ---
    stamp, stamp_src = archive_stamp(files[-1])
    prev_stamp, _src = archive_stamp(prev_file) if prev_file else ("", "")
    d0, d1 = (dates[0], dates[-1]) if dates else ("", "")

    # --- raw series ---
    raw = {}
    for h in hotels:
        arr = []
        for d in dates:
            r = data.get((h, d))
            arr.append(r["curr"] if r else None)
        raw[h] = arr

    current_high = high_price_dates(cur, cap)
    previous_high = high_price_dates(prev, cap)
    suite = {h: [(h, d) in current_high for d in dates] for h in hotels}
    # normal-price series: high-price days are blanked; charts, medians and ranks use it
    series = {h: [(None if suite[h][i] else raw[h][i]) for i in range(len(dates))]
              for h in hotels}
    suite_n = sum(1 for h in hotels for x in suite[h] if x)
    def plain(h):
        """Name for warning text: your own hotel is always just "You"."""
        return "You" if h == home else short(h)

    def few_text(which, hs):
        hs = [h for h in hs if h in hotels]
        if not hs:
            return ""
        names = ", ".join(plain(h) for h in hs)
        if cap is not None:
            return ("In {} the hotels with fewer than {} prices were checked only against the cap of {}, "
                    "not the {}x rule, so unusually high prices may remain: {}.".format(
                        which, MIN_DAYS, money(cap), SUITE_RATIO, names))
        return ("In {} the hotels with fewer than {} prices could not be checked for unusually high prices "
                "(the {}x rule needs {} prices; --cap adds a fixed limit): {}.".format(
                    which, MIN_DAYS, SUITE_RATIO, MIN_DAYS, names))

    for which, snap in (("this run", cur), ("the previous run", prev)):
        t = few_text(which, few_price_hotels(snap, cap))
        if t:
            coverage_warn = (coverage_warn + " " + t).strip()
    if coverage_warn:
        print("WARNING:", coverage_warn)

    def val(h, d):
        return series[h][dates.index(d)] if d in dates else None

    didx = {d: i for i, d in enumerate(dates)}
    d_ord0 = date.fromisoformat(dates[0]).toordinal()
    offs = [date.fromisoformat(d).toordinal() - d_ord0 for d in dates]   # real position of each stay date

    # --- per day: competitor median (excluding you), each hotel’s median, rank ---
    # One rule for the whole page: the median. A mean is pulled by one extreme price; a median is not.
    comp_med, comp_n, day_med, day_n = {}, {}, {}, {}
    rank_hist = {h: [] for h in hotels}
    soldout_n, soldout_who = {}, {}
    for d in dates:
        i = didx[d]
        vs = {h: series[h][i] for h in hotels if series[h][i]}
        day_n[d] = len(vs)
        if vs:
            day_med[d] = med_of(list(vs.values()))      # median of all hotels with a valid price that day (one is enough)
        if len(vs) >= 2:                                # ranks need at least two hotels with a price that day
            for h, v in vs.items():
                rank_hist[h].append(1 + sum(1 for x in vs.values() if x < v))
        cv = [series[h][i] for h in comps if series[h][i]]
        comp_n[d] = len(cv)
        if cv:
            comp_med[d] = med_of(cv)
        who = [h for h in hotels
               if (data.get((h, d)) or {}).get("status") == "soldout"]
        soldout_n[d] = len(who)
        soldout_who[d] = who

    # A hotel is ranked only on days when at least one other hotel also has a valid price that day.
    # With no such day it has no rank (shown as "—") and is not counted in the "/N" of the rank column.
    avg_rank = {h: (sum(rank_hist[h]) / len(rank_hist[h]) if rank_hist[h] else None)
                for h in hotels}
    cheap_days = {h: sum(1 for k in rank_hist[h] if k == 1) for h in hotels}
    rank_days = {h: len(rank_hist[h]) for h in hotels}

    # --- per hotel: window median ---
    # There is deliberately no "X% above/below the others over the whole window" figure:
    # a median across days lands between the weekday and weekend price levels and can point
    # the wrong way. Position against the comp set is only ever stated per stay date.
    stat = {h: sorted([v for v in series[h] if v]) for h in hotels}
    med = {h: med_of(stat[h]) for h in hotels}
    live = [h for h in hotels if med[h]]

    # you vs the comp-set median, per stay date (the same figure as the daily table and the calendar)
    day_gap = {}
    if home:
        for d in dates:
            hv, cv = series[home][didx[d]], comp_med.get(d)
            if hv and cv:
                day_gap[d] = pct(hv, cv)

    # --- how often each hotel changed its price ---
    # One record of valid price pairs feeds both the "What changed" table and the "Moves" column:
    # both ends need a price, and neither end may be a flagged high price.
    valid_pair = {}
    for r in rows:
        h, d = r["hotel"], r["stay_date"]
        if r["curr"] and r["prev"] and not suite[h][didx[d]] and (h, d) not in previous_high:
            valid_pair[(h, d)] = (r["prev"], r["curr"], r["diff"])
    pair_days = {h: sum(1 for (hh, _d) in valid_pair if hh == h) for h in hotels}
    moved_days, price_steps = {}, {}
    for h in hotels:
        moved_days[h] = sum(1 for (hh, _d), v in valid_pair.items() if hh == h and v[2])
        price_steps[h] = len({v for v in series[h] if v})

    # --- sold-out days ---
    sold_days = {h: sum(1 for d in dates
                        if (data.get((h, d)) or {}).get("status") == "soldout")
                 for h in hotels}

    ok = sum(1 for r in rows if r["curr"])
    soldout_total = sum(1 for r in rows if r.get("status") == "soldout")
    no_price_total = sum(1 for r in rows if r.get("status") == "no_price")
    valid_n = sum(1 for h in hotels for v in series[h] if v)       # prices that take part in medians and ranks
    valid_days = {h: sum(1 for v in series[h] if v) for h in hotels}

    # ================= panel 1: where you stand =================
    def tile(big, label, cls=""):
        return ('<div class="tile"><div class="tb {}">{}</div>'
                '<div class="tl">{}</div></div>').format(cls, big, label)

    if home and med[home]:
        tiles = (
            tile(money(med[home]), "Your median price, over {} of {} stay dates with a valid price".format(
                valid_days[home], len(dates))) +
            tile("{} / {}".format(
                "{} of {}".format(cheap_days[home], rank_days[home]) if rank_days[home] else "—",
                dy(sold_days[home])),
                 "Days you are cheapest (of the days with a rival price) / days sold out")
        )
        homepanel = ('<div class="panel"><h2>Where you stand now'
                     '<span class="h2sub">{} competitor{} · definitions in the footer</span></h2>'
                     '<div class="tiles">{}</div></div>\n').format(len(comps), "" if len(comps) == 1 else "s", tiles)
    else:
        homepanel = ""

    # ================= panel 2: what changed since the previous run =================
    def dlabel(d):
        y, m, dd = d.split("-")
        w = WEEK[date(int(y), int(m), int(dd)).weekday()]
        return "{} {} {}".format(w, MON[int(m) - 1], int(dd))

    def dshort(d):
        _y, m, dd = d.split("-")
        return "{}/{}".format(int(m), int(dd))

    def hlabel(h):
        """Your hotel is labelled simply "You", with no hotel name."""
        return '<i class="meh">You</i>' if h == home else escape(short(h))

    newsold, reopen, moves = [], [], []
    for h in hotels:
        for d in dates:
            r = data.get((h, d))
            if not r:
                continue
            pv, ps = prev.get((h, d), (None, ""))
            now_sold = r.get("status") == "soldout"
            has_now = bool(r["curr"])
            if now_sold and pv:
                newsold.append((h, d, pv, (h, d) in previous_high))
            elif has_now and ps == "soldout":
                reopen.append((h, d, r["curr"]))
            vp = valid_pair.get((h, d))
            if vp and vp[2]:
                moves.append((h, d, vp[0], vp[1], vp[2]))

    if not prev:
        changepanel = ('<div class="panel"><h2>What changed since the previous run</h2>'
                       '<div class="note">{} '
                       'After the next full run this panel lists, by hotel, who changed price, who sold out and who reopened.</div></div>\n').format(
                           "There is no earlier full run to compare (partial runs and runs that stopped early are skipped)." if len(files) > 1
                           else "This is the first run, so there is no previous run to compare.")
    else:
        crows = []
        for h in hotels:
            mv = [m for m in moves if m[0] == h]
            ups = sorted([m for m in mv if m[4] > 0], key=lambda m: -m[4])
            dns = sorted([m for m in mv if m[4] < 0], key=lambda m: m[4])
            ns = [x for x in newsold if x[0] == h]
            ro = [x for x in reopen if x[0] == h]

            def one(m, cls):
                return ('<b class="{}">{}{}</b><span class="when">{}</span>'.format(
                    cls, "+" if m[4] > 0 else "−", money(abs(m[4])), dshort(m[1])))

            crows.append(
                '<tr class="{me}"><th>{nm}</th>'
                '<td class="c">{n}</td>'
                '<td>{up}</td><td>{dn}</td>'
                '<td class="ev">{ns}</td><td class="ev">{ro}</td></tr>'.format(
                    me="me" if h == home else "", nm=hlabel(h),
                    n=(dy(len(mv)) if pair_days[h] else "—"),
                    up=one(ups[0], "up") if ups else "—",
                    dn=one(dns[0], "down") if dns else "—",
                    ns=", ".join(dshort(x[1]) for x in ns) if ns else "—",
                    ro=", ".join(dshort(x[1]) for x in ro) if ro else "—"))

        g = gap_text(stamp, prev_stamp)
        prev_note = ""
        if is_partial(files[-1]):
            prev_note = " This is a partial run, so only its own stay dates are compared."
        changepanel = (
            '<div class="panel"><h2>What changed since the previous run'
            '<span class="h2sub">by hotel · previous run {}{}</span></h2>'
            '<table class="mini wide"><thead><tr><th>Hotel</th><th>Changes</th>'
            '<th>Biggest rise</th><th>Biggest drop</th><th>Newly sold out</th><th>Reopened</th>'
            '</tr></thead><tbody>{}</tbody></table>'
            '<div class="note">"Changes" = how many stay dates have a different price from the previous run. '
            'The rise and drop columns show the biggest single day; every change is in the small print of the daily table below. '
            'A day only counts when both runs have a price for it and neither price is flagged as unusually high; "—" means no such day.{}</div></div>\n').format(
            escape(pretty_stamp(prev_stamp)), " ({})".format(g) if g else "",
            "".join(crows), escape(prev_note))

    # ================= panel 4: position of each hotel =================
    allnorm = [v for h in hotels for v in series[h] if v]
    sp_lo, sp_hi = (min(allnorm), max(allnorm)) if allnorm else (0, 1)
    order = sorted(hotels, key=lambda x: (avg_rank[x] if avg_rank[x] else 99,
                                          med[x] if med[x] else 10 ** 9))
    prow = []
    # equal average daily ranks share a position
    ranked = [o for o in live if avg_rank[o] is not None]
    N = len(ranked)      # only hotels that were compared with a rival on at least one day take part in the rank
    pos_of = {h: (1 + sum(1 for o in ranked if avg_rank[o] < avg_rank[h]) if avg_rank[h] is not None else None)
              for h in hotels}
    for _i, h in enumerate(order, 1):
        i2 = pos_of[h]
        ishome = (h == home)
        if not med[h]:
            availability = ("sold out for the whole window" if sold_days[h] == len(dates)
                            else "no comparable prices in this window")
            prow.append('<div class="prow{}"><span class="rk">—</span>'
                        '<div class="hin"><span class="hname">{}</span>'
                        '<span class="hsub">{}</span></div>'
                        '<span class="sp"></span>'
                        '<span class="pv">—</span>'
                        '<span class="mvv">—</span></div>'.format(
                            " me" if ishome else "", hlabel(h), availability))
            continue
        vals = stat[h]
        out_n = sum(1 for x in suite[h] if x)
        sub = "{} ~ {} · {} valid price day{} · {}".format(
            money(vals[0]), money(vals[-1]), valid_days[h], "" if valid_days[h] == 1 else "s",
            "cheapest on {} of {} compared day{}".format(cheap_days[h], rank_days[h], "" if rank_days[h] == 1 else "s")
            if rank_days[h] else "never compared with a rival on the same day")
        dot = ('<i class="hdot" title="{} price(s) flagged as unusually high (possibly a suite or other high-price room type); excluded"></i>'
               .format(out_n)) if out_n else ""
        spark = sparkline(series[h], offs, cidx[h], sp_lo, sp_hi,
                          width=2.4 if ishome else 1.6)
        prow.append(
            '<div class="prow{me}"><span class="rk">{rk}</span>'
            '<div class="hin"><span class="hname">{nm}{dot}</span>'
            '<span class="hsub">{sub}</span></div>'
            '{spark}'
            '<span class="pv">{mv}</span>'
            '<span class="mvv">{moves}</span></div>'.format(
                me=" me" if ishome else "", nm=hlabel(h), dot=dot,
                rk=("{}<em>/{}</em>".format(i2, N) if i2 else "—"),
                sub=sub, spark=spark, mv=money(med[h]),
                moves=("{} of {} chg · {} price{}".format(moved_days[h], pair_days[h], price_steps[h], "" if price_steps[h] == 1 else "s")
                       if pair_days[h] else "— chg · {} prices".format(price_steps[h]))))

    diffnote = ('The hotels were ranked on different numbers of days ({} to {}), so a rank built on fewer days is weaker. '.format(
        min(rank_days[h] for h in ranked), max(rank_days[h] for h in ranked))
        if len({rank_days[h] for h in ranked}) > 1 else "")
    pospanel = (
        '<div class="panel">\n<h2>Position of each hotel'
        '<span class="h2sub">compared day by day, ranked by average daily rank</span></h2>\n'
        '<div class="phead"><span class="rk">Rank</span>'
        '<span class="hin">Hotel · price range</span>'
        '<span class="sp">Trend</span>'
        '<span class="pv">Median price</span>'
        '<span class="mvv">Moves</span></div>\n'
        '<div class="poslist">\n{}</div>\n'
        '<div class="note">'
        'Rank = position when the hotels are sorted by their average daily rank (each day, 1 = cheapest; equal prices share a rank). '
        'A hotel is ranked only on days when another hotel also has a valid price; "—" means it was never compared with a rival on the same day and is not counted in the "/N". '
        '{diffnote}'
        'All trend lines share one vertical scale; they are drawn at real dates and only between consecutive days. '
        '"Moves" = days with a different price from the previous run, out of the days that could be compared (chg) · different prices used in the window (prices). '
        '<b>More expensive does not mean worse, and cheaper does not mean better.</b></div>\n'
        '</div>\n'
    ).format("\n".join(prow), diffnote=diffnote)

    # ================= panel 5: weekday/weekend + days to stay =================
    # Counted per stay date against that day's comp-set median, like the daily table.
    # A ratio of two medians taken across many days can point the wrong way, so it is not used.
    try:
        cap_day = date.fromisoformat(stamp[:10])      # "" (collection time unknown) -> None
    except ValueError:
        cap_day = None

    def lead(d):
        """Days between the collection date and the stay date (negative = already past)."""
        return (date.fromisoformat(d) - cap_day).days

    def count_row(lab, ds):
        gs = [day_gap[d] for d in ds if d in day_gap]
        up = sum(1 for g in gs if g > 0.5)
        dn = sum(1 for g in gs if g < -0.5)
        eq = len(gs) - up - dn
        return ('<tr><th>{}</th><td class="pos">{}</td><td class="neg">{}</td>'
                '<td class="flat">{}</td><td>{}</td></tr>').format(
            lab, up if gs else "—", dn if gs else "—", eq if gs else "—", len(gs))

    def is_weekend(d):
        return date.fromisoformat(d).weekday() in (4, 5)

    wk_rows = [count_row("Weekdays (Sun-Thu)", [d for d in dates if not is_weekend(d)]),
               count_row("Weekend (Fri, Sat)", [d for d in dates if is_weekend(d)])]
    bd_rows = []
    past_n = 0
    if cap_day:
        past_n = sum(1 for d in dates if lead(d) < 0)
        for nm, a, b in (("Next 7 days", 0, 6), ("Days 8 to 14", 7, 13), ("After 14 days", 14, 10 ** 6)):
            ds = [d for d in dates if a <= lead(d) <= b]
            if ds:
                bd_rows.append(count_row(nm, ds))

    thead5 = ('<thead><tr><th></th><th>You higher</th><th>You lower</th>'
              '<th>Within 0.5%</th><th>Days compared</th></tr></thead>')
    structpanel = "" if not home else (
        '<div class="panel"><h2>Price structure'
        '<span class="h2sub">days you are higher or lower than the comp-set median that day</span></h2>'
        '<div class="two">'
        '<div class="half"><h3>Weekday vs weekend</h3>'
        '<table class="mini">{th}<tbody>{}</tbody></table>'
        '<div class="note">Each stay date is compared with the comp set on that same date, as in the daily table.{pastnote}</div></div>'
        '<div class="half"><h3>Days until stay</h3>'
        '{bd}'
        '<div class="note">{basis} Prices only. <b>Do not compare sold-out rates across stay dates</b>: the closer a date is to today, the longer it has been on sale, so it sells out more easily, which says nothing about demand.</div></div>'
        '</div></div>\n').format("".join(wk_rows), th=thead5,
                  pastnote=(" This table includes the {} stay date{} before the collection date; Days until stay does not.".format(past_n, "" if past_n == 1 else "s") if past_n else ""),
                  bd=('<table class="mini">{}<tbody>{}</tbody></table>'.format(thead5, "".join(bd_rows)) if cap_day else ""),
                  basis=(("Counted from the collection date: the next 7 days are the collection date and the 6 days after it."
                          + (" {} stay date{} before the collection date {} not counted.".format(
                              past_n, "" if past_n == 1 else "s", "is" if past_n == 1 else "are") if past_n else ""))
                         if cap_day else
                         "Hidden: this run has no valid collection time (captured_at column or run file name), so days until stay cannot be worked out."))

    # ================= line chart =================
    vmin, vmax = (min(allnorm), max(allnorm)) if allnorm else (0, 500)
    step = 100
    for cand in (100, 200, 250, 500, 1000, 2000, 5000):
        step = cand
        if (vmax * 1.04 - vmin) / cand <= 6:
            break
    lo = int(vmin // step * step)
    hi = int(-(-int(vmax * 1.04) // step) * step)
    if hi <= lo:
        hi = lo + step
    chart = {
        "hotels": hotels,
        "names": [short(h) for h in hotels],
        "home": home,
        "soldout": {h: [cur.get((h, d), (None, None))[1] == "soldout" for d in dates] for h in hotels},
        "dates": dates,
        "offs": offs,
        "series": series,
        "raw": raw,
        "suite": {h: suite[h] for h in hotels},
        "colors": [cidx[h] for h in hotels],
        "events": {str(didx[k]): "; ".join(v) for k, v in events.items() if k in didx},
        "weeks": [WEEK[date(*map(int, d.split("-"))).weekday()] for d in dates],
        "lo": lo,
        "hi": hi,
        "step": step,
    }

    comp_h = "Comp-set median" if home else "Median"

    # ================= calendar =================
    # Each cell shows only your price and how far above or below the comp-set median it is.
    # Position is shown by the cell colour: zero is the axis, warm = more expensive, cool = cheaper,
    # stronger = bigger gap. Other detail goes in the hover text, not in the cell.
    # Red means you are more expensive than the comp set; it does not mean bad.
    def cal_tone(g, sold):
        # 5 tiers on the UNROUNDED gap, zero is the axis, there is no "equal" tier
        if sold:
            return "cs"
        if g is None:
            return "cna"
        if g >= 20:
            return "w3"
        if g >= 10:
            return "w2"
        if g >= 0:
            return "w1"
        if g >= -10:
            return "k1"
        return "k2"

    d_first = date(*map(int, dates[0].split("-")))
    d_last = date(*map(int, dates[-1].split("-")))
    mons, yy, mm = [], d_first.year, d_first.month
    while (yy, mm) <= (d_last.year, d_last.month):
        mons.append((yy, mm))
        mm += 1
        if mm > 12:
            mm, yy = 1, yy + 1

    cal_mon = []
    for yy, mm in mons:
        f1 = date(yy, mm, 1)
        ndays = (date(yy + (mm == 12), (mm % 12) + 1, 1) - f1).days
        cs = ['<div class="cpad"></div>'] * f1.weekday()
        for dd in range(1, ndays + 1):
            key = "{:04d}-{:02d}-{:02d}".format(yy, mm, dd)
            if key not in didx:
                cs.append('<div class="cc cna coff"><span class="cd">{}</span></div>'.format(dd))
                continue
            i4 = didx[key]
            hv = series[home][i4] if home else None
            cv = comp_med.get(key) if home else day_med.get(key)
            cn4 = comp_n.get(key, 0) if home else day_n.get(key, 0)
            sold = (data.get((home, key)) or {}).get("status") == "soldout" if home else False
            g4 = pct(hv, cv) if (hv and cv) else None
            tip = "; ".join(
                "{} {}".format(plain(h),
                               money(raw[h][i4]) + " (flagged as unusually high)" if suite[h][i4]
                               else money(series[h][i4]) if series[h][i4]
                               else ("Sold out" if (data.get((h, key)) or {}).get("status") == "soldout"
                                     else "No price"))
                for h in hotels)
            if cv:
                tip += " | {} {}".format(comp_h, money(cv))
            if home and key in occ:
                tip += " | Your occupancy {:.0f}%".format(occ[key])
            if key in events:
                tip += " | Event: " + ", ".join(events[key])
            if not home:
                # no home hotel: the cell shows the median of all hotels that day, nothing is compared
                big = '<span class="cb">{}</span>'.format(money(cv) if cv else "—")
                sub = '<span class="cv">{} price{}</span>'.format(cn4, "" if cn4 == 1 else "s") if cv else '<span class="cv">—</span>'
            elif sold:
                pv4 = (data.get((home, key)) or {}).get("prev") or ""
                big = '<span class="cb so">Sold out</span>'
                sub = ('<span class="cv">Price in previous full run {}</span>'.format(money(pv4))
                       if pv4 and (home, key) not in previous_high else '<span class="cv">—</span>')
            else:
                big = '<span class="cb">{}</span>'.format(money(hv) if hv else "—")
                sub = ('<span class="cv">{} vs comp set</span>'.format(gap_label(g4)[0]) if g4 is not None
                       else '<span class="cv">—</span>')
            evdot = '<span class="evdot" title="Event"></span>' if key in events else ""
            cs.append('<div class="cc {}" title="{}"><span class="cd">{}{}</span>{}{}</div>'.format(
                cal_tone(g4, sold) if home else ("cm" if cv else "cna"), escape(tip), dd, evdot, big, sub))
        cal_mon.append(
            '<div class="cmon"><h3>{} {}</h3><div class="cgrid">{}{}</div></div>'.format(
                MON[mm - 1], yy,
                "".join('<div class="cwh">{}</div>'.format(x) for x in WEEK), "".join(cs)))

    if home:
        calpanel = (
            '<div class="panel"><h2>Calendar'
            '<span class="h2sub">large figure = your price that day, line below = how far above or below the {}; the cell colour follows that percentage</span></h2>'
            '<div class="ckey">'
            '<span><i class="w3"></i>+20% or more</span><span><i class="w2"></i>+10% to under +20%</span>'
            '<span><i class="w1"></i>0% to under +10%</span>'
            '<span><i class="k1"></i>below 0% down to −10%</span><span><i class="k2"></i>below −10%</span>'
            '<span><i class="cs"></i>You are sold out</span>'
            '</div>{}'
            '<div class="note">Gap = (your price ÷ comp-set median that day − 1) × 100. Colours use the exact gap, the text is rounded to a whole percent, '
            'so a gap of −0.4% shows "0%" in a cool colour. '
            'Hover over a cell to see every hotel’s price that day. '
            '<b>Red only means you are above the comp set; it does not mean bad.</b></div></div>\n').format(
            comp_h.lower(), "".join(cal_mon))
    else:
        calpanel = (
            '<div class="panel"><h2>Calendar'
            '<span class="h2sub">no home hotel is set, so each day shows the median price of all hotels; nothing is compared</span></h2>'
            '{}'
            '<div class="note">Hover over a cell to see every hotel’s price that day. '
            'Set your own hotel (--home) to get a calendar of your price against the comp set.</div></div>\n').format(
            "".join(cal_mon))

    # ================= daily price table =================
    thead = "".join(
        '<th class="{}">{}</th>'.format(
            "homecol" if h == home else "",
            "You" if h == home else escape(short(h)))
        for h in hotels)
    thead += '<th class="davg-h">{}</th>'.format(comp_h)
    if home:
        thead += '<th class="davg-h">You vs comp set</th>'
    if occ and home:
        thead += '<th class="davg-h">Your occupancy</th>'
    if events:
        thead += '<th class="evh">Events</th>'

    body = []
    for d in dates:
        i2 = didx[d]
        y, m, dd = d.split("-")
        w = WEEK[date(int(y), int(m), int(dd)).weekday()]
        cells = []
        for h in hotels:
            r = data.get((h, d))
            hc = " homecol" if h == home else ""
            if not r or not r["curr"]:
                sold = bool(r and r.get("status") == "soldout")
                tag = "Sold out" if sold else "No price"
                pv = (r or {}).get("prev") or ""
                if (h, d) in previous_high:
                    pv = ""      # a flagged high-price quote is never shown as the previous-full-run price
                sub = ('<span class="was">previous full run {}</span>'.format(money(pv))
                       if sold and pv else "")
                cells.append('<td class="miss {}{}">{}{}</td>'.format(
                    "soldout" if sold else "noprice", hc, tag, sub))
                continue
            cur = r["curr"]
            # Prices are always black; days with only a high-price room left get a grey dotted underline,
            # because they are excluded from medians and the chart and would otherwise be invisible.
            numcls = "num out" if suite[h][i2] else "num"
            diff = r.get("diff", "")
            if suite[h][i2] or (h, d) in previous_high:
                diff = ""     # if either end is a high-price room type the gap is room type, not price: no small print
            if diff:
                dv = diff
                dhtml = '<span class="d {}">{}{}</span>'.format(
                    "up" if dv > 0 else "down", "+" if dv > 0 else "−", money(abs(dv)))
            else:
                dhtml = ""
            ttl = (' title="Flagged as an unusually high price (possibly a suite or other high-price room type); excluded from the median and the chart"'
                   if suite[h][i2] else '')
            cells.append('<td class="p{}"><span class="{}"{}>{}</span>{}</td>'.format(
                hc, numcls, ttl, money(cur), dhtml))

        ca = comp_med.get(d) if home else day_med.get(d)
        cn = comp_n.get(d, 0) if home else day_n.get(d, 0)
        full = len(comps) if home else len(hotels)
        if ca:
            mark = ('<i class="cn">{} hotel{}</i>'.format(cn, "" if cn == 1 else "s")) if cn < full else ""
            avgcell = '<td class="davg">{}{}</td>'.format(money(ca), mark)
        else:
            avgcell = '<td class="davg thin">—</td>'
        rowcells = "".join(cells) + avgcell
        if home:
            hv = series[home][i2]
            g = pct(hv, ca) if (hv and ca) else None
            gt, gc = gap_label(g)
            rowcells += '<td class="hgap {}">{}</td>'.format(gc, gt)
        if occ and home:
            rowcells += ('<td class="davg">{:.0f}%</td>'.format(occ[d]) if d in occ
                         else '<td class="davg thin">—</td>')
        if events:
            rowcells += '<td class="evc">{}</td>'.format(
                escape("; ".join(events[d])) if d in events else "")
        tight = soldout_n.get(d, 0) >= 2
        badge = '<em>{}</em>'.format(w)
        if tight:
            badge += '<em class="tight">{} sold out</em>'.format(soldout_n[d])
        body.append('<tr{}><th class="dt">{} {} {}</th>{}</tr>'.format(
            ' class="tightrow"' if tight else "", MON[int(m) - 1], int(dd), badge, rowcells))

    # ================= CSS =================
    css = """
:root{
 --ink:#1f2328; --mute:#6b7280; --faint:#9aa0a6; --line:#e8eaed; --hair:#f1f3f5;
 --up:#2e7d51; --down:#c4544c; --home:#2f6fed; --homebg:#f5f9ff; --suite:#c77a1e;
 --f1:20px; --f2:15px; --f3:13.5px; --f4:12.5px; --f5:11px;
}
*{box-sizing:border-box}
body{margin:0;padding:24px 28px 44px;background:#f6f7f9;color:var(--ink);
font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
font-size:var(--f4);line-height:1.5;-webkit-font-smoothing:antialiased}
h1{font-size:var(--f1);margin:0 0 5px;font-weight:600;letter-spacing:-.2px}
h2{font-size:var(--f2);margin:0 0 12px;font-weight:600}
h3{font-size:var(--f4);margin:0 0 8px;font-weight:600;color:var(--ink)}
.meta{color:var(--mute);font-size:var(--f4);margin-bottom:18px}
.meta b{color:var(--ink);font-weight:600}
.panel{background:#fff;border:1px solid var(--line);border-radius:10px;
padding:16px 18px 13px;margin-bottom:16px}
.panel.lead{border-color:#cfe0fd;box-shadow:0 1px 0 #e8f0fe}
.panel.lead h2{color:var(--home)}
.h2sub{font-size:var(--f5);font-weight:400;color:var(--faint);margin-left:10px}
.note{color:var(--faint);font-size:var(--f5);margin-top:10px;line-height:1.75}
.note b{color:var(--mute);font-weight:600}
.empty{color:var(--faint);font-size:var(--f4);padding:4px 0 8px}
.meh{font-style:normal;color:var(--home);font-weight:600}
/* your tiles */
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:2px 0}
.tile{background:#fbfcfd;border:1px solid var(--hair);border-radius:8px;padding:12px 14px}
.tb{font-size:var(--f1);font-weight:600;line-height:1.3;font-variant-numeric:tabular-nums}
.tb.up{color:var(--suite)}.tb.down{color:var(--up)}
.tl{font-size:var(--f5);color:var(--faint);margin-top:2px}
/* small tables */
table.mini{border-collapse:separate;border-spacing:0;width:100%}
table.mini th,table.mini td{padding:7px 10px;font-size:var(--f4);text-align:right;
vertical-align:middle;border-bottom:1px solid var(--hair);white-space:nowrap;
font-variant-numeric:tabular-nums}
table.mini thead th{color:var(--faint);font-weight:400;font-size:var(--f5);
border-bottom:1px solid var(--line)}
table.mini thead th:first-child{text-align:left}
table.mini tbody th{text-align:left;font-weight:600;color:var(--ink)}
table.mini tr:last-child th,table.mini tr:last-child td{border-bottom:none}
table.mini tr.me th,table.mini tr.me td{background:var(--homebg)}
table.mini td.pos{color:var(--suite)}
table.mini td.neg{color:var(--up)}
table.mini td.flat{color:var(--faint)}
table.wide td.c{color:var(--mute)}
table.wide td.ev{color:var(--mute);font-variant-numeric:normal}
table.wide b{font-weight:600}
table.wide b.up{color:var(--suite)}
table.wide b.down{color:var(--up)}
.when{color:var(--faint);font-size:var(--f5);margin-left:6px}
/* dates to watch */
.cl{list-style:none;margin:0;padding:0}
.cl li{padding:9px 0;border-bottom:1px solid var(--hair)}
.cl li:last-child{border-bottom:none}
.cl li>b{display:block;font-size:var(--f3);font-weight:600;margin-bottom:2px}
.cl span b{display:inline;font-size:inherit;color:var(--ink);font-weight:600}
.cl span{color:var(--mute);font-size:var(--f4);font-variant-numeric:tabular-nums}
.wl{list-style:none;margin:0;padding:0}
.wl li{display:flex;align-items:center;gap:10px;padding:7px 0;
border-bottom:1px solid var(--hair);font-size:var(--f4)}
.wl li:last-child{border-bottom:none}
.wd{width:94px;flex:none;font-weight:600}
.wt{flex:none;width:76px;text-align:center;font-size:var(--f5);border-radius:4px;
padding:2px 0;font-weight:600}
.wt.comp_down{color:var(--up);background:#eaf5ef}
.wt.comp_up{color:var(--suite);background:#fdf3e6}
.wt.home_sold{color:var(--down);background:#fcecea}
.wt.home_high{color:var(--home);background:#eef4fe}
.wx{color:var(--mute);font-variant-numeric:tabular-nums}
/* position panel */
.poslist{display:flex;flex-direction:column}
.phead{display:flex;align-items:flex-end;gap:14px;padding:0 0 7px;
border-bottom:1px solid var(--line);font-size:var(--f5);color:var(--faint)}
.phead .rk{width:40px;text-align:center}
.phead .hin{flex:1}
.phead .sp{text-align:center}
.phead .pv{width:78px;text-align:right}
.phead .mvv{width:150px;text-align:right}
.prow{display:flex;align-items:center;gap:14px;padding:9px 0;
border-bottom:1px solid var(--hair)}
.prow:last-child{border-bottom:none}
.prow.me{background:var(--homebg);margin:0 -10px;padding-left:10px;padding-right:10px;
border-radius:6px}
.rk{width:40px;flex:none;font-size:var(--f3);font-weight:600;text-align:center;
font-variant-numeric:tabular-nums}
.rk em{font-style:normal;font-size:var(--f5);color:var(--faint);font-weight:400}
.hin{flex:1;min-width:180px;display:flex;flex-direction:column;line-height:1.35;
white-space:nowrap}
.hname{font-size:var(--f3);font-weight:600}
.hsub{font-size:var(--f5);color:var(--faint)}
.hdot{display:inline-block;width:5px;height:5px;border-radius:50%;background:var(--suite);margin-left:6px;vertical-align:2px}
.sp{width:70px;height:22px;flex:none;display:block}
.pv{width:78px;flex:none;text-align:right;font-size:var(--f3);font-weight:600;
font-variant-numeric:tabular-nums}
.mvv{width:150px;flex:none;text-align:right;font-size:var(--f5);color:var(--faint);
white-space:nowrap;font-variant-numeric:tabular-nums}
/* structure columns */
.two{display:grid;grid-template-columns:1fr 1fr;gap:22px}
/* line chart */
.lgb{display:flex;flex-wrap:wrap;gap:16px;margin-bottom:8px}
.lgb span{display:inline-flex;align-items:center;gap:6px;font-size:var(--f4);
color:var(--mute);cursor:pointer;user-select:none}
.lgb span.off{opacity:.3}
.lgb i{width:16px;height:3px;border-radius:2px;display:inline-block}
.chartbox{position:relative}
svg#chart{display:block;width:100%;height:auto;overflow:visible}
.tip{position:absolute;pointer-events:none;background:rgba(255,255,255,.98);
border:1px solid #d9dde2;border-radius:8px;box-shadow:0 4px 18px rgba(20,30,50,.12);
padding:9px 11px;font-size:var(--f4);min-width:180px;display:none;z-index:9}
.tip .td{font-weight:600;margin-bottom:6px}
.tip .tr{display:flex;justify-content:space-between;gap:14px;padding:1.5px 0;color:var(--mute)}
.tip .tr b{color:var(--ink);font-variant-numeric:tabular-nums}
.tip .tr i{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:5px}
/* calendar */
.cmon{margin-top:10px}
.cmon h3{font-size:var(--f4);margin:0 0 8px}
.cgrid{display:grid;grid-template-columns:repeat(7,1fr);gap:5px}
.cwh{font-size:var(--f5);color:var(--faint);text-align:center;padding-bottom:2px}
.cpad{min-height:72px}
.cc{min-height:72px;border-radius:7px;padding:6px 9px;display:flex;flex-direction:column}
.cd{font-size:var(--f5);color:#8a9099}
.evdot{display:inline-block;width:6px;height:6px;border-radius:50%;background:#7b5ea7;margin-left:5px;vertical-align:1px}
table.day th.evh,table.day td.evc{text-align:left;white-space:normal;min-width:150px;color:#5b4a7a}
.cb{font-size:17px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.3;margin-top:1px}
.cb.so{font-size:var(--f3);color:#b3453c}
.cv{font-size:var(--f5);margin-top:auto;font-variant-numeric:tabular-nums}
.w3{background:#f6cdc6}.w3 .cv{color:#9d352b}
.w2{background:#fbdcc9}.w2 .cv{color:#9c5420}
.w1{background:#fdf4e4}.w1 .cv{color:#8d7033}
.k1{background:#e1f0e5}.k1 .cv{color:#35724c}
.k2{background:#c9e4d3}.k2 .cv{color:#1f5c39}
.cs{background:#f3e3e1}.cs .cv{color:#9a6b66}
.cna{background:#fafbfc}.cna .cv{color:#b8bcc1}
.cm{background:#f1f4f8}.cm .cv{color:#7a828c}
.coff{opacity:.4}
.ckey{display:flex;gap:12px;flex-wrap:wrap;align-items:center;font-size:var(--f5);
color:var(--faint);margin-bottom:2px}
.ckey span{display:inline-flex;align-items:center;gap:5px}
.ckey i{width:20px;height:11px;border-radius:3px;display:inline-block}
/* daily price table */
/* .tablewrap is retired: it breaks sticky headers */
table.day{border-collapse:separate;border-spacing:0;width:100%;background:#fff;
border-radius:10px}
.bare table.day{border:1px solid var(--line)}
table.day th,table.day td{padding:7px 13px;text-align:right;vertical-align:middle;
border-bottom:1px solid var(--hair);white-space:nowrap;font-variant-numeric:tabular-nums}
table.day thead th{position:sticky;top:0;z-index:3;background:#fff;
font-size:var(--f5);font-weight:600;color:var(--mute);text-align:right;
padding-top:11px;padding-bottom:9px;border-bottom:1px solid var(--line);
box-shadow:0 1px 0 var(--line)}
table.day thead th.homecol{color:var(--home)}
table.day thead th:first-child{left:0;z-index:5;text-align:left}
table.day tbody th.dt{text-align:left;font-weight:600;font-size:var(--f4);
background:#fff;position:sticky;left:0;z-index:2}
table.day tbody th.dt em{font-style:normal;color:var(--faint);font-weight:400;
font-size:var(--f5);margin-left:5px}
table.day tbody th.dt em.tight{color:var(--suite);font-weight:600}
tr.tightrow th.dt,tr.tightrow td{background:#fffdfa}
td.p{font-size:var(--f3);font-weight:600}
td.homecol,th.homecol{background:var(--homebg)}
tr.tightrow td.homecol{background:#f6f9fe}
td.miss{color:var(--faint);font-weight:400;font-size:var(--f4);text-align:center}
td.soldout{background:#fdeeed;color:var(--down);font-weight:600}
td.noprice{background:#f3f4f6;color:var(--faint)}
tr.tightrow td.soldout{background:#fdeae8}
td.miss .was{display:block;font-size:var(--f5);color:var(--faint);margin-top:1px;
font-weight:400}
td.davg{color:var(--mute);font-size:var(--f4);border-left:1px solid var(--line)}
td.davg .cn{font-style:normal;font-size:var(--f5);color:var(--faint);margin-left:4px}
td.davg.thin{color:#c3c7cc}
td.hgap{font-size:var(--f4);font-weight:600}
td.hgap.pos{color:var(--suite)}td.hgap.neg{color:var(--up)}td.hgap.flat{color:var(--faint)}
td.hgap.thin{color:#c3c7cc;font-weight:400}
th.davg-h{border-left:1px solid var(--line)}
.num{display:block;line-height:1.35}
.out{border-bottom:1px dotted #c3c7cc;padding-bottom:1px}
.d{display:block;font-size:var(--f5);font-weight:400;line-height:1.3}
.d.up{color:var(--suite)} .d.down{color:var(--up)}
/* footer notes */
.foot{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:16px}
.fbox{background:#fff;border:1px solid var(--line);border-radius:10px;padding:13px 15px}
.fbox ul{margin:0;padding-left:16px}
.fbox li{color:var(--faint);font-size:var(--f5);line-height:1.75;margin-bottom:5px}
.fbox li:last-child{margin-bottom:0}
.fbox b{color:var(--mute)}
.fbox i.sw{display:inline-block;width:9px;height:9px;border-radius:2px;
margin-right:5px;vertical-align:-1px}
@media(max-width:1100px){.tiles{grid-template-columns:repeat(2,1fr)}
.two{grid-template-columns:1fr}.foot{grid-template-columns:1fr}.sp{display:none}}
@media print{
 body{background:#fff;padding:0 0 10px}
 .panel,.fbox{border-color:#d9dde2}
 table.day thead th{position:static;box-shadow:none}
 table.day tbody th.dt{position:static}
 table.day thead{display:table-header-group}
 table.day tbody tr{break-inside:avoid}
 .tiles,.tile,.fbox,.prow,.half,h2,.cmon{break-inside:avoid}
 h2,h3{break-after:avoid}
 .chartbox{break-inside:avoid}
 .noprint{display:none}
 *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
"""

    # ================= assemble =================
    html = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '<title>Competitor rate board</title>\n<style>' + css + '</style></head><body>\n')

    html += '<h1>Competitor rate board</h1>\n'
    prevtxt = ""
    if prev_stamp:
        g = gap_text(stamp, prev_stamp)
        prevtxt = " · compared with previous run <b>{}</b>{}".format(
            escape(pretty_stamp(prev_stamp)), " ({})".format(g) if g else "")
    html += ('<div class="meta">Collected <b>{}</b>{} · covers <b>{} ~ {}</b>'
             ' ({} stay date{}, 1 night, 1 room){} · <b>{} price{}</b>{} · <b>{} sold out</b>{}'
             '</div>\n').format(
        escape(stamp) + (" (from file name)" if stamp_src == "file name" else "") if stamp else "unknown",
        prevtxt, d0, d1, len(dates), "" if len(dates) == 1 else "s",
        " · prices in <b>{}</b>".format(currency) if currency else "", ok, "" if ok == 1 else "s",
        " ({} used in medians and ranks; {} flagged as unusually high)".format(valid_n, suite_n) if suite_n else "",
        soldout_total, " · <b>{} no price</b>".format(no_price_total) if no_price_total else "")

    if coverage_warn:
        # warning text can contain hotel names from the CSV: always escape it
        html += '<div class="panel" style="border-left:4px solid #c77a1e"><b>Check this run.</b> ' + escape(coverage_warn) + '</div>\n'
    html += homepanel
    html += changepanel
    html += pospanel
    html += structpanel

    html += ('<div class="panel">\n<h2>Lowest price trend</h2>\n'
             '<div class="lgb" id="lgb"></div>\n'
             '<div class="chartbox"><svg id="chart" viewBox="0 0 1120 400"></svg>\n'
             '<div class="tip" id="tip"></div></div>\n'
             '<div class="note noprint">Hover over any day to list every hotel’s price. '
             'Click a name in the legend to hide that hotel. Dates sit at their real position; a line is drawn only between consecutive days, so a missing day leaves a gap. {}{}</div>\n</div>\n').format(
        "Your line is drawn thicker." if home else "",
        " A purple marker at the top = a city event that day." if events else "")

    html += calpanel

    # Never wrap the table in an overflow container: sticky headers then only stick inside it.
    # Let the whole page scroll sideways instead; header row and date column stay pinned.
    table_html = ('<table class="day">\n<thead><tr><th>Stay date</th>{}</tr></thead>\n'
                  '<tbody>{}</tbody>\n</table>').format(thead, "".join(body))
    html += '<div class="bare">{}</div>\n'.format(table_html)

    namelist = "; ".join(
        "{} = {}".format("You" if h == home else escape(short(h)), escape(h)) for h in hotels)
    median_li = ('"{}" = the median of the other hotels\' normal prices that day, you excluded (with an even count, average the two middle prices); the count is shown when it is short, and "—" appears when there is no usable comparison'.format(comp_h)
                 if home else
                 '"Median" = the median of all hotels\' normal prices that day, with an even count averaging the two middle prices; one valid price is enough to show it, the count is shown when it is short, and "—" appears only when no hotel has a valid price. Ranks need at least two hotels with a price that day')
    html += ('<div class="foot">'
             '<div class="fbox"><h3>Definitions</h3><ul>'
             '<li>Price summaries use the <b>median</b>, not the mean (a mean is pulled by one extreme price)</li>'
             '<li>{median_li}</li>'
             '<li>The number of hotels that can be compared changes every day, so this column read down the page is not a trend</li>'
             '{vs_li}'
             '<li>Rank uses each hotel\'s average daily rank, not a count of days won.{occ}</li>'
             '<li>Lowest bookable price under the same search conditions every run (1 room, 1 night, 1 adult); dates roll forward</li>'
             '</ul></div>'
             '<div class="fbox"><h3>Price cells</h3><ul>'
             '<li>Normal prices have no background; the small figure below = change from the previous run, '
             '<b style="color:#c77a1e">+</b> higher, <b style="color:#2e7d51">−</b> lower (the same colours as the calendar: warm = higher, green = lower). Blank = unchanged, or no comparable previous price (a new stay date, or no valid, unflagged price for that date in the previous full run)</li>'
             '<li>A figure with a <b>grey dotted underline</b> = flagged as an unusually high price, possibly a suite or other high-price room type (above {} times that hotel’s own median, '
             '{}); excluded from the median, ranks, changes and the chart. The flag is a rule, not a confirmed room type</li>'
             '<li><b style="color:#c4544c">Sold out</b> = no rooms left, with the price quoted in the previous full run below (a quote, not a confirmed sale; a newer run that stopped early may have seen a different price); '
             '<b>No price</b> = nothing was read. Neither is ever filled in</li>'
             '<li>A <b style="color:#c77a1e">"N sold out"</b> tag next to a date = two or more hotels sold out that day</li>'
             '</ul></div>'
             '<div class="fbox"><h3>Hotels</h3><ul>'
             '<li>{}</li>'
             '<li>"Cheapest" counts a day when no hotel was cheaper (a tie counts for each hotel in it)</li>'
             '{recalc_li}'
             '</ul></div>'
             '</div>\n').format(SUITE_RATIO,
        "or above {}".format(money(cap)) if cap is not None else "applied only to hotels with at least {} prices in the run".format(MIN_DAYS), namelist,
        median_li=median_li,
        vs_li=('<li>"You vs comp set" for a day = (your price ÷ that day\'s comp-set median − 1) × 100, rounded to a whole percent (0% when within ±0.5%). '
               'You are compared with the comp set only on the same stay date; there is no whole-period figure</li>') if home else "",
        occ=(' "Your occupancy" comes from your own occupancy.csv; it is not collected and is not the market\'s occupancy.' if (home and occ) else ""),
        recalc_li=('<li>Add or remove a hotel and every comparison with the comp set is recalculated</li>' if home else ""))

    chart_json = json.dumps(chart, ensure_ascii=False).replace("<", "\\u003c")
    html += '<script type="application/json" id="chart-data">' + chart_json + '</script>\n'
    html += CHART_JS
    html += "</body></html>"
    open(OUT, "w", encoding="utf-8").write(html)
    print("BOARD", OUT)
    print("HOME", home or "(no home hotel set)")
    print("SUITE_EXCLUDED", suite_n)


CHART_JS = r"""<script>
(function(){
var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
var W=1120,H=400,padL=52,padR=18,padT=16,padB=42;
var svg=document.getElementById('chart'),tip=document.getElementById('tip');
var D=JSON.parse(document.getElementById('chart-data').textContent);
var H0=D.hotels,NM=D.names,DATES=D.dates,SER=D.series,COL=D.colors,LO=D.lo,HI=D.hi;
var HOME=D.home;
var PW=W-padL-padR,PH=H-padT-padB;
var n=DATES.length,OFF=D.offs;
var span=Math.max(OFF[n-1]-OFF[0],1),step=PW/span;   // one day wide; dates sit at their real position
var hidden=Object.create(null);
function htmlText(value){
  var span=document.createElement('span');
  span.textContent=value;
  return span.innerHTML;
}
function X(i){return padL+(OFF[i]-OFF[0])*step;}
function Y(v){return padT+PH-((v-LO)/(HI-LO))*PH;}
var NS='http://www.w3.org/2000/svg';
function el(t,a){var e=document.createElementNS(NS,t);for(var k in a)e.setAttribute(k,a[k]);return e;}
var g=el('g',{});svg.appendChild(g);
var stepv=D.step;
for(var v=LO;v<=HI;v+=stepv){
  var y=Y(v);
  g.appendChild(el('line',{x1:padL,y1:y,x2:W-padR,y2:y,stroke:v===LO?'#c9ced4':'#eef0f3','stroke-width':1}));
  var t=el('text',{x:padL-9,y:y+4,'text-anchor':'end','font-size':11,fill:'#9aa0a6'});
  t.textContent=v.toLocaleString();g.appendChild(t);
}
var lastLab=-1e9;
DATES.forEach(function(d,i){
  var x=X(i),m=+d.split('-')[1],dd=+d.split('-')[2];
  var we=(D.weeks[i]==='Fri'||D.weeks[i]==='Sat');
  if(we){g.appendChild(el('rect',{x:x-step/2,y:padT,width:step,height:PH,fill:'#fafbfd'}));}
  g.appendChild(el('line',{x1:x,y1:padT+PH,x2:x,y2:padT+PH+4,stroke:'#d6dae0'}));
  if(x-lastLab>=34){
    lastLab=x;
    var t=el('text',{x:x,y:padT+PH+19,'text-anchor':'middle','font-size':10.5,fill:'#7a7f85'});
    t.textContent=m+'/'+dd;g.appendChild(t);
    var w=el('text',{x:x,y:padT+PH+32,'text-anchor':'middle','font-size':9.5,
      fill:we?'#b06000':'#b0b4b9'});
    w.textContent=D.weeks[i];g.appendChild(w);
  }
});
Object.keys(D.events||{}).forEach(function(k){
  var x=X(+k);
  var tri=el('path',{d:'M'+(x-5)+','+padT+' L'+(x+5)+','+padT+' L'+x+','+(padT+8)+' Z',fill:'#7b5ea7'});
  var tt=el('title',{});tt.textContent=D.events[k];tri.appendChild(tt);g.appendChild(tri);
});
var lines=[];
H0.forEach(function(h,hi){
  var arr=SER[h],path='',pen=false,isHome=(h===HOME),lastOff=null;
  arr.forEach(function(v,i){
    if(v===null){pen=false;return;}
    if(lastOff!==null&&OFF[i]-lastOff>1)pen=false;   // a missing day breaks the line
    lastOff=OFF[i];
    var x=X(i),y=Y(v);
    path+=(pen?'L':'M')+x.toFixed(1)+','+y.toFixed(1)+' ';pen=true;
  });
  var gg=el('g',{});
  gg.appendChild(el('path',{d:path,fill:'none',stroke:COL[hi],
    'stroke-width':isHome?3:1.8,'stroke-linejoin':'round','stroke-linecap':'round',
    opacity:isHome?1:.72}));
  arr.forEach(function(v,i){
    if(v===null){
      gg.appendChild(el('circle',{cx:X(i),cy:padT+PH-5,r:2.6,fill:'none',
        stroke:'#c4c9cf','stroke-width':1.4}));
      return;
    }
    gg.appendChild(el('circle',{cx:X(i),cy:Y(v),r:isHome?3.4:2.6,fill:'#fff',
      stroke:COL[hi],'stroke-width':isHome?2.2:1.6,opacity:isHome?1:.85}));
  });
  g.appendChild(gg);lines.push(gg);
});
var vline=el('line',{x1:0,y1:padT,x2:0,y2:padT+PH,stroke:'#9aa0a6','stroke-width':1,
  'stroke-dasharray':'3 3',opacity:0});g.appendChild(vline);
svg.addEventListener('mousemove',function(ev){
  var box=svg.getBoundingClientRect();
  var px=(ev.clientX-box.left)/box.width*W;
  var i=0,best=1e9;
  for(var k=0;k<n;k++){var dist=Math.abs(X(k)-px);if(dist<best){best=dist;i=k;}}
  if(px<padL-step/2||px>W-padR+step/2){tip.style.display='none';vline.setAttribute('opacity',0);return;}
  var x=X(i);
  vline.setAttribute('x1',x);vline.setAttribute('x2',x);vline.setAttribute('opacity',1);
  var d=DATES[i],m=+d.split('-')[1],dd=+d.split('-')[2];
  var html='<div class="td">'+D.weeks[i]+' '+MON[m-1]+' '+dd+'</div>';
  H0.forEach(function(h,hi){
    if(hidden[h])return;
    var v=SER[h][i],rv=D.raw[h][i],su=D.suite[h][i];
    var val;
    if(v!==null){val='<b>'+v.toLocaleString()+'</b>';}
    else if(su&&rv){val='<b style="color:#b06000">'+rv.toLocaleString()+'</b>'+
      '<span style="color:#b06000;font-size:11px"> flagged high</span>';}
    else{val='<b style="color:#b0b4b9">'+(D.soldout[h][i]?'Sold out':'No price')+'</b>';}
    var nm=(h===HOME)?'You':htmlText(NM[hi]);
    html+='<div class="tr"><span><i style="background:'+COL[hi]+'"></i>'+nm+'</span>'+val+'</div>';
  });
  if(D.events&&D.events[i]){html+='<div class="tr"><span style="color:#7b5ea7">Event</span><b>'+htmlText(D.events[i])+'</b></div>';}
  tip.innerHTML=html;tip.style.display='block';
  var left=(x/W)*box.width+12, tw=tip.offsetWidth, bw=box.width;
  if(left+tw>bw-4)left=(x/W)*box.width-tw-12;
  tip.style.left=Math.max(0,left)+'px';
  var ty=(ev.clientY-box.top)-10;tip.style.top=Math.max(0,ty)+'px';
});
svg.addEventListener('mouseleave',function(){tip.style.display='none';vline.setAttribute('opacity',0);});
var lg=document.getElementById('lgb');
H0.forEach(function(h,hi){
  var s=document.createElement('span');
  s.innerHTML='<i style="background:'+COL[hi]+'"></i>'+
    ((h===HOME)?'<b style="color:#2f6fed">You</b>':htmlText(NM[hi]));
  s.onclick=function(){
    hidden[h]=!hidden[h];
    s.className=hidden[h]?'off':'';
    lines[hi].style.display=hidden[h]?'none':'';
  };
  lg.appendChild(s);
});
})();
</script>
"""


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getcwd(), help="project folder")
    ap.add_argument("--home", default=None, help="your hotel (name or short name; set once)")
    ap.add_argument("--cap", type=float, default=None,
                    help="optional: treat any price above this number as a high-price room type (depends on your currency)")
    a = ap.parse_args()
    if a.cap:
        CAP = a.cap
    set_data_dir(a.data_dir)
    main(a.home)
