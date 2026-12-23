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


def load_prefs(club=None):
    """prefs.json over the defaults in prefs.example.json; its "clubs" entry for this club goes on top."""
    def over(base, mine): return {**base, **mine, "moneyball": {**base["moneyball"], **mine.get("moneyball", {})}}
    prefs = over(read_json(DEFAULTS), read_json(PREFS) if os.path.exists(PREFS) else {})
    return over(prefs, prefs["clubs"].get(club, {}))
