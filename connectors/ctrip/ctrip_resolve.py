# -*- coding: utf-8 -*-
"""Turn hotel names into the hotel list the collector needs (exact match only).

Usage:
  python ctrip_resolve.py --data-dir my_project --names "Hotel A name" "Hotel B name"
  python ctrip_resolve.py --data-dir my_project --file names.txt        # one name per line
  python ctrip_resolve.py --data-dir my_project --names "..." --append  # add to an existing list
  python ctrip_resolve.py --data-dir my_project --names "Hotel A" --city "Shanghai"   # only hotels in that city
  python ctrip_resolve.py --data-dir my_project --names "Hotel A" --pick "Hotel A=123456"  # choose one by Ctrip hotel id

Names can be the Ctrip Chinese name or the English name Ctrip shows. Chinese names work best.

Output:
  <data-dir>/ctrip_hotels.csv   hotel,hotel_id,city,city_id,label   (read by ctrip_collect.py)
  <data-dir>/hotels.csv         hotel,short_name                    (read by make_board.py; edit the short names freely)

Rule: exact match only (Chinese and English names are both checked; the same hotel found twice
counts once, by hotel id). If a name has no match, or matches several different hotels, the
candidates are listed (with their Ctrip hotel ids) and NOTHING is written (the existing list stays as it was). Nothing is guessed.
Choose one with --city or --pick "name=hotel_id", then run again with --append.

"label" is the name used in the archive and on the board. It equals "hotel" unless two hotels share
the same name; then the city (and, if needed, the id) is added so every hotel has its own unique name.
"""
import argparse
import csv
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request

API = ("https://m.ctrip.com/restapi/h5api/globalsearch/search?action=gsonline"
       "&source=globalonline&keyword={kw}&contentType=json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def search(kw):
    url = API.format(kw=urllib.parse.quote(kw))
    last = None
    for _ in range(2):  # one retry for a network hiccup, no more
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                data = json.load(r)
            return [x for x in (data.get("data") or []) if x.get("type") == "hotel"]
        except Exception as e:
            last = e
            time.sleep(1.2)
    raise RuntimeError("lookup failed: {} ({})".format(kw, last))


def norm(s):
    return "".join((s or "").lower().split())


def exact_hits(kw, hotels):
    """Every hotel whose Chinese OR English name equals the query exactly, one entry per hotel id."""
    n = norm(kw)
    seen, hits = set(), []
    for h in hotels:
        if n in (norm(h.get("word")), norm(h.get("eName"))) and str(h.get("id")) not in seen:
            seen.add(str(h.get("id")))
            hits.append(h)
    return hits


def match(kw, hotels, city=None, pick=None):
    """Return (hotel, how) or (None, reason). Several different hotels with the exact name -> never guess."""
    if not hotels:
        return None, "no result"
    if pick:
        chosen = [h for h in hotels if str(h.get("id")) == str(pick)]
        if not chosen:
            return None, "hotel id {} is not among the search results".format(pick)
        return chosen[0], "chosen by id"
    hits = exact_hits(kw, hotels)
    if city:
        hits = [h for h in hits if norm(city) in norm(h.get("cityName"))]
    if len(hits) == 1:
        h = hits[0]
        return h, "exact (Chinese name)" if norm(h.get("word")) == norm(kw) else "exact (English name)"
    if len(hits) > 1:
        return None, ("{} different hotels have exactly this name; not guessing. "
                      "Use --city or --pick \"name=hotel_id\"".format(len(hits)))
    return None, "no exact name match ({} result(s)); not guessing".format(len(hotels))


def lcs_len(a, b):
    best, prev = 0, [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def related(kw, hotels):
    """Only show candidates that share a run of >= 4 characters with the query."""
    n = norm(kw)
    need = 4 if len(n) >= 4 else 2
    return [h for h in hotels
            if any(lcs_len(n, norm(x)) >= need for x in (h.get("word") or "", h.get("eName") or ""))]


def short_name(cn, city):
    s = cn
    if city and s.startswith(city):
        s = s[len(city):]
    for suf in ("大酒店", "酒店", "饭店", "宾馆"):
        if s.endswith(suf) and len(s) > len(suf) + 1:
            return s[: -len(suf)]
    return s or cn


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def unique_labels(rows):
    """Archive names must be unique. A label that already exists is never changed (it is the key of your archive
    history). Only new hotels (no label yet) get one: the plain name, or "name (city)" when it is shared,
    then "#id" if that still clashes."""
    count = {}
    for r in rows:
        count[r["hotel"]] = count.get(r["hotel"], 0) + 1
    taken = {r["label"] for r in rows if r.get("label")}
    for r in rows:
        if r.get("label"):
            continue
        lab = r["hotel"] if count[r["hotel"]] == 1 and r["hotel"] not in taken else \
            "{} ({})".format(r["hotel"], r.get("city") or r["hotel_id"])
        if lab in taken:
            lab = "{} #{}".format(lab, r["hotel_id"])
        r["label"] = lab
        taken.add(lab)
    return rows


def write_csv(path, fields, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_short_rows(path):
    return [(r.get("hotel", ""), r.get("short_name", "")) for r in read_csv(path)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.getcwd())
    ap.add_argument("--names", nargs="*", default=[])
    ap.add_argument("--file")
    ap.add_argument("--append", action="store_true")
    ap.add_argument("--city", help="only accept hotels whose city name contains this text")
    ap.add_argument("--pick", action="append", default=[], metavar="NAME=HOTEL_ID",
                    help="choose one hotel by Ctrip hotel id when a name matches several (repeatable)")
    a = ap.parse_args()
    picks = {}
    for x in a.pick:
        if "=" not in x:
            sys.exit('--pick needs the form "name=hotel_id"')
        k, v = x.rsplit("=", 1)
        picks[k.strip()] = v.strip()

    names = list(a.names)
    if a.file:
        with open(a.file, encoding="utf-8-sig") as f:
            names += [ln.strip() for ln in f if ln.strip()]
    names = [n.strip() for n in names if n and n.strip()]
    if not names:
        sys.exit('Give me hotel names: --names "A" "B" or --file names.txt')

    d = os.path.abspath(a.data_dir)
    os.makedirs(d, exist_ok=True)
    hp, sp = os.path.join(d, "ctrip_hotels.csv"), os.path.join(d, "hotels.csv")
    rows = read_csv(hp) if a.append else []
    for r in rows:          # older lists have no label column: the label was the plain name, keep it
        r["label"] = (r.get("label") or r.get("hotel") or "").strip()
    # always keep short names you already edited, even without --append
    old_rows = read_csv(hp)
    shorts = {r["hotel"]: r.get("short_name", "") for r in read_csv(sp)}
    for r in old_rows:      # short names kept by label (new files) or by name (older files)
        if r.get("label"):
            shorts.setdefault(r["label"], shorts.get(r["hotel"], ""))
    if not a.append and rows == [] and os.path.exists(hp):
        print("Note: replacing the existing list (use --append to add instead). Short names of hotels that stay on the list are kept; hotels dropped from the list are removed from hotels.csv too (hand-kept watch-list entries stay).")
    seen = {r.get("hotel_id", "") for r in rows}
    bad = []

    for n_, kw in enumerate(names):
        if n_:
            time.sleep(random.uniform(0.5, 1.0))  # gentle on the lookup service
        try:
            hotels = search(kw)
        except RuntimeError as e:
            bad.append((kw, str(e)))
            print("  x {} -> {}".format(kw, e))
            continue
        hit, why = match(kw, hotels, a.city, picks.get(kw))
        if not hit:
            bad.append((kw, why))
            print("  x {} -> {}".format(kw, why))
            exact = exact_hits(kw, hotels)
            cand = exact if len(exact) > 1 else related(kw, hotels)
            for h in (cand if len(exact) > 1 else cand[:6]):
                print("       candidate: {} (id={}, {}, cityId={})".format(
                    h.get("word"), h.get("id"), h.get("cityName"), h.get("cityId")))
            if hotels and not cand:
                print("       ({} results found, none look related. Do not force a match.)".format(len(hotels)))
            continue
        hid = str(hit["id"])
        if hid in seen:
            print("  = {} -> already in the list".format(hit.get("word")))
            continue
        seen.add(hid)
        city = hit.get("cityName") or ""
        cn = hit.get("word", "")
        rows.append({"hotel": cn, "hotel_id": hid, "city": city, "city_id": hit.get("cityId", "")})
        print("  ok {} -> {} ({}, cityId={}, id={}, {})".format(kw, cn, city, hit.get("cityId"), hid, why))

    unique_labels(rows)
    old_label = {r.get("hotel_id", ""): r.get("label") or r.get("hotel") for r in old_rows}
    for r in rows:      # a hotel already in the list keeps its label, so its archive history still matches
        keep = old_label.get(r.get("hotel_id", ""))
        if keep and keep != r["label"]:
            print("  Note: kept the existing label \"{}\" (the new rule would give \"{}\")".format(keep, r["label"]))
            r["label"] = keep
    if bad or not rows:
        print("\nNothing was written, so your existing list is unchanged.")
        for kw, why in bad:
            print("  - {}: {}".format(kw, why))
        print("Fix the names, or choose with --city / --pick \"name=hotel_id\", and run again (with --append to add to the list).")
        sys.exit(2)
    for r in rows:
        city = r.get("city") or ""
        base = short_name(r["hotel"], city)
        if r["label"] == r["hotel"]:
            shorts.setdefault(r["label"], shorts.get(r["hotel"]) or base)
        else:       # a shared name: the short name carries the same city/id suffix, so two columns never look alike
            shorts.setdefault(r["label"], base + r["label"][len(r["hotel"]):])
    write_csv(hp, ["hotel", "hotel_id", "city", "city_id", "label"], rows)
    labels = {r["label"] for r in rows}
    # Watch-list entries you keep by hand stay. A hotel that was on the old collector list and is not on the
    # new one has been removed on purpose (no --append), so it leaves the watch list too: otherwise the board
    # would report its missing days as gaps.
    removed = set()
    if not a.append:
        for r in old_rows:
            removed |= {(r.get("label") or "").strip(), (r.get("hotel") or "").strip()}
        removed -= labels
        removed.discard("")
    kept = [{"hotel": h, "short_name": sn} for h, sn in read_short_rows(sp)
            if h not in labels and h not in removed]
    write_csv(sp, ["hotel", "short_name"],
              [{"hotel": r["label"], "short_name": shorts.get(r["label"], "")} for r in rows] + kept)
    print("\n{} hotels -> {}".format(len(rows), hp))


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
