"""The players of the last read save, and the searches that need no formation: squad, similar and search.

Each command returns a dict that fm27.py prints as a table or as JSON.
"""
import datetime, os
import numpy as np
import pandas as pd

from paths import Problem

OUTFIELD = ["crossing", "dribbling", "finishing", "first_touch", "heading", "long_shots", "marking",
            "passing", "tackling", "technique", "corners", "free_kick_taking", "long_throws",
            "penalty_taking", "aggression", "anticipation", "bravery", "composure", "concentration",
            "decisions", "determination", "flair", "leadership", "off_the_ball", "positioning",
            "teamwork", "vision", "work_rate", "acceleration", "agility", "balance", "jumping_reach",
            "natural_fitness", "pace", "stamina", "strength"]
GK = ["handling", "aerial_reach", "command_of_area", "communication", "kicking", "throwing",
      "one_on_ones", "reflexes", "rushing_out", "punching", "anticipation", "decisions", "positioning",
      "concentration", "composure", "agility", "first_touch", "passing"]
POS = ["gk", "sw", "dl", "dc", "dr", "dm", "ml", "mc", "mr", "aml", "amc", "amr", "stc", "wbl", "wbr"]
# small-weight attributes that rarely decide a replacement
LOW_W = {"corners", "free_kick_taking", "long_throws", "penalty_taking", "natural_fitness"}
COLUMNS = ["uid", "name", "age", "nation_id", "second_nation_ids", "ability_current", "ability_potential",     # read from the save
           "club_uid", "club_name", "club_short_name", "team_id", "on_loan", "natural_positions", "left_foot", "right_foot",
           "transfer_value", "contract_wage", "contract_end", "contract_squad_status",
           *[f"positions_{p}" for p in POS], *[f"attributes_{a}" for a in dict.fromkeys(OUTFIELD + GK)]]
VALUE_NOTE = "valued_at_m is the game's valuation in EUR millions, not an asking price; null means the save holds no price"


def load(read_dir):
    df = pd.read_csv(os.path.join(read_dir, "players.csv"), low_memory=False, dtype={"second_nation_ids": str})
    df = df[df.name.notna()].copy()
    free = df.club_uid.isna()
    df["club"] = df["club_short_name"].fillna(df["club_name"]).where(~free, "Free agent")
    df["value_m"] = (df["transfer_value"] / 1e6).round(1).mask(free, 0.0)      # no club to pay; other gaps stay unknown
    df["wage_k"] = (df["contract_wage"] / 1e3).round(0)
    df["best_pos"] = df[[f"positions_{p}" for p in POS]].idxmax(axis=1).str.replace("positions_", "").str.upper()
    return df


def load_season(read_dir):
    """Season totals by uid, or None when the save's could not be read."""
    path = os.path.join(read_dir, "player-season-stats.csv")
    return pd.read_csv(path, index_col="player_uid") if os.path.exists(path) else None


def find(df, name):
    """The player with this name (the ablest if several), and the others it could have been."""
    m = df[df["name"].str.lower() == name.lower()]
    if m.empty:
        m = df[df["name"].str.contains(name, case=False, regex=False)]
    if m.empty:
        raise Problem(f"No player matching '{name}'. Write it as the game does, accents included; a part of the name is enough.")
    m = m.sort_values("ability_current", ascending=False)
    return m.iloc[0], [f"{p['name']} ({int(p.age)}, {p.club})" for _, p in m.iloc[1:6].iterrows()]


def similarity(X, target, attrs):
    """0-100: how close each row of X is to the target. What the target is good at counts most, set pieces little,
    and a shortfall costs more than a surplus, because he is being replaced."""
    w = (target / 20.0) ** 2 + 0.3
    w[[a in LOW_W for a in attrs]] *= 0.3
    diff = X - target
    pen = np.where(diff < 0, 1.0, 0.35) * diff ** 2
    return 100 * np.exp(-np.sqrt((pen * w).sum(axis=1) / w.sum()) / 5.0)


def row(p):
    """One player, short enough to be read out."""
    def whole(v): return None if pd.isna(v) else int(v)
    return {"name": p["name"], "pos": p.best_pos, "age": int(p.age), "club": p.club,
            "ca": int(p.ability_current), "pa": int(p.ability_potential),
            "valued_at_m": None if pd.isna(p.value_m) else float(p.value_m), "wage_k": whole(p.wage_k),
            "contract_end": None if pd.isna(p.contract_end) else p.contract_end[:10]}


def apply_filters(df, a):
    """The rows that pass, and how many were left out only because the save holds no price for them."""
    pos = [p.strip().lower() for p in a.pos.split(",")] if a.pos else []
    if set(pos) - set(POS):
        raise Problem("Unknown position. Use " + ", ".join(p.upper() for p in POS))
    for p in pos: df = df[df[f"positions_{p}"] >= a.min_pos]
    if a.max_age is not None: df = df[df.age <= a.max_age]
    if a.min_age is not None: df = df[df.age >= a.min_age]
    if a.max_wage is not None: df = df[~(df.wage_k > a.max_wage)]
    if a.min_ca is not None: df = df[df.ability_current >= a.min_ca]
    if a.min_pa is not None: df = df[df.ability_potential >= a.min_pa]
    if a.expiring_by:
        try: datetime.date.fromisoformat(a.expiring_by)
        except ValueError: raise Problem(f"--expiring-by needs a date like 2027-06-30, not '{a.expiring_by}'")
        df = df[pd.to_datetime(df.contract_end, errors="coerce") <= pd.Timestamp(a.expiring_by)]
    if a.nation is not None: df = df[df.nation_id == a.nation]
    if a.exclude_club: df = df[~df.club.str.contains(a.exclude_club, case=False, regex=False)]
    if a.free_only: df = df[df.club_uid.isna()]
    if a.max_value is None: return df, 0
    return df[df.value_m <= a.max_value], int(df.value_m.isna().sum())


def similar(df, a):
    t, others = find(df, a.player)
    is_gk = t["positions_gk"] >= 15
    attrs = GK if is_gk else OUTFIELD
    if not a.pos:                                  # default: the (up to two) positions he is genuinely good at
        top = sorted(POS, key=lambda p: -t[f"positions_{p}"])[:2]
        a.pos = ",".join(p for p in top if t[f"positions_{p}"] >= 15)
    pool, unpriced = apply_filters(df[(df.uid != t.uid) & ((df.positions_gk >= 15) == is_gk)], a)
    cols = [f"attributes_{x}" for x in attrs]
    tv = t[cols].astype(float).values
    pool = pool.assign(match=similarity(pool[cols].astype(float).values, tv, attrs))
    rows = []
    for _, p in pool.sort_values("match", ascending=False).head(a.top).iterrows():
        gaps = sorted((int(p[c] - t[c]), x) for c, x in zip(cols, attrs))[:2]
        rows.append({**row(p), "match": round(p.match), "weaker_at": ", ".join(f"{x} {d}" for d, x in gaps if d < 0)})
    return {"target": row(t), "also_matching": others, "positions": a.pos.upper(), "considered": len(pool),
            "left_out_no_price": unpriced, "value_note": VALUE_NOTE, "players": rows}


def search(df, a):
    found, unpriced = apply_filters(df, a)
    top = found.sort_values({"ca": "ability_current", "pa": "ability_potential"}[a.sort], ascending=False).head(a.top)
    return {"found": len(found), "left_out_no_price": unpriced, "value_note": VALUE_NOTE,
            "players": [row(p) for _, p in top.iterrows()]}


def first_team(df, club_uid):
    """The team of the club's ablest player, without those out on loan."""
    d = df[df.club_uid == club_uid].sort_values("ability_current", ascending=False)
    return d[(d.team_id == d.iloc[0].team_id) & (d.on_loan != True)]        # noqa: E712  (empty means unknown)


def squad(df, season, club_uid, club=None, attributes=False):
    """The first team of a club (the managed one unless named), with this season's minutes and average rating."""
    if club:
        m = df[df.club.str.lower() == club.lower()]
        if m.empty: m = df[df.club.str.contains(club, case=False, regex=False)]
        if m.empty: raise Problem(f"No club matching '{club}'. Write it as the game does, accents included; a part of the name is enough.")
        club_uid = m.sort_values("ability_current", ascending=False).iloc[0].club_uid
    rows = []
    for _, p in first_team(df, club_uid).iterrows():
        r = {**row(p), "plays": p.natural_positions, "status": None if pd.isna(p.contract_squad_status) else p.contract_squad_status}
        if season is not None:
            s = season.loc[p.uid] if p.uid in season.index else None
            r["minutes"] = 0 if s is None else int(s.minutes)
            r["rating"] = None if s is None or pd.isna(s.average_rating) else round(float(s.average_rating), 2)
        if attributes:
            r["attributes"] = {x: int(p[f"attributes_{x}"]) for x in (GK if p.positions_gk >= 15 else OUTFIELD)}
        rows.append(r)
    return {"value_note": VALUE_NOTE, "players": rows}
