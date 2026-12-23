"""Moneyball mode: rank players on this season's production, stars, age and value. No attributes, but not free of
hidden information either: the stars are the save's hidden CA/PA, and the pool is cut on CA.

Stats are fmsave's player-season-stats, the "overall" row: league, cup and continental matches of the current season,
no friendlies and no internationals. Each per-90 number becomes a percentile against players of the same kind of
position with enough minutes, shrunk toward average for small samples.
"""
import numpy as np
import pandas as pd

# (key, label, higher_is_better, weight, fmt); the keys are fmsave's column names
_TACKLES = ("tackles_completed_per_90", "Tackles won /90", True, 1.0, "{:.1f}")
_WON = ("possession_won_per_90", "Possession won /90", True, 1.0, "{:.1f}")
_XA = ("expected_assists_per_90", "xA /90", True, 1.0, "{:.2f}")
_PASSING = ("pass_completion_percent", "Pass completion", True, 0.8, "{:.0f}%")
_RATING = ("average_rating", "Avg rating", True, 2.0, "{:.2f}")
_MIDFIELD = [("progressive_passes_per_90", "Progressive passes /90", True, 1.2, "{:.1f}"),
             ("key_passes_per_90", "Key passes /90", True, 1.0, "{:.2f}"), _XA, _PASSING, _TACKLES,
             ("interceptions_per_90", "Interceptions /90", True, 0.8, "{:.1f}"), _WON,
             ("dribbles_per_90", "Dribbles /90", True, 0.6, "{:.1f}"), _RATING]
_ATTACK = [("non_penalty_expected_goals_per_90", "npxG /90", True, 1.5, "{:.2f}"),
           ("expected_assists_per_90", "xA /90", True, 1.2, "{:.2f}"),
           ("goals_per_90", "Goals /90", True, 1.0, "{:.2f}"), ("assists_per_90", "Assists /90", True, 0.8, "{:.2f}"),
           ("key_passes_per_90", "Key passes /90", True, 1.0, "{:.2f}"),
           ("dribbles_per_90", "Dribbles /90", True, 0.8, "{:.1f}"),
           ("shots_on_target_per_90", "Shots on target /90", True, 0.6, "{:.2f}"), _RATING]
METRICS = {                                   # peer group -> its metrics
    "Goalkeepers": [("save_percent", "Save %", True, 1.5, "{:.0f}%"),
                    ("expected_goals_prevented_per_90", "xG prevented /90", True, 2.0, "{:+.2f}"),
                    ("goals_allowed_per_90", "Goals conceded /90", False, 1.0, "{:.2f}"), _RATING],
    "Centre-backs": [_TACKLES, ("interceptions_per_90", "Interceptions /90", True, 1.0, "{:.1f}"), _WON,
                     ("headers_won_per_90", "Headers won /90", True, 1.0, "{:.1f}"),
                     ("clearances_per_90", "Clearances /90", True, 0.6, "{:.1f}"),
                     ("progressive_passes_per_90", "Progressive passes /90", True, 1.0, "{:.1f}"), _PASSING, _RATING],
    "Full-backs": [_TACKLES, ("interceptions_per_90", "Interceptions /90", True, 1.0, "{:.1f}"), _WON,
                   ("progressive_passes_per_90", "Progressive passes /90", True, 1.0, "{:.1f}"),
                   ("key_passes_per_90", "Key passes /90", True, 1.0, "{:.2f}"), _XA,
                   ("dribbles_per_90", "Dribbles /90", True, 0.6, "{:.1f}"), _PASSING, _RATING],
    "Holding midfielders": _MIDFIELD, "Central midfielders": _MIDFIELD,
    "Wide players": _ATTACK, "Attacking midfielders": _ATTACK, "Strikers": _ATTACK,
}
POS_GROUP = {"gk": "Goalkeepers", "sw": "Centre-backs", "dc": "Centre-backs",
             "dl": "Full-backs", "dr": "Full-backs", "wbl": "Full-backs", "wbr": "Full-backs",
             "dm": "Holding midfielders", "mc": "Central midfielders", "amc": "Attacking midfielders",
             "ml": "Wide players", "mr": "Wide players", "aml": "Wide players", "amr": "Wide players", "stc": "Strikers"}
RATES = list(dict.fromkeys(m[0] for metrics in METRICS.values() for m in metrics))
COLUMNS = ["player_uid", "kind", "minutes", "possession_won", *RATES]


def season_totals(d):
    """One row per player: minutes and rates over his clubs this season. What the save does not hold stays empty.
    minutes is all he played; minutes_with_stats is the part the rates come from, and so the size of the sample."""
    d = d[d.kind == "overall"].set_index("player_uid")
    # Leagues the game only simulates in outline store invented numbers (20 passes per 90 for everyone, ratings near 7.2)
    # and a zero for what was not counted, the ball won included. Those minutes count as played and give no rates.
    real = d.possession_won > 0
    rates = d[RATES].astype(float).where(real)
    played = rates.notna().mul(d.minutes, axis=0)
    out = (rates.mul(d.minutes, axis=0).groupby(level=0).sum() / played.groupby(level=0).sum()).round(4)
    out.insert(0, "minutes", d.minutes.groupby(level=0).sum())
    out.insert(1, "minutes_with_stats", d.minutes.where(real, 0).groupby(level=0).sum())
    return out


def stars(v):
    """CA/PA (1-200) -> stars in half steps (CA/40). Approximation of the in-game star display."""
    return float(np.floor(np.clip(v, 0, 200) / 40 * 2 + 0.5) / 2)


def score_group(stats, players, group, min_minutes, shrink_k):
    """stats: season_totals, indexed by uid; players: df with uid + group. Returns a DataFrame indexed by uid
    with prod (0-100, shrunk) and pct_<metric>."""
    peers = stats[stats.index.isin(players[players.group == group].uid) & (stats.minutes_with_stats >= min_minutes)]
    res = pd.DataFrame(index=stats.index)
    wsum = np.zeros(len(res)); acc = np.zeros(len(res))
    for key, label, hib, w, fmt in METRICS[group]:
        ref = np.sort(peers[key].dropna().values)
        if len(ref) < 20:
            res["pct_" + key] = np.nan; continue
        vals = stats[key].values
        pct = 50.0 * (np.searchsorted(ref, vals, "left") + np.searchsorted(ref, vals, "right")) / len(ref)
        if not hib: pct = 100 - pct
        pct = np.where(np.isnan(vals), np.nan, pct)
        res["pct_" + key] = pct
        ok = ~np.isnan(pct)
        acc += np.where(ok, pct, 0) * w; wsum += np.where(ok, w, 0)
    comp = np.where(wsum > 0, acc / np.maximum(wsum, 1e-9), np.nan)
    res["prod"] = 50 + (comp - 50) * (stats.minutes_with_stats / (stats.minutes_with_stats + shrink_k))
    return res
