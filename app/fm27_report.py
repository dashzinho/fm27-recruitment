"""Who starts, who could replace each starter, and the page that shows it (one self-contained HTML file)."""
import datetime, json, os
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
import fm27_recruit as fr
import fm27_roles as roles_lib
import fm27_moneyball as mb

from paths import APP, Problem, load_prefs

FORMATIONS = {
    "4-2-3-1": [
        ("GK", "GK", ["gk"], 50, 91), ("LB", "LB", ["dl", "wbl"], 13, 71), ("CB", "CB", ["dc"], 37, 75),
        ("CB", "CB", ["dc"], 63, 75), ("RB", "RB", ["dr", "wbr"], 87, 71), ("DM", "DM", ["dm", "mc"], 35, 53),
        ("DM", "DM", ["dm", "mc"], 65, 53), ("LW", "LW", ["aml", "ml"], 15, 31), ("AM", "AM", ["amc"], 50, 31),
        ("RW", "RW", ["amr", "mr"], 85, 31), ("ST", "ST", ["stc"], 50, 11)],
    "4-3-3": [
        ("GK", "GK", ["gk"], 50, 91), ("LB", "LB", ["dl", "wbl"], 13, 71), ("CB", "CB", ["dc"], 37, 75),
        ("CB", "CB", ["dc"], 63, 75), ("RB", "RB", ["dr", "wbr"], 87, 71), ("DM", "DM", ["dm", "mc"], 50, 55),
        ("CM", "CM", ["mc", "dm"], 28, 40), ("CM", "CM", ["mc", "amc"], 72, 40), ("LW", "LW", ["aml", "ml"], 16, 20),
        ("RW", "RW", ["amr", "mr"], 84, 20), ("ST", "ST", ["stc"], 50, 10)],
    "4-4-2": [
        ("GK", "GK", ["gk"], 50, 91), ("LB", "LB", ["dl", "wbl"], 13, 71), ("CB", "CB", ["dc"], 37, 75),
        ("CB", "CB", ["dc"], 63, 75), ("RB", "RB", ["dr", "wbr"], 87, 71), ("LM", "LM", ["ml", "aml"], 14, 46),
        ("CM", "CM", ["mc"], 38, 49), ("CM", "CM", ["mc"], 62, 49), ("RM", "RM", ["mr", "amr"], 86, 46),
        ("ST", "ST", ["stc"], 37, 14), ("ST", "ST", ["stc"], 63, 14)],
    "3-5-2": [
        ("GK", "GK", ["gk"], 50, 91), ("CB", "CB", ["dc"], 25, 74), ("CB", "CB", ["dc"], 50, 77),
        ("CB", "CB", ["dc"], 75, 74), ("LWB", "LWB", ["wbl", "dl", "ml"], 9, 49), ("DM", "DM", ["dm", "mc"], 50, 58),
        ("CM", "CM", ["mc"], 32, 43), ("CM", "CM", ["mc", "amc"], 68, 43), ("RWB", "RWB", ["wbr", "dr", "mr"], 91, 49),
        ("ST", "ST", ["stc"], 37, 14), ("ST", "ST", ["stc"], 63, 14)],
}

NATIONS = {  # nation_id: (code, name) - verified against well-known players in the FM27 database
    162: ("PT", "Portugal"), 189: ("BR", "Brazil"), 170: ("ES", "Spain"), 187: ("AR", "Argentina"),
    191: ("CO", "Colombia"), 195: ("UY", "Uruguay"), 190: ("CL", "Chile"), 192: ("EC", "Ecuador"),
    109: ("MX", "Mexico"), 193: ("PY", "Paraguay"), 194: ("PE", "Peru"), 196: ("VE", "Venezuela"),
    188: ("BO", "Bolivia"), 99: ("CR", "Costa Rica"), 112: ("PA", "Panama"), 7: ("CV", "Cape Verde"),
    1: ("AO", "Angola"), 18: ("GW", "Guinea-Bissau"), 30: ("MZ", "Mozambique"), 150: ("IT", "Italy"),
    139: ("EN", "England"), 143: ("FR", "France"), 145: ("DE", "Germany"), 158: ("NL", "Netherlands"),
    131: ("BE", "Belgium"), 135: ("HR", "Croatia"), 172: ("CH", "Switzerland"), 138: ("DK", "Denmark"),
    171: ("SE", "Sweden"), 160: ("NO", "Norway"), 161: ("PL", "Poland"), 129: ("AT", "Austria"),
    173: ("TR", "Turkey"), 176: ("RS", "Serbia"), 167: ("SC", "Scotland"), 163: ("IE", "Ireland"),
    137: ("CZ", "Czechia"), 147: ("HU", "Hungary"), 146: ("GR", "Greece"), 29: ("MA", "Morocco"),
    36: ("SN", "Senegal"), 33: ("NG", "Nigeria"), 16: ("GH", "Ghana"), 19: ("CI", "Ivory Coast"),
    0: ("DZ", "Algeria"), 57: ("EG", "Egypt"), 61: ("JP", "Japan"), 120: ("US", "USA"), 97: ("CA", "Canada"),
    177: ("AU", "Australia"), 168: ("SK", "Slovakia"), 169: ("SI", "Slovenia"), 142: ("FI", "Finland"),
    148: ("IS", "Iceland"), 149: ("IL", "Israel"), 144: ("GE", "Georgia"), 126: ("AL", "Albania"),
    219: ("XK", "Kosovo"), 133: ("BA", "Bosnia"), 155: ("MK", "North Macedonia"), 17: ("GN", "Guinea"),
    26: ("ML", "Mali"), 48: ("CD", "DR Congo"), 14: ("GA", "Gabon"), 78: ("SA", "Saudi Arabia"),
    59: ("IR", "Iran"), 180: ("NZ", "New Zealand"), 108: ("JM", "Jamaica"), 128: ("AM", "Armenia"),
}
NATION_CODES = {k: v[0] for k, v in NATIONS.items()}
NATION_NAMES = {k: v[1] for k, v in NATIONS.items()}


def read_form(read_dir):
    """Minutes and rating of the managed club's players over the last 15 matches (empty when no matches played)."""
    path = os.path.join(read_dir, "player-match-stats.csv")
    if not os.path.exists(path):
        return {}, 0
    d = pd.read_csv(path)
    d = d[d.minutes > 0]
    if d.empty:
        return {}, 0
    last = sorted(d.date.unique())[-15:]
    d = d[d.date.isin(last)]
    form = {}
    for uid, g in d.groupby("player_uid"):
        mins = g.minutes.sum(); share = mins / (90.0 * len(last))
        rating = g.rating.dropna(); rating = rating[rating > 0]
        rt = rating.mean() if len(rating) else None
        form[int(uid)] = 25.0 * min(1.0, share) + (6.0 * (rt - 6.8) if rt else 0.0)
    return form, int(d.minutes.sum())


def best_xi(squad, slots, form, pins):
    """Assign squad players to formation slots (Hungarian). `pins` {slot_index: name} go first; the names that match
    nobody in the squad come back with the XI."""
    chosen, unmatched, free_slots = {}, [], list(range(len(slots)))
    pool = squad.copy()
    for k, name in pins.items():
        m = pool[pool.name.str.contains(str(name), case=False, regex=False)]
        if len(m) and k in map(str, free_slots):
            k = int(k); chosen[k] = m.iloc[0]; free_slots.remove(k); pool = pool[pool.uid != m.iloc[0].uid]
        else:
            unmatched.append(str(name))
    cost = np.zeros((len(free_slots), len(pool)))
    for a, i in enumerate(free_slots):
        cols = slots[i][2]
        for j, (_, p) in enumerate(pool.iterrows()):
            # first-listed position is the natural one; alternatives count slightly less
            rating = max(p[f"positions_{cols[0]}"], max(p[f"positions_{c}"] for c in cols) - 3)
            pen = max(0, 15 - rating) * 6 + (40 if rating < 10 else 0)
            cost[a, j] = -(p["ability_current"] - pen + 1.0 * rating + form.get(int(p.uid), 0))
    r, c = linear_sum_assignment(cost)
    for a, j in zip(r, c):
        chosen[free_slots[a]] = pool.iloc[j]
    return chosen, unmatched


def slot_numbers(layout): return ", ".join(f"{i} {label}" for i, (_, label, *_) in enumerate(layout))


def my_roles(layout, mine):
    """The default roles, with those of prefs.json on top."""
    roles = roles_lib.default_roles(layout)
    for k, v in mine.items():
        if k not in map(str, range(len(layout))) or not isinstance(v, dict):
            raise Problem(f'"roles" in prefs.json goes from slot number to roles, like {{"1": {{"ip": "Wing Back"}}}}, not "{k}": {json.dumps(v)}. '
                          "Slots: " + slot_numbers(layout))
        for phase, lib in (("ip", roles_lib.IP), ("oop", roles_lib.OOP)):
            if phase in v and v[phase] not in list(lib):
                raise Problem(f'"roles" in prefs.json: there is no {phase} role {json.dumps(v[phase])}. Use one of: ' + ", ".join(lib))
        roles[int(k)].update(v)
    return roles


def lineup(df, meta, prefs):
    """The slots of the formation, each with its starter and roles, and a sentence on how the XI was picked."""
    if prefs["formation"] not in FORMATIONS:
        raise Problem(f"Unknown formation {prefs['formation']}. Use one of: " + ", ".join(FORMATIONS))
    layout = FORMATIONS[prefs["formation"]]
    squad = fr.first_team(df, meta["club_uid"])
    form, minutes = read_form(meta["dir"])
    use_form = minutes >= 900
    pins = prefs["xi_override"]
    xi, unmatched = best_xi(squad, layout, form if use_form else {}, pins)
    if len(xi) < len(layout):
        raise Problem(f"The first team of {meta['club']} has only {len(squad)} players, too few for {prefs['formation']}.")
    basis = f"ability + recent form ({minutes:,} minutes of match history)" if use_form else "ability only: no match history in the save yet"
    if len(pins) > len(unmatched): basis = f"{len(pins) - len(unmatched)} pinned in prefs.json, the rest by " + basis
    if unmatched: basis += "; pinned in prefs.json but not placed (not in this squad, or a slot that does not exist): " + ", ".join(unmatched)
    if unmatched: basis += ". Slots: " + slot_numbers(layout)
    roles = my_roles(layout, prefs["roles"])
    slots = [{"i": i, "label": label, "cols": cols, "x": x, "y": y, "gk": cols == ["gk"], "group": mb.POS_GROUP[cols[0]],
              "starter": xi[i], "roles": roles[i]} for i, (_, label, cols, x, y) in enumerate(layout)]
    return {"slots": slots, "squad": squad, "xi_uids": {int(p.uid) for p in xi.values()}, "basis": basis}


# ---- candidates for one slot ----
def pool_for(df, slot, prefs, xi_uids, club_uid):
    """Players of other clubs who can play there. A little past the age and value limits, for the page's sliders;
    those without a known value stay in, to be counted."""
    bp = df[(df.club_uid != club_uid) & (~df.uid.isin(xi_uids))]
    bp = bp[(bp.positions_gk >= 15) == slot["gk"]]
    bp = bp[bp[[f"positions_{c}" for c in slot["cols"]]].max(axis=1) >= prefs["min_pos_rating"]]
    return bp[(bp.age <= prefs["max_age"] + 3) & ~(bp.value_m > prefs["max_value_m"] * 1.8)]


def near_ability(bp, target, prefs):
    drop = prefs["max_ca_drop"]
    for drop in (drop, drop + 8, drop + 16, drop + 28):          # relax the CA floor if the position is thin
        pool = bp[bp.ability_current >= target.ability_current - drop]
        if ((pool.age <= prefs["max_age"]) & (pool.value_m <= prefs["max_value_m"])).sum() >= 15:
            break
    return pool


def preferred(pool, prefs):
    ids = {str(k) for k in prefs["preferred_nations"]}
    return [bool(ids & {str(n).removesuffix(".0"), *str(second).split(";")}) for n, second in zip(pool.nation_id, pool.second_nation_ids)]


def role_weights(role_name, attrs, phase):
    lib = roles_lib.IP if phase == "ip" else roles_lib.OOP
    w = lib.get(role_name, {})
    return np.array([w.get(a, 0.0) for a in attrs])


def role_fit(X, w):
    """X: n x attrs (1-20). Weighted mean attribute as a 0-100 rating. 50 when role has no weights here."""
    if w.sum() == 0:
        return np.full(len(X), 50.0)
    return 100.0 * (X * w).sum(axis=1) / (20.0 * w.sum())


def attr_candidates(df, slot, prefs, xi_uids, club_uid):
    """The pool with its score. The page recomputes the role part and the nation bonus when you change them
    (score() in board_template.html); a test holds the two together."""
    target, attrs, k_oop = slot["starter"], fr.GK if slot["gk"] else fr.OUTFIELD, prefs["oop_weight"]
    cols = [f"attributes_{x}" for x in attrs]
    pool = near_ability(pool_for(df, slot, prefs, xi_uids, club_uid), target, prefs)
    X = pool[cols].astype(float).values
    match = fr.similarity(X, target[cols].astype(float).values, attrs)
    fit = (1 - k_oop) * role_fit(X, role_weights(slot["roles"]["ip"], attrs, "ip")) + k_oop * role_fit(X, role_weights(slot["roles"]["oop"], attrs, "oop"))
    rest = (20 * np.clip((pool.ability_current.values - (target.ability_current - 12)) / 24, 0, 1)
            + 20 * np.clip((pool.ability_potential.values - (target.ability_potential - 12)) / 24, 0, 1)
            + 10 * np.clip((28 - pool.age.values) / 10, 0, 1))
    pref = np.array(preferred(pool, prefs), dtype=bool)
    score = 0.25 * match + 25 * np.clip((fit - 50) / 35, 0, 1) + rest + prefs["nation_bonus"] * pref
    return pool.assign(match=match, rest=rest, pref=pref, score=score)


def money_candidates(df, slot, prefs, xi_uids, club_uid, season, scored):
    """The pool scored on production percentile + stars + age + affordability. Second value: whether enough of them
    have stats; if not, everyone is ranked on the rest."""
    target, mprefs = slot["starter"], prefs["moneyball"]
    pool = pool_for(df, slot, prefs, xi_uids, club_uid)
    pool = pool[pool.ability_current >= target.ability_current - 40]          # at most ~1 star below the starter
    pool = pool.join(scored[slot["group"]][["prod"]], on="uid").join(season[["minutes_with_stats"]], on="uid")
    minutes = pool.minutes_with_stats.fillna(0)
    ca_s = pool.ability_current.map(mb.stars); pa_s = pool.ability_potential.map(mb.stars)
    cur_s = mb.stars(target.ability_current)
    star_t = ((ca_s - (cur_s - 1.0)) / 2.0).clip(0, 1) * 0.5 + ((pa_s - 3.0) / 2.0).clip(0, 1) * 0.5
    age_t = ((28 - pool.age) / 10).clip(0, 1)
    afford = 1 - (pool.value_m / (prefs["max_value_m"] * 1.8)).clip(0, 1)
    has = pool["prod"].notna() & (minutes >= mprefs["min_minutes_small"])
    use_stats = int(has.sum()) >= mprefs["min_candidates_with_stats"]
    base_stats = 0.55 * pool["prod"].fillna(50) + 15 * star_t + 10 * age_t + 20 * afford
    base_stars = 45 * star_t + 15 * age_t + 25 * afford                        # stars-only fallback (no data)
    mbase = np.where(has, base_stats, base_stars * 0.8) if use_stats else base_stars
    pref = np.array(preferred(pool, prefs), dtype=bool)
    return pool.assign(minutes_with_stats=minutes, mbase=mbase, has_stats=has, pref=pref, score=mbase + prefs["nation_bonus"] * pref), use_stats


def shortlist(pool, prefs):
    """Best first: (those inside the preferences, those just outside, how many had to go because their value is unknown)."""
    pool = pool.sort_values("score", ascending=False)
    inside = pool.age <= prefs["max_age"]
    if prefs["strict_nationality"]: inside &= pool.pref
    known = pool.value_m.notna()
    near = inside & (pool.value_m <= prefs["max_value_m"])
    return pool[near], pool[known & ~near], int((inside & ~known).sum())


def score_season(df, season, prefs):
    """The production percentiles of every position group."""
    m = prefs["moneyball"]
    players = pd.DataFrame({"uid": df.uid, "group": df.best_pos.str.lower().map(mb.POS_GROUP)})
    return {g: mb.score_group(season, players, g, m["min_minutes"], m["shrink_k"]) for g in mb.METRICS}


def targets(df, meta, prefs, label, mode, top):
    """The best replacements for one position, each slot ranked on its own whatever the other slots hold."""
    team = lineup(df, meta, prefs)
    slots = [s for s in team["slots"] if s["label"].lower() == label.lower()]
    if not slots:
        raise Problem(f"No '{label}' in {prefs['formation']}. Positions: " + ", ".join(dict.fromkeys(s["label"] for s in team["slots"])))
    if mode == "moneyball":
        season = fr.load_season(meta["dir"])
        if season is None: raise Problem("Moneyball needs season stats: " + meta["missing"]["player-season-stats"])
        scored = score_season(df, season, prefs)
    out = []
    for s in slots:
        r = {"slot": s["label"], "starter": fr.row(s["starter"])}
        if mode == "moneyball":
            pool, r["ranked_on_stats"] = money_candidates(df, s, prefs, team["xi_uids"], meta["club_uid"], season, scored)
        else:
            pool = attr_candidates(df, s, prefs, team["xi_uids"], meta["club_uid"])
            r["roles"] = s["roles"]
        best, _, r["left_out_no_price"] = shortlist(pool, prefs)
        r["targets"] = []
        for _, p in best.head(top).iterrows():
            extra = ({"production": round(p["prod"]) if p.has_stats else None, "minutes_with_stats": int(p.minutes_with_stats)} if mode == "moneyball"
                     else {"match": round(p.match)})
            r["targets"].append({**fr.row(p), "score": round(p.score), **extra})
        if not r["targets"]:
            r["nobody"] = "No player fits. Allow a higher age or value: --max-age, --max-value, or max_age and max_value_m in prefs.json"
            if prefs["strict_nationality"]: r["nobody"] += "; or set strict_nationality to false there: only players of preferred_nations count now"
        out.append(r)
    answer = {"mode": mode, "max_age": prefs["max_age"], "max_value_m": prefs["max_value_m"], "xi_basis": team["basis"],
              "value_note": fr.VALUE_NOTE, "slots": out}
    if mode == "moneyball": answer["ability_note"] = "stars and the pool come from the save's hidden CA/PA"
    return answer


# ---- the page ----
def stat_pack(uid, scored_g, season, group):
    """[value, percentile] per metric of the group."""
    out = []
    for key, *_ in mb.METRICS[group]:
        if uid not in season.index:
            out.append([None, None]); continue
        v, pct = season.at[uid, key], scored_g.at[uid, "pct_" + key]
        out.append([None if pd.isna(v) else round(float(v), 3), None if pd.isna(pct) else round(float(pct))])
    return out


def mini_player(p, attrs=None):
    nid = int(p["nation_id"]) if not pd.isna(p["nation_id"]) else -1
    end = p.get("contract_end")
    d = {"uid": int(p["uid"]), "name": p["name"], "age": int(p["age"]), "club": p["club"],
         "nat": NATION_CODES.get(nid, "—"), "nat_name": NATION_NAMES.get(nid, f"Nation {nid}"),
         "pos": str(p["natural_positions"]).replace(";", " · "),
         "ca": int(p["ability_current"]), "pa": int(p["ability_potential"]),
         "sc": mb.stars(p["ability_current"]), "sp": mb.stars(p["ability_potential"]),
         "value": float(p["value_m"]) if not pd.isna(p["value_m"]) else None,
         "wage": float(p["wage_k"]) if not pd.isna(p["wage_k"]) else None,
         "end": None if pd.isna(end) else str(end)[:10],
         "foot": f"L{int(p['left_foot'])}/R{int(p['right_foot'])}",
         "status": None if pd.isna(p.get("contract_squad_status")) else str(p["contract_squad_status"]).replace("_", " ")}
    if attrs is not None:
        d["attrs"] = [int(p[f"attributes_{a}"]) for a in attrs]
    return d


def page_data(df, meta, prefs, season, mode):
    """Everything the page shows, as one dict."""
    team, club_uid = lineup(df, meta, prefs), meta["club_uid"]
    mprefs = prefs["moneyball"]
    if season is None:
        money_note = "This save's season stats could not be read"
    else:
        scored = score_season(df, season, prefs)
        n = int((season.average_rating.notna() & (season.minutes_with_stats >= mprefs["min_minutes"])).sum())
        money_note = f"{n:,} players have at least {mprefs['min_minutes']} minutes of stats this season"

    def embedded(pool):
        """What the page holds for a slot: its best inside the preferences, and some just outside for the sliders."""
        best, outside, unpriced = shortlist(pool, prefs)
        return pd.concat([best.head(prefs["pool_per_slot"]), outside.head(prefs["pool_per_slot"] // 4)]), unpriced

    out_slots = []
    for s in team["slots"]:
        t, group, attrs = s["starter"], s["group"], fr.GK if s["gk"] else fr.OUTFIELD
        rows, unpriced = embedded(attr_candidates(df, s, prefs, team["xi_uids"], club_uid))
        cands = [{**mini_player(c, attrs), "match": round(c.match, 3), "rest": round(c.rest, 3), "pref": bool(c.pref)} for _, c in rows.iterrows()]
        player = {**mini_player(t, attrs), "mins": 0, "stats": [], "prod": None}
        mcands, use_stats, munpriced = [], False, 0
        if season is not None:
            pool, use_stats = money_candidates(df, s, prefs, team["xi_uids"], club_uid, season, scored)
            rows, munpriced = embedded(pool)
            for _, c in rows.iterrows():
                rating = season.average_rating.get(c.uid)
                mcands.append({**mini_player(c), "mins": int(c.minutes_with_stats), "prod": None if pd.isna(c["prod"]) else round(c["prod"], 1),
                               "rating": None if pd.isna(rating) else round(rating, 2), "has": bool(c.has_stats), "mbase": round(c.mbase, 3),
                               "stats": stat_pack(c.uid, scored[group], season, group), "pref": bool(c.pref)})
            if t.uid in season.index:
                prod = scored[group].at[t.uid, "prod"]
                player.update(mins=int(season.at[t.uid, "minutes_with_stats"]), prod=None if pd.isna(prod) else round(prod, 1),
                              stats=stat_pack(t.uid, scored[group], season, group))
        out_slots.append({"i": s["i"], "label": s["label"], "x": s["x"], "y": s["y"], "group": group,
                          "player": player, "cands": cands, "mcands": mcands, "attr_names": attrs,
                          "unpriced": unpriced, "munpriced": munpriced, "roles": s["roles"], "use_stats": use_stats,
                          "metrics": [{"k": m[0], "label": m[1], "fmt": m[4]} for m in mb.METRICS[group]]})
    bench = [mini_player(p) for _, p in team["squad"][~team["squad"].uid.isin(team["xi_uids"])].iterrows()]

    return {"mode": mode,
            "meta": {"club": meta["club"], "manager": meta["manager"], "date": meta["game_date"], "formation": prefs["formation"],
                     "balance": None if meta["balance"] is None else round(meta["balance"] / 1e6, 1),
                     "scouting": None if meta["scouting_left"] is None else round(meta["scouting_left"] / 1e3),
                     "generated": datetime.datetime.now().strftime("%d %b %Y %H:%M"), "save": meta["save_name"],
                     "xi_basis": team["basis"], "money_note": money_note},
            "prefs": {"max_age": prefs["max_age"], "max_value": prefs["max_value_m"], "nation_bonus": prefs["nation_bonus"],
                      "per_slot": prefs["per_slot"], "pool_per_slot": prefs["pool_per_slot"], "strict": prefs["strict_nationality"],
                      "oop_weight": prefs["oop_weight"], "pref_nations": sorted(prefs["preferred_nations"].values())},
            "roles": {"ip": roles_lib.IP, "oop": roles_lib.OOP}, "slots": out_slots, "bench": bench}


def build(meta, out, mode):
    """Write the page for a read save."""
    data = page_data(fr.load(meta["dir"]), meta, load_prefs(meta["club"]), fr.load_season(meta["dir"]), mode)
    with open(os.path.join(APP, "board_template.html"), encoding="utf-8") as f: html = f.read()
    # "</" inside the data would end its <script> element early
    html = html.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    with open(out, "w", encoding="utf-8") as f: f.write(html)
    print(f"Board written: {out} ({os.path.getsize(out) / 1e3:.0f} KB)")
    print(f"  XI basis: {data['meta']['xi_basis']}")
    print(f"  Moneyball: {data['meta']['money_note']}")
