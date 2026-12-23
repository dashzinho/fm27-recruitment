"""Folder layout:  <root>/{fm27.py, prefs.json, prefs.example.json, app/, data/, output/}"""
import json, os
APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "output")
PREFS = os.path.join(ROOT, "prefs.json")
DEFAULTS = os.path.join(ROOT, "prefs.example.json")
for _d in (DATA, OUT):
    os.makedirs(_d, exist_ok=True)


class Problem(Exception):
    """Something the person has to know or do, already worded for them."""


def read_json(path):
    with open(path, encoding="utf-8") as f: return json.load(f)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f: json.dump(data, f, indent=2, ensure_ascii=False)


def my_prefs():
    if not os.path.exists(PREFS): return {}
    try:
        with open(PREFS, encoding="utf-8-sig") as f: return json.load(f)         # Notepad may put a BOM in front
    except ValueError as e:
        raise Problem(f"prefs.json cannot be read: {e}. Write folders with / instead of \\, put a comma between two settings "
                      "and none after the last, and save it as UTF-8.")


KINDS = {bool: "true or false", int: "a number", float: "a number", str: "text in quotes", dict: "a group in { }"}


def over(base, mine, where="prefs.json"):
    """The settings of `mine` on top of `base`, each of the kind its default has."""
    if not isinstance(mine, dict): raise Problem(f"{where} has to be {KINDS[dict]}, like prefs.example.json.")
    for k, v in mine.items():
        kind = type(base.get(k, v))
        if not isinstance(v, (int, float) if kind in (int, float) else kind) and (v, base[k]) != (None, ""):
            raise Problem(f'"{k}" in {where} has to be {KINDS[kind]}, not {json.dumps(v, ensure_ascii=False)}.')
    if not all(str(n).isdigit() for n in mine.get("preferred_nations", {})):
        raise Problem(f'"preferred_nations" in {where} goes from id to name, like {{"162": "Portugal"}}. The ids are in NATIONS in app/fm27_report.py.')
    merged = {**base, **mine}
    if "moneyball" in mine: merged["moneyball"] = over(base["moneyball"], mine["moneyball"], '"moneyball"')
    return merged


def load_prefs(club=None):
    """prefs.json over the defaults in prefs.example.json; its "clubs" entry for this club goes on top."""
    prefs = over(read_json(DEFAULTS), my_prefs())
    return over(prefs, prefs["clubs"].get(club, {}), f'"clubs" > "{club}"')
