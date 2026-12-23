"""Reads a save with fmsave and keeps the result, one folder per managed club:

    data/save-<club>-<time>/    meta.json and a CSV per table

A read works on a copy of the save, in a data/reading-* folder that only gets its final name when every needed
table is there. A read that fails or is killed therefore leaves the previous one as it was.
"""
import glob, importlib.metadata, json, os, shutil, subprocess, sys, tempfile, time

from paths import DATA, ROOT, Problem, load_prefs, read_json, write_json

SAVE_DIRS = [r"~\Documents\Sports Interactive\Football Manager 27\games",
             r"~\OneDrive\Documents\Sports Interactive\Football Manager 27\games",
             "~/Library/Application Support/Sports Interactive/Football Manager 27/games"]
LAST_ERROR = os.path.join(DATA, "last_error.json")


class UnknownLayout(Problem):
    """This fmsave cannot read the save and never will; a newer one may."""


def newest_save(path=None):
    if path:
        if not os.path.isfile(path): raise Problem(f"There is no save at {path}")
        return path
    mine = load_prefs()["save_dir"]
    dirs = [mine] if mine else SAVE_DIRS
    files = [f for d in dirs for f in glob.glob(os.path.join(os.path.expanduser(d), "*.fm"))
             if "overwrite backup" not in f.lower()]
    if not files and mine:
        raise Problem(f'No .fm save found in {mine}. Correct "save_dir" in prefs.json: the folder with your saves, written with / and not \\.')
    if not files:
        raise Problem("No .fm save found in " + " or ".join(os.path.expanduser(d) for d in dirs) + ". Save your game there, or copy "
                      'prefs.example.json to prefs.json and set "save_dir" in it to the folder with your saves, written with / and not \\.')
    return max(files, key=os.path.getmtime)


def signature(path):
    st = os.stat(path); return f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"


def fmsave_version():
    try: return importlib.metadata.version("fmsave")
    except importlib.metadata.PackageNotFoundError: return None


def upgrade_command():
    if os.path.normcase(sys.prefix) == os.path.normcase(os.path.join(ROOT, ".venv")):
        return "uv run --upgrade-package fmsave fm27.py"
    return f'"{sys.executable}" -m pip install --upgrade fmsave'


def game_running():
    if os.name != "nt": return False
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq fm.exe", "/NH"], capture_output=True, text=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return "fm.exe" in r.stdout.lower()


# ---- what has been read ----
def cached():
    """Every complete read, newest first."""
    metas = [{**read_json(f), "dir": os.path.dirname(f)} for f in glob.glob(os.path.join(DATA, "save-*", "meta.json"))]
    return sorted(metas, key=lambda m: (m["read_at"], m["dir"].rsplit("-", 1)[1]), reverse=True)     # save-<club>-<time>


def read_of(save):
    """The read of exactly this save, or None."""
    sig = signature(save)
    return next((m for m in cached() if m["save"] == sig), None)


def worth_reading_again(meta):
    """A table is missing, and the same save may give it now: fmsave changed, or it was not fmsave's fault."""
    return bool(meta["missing"]) and (meta["may_pass"] or meta["fmsave"] != fmsave_version())


def current():
    """What to answer from: the newest save if it was read, else the last good read marked stale."""
    try: found = read_of(newest_save())
    except Problem: found = None
    if found: return {**found, "stale": False}
    last = cached()
    if not last:
        raise Problem("No save has been read yet. Read yours first: uv run fm27.py (without uv: python fm27.py).")
    return {**last[0], "stale": True}


# ---- reading ----
def _fmsave(build, *args):
    low = {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    nice = [] if os.name == "nt" else ["nice"]                   # the game may be running next to this
    r = subprocess.run([*nice, sys.executable, "-m", "fmsave", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **low)
    if not r.returncode:
        return r.stdout
    said = (r.stderr.strip().splitlines() or ["no message"])[-1].removeprefix("fmsave: error: ")
    if "not a Football Manager save" in said:
        raise Problem(f"{said}. Save again in the game, or read another one: uv run fm27.py --save <path>")
    if r.returncode == 3:                                        # fmsave: not a save it knows, or a check failed
        raise UnknownLayout(f"fmsave {fmsave_version()} cannot read this save (game build {build or 'unknown'}: {said}). "
                            f"The game was probably updated. Try a newer fmsave: {upgrade_command()}")
    raise Problem(f"The save could not be read to the end ({said}). If the game is saving, wait a moment and update again.")


def _read_into(work, save):
    import pandas as pd
    import fm27_moneyball as mb, fm27_recruit as fr
    copy = os.path.join(work, os.path.basename(save))            # fmsave names the file in what it says
    before = signature(save)
    try: shutil.copyfile(save, copy)
    except OSError as e:
        raise Problem(f"The save could not be copied ({e.strerror}). If the game is saving, wait a moment and update again.")
    if signature(save) != before:
        raise Problem("The game was writing the save. Wait a moment and update again.")
    info = json.loads(_fmsave(None, "info", "--json", copy))

    def table(name, scope, columns=None):
        print(f"  reading {name}...", flush=True)
        out = os.path.join(work, name + ".csv")
        try: _fmsave(info["build"], "export", copy, name, scope, *(["--columns", ",".join(columns)] if columns else []), "-o", out)
        except Problem:
            if os.path.exists(out): os.remove(out)               # half a table
            raise
        return out

    clubs = pd.read_csv(table("managed-clubs", "--all"))
    if clubs.empty:
        raise Problem("This save has no managed club (between jobs?), so there is no team to find replacements for.")
    club = {k: None if pd.isna(v) else v for k, v in clubs.to_dict("records")[0].items()}
    table("players", "--all", fr.COLUMNS)
    missing = {}                                                 # the board works without these two, and says so
    try: table("player-match-stats", "--managed-club", ["player_uid", "date", "minutes", "rating"])
    except Problem as e: missing["player-match-stats"] = e
    try:
        stats = table("player-season-stats", "--all", mb.COLUMNS)
        mb.season_totals(pd.read_csv(stats, low_memory=False)).to_csv(stats)
    except Problem as e: missing["player-season-stats"] = e
    os.remove(copy)
    return {"save": before, "save_name": os.path.basename(save), "game_date": info["game_date"], "build": info["build"],
            "fmsave": fmsave_version(), "read_at": time.strftime("%Y-%m-%d %H:%M:%S"), "club_uid": club["club_uid"],
            "club": club["club_short_name"], "manager": club["manager_name"], "balance": club["balance"],
            "scouting_left": club["scouting_budget_remaining"], "missing": {table: str(e) for table, e in missing.items()},
            "may_pass": any(not isinstance(e, UnknownLayout) for e in missing.values())}


def read(save):
    """Read a save into a new folder and drop the older reads of the same club."""
    for old in glob.glob(os.path.join(DATA, "reading-*")):       # left by a read that was killed
        if time.time() - os.path.getmtime(old) > 3600: shutil.rmtree(old, ignore_errors=True)
    work = tempfile.mkdtemp(prefix="reading-", dir=DATA)
    try:
        meta = _read_into(work, save)
        write_json(os.path.join(work, "meta.json"), meta)
        done = os.path.join(DATA, f"save-{meta['club_uid']}-{time.time_ns()}")
        os.rename(work, done)
    except Problem as e:
        write_json(LAST_ERROR, {"at": time.strftime("%Y-%m-%d %H:%M"), "save": os.path.basename(save), "message": str(e)})
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if os.path.exists(LAST_ERROR): os.remove(LAST_ERROR)
    for m in cached():
        if m["club_uid"] == meta["club_uid"] and m["dir"] != done: shutil.rmtree(m["dir"], ignore_errors=True)
    return {**meta, "dir": done}


def last_error():
    return read_json(LAST_ERROR) if os.path.exists(LAST_ERROR) else None
