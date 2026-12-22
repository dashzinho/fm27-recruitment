"""An invented league for the tests, a stand-in fmsave that "reads" it, and a copy of the project to run them in."""
import atexit, csv, os, random, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = tempfile.mkdtemp(prefix="fm27-tests-")                    # the tests never see the real data/ or prefs.json
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
for f in ("fm27.py", "prefs.example.json", "pyproject.toml"): shutil.copy(os.path.join(ROOT, f), HOME)
shutil.copytree(os.path.join(ROOT, "app"), os.path.join(HOME, "app"), ignore=shutil.ignore_patterns("__pycache__"))
DATA, SAVES, FAKE = (os.path.join(HOME, d) for d in ("data", "saves", "fake"))
sys.path[:0] = [HOME, os.path.join(HOME, "app"), FAKE]
MINE = os.path.join(HOME, "prefs.json")
os.makedirs(SAVES)

import fm27_moneyball as mb, fm27_recruit as fr                  # noqa: E402
from paths import write_json                                     # noqa: E402

# python -m fmsave, as the reader calls it: the tables are files in FAKE; FAKE/fail.json {table: [exit code, message]}
os.makedirs(os.path.join(FAKE, "fmsave"))
open(os.path.join(FAKE, "fmsave", "__init__.py"), "w").close()
with open(os.path.join(FAKE, "fmsave", "__main__.py"), "w", encoding="utf-8") as f:
    f.write('''import json, os, shutil, sys
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
name = "info" if sys.argv[1] == "info" else sys.argv[3]
fail = json.loads(open(os.path.join(here, "fail.json")).read())
if name in fail:
    if "-o" in sys.argv: open(sys.argv[sys.argv.index("-o") + 1], "w").write("half a table")
    sys.exit(print("fmsave: warning: partial coverage\\nfmsave: error: " + fail[name][1], file=sys.stderr) or fail[name][0])
if name == "info": print(open(os.path.join(here, "info.json")).read())
else: shutil.copy(os.path.join(here, name + ".csv"), sys.argv[sys.argv.index("-o") + 1])
''')
os.environ["PYTHONPATH"] = FAKE


def fmsave_is(version):
    d = os.path.join(FAKE, "fmsave-0.dist-info"); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "METADATA"), "w") as f: f.write(f"Metadata-Version: 2.1\nName: fmsave\nVersion: {version}\n")


OWN = 1
PLACES = ["gk", "dl", "dc", "dr", "dm", "mc", "aml", "amc", "amr", "stc"]


def player(uid, place, ca, club, **over):
    """A player whose attributes sit around his ability; the same uid always gives the same player."""
    r = random.Random(uid)
    p = {"uid": uid, "name": f"Player {uid}", "age": r.randint(18, 31), "nation_id": r.randint(1, 9), "second_nation_ids": "",
         "ability_current": ca, "ability_potential": min(200, ca + r.randint(0, 30)), "club_uid": club, "club_name": f"Club {club} FC",
         "club_short_name": f"Club {club}", "team_id": (club or 0) * 10, "on_loan": False, "natural_positions": place.upper(),
         "left_foot": 10, "right_foot": 20, "transfer_value": ca * 200_000, "contract_wage": 10_000, "contract_end": "2029-06-30",
         "contract_squad_status": "squad_player"}
    p.update({f"positions_{q}": 20 if q == place else 1 for q in fr.POS})
    p.update({c: max(1, min(20, ca // 10 + r.randint(-4, 4))) for c in fr.COLUMNS if c.startswith("attributes_")})
    return {**p, **over}


def league(clubs=20):
    """Two players per place in every club, the managed one (OWN) in the middle."""
    r = random.Random(27)
    return [player(club * 100 + 2 * i + k, place, r.randint(100, 140), club)
            for club in range(1, clubs + 1) for i, place in enumerate(PLACES) for k in (0, 1)]


def season_row(uid, minutes=1800, kind="overall", seed=None, **over):
    r = random.Random(uid if seed is None else seed)
    return {"player_uid": uid, "kind": kind, "minutes": minutes, "possession_won": 80, **{c: round(r.uniform(0.1, 5), 2) for c in mb.RATES}, **over}


def write_csv(path, rows, columns):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns); w.writeheader(); w.writerows(rows)


def put_save(name="career.fm", players=None, season=None, club=OWN, mtime=None):
    """A save file in SAVES, and what the stand-in fmsave will say about it."""
    path = os.path.join(SAVES, name)
    with open(path, "w") as f: f.write(name)
    if mtime: os.utime(path, (mtime, mtime))
    players = league() if players is None else players
    write_csv(os.path.join(FAKE, "players.csv"), players, fr.COLUMNS)
    write_csv(os.path.join(FAKE, "player-season-stats.csv"), [season_row(p["uid"]) for p in players] if season is None else season, mb.COLUMNS)
    write_csv(os.path.join(FAKE, "player-match-stats.csv"), [], ["player_uid", "date", "minutes", "rating"])
    own = [{"club_uid": club, "club_name": f"Club {club} FC", "club_short_name": f"Club {club}", "manager_name": "Alex Example",
            "balance": 30_000_000, "scouting_budget_remaining": 200_000}] if club else []
    write_csv(os.path.join(FAKE, "managed-clubs.csv"), own, ["club_uid", "club_name", "club_short_name", "manager_name", "balance", "scouting_budget_remaining"])
    write_json(os.path.join(FAKE, "info.json"), {"build": "27.9.9+1", "game_date": "2026-12-01"})
    fail({})
    return path


def fail(tables): write_json(os.path.join(FAKE, "fail.json"), tables)


def prefs(**mine): write_json(MINE, {"save_dir": SAVES, **mine})


def fresh():
    """No saves, no reads, no preferences but the test's save folder."""
    for d in (DATA, SAVES, os.path.join(HOME, "output")):
        shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    prefs(); fmsave_is("99.0")
