# FM27 Recruitment Board

Reads your Football Manager 27 save and builds an interactive, offline HTML board: your starting XI on a pitch with 5 replacement targets per position, in two modes.

- **Attributes**: profile similarity to the player being replaced, in-possession / out-of-possession role fit, CA/PA, age and nationality preference.
- **Moneyball**: ranks on this season's stats (per-90 percentiles against players of the same kind of position, shrunk for small samples), stars, age and value. It shows no attributes, but it is not free of hidden information: the stars are the save's hidden CA/PA, and only players within 40 CA of the starter are considered.

Save parsing is done by [fmsave](https://github.com/rhiever/fmsave) (read-only, never modifies the save).

## Run

Get the code: **Code > Download ZIP** on GitHub and unpack it, or `git clone https://github.com/dashzinho/fm27-recruitment`. Open a terminal in that folder (Windows without a terminal: [start.bat](#one-click-mode-update-button)). Save your game once, so there is a save to read.

Needs Python 3.12 or newer. With [uv](https://docs.astral.sh/uv/), which makes the project its own environment (`.venv`) and keeps it up to date:

```
uv run fm27.py --open
```

Without uv: `pip install "fmsave>=0.23" numpy pandas scipy`, then `python fm27.py --open`; write `python` for `uv run` in every command below.

It reads the newest save in the game's `games` folder (Documents on Windows, Application Support on a Mac; set `save_dir` in `prefs.json` for any other place) and builds `output/recruitment_board.html`. Reading a 246 MB save took under two minutes and up to 1.5 GB of memory; it works on a copy and at low priority, so the game can stay open. If the save, the code and your preferences are unchanged it says "Up to date" at once; a change to only the preferences or code rebuilds from what was read before.

Flags: `--force`, `--mode moneyball` (tab shown first), `--save <path>`, `--open`.

**After a game update** fmsave may need a newer version to read your saves. The error then says so, with the command to run: `uv run --upgrade-package fmsave fm27.py`. Until then the last board stays, and answers in the terminal say they are stale.

## Preferences (`prefs.json`)

Copy `prefs.example.json` to `prefs.json` and change what you want; what you leave out keeps its default. Then run it again, or press **Update data**. The defaults suit a rich club: start with `max_value_m`. Write folders with `/`, not `\`. `prefs.json` is not tracked by git.

| Key | Meaning |
|---|---|
| `formation` | 4-2-3-1, 4-3-3, 4-4-2 or 3-5-2 |
| `max_age`, `max_value_m` | candidate filters (age, the game's valuation in EUR millions) |
| `preferred_nations`, `nation_bonus`, `strict_nationality` | nationality preference (ids -> names, e.g. `{"162": "Portugal"}`; ids are in `NATIONS` in `app/fm27_report.py`), ranking bonus or hard filter |
| `oop_weight` | how much out-of-possession role fit counts (0-1) |
| `roles` | per-slot role override, e.g. `{"1": {"ip": "Inverted Wing Back", "oop": "Track Back"}}`. Slots count from 0: goalkeeper, defence, midfield, attack, each from left to right, the striker last. In 4-2-3-1: 0 GK, 1 LB, 2 and 3 CB, 4 RB, 5 and 6 DM, 7 LW, 8 AM, 9 RW, 10 ST |
| `xi_override` | pin your players to the same slots, e.g. `{"0": "Diogo Costa"}` |
| `clubs` | preferences for one club only, for several careers: `{"Club Name": {"formation": "4-3-3", "xi_override": {}}}`, named as `status` and the top of the page name it |
| `moneyball` | minutes thresholds for the stats-based ranking |
| `save_dir` | folder with your saves, if it is not the usual one |

## How it works

- **Starting XI**: inferred, not read: best player per formation slot by CA (natural position first), plus recent form once the squad has 900+ minutes of match history. Pin real players with `xi_override`; a pin that matches nobody in the squad is reported under the pitch.
- **Roles**: in-possession roles and out-of-possession behaviours (Press, Track Back, Screen, Cover, ...) are attribute profiles in `app/fm27_roles.py`. They are approximations of the in-game roles (exact definitions aren't in the save) and are meant to be edited.
- **Each position is ranked on its own**, so one player can be a target for two of them; the page tags him "Also fits".
- **Value** is the game's valuation, not an asking price. A free agent counts as free. A player whose value the save does not hold is left out, and the page says how many were.
- **Moneyball** uses the "overall" row of the current season: league, cup and continental matches, no friendlies or internationals. Leagues the game only simulates in outline store invented numbers (20 passes per 90 for everyone); those minutes count as having no stats. Early in a season, until enough candidates pass 300 minutes, the ranking falls back to stars, age and value. Stars are CA / 40 in half steps.
- **Several careers**: each managed club keeps its own last read. Everything answers from the newest save, or from the last one that could be read, and then says so.

## Layout

```
fm27.py               the one command (board, server, answers in the terminal)
prefs.example.json    the defaults; prefs.json is yours
pyproject.toml        the packages it needs
app/                  reader.py (save -> data/), fm27_recruit.py (players, searches), fm27_report.py (XI, ranking, page),
                      fm27_moneyball.py, fm27_roles.py, server.py, board_template.html
data/                 what was read, one folder per club (git-ignored)
output/               recruitment_board.html (git-ignored, data embedded)
tests/                python -m unittest discover -s tests  (an invented league; no game or save needed)
```

## In the terminal

```
uv run fm27.py status                                  which saves are read, is the newest one, last error
uv run fm27.py squad --attributes                      the first team: positions, minutes, rating, attributes
uv run fm27.py targets --slot LB --max-value 20        the board's ranking for one position
uv run fm27.py similar "Gabri Veiga" --max-age 26
uv run fm27.py search --pos MC --min-ca 120
```

They answer from the last save that was read and never read one themselves. Add `--json` for one line of UTF-8 JSON (`ok`, the in-game date of the data, `stale` when a newer save is waiting, then the rows).

## Caveats

- fmsave reports newer FM27 builds as "unverified (partial coverage)". Attributes, age, contract and value were checked against the in-game profile for one player (36/36 attributes matched); wages can differ slightly from the in-game screen.
- Nation ids are mapped for about 70 countries (`NATIONS` in `app/fm27_report.py`); others show a dash.

## One-click mode (Update button)

Double-click `start.bat` (or run `uv run fm27.py --serve --open`). It serves the page on localhost and shows an **Update data** button in the corner: one click runs the same update flow and reloads the page, so you never need an editor or terminal. If the update fails, the page keeps showing the last board and says why. The server binds to 127.0.0.1 only and the page works read-only if opened directly as a file (the button only appears when served).

## License

Copyright (c) 2026 André Santos. All rights reserved. The code is public for viewing only; see [LICENSE](LICENSE). Contact me for permission to use it.
