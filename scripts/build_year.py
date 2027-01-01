"""The year in review, from the archive on the data branch.

For every complete year since FIRST_YEAR writes

  web/src/data/years/<year>.json                 figures, daily and monthly values, extremes
  web/public/archive/year/<year>-tanom.webp      annual mean temperature against normal
  web/public/archive/year/<year>-nsum.webp       annual precipitation
  web/public/archive/year/<year>-MM-tanom-s.webp the same for each month, small

A year is complete once its 31 December is archived. It is ranked among the
years up to it, so its page does not change when warmer years follow. Only
the daily values are read. The maps are kept between runs and drawn again
when the numbers behind them change.
"""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np

import fields
import render_maps as rm
from meteo import archive as arc
from meteo import climate

ROOT = Path(__file__).resolve().parent.parent
FIRST_YEAR = 2026
COVERAGE = 0.9        # share of a span's days a station needs for its mean on a map
COVERAGE_SUM = 0.97   # and for its precipitation sum, where missing days leave a gap
DRY = 1.0             # mm in the network mean: below, a day counts as dry
YA_LEVELS = [-2, -1.4, -1, -0.6, -0.2, 0.2, 0.6, 1, 1.4, 2]  # annual and monthly means vary less than days
YM_LEVELS = [-4, -3, -2, -1, -0.5, 0.5, 1, 2, 3, 4]
YN_LEVELS = [400, 500, 600, 700, 800, 900, 1000, 1200]
# The main towns' stations, low to high, for the day counts; by code, as a name can occur twice:
# Bozen, Meran, Brixen-Vahrn, Schlanders, Bruneck, Sterzing, Toblach.
TOWNS = ("83200MS", "23200MS", "39100MS", "09700MS", "59700MS", "37100MS", "41000MS")


def r(v, digits=1):
    return None if v is None or not np.isfinite(v) else round(float(v), digits)


def complete_years(days, first=FIRST_YEAR):
    """Years from `first` whose last day is archived."""
    return [y for y in range(first, max(days).year + 1) if date(y, 12, 31) in days] if days else []


def rain(history, normals):
    """Network precipitation and its normal per day, in mm.

    As with the temperature, each day compares the reporting stations with
    their own normals, so a change in the network does not read as a change
    in the weather: the network's normal times that ratio.
    """
    slots = np.array([climate.slot(d) for d in history.dates])
    norm = np.where(normals.usable, normals.values["n_mean"][slots], np.nan)
    obs = np.where(np.isfinite(norm), history.values["n_sum"], np.nan)
    full = climate._nanmean(norm, 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = (climate._nanmean(obs, 1, climate.MIN_NETWORK)
                 / climate._nanmean(np.where(np.isfinite(obs), norm, np.nan), 1))
    return full * ratio, full


def span(sel, t_anom, t_abs, n, n_norm):
    """Mean anomaly and temperature, precipitation and its share of normal over the days `sel`; None with gaps."""
    sel = np.asarray(sel)
    if np.isfinite(t_anom[sel]).mean() < COVERAGE or np.isfinite(n[sel]).mean() < COVERAGE:
        return None
    wet = sel & np.isfinite(n)
    return {"t_anom": float(np.nanmean(t_anom[sel])), "t": float(np.nanmean(t_abs[sel])),
            "n": float(n[wet].sum()), "n_pct": float(100 * n[wet].sum() / n_norm[wet].sum())}


def ranked(per_year, year):
    """The figures of `year` with its ranks among the years of per_year: warmest, coldest, wettest and driest first."""
    me = per_year[year]
    t, n = [v["t_anom"] for v in per_year.values()], [v["n_pct"] for v in per_year.values()]
    return {"t": r(me["t"]), "t_anom": r(me["t_anom"]), "n": r(me["n"], 0), "n_pct": r(me["n_pct"], 0),
            "warm": 1 + sum(v > me["t_anom"] for v in t), "cold": 1 + sum(v < me["t_anom"] for v in t),
            "wet": 1 + sum(v > me["n_pct"] for v in n), "dry": 1 + sum(v < me["n_pct"] for v in n),
            "years": len(per_year), "first": min(per_year)}


def longest_dry(n, limit=DRY):
    """(first, last) index of the longest run of days below `limit`; a missing day ends it."""
    best, start = None, None
    for i, v in enumerate([*n, np.nan]):
        if np.isfinite(v) and v < limit:
            start = i if start is None else start
        elif start is not None:
            if best is None or i - start > best[1] - best[0] + 1:
                best = (start, i - 1)
            start = None
    return best


def extreme(rows, stations, key, lowest=False):
    """Highest (or lowest) daily value of the year, with every station and day that reached it."""
    vals = [(row[key], row["date"], row["station"]) for row in rows
            if row[key] is not None and row["station"] in stations]
    if not vals:
        return None
    top = (min if lowest else max)(round(v, 1) for v, _, _ in vals)
    hits = sorted((d, c) for v, d, c in vals if round(v, 1) == top)
    return {"value": top, "at": [{"date": d.isoformat(), **who(stations[c])} for d, c in hits]}


def who(s):
    return {"code": s["code"], "name": s["name"], "name_it": s.get("name_it") or s["name"], "alt": s["alt"]}


def sunniest(rows, stations, n_days):
    """Station with the most sunshine hours, among those that measured nearly all year."""
    hours = {}
    for row in rows:
        if row["sun_h"] is not None and row["station"] in stations:
            hours.setdefault(row["station"], []).append(row["sun_h"])
    full = {c: sum(v) for c, v in hours.items() if len(v) >= COVERAGE_SUM * n_days}
    if not full:
        return None
    c = max(full, key=full.get)
    return {"value": r(full[c], 0), **who(stations[c])}


def day_ranks(tmean, dates, year):
    """How many days of the year were the warmest and the coldest of their date so far, and of how many."""
    warm = cold = n = 0
    for i, d in enumerate(dates):
        # Later years do not count; series and dates end with the year.
        if d.year == year and (k := climate.same_date(tmean, dates, i)):
            n += 1
            warm += k["warm"] == 1
            cold += k["cold"] == 1
    return {"warm": warm, "cold": cold, "days": n}


def date_range(net, dates, year):
    """Per day of the year: lowest and highest network value of that date in the years before."""
    cal = np.array([climate.slot(d) for d in dates])
    before = np.array([d.year < year for d in dates])
    lo, hi = [], []
    for d in (d for d in dates if d.year == year):
        sel = before & (cal == climate.slot(d))
        a, b = net["tmin"][sel], net["tmax"][sel]
        lo.append(r(np.nanmin(a)) if np.isfinite(a).any() else None)
        hi.append(r(np.nanmax(b)) if np.isfinite(b).any() else None)
    return lo, hi


def kenntage(history, stations, year, period):
    """Day counts of the towns and the station with the most of each kind, with their means over the period."""
    c = climate.kenntage_years(history, date(year, 12, 31))
    mean = {k: climate.kenntage_mean(c[k], c["years"], period) for k in climate.KENNTAGE}
    codes = history.codes

    def entry(j, kind):
        past = c[kind][:-1, j]
        v = c[kind][-1, j]
        return {"n": None if not np.isfinite(v) else int(v), "mean": r(mean[kind][j]),
                "record": bool(np.isfinite(v) and v > 0 and np.isfinite(past).sum() >= climate.MIN_YEARS_RANK
                               and v > np.nanmax(past))}

    towns = [{**who(stations[t]), **{k: entry(codes.index(t), k) for k in climate.KENNTAGE}}
             for t in TOWNS if t in codes]
    most = {}
    for k in climate.KENNTAGE:
        a = np.nan_to_num(c[k][-1], nan=-1)
        if (top := a.max()) > 0:
            most[k] = [{**who(stations[codes[j]]), **entry(j, k)} for j in np.flatnonzero(a == top)]
    return {"towns": towns, "most": most}


def review(year, history, normals, stations, rows):
    """Everything the page says about one year, except the maps. `history` ends with the year."""
    dates = history.dates
    yr, mo = np.array([d.year for d in dates]), np.array([d.month for d in dates])
    net = climate.network(history, normals)
    n, n_norm = rain(history, normals)
    args = (net["tmean_anom"], net["tmean"], n, n_norm)
    years = {y: s for y in range(dates[0].year, year + 1) if (s := span(yr == y, *args))}
    months = []
    for m in range(1, 13):
        per = {y: s for y in years if (s := span((yr == y) & (mo == m), *args))}
        months.append({"month": m, **ranked(per, year), "n_norm": r(n_norm[(yr == year) & (mo == m)].sum(), 0)}
                      if year in per else {"month": m})
    me = np.flatnonzero(yr == year)
    lo, hi = date_range(net, dates, year)
    slots = [climate.slot(dates[i]) for i in me]
    base = {f: climate._nanmean(normals.values[f][:, normals.usable], 1)[slots] for f in ("tmean", "tmin", "tmax")}
    dry = longest_dry(n[me])
    day = lambda i, v: {"date": dates[me[i]].isoformat(), "value": r(v[me[i]])}  # noqa: E731
    return {
        "year": year, "period": normals.period,
        "stations": {"t": int((np.isfinite(history.values["tmean"][me]) & normals.usable).any(0).sum()),
                     "n": int((np.isfinite(history.values["n_sum"][me]) & normals.usable).any(0).sum())},
        "total": {**ranked(years, year), "n_norm": r(n_norm[me].sum(), 0)},
        "years": [{"year": y, "t_anom": r(s["t_anom"], 2), "n": r(s["n"], 0), "n_pct": r(s["n_pct"], 0)}
                  for y, s in years.items()],
        "months": months,
        "days": {"dates": [dates[i].isoformat() for i in me],
                 **{f: [r(v) for v in net[f][me]] for f in ("tmin", "tmax", "tmean", "tmean_anom")},
                 **{f"norm_{f}": [r(v) for v in base[f]] for f in base},
                 "lo": lo, "hi": hi, "n": [r(v) for v in n[me]]},
        # Running totals of every year, every fifth day and the last, for the comparison.
        "cumulative": {"norm": totals(n_norm[me]), **{str(y): totals(n[yr == y]) for y in years}},
        "above": int((net["tmean_anom"][me] > 0).sum()),
        "ranks": day_ranks(net["tmean"], dates, year),
        "network": {"warmest": day(int(np.nanargmax(net["tmean"][me])), net["tmean"]),
                    "coldest": day(int(np.nanargmin(net["tmean"][me])), net["tmean"]),
                    "wettest": day(int(np.nanargmax(n[me])), n),
                    "dry": {"from": dates[me[dry[0]]].isoformat(), "to": dates[me[dry[1]]].isoformat(),
                            "days": dry[1] - dry[0] + 1} if dry else None},
        "extremes": {"tmax": extreme(rows, stations, "tmax"), "tmin": extreme(rows, stations, "tmin", lowest=True),
                     "night": extreme(rows, stations, "tmin"), "n": extreme(rows, stations, "n_sum"),
                     "gust": extreme(rows, stations, "gust_max"),
                     # In the evening: a sensor that reads falling snow or a groomer recovers by then.
                     "snow": extreme(rows, stations, "hs_end")},
        "sunniest": sunniest(rows, stations, len(me)),
        "kenntage": kenntage(history, stations, year, normals.period),
    }


def totals(daily, step=5):
    """Running total after every `step`-th day and the last: [[day of the year, mm], ...]."""
    c = np.cumsum(np.nan_to_num(daily))
    idx = sorted({*range(step - 1, len(c), step), len(c) - 1})
    return [[i + 1, r(c[i], 0)] for i in idx]


def station_fields(history, normals, sel):
    """Per station over the days `sel`: mean anomaly and precipitation sum, None without enough days."""
    a = climate.anomalies(history, normals)[sel]
    p = history.values["n_sum"][sel]
    t = np.where(np.isfinite(a).mean(0) >= COVERAGE, climate._nanmean(a, 0), np.nan)
    s = np.where(np.isfinite(p).mean(0) >= COVERAGE_SUM, np.nansum(p, 0), np.nan)
    return [r(v, 3) for v in t], [r(v) for v in s]


def draw(renderer, stations, values, name, levels, small=False):
    xy = ([s["x"] for s, v in zip(stations, values) if v is not None],
          [s["y"] for s, v in zip(stations, values) if v is not None])
    if levels is YN_LEVELS:
        field, _ = fields.precipitation(stations, values, renderer.t, method="krige")
        renderer.banded(field, xy, "year", name, YN_LEVELS, rm.P_COLORS, clear_below=YN_LEVELS[0])
    else:
        field, _ = fields.plain(stations, values, renderer.t)
        renderer.banded(field, xy, "year", name, levels, rm.TA_COLORS, lines=[0], small=small)


def maps(year, history, normals, stations, out):
    """Draw the year's maps unless they are there from the same numbers; the names drawn, without suffix."""
    dates = history.dates
    t, n = station_fields(history, normals, np.array([d.year == year for d in dates]))
    todo = {f"{year}-tanom": (t, YA_LEVELS, False), f"{year}-nsum": (n, YN_LEVELS, False)}
    for m in range(1, 13):
        sel = np.array([(d.year, d.month) == (year, m) for d in dates])
        todo[f"{year}-{m:02d}-tanom"] = (station_fields(history, normals, sel)[0], YM_LEVELS, True)
    todo = {k: v for k, v in todo.items() if sum(x is not None for x in v[0]) >= rm.MIN_STATIONS}
    digest = hashlib.sha1(json.dumps(todo).encode()).hexdigest()
    stamp = out / "year" / f"{year}.sha1"
    files = [out / "year" / f"{k}{'-s' if small else ''}.webp" for k, (_, _, small) in todo.items()]
    if not (stamp.exists() and stamp.read_text() == digest and all(f.exists() for f in files)):
        renderer = rm.Renderer(fields.Terrain.load(ROOT / "data/geo"), out)
        for name, (values, levels, small) in todo.items():
            draw(renderer, stations, values, name, levels, small)
        stamp.write_text(digest)
        print(f"{year}: {len(todo)} maps drawn")
    return sorted(todo)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", default=ROOT / "archive", type=Path, help="checkout of the data branch")
    parser.add_argument("--out", default=ROOT / "web/public/archive", type=Path)
    parser.add_argument("--data", default=ROOT / "web/src/data/years", type=Path)
    parser.add_argument("--first", type=int, default=FIRST_YEAR)
    args = parser.parse_args()

    years = complete_years(arc.archived_days(args.archive, "daily"), args.first)
    stations = json.loads((args.archive / "stations.json").read_text())
    codes = [s["code"] for s in stations]
    normals = climate.Normals.load(args.archive / "normals", codes)
    if not years or not normals:
        print("no complete year with normals yet")
        return
    everything = climate.History.load(args.archive, codes)
    args.data.mkdir(parents=True, exist_ok=True)
    for year in years:
        n = (date(year, 12, 31) - everything.first).days + 1
        history = climate.History(everything.first, codes, {f: v[:n] for f, v in everything.values.items()})
        days = [d for d in history.dates if d.year == year]
        rows = arc.read(args.archive, "daily", days).to_pylist()
        out = review(year, history, normals, {s["code"]: s for s in stations}, rows)
        out["maps"] = maps(year, history, normals, stations, args.out)
        out["legend"] = {"tanom": {"levels": YA_LEVELS, "colors": rm.TA_COLORS},
                         "month": {"levels": YM_LEVELS, "colors": rm.TA_COLORS},
                         "nsum": {"levels": YN_LEVELS, "colors": rm.P_COLORS}}
        (args.data / f"{year}.json").write_text(json.dumps(out, ensure_ascii=False))
        print(f"{year}: {out['total']}")


if __name__ == "__main__":
    main()
