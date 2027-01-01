from datetime import date, timedelta

import numpy as np

import build_year as by
from meteo import climate


def network(first, last, stations=25, tmean=10.0, rain=2.0):
    """A network whose stations all have a normal of 10 °C and 2 mm a day."""
    n = (last - first).days + 1
    codes = [f"S{i}" for i in range(stations)]
    full = lambda v: np.full((n, stations), v, float)  # noqa: E731
    h = climate.History(first, codes, {"tmean": full(tmean), "tmin": full(tmean - 5), "tmax": full(tmean + 5), "n_sum": full(rain)})
    flat = {f: np.full((366, stations), v) for f, v in
            (("tmean", 10.0), ("tmin", 5.0), ("tmax", 15.0), ("n_mean", 2.0))}
    return h, climate.Normals(codes, flat, {"period": [2015, 2025], "stations": {c: {"quality": "ok"} for c in codes}})


def stations(h):
    return {c: {"code": c, "name": c, "name_it": None, "alt": 300} for c in h.codes}


def test_a_year_counts_once_its_last_day_is_archived():
    days = {date(2026, 12, 31), date(2027, 12, 30)}
    assert by.complete_years(days, 2026) == [2026]
    assert by.complete_years(set(), 2026) == []


def test_rain_ignores_changes_in_the_network():
    h, normals = network(date(2026, 1, 1), date(2026, 1, 3), stations=40)
    normals.values["n_mean"][:, 20:] = 6.0          # half of the stations are three times as wet
    h.values["n_sum"][:, 20:] = 6.0
    h.values["n_sum"][1, 20:] = np.nan              # and do not report on the second day
    n, norm = by.rain(h, normals)
    assert np.allclose(n, 4.0) and np.allclose(norm, 4.0)
    h.values["n_sum"][2, 10:] = np.nan              # too few stations for a network value
    assert np.isnan(by.rain(h, normals)[0][2])


def test_longest_dry_spell_ends_at_rain_and_at_gaps():
    assert by.longest_dry([0, 0, 5, 0, 0, 0.9, 1.0, 0]) == (3, 5)
    assert by.longest_dry([0, 0, np.nan, 0]) == (0, 1)
    assert by.longest_dry([2, 3]) is None


def test_extremes_name_every_station_that_reached_them():
    s = {c: {"code": c, "name": c, "alt": 1} for c in "AB"}
    rows = [{"date": date(2026, 7, 31), "station": "B", "tmax": 38.71}, {"date": date(2026, 7, 31), "station": "A", "tmax": 38.68},
            {"date": date(2026, 7, 30), "station": "A", "tmax": None}, {"date": date(2026, 7, 1), "station": "gone", "tmax": 50.0}]
    e = by.extreme(rows, s, "tmax")
    assert e["value"] == 38.7 and [x["code"] for x in e["at"]] == ["A", "B"]


def test_review_ranks_the_year_among_those_before():
    h, normals = network(date(2020, 1, 1), date(2026, 12, 31))
    year = np.array([d.year for d in h.dates])
    for f in ("tmean", "tmin", "tmax"):
        h.values[f][year == 2026] += 1
        h.values[f][year == 2021] += 2
    h.values["n_sum"][year == 2026] = 1.0
    out = by.review(2026, h, normals, stations(h), [
        {"date": date(2026, 1, 1), "station": "S0", "tmin": 1.0, "tmax": 2.0, "n_sum": 0.0, "gust_max": None, "hs_end": None, "sun_h": None}])
    t = out["total"]
    assert (t["t_anom"], t["warm"], t["n"], t["n_pct"], t["dry"], t["years"]) == (1.0, 2, 365, 50, 1, 7)
    assert out["ranks"] == {"warm": 0, "cold": 0, "days": 365}  # 2021 was warmer on every date
    assert out["above"] == 365 and len(out["months"]) == 12 and out["months"][1]["n"] == 28
    assert out["cumulative"]["2026"][-1] == [365, 365.0] and out["cumulative"]["norm"][-1] == [365, 730.0]
    assert out["days"]["hi"][0] == 17.0 and out["extremes"]["gust"] is None


def test_a_station_with_gaps_is_left_out_of_the_maps():
    h, normals = network(date(2026, 1, 1), date(2026, 12, 31), stations=3)
    h.values["n_sum"][:20, 1] = np.nan     # 5 % missing: too much for a sum
    h.values["tmean"][:60, 2] = np.nan
    t, n = by.station_fields(h, normals, np.ones(365, bool))
    assert t == [0.0, 0.0, None] and n == [730.0, None, 730.0]
