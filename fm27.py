#!/usr/bin/env python
"""FM27 Recruitment Board: who could replace each player of your Football Manager 27 team.

    uv run fm27.py            build the board from the newest save (does work only if the save, code or prefs changed)
      --open                  also open it in your browser
      --force                 read the save again even if it hasn't changed
      --mode moneyball        which tab opens first (attributes | moneyball)
      --save "path\\to\\x.fm"   use a specific save instead of the newest one
      --serve                 serve the board locally with an Update button (start.bat does this)

Answers in the terminal, from the last save that was read (add --json for one line of JSON):

    uv run fm27.py status
    uv run fm27.py squad [--attributes]
    uv run fm27.py targets --slot LB [--mode moneyball] [--max-value 20]
    uv run fm27.py similar "Player Name" [--max-age 26]
    uv run fm27.py search --pos MC --min-ca 120
"""
import sys
if sys.version_info < (3, 12):
    sys.exit("This needs Python 3.12 or newer, and this is Python %d.%d. Install a newer one from https://www.python.org/downloads/, "
             'or uv (https://docs.astral.sh/uv/), which brings its own: uv run fm27.py' % sys.version_info[:2])
import argparse, copy, hashlib, importlib.util, json, os, re, time, tomllib, webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "app"))
import reader                                                    # noqa: E402
from paths import APP, DATA, DEFAULTS, OUT, PREFS, Problem, load_prefs, read_json, write_json   # noqa: E402

STATE = os.path.join(DATA, "state.json")
HTML = os.path.join(OUT, "recruitment_board.html")


def log(msg): print(msg, flush=True)


# ---- the packages this needs ----
def numbers(version): return tuple(int(n) for n in re.findall(r"\d+", version))


def needed():
    """Package -> lowest version ("" for any), from pyproject.toml."""
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
        return dict((d.split(">=") + [""])[:2] for d in tomllib.load(f)["project"]["dependencies"])


def packages_problem():
    want = needed()
    missing = [p for p in want if importlib.util.find_spec(p) is None]
    have = reader.fmsave_version()
    if missing: what = "Not installed for this Python: " + ", ".join(missing)
    elif numbers(have) < numbers(want["fmsave"]): what = f"fmsave {have} is too old for the current game, this needs {want['fmsave']} or newer"
    else: return None
    install = " ".join(f'"{p}>={v}"' if v else p for p, v in want.items())
    return f'{what}. Run it with "uv run fm27.py", which keeps its own up to date, or: "{sys.executable}" -m pip install --upgrade {install}'


# ---- the board ----
def signature(*files):
    h = hashlib.md5()
    for f in files:
        if os.path.exists(f):
            with open(f, "rb") as data: h.update(data.read())
    return h.hexdigest()[:12]


def load_state():
    try: return read_json(STATE)
    except (OSError, ValueError): return {}


def update(a):
    """Read the save if it is new, and build the board if anything it depends on changed."""
    save = reader.newest_save(a.save)
    meta = None if a.force else reader.read_of(save)
    if meta and reader.worth_reading_again(meta): meta = None
    code = signature(*sorted(os.path.join(APP, f) for f in os.listdir(APP) if f.endswith((".py", ".html"))))
    now = {"save": reader.signature(save), "code": code, "prefs": signature(DEFAULTS, PREFS), "mode": a.mode}
    state = load_state()
    if meta and os.path.exists(HTML) and all(state.get(k) == v for k, v in now.items()):
        log(f"Up to date: nothing changed since {state['built_at']} (save: {meta['save_name']}, in-game {meta['game_date']}).")
        log(f"Board: {HTML}")
    else:
        problem = packages_problem()
        if problem: raise Problem(problem)
        t0 = time.time()
        if not meta:
            if reader.game_running():
                log("Football Manager is running: reading takes about two minutes of one core and up to 1.5 GB of memory, at low priority.")
            log(f"Reading {os.path.basename(save)}...")
            meta = reader.read(save)
        for table, why in meta["missing"].items(): log(f"  without {table}: {why}")
        import fm27_report
        fm27_report.build(meta, HTML, a.mode)
        write_json(STATE, {**now, "built_at": time.strftime("%Y-%m-%d %H:%M")})
        log(f"Done in {round(time.time() - t0)}s -> {HTML}")
    if a.open: webbrowser.open("file:///" + HTML.replace("\\", "/"))


def serve(a):
    b = copy.copy(a); b.open = False
    failed = ""
    try: update(b)                                               # make sure a board exists / is current
    except Problem as e:
        if not os.path.exists(HTML): raise
        failed = str(e); log(failed)
    import server
    cmd = [sys.executable, os.path.abspath(__file__), "--mode", a.mode] + (["--save", a.save] if a.save else [])
    server.serve(ROOT, HTML, cmd, a.port, a.open, failed)


# ---- answers ----
def newest_save():
    """The newest save, or None and why there is none."""
    try: return reader.newest_save(), None
    except Problem as e: return None, str(e)


def status():
    metas, (newest, none) = reader.cached(), newest_save()
    return {"reads": [{"club": m["club"], "manager": m["manager"], "game_date": m["game_date"], "read_at": m["read_at"],
                       "save": m["save_name"], "build": m["build"], "fmsave": m["fmsave"], "missing": m["missing"]} for m in metas],
            "newest_save": newest and os.path.basename(newest), "no_save": none, "newest_save_read": bool(newest and reader.read_of(newest)),
            "game_running": reader.game_running(), "fmsave": reader.fmsave_version(), "packages_problem": packages_problem(),
            "last_read_error": reader.last_error()}


def answer(a):
    if a.cmd == "status": return status()
    problem = packages_problem()
    if problem and importlib.util.find_spec("pandas") is None: raise Problem(problem)
    import fm27_recruit as fr
    meta = reader.current()
    age = {"club": meta["club"], "game_date": meta["game_date"], "read_at": meta["read_at"], "stale": meta["stale"]}
    if meta["stale"]:
        error, (newest, none) = reader.last_error(), newest_save()
        age["stale_note"] = none or "The newest save has not been read. " + (f"The last try failed: {error['message']}" if error
                                                                             else "Run fm27.py without a command to read it.")
    df = fr.load(meta["dir"])
    if a.cmd == "squad": found = fr.squad(df, fr.load_season(meta["dir"]), meta["club_uid"], a.club, a.attributes)
    elif a.cmd == "similar": found = fr.similar(df, a)
    elif a.cmd == "search": found = fr.search(df, a)
    else:
        import fm27_report
        prefs = load_prefs(meta["club"])
        for key, given in (("max_age", a.max_age), ("max_value_m", a.max_value)):
            if given is not None: prefs[key] = given
        found = fm27_report.targets(df, meta, prefs, a.slot, a.mode, a.top)
    return {**age, **found}


def show(found, indent=""):
    """The same answer for a person: lists of rows as tables, the rest line by line."""
    for key, v in found.items():
        name = key.replace("_", " ")
        if isinstance(v, list) and v and isinstance(v[0], dict) and not any(isinstance(x, list) for x in v[0].values()):
            import pandas as pd
            print(pd.DataFrame(v).to_string(index=False, na_rep="-"))
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            for item in v: print(); show(item)
        elif isinstance(v, dict): print(f"{name}: " + ", ".join(f"{k} {x}" for k, x in v.items()))
        elif v not in (None, [], ""): print(f"{name}: {', '.join(v) if isinstance(v, list) else v}")


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--open", action="store_true"); ap.add_argument("--force", action="store_true")
    ap.add_argument("--mode", choices=["attributes", "moneyball"], default="attributes")
    ap.add_argument("--save")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--port", type=int, default=8802)
    sp = ap.add_subparsers(dest="cmd")

    def command(name, text):
        p = sp.add_parser(name, help=text); p.add_argument("--json", action="store_true"); return p

    def filters(p):
        p.add_argument("--pos", help="position(s), comma separated: GK,DL,DC,DR,DM,ML,MC,MR,AML,AMC,AMR,STC,WBL,WBR")
        p.add_argument("--min-pos", type=int, default=15, help="min position rating 1-20 (default 15)")
        p.add_argument("--max-age", type=int); p.add_argument("--min-age", type=int)
        p.add_argument("--max-value", type=float, help="highest valuation, EUR millions")
        p.add_argument("--max-wage", type=float, help="max weekly wage, thousands")
        p.add_argument("--min-ca", type=int); p.add_argument("--min-pa", type=int)
        p.add_argument("--expiring-by", help="contract end on/before YYYY-MM-DD")
        p.add_argument("--nation", type=int, help="nation id, from NATIONS in app/fm27_report.py (162 is Portugal)"); p.add_argument("--exclude-club")
        p.add_argument("--free-only", action="store_true"); p.add_argument("--top", type=int, default=25)

    command("status", "which saves are read, and whether the newest one is")
    p = command("squad", "the first team, with minutes and ratings")
    p.add_argument("--club", help="another club than yours"); p.add_argument("--attributes", action="store_true")
    p = command("targets", "replacements for one position of your formation")
    p.add_argument("--slot", required=True, help="GK, LB, CB, RB, DM, CM, LM, RM, AM, LW, RW, ST, LWB, RWB")
    p.add_argument("--mode", choices=["attributes", "moneyball"], default="attributes")
    p.add_argument("--max-age", type=int); p.add_argument("--max-value", type=float, help="highest valuation, EUR millions")
    p.add_argument("--top", type=int, default=5)
    p = command("similar", "players with a profile close to someone's"); p.add_argument("player"); filters(p)
    p = command("search", "players by filters"); filters(p); p.add_argument("--sort", choices=["ca", "pa"], default="ca")
    return ap


def main():
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8")      # names do not fit a cp1252 pipe
    a = parser().parse_args()
    try:
        if not a.cmd: return serve(a) if a.serve else update(a)
        found = answer(a)
        if a.json: print(json.dumps({"ok": True, **found}, ensure_ascii=False))
        else: show(found)
    except Problem as e:
        if a.cmd and a.json: print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)); sys.exit(1)
        sys.exit(str(e))


if __name__ == "__main__":
    main()
