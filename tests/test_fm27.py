"""Run: python -m unittest discover -s tests   (from the project folder; no game, no save and no network needed)"""
import argparse, contextlib, http.client, io, json, os, re, shutil, socket, subprocess, sys, threading, time, unittest, unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import league as lg                                              # noqa: E402  (first: it sets the paths)
import numpy as np, pandas as pd                                 # noqa: E402
import fm27, fm27_moneyball as mb, fm27_recruit as fr, fm27_report as rep, reader, server   # noqa: E402
from paths import Problem, load_prefs, write_json                       # noqa: E402


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as out: f(*a, **k)
    return out.getvalue()


def text(*path):
    with open(os.path.join(*path), encoding="utf-8") as f: return f.read()


def update(*flags): return quiet(fm27.update, fm27.parser().parse_args(flags))


def cli(*args, **env):
    """fm27.py as a script would run it: its output a pipe, on a Windows code page."""
    r = subprocess.run([sys.executable, os.path.join(lg.HOME, "fm27.py"), *args], capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252", **env})
    return r.returncode, r.stdout.decode("utf-8")


def loaded(club=None):
    meta = reader.current()
    return fr.load(meta["dir"]), meta, load_prefs(meta["club"])


class Reading(unittest.TestCase):
    def setUp(self): lg.fresh()

    def test_a_good_read_is_complete_and_current(self):
        update_out = (lg.put_save(), update())[1]
        self.assertIn("Done in", update_out)
        meta = reader.current()
        self.assertEqual((meta["club"], meta["manager"], meta["stale"], meta["missing"]), ("Club 1", "Alex Example", False, {}))
        self.assertEqual([d for d in os.listdir(lg.DATA) if d.startswith("reading-")], [])
        self.assertIn("Up to date", update())

    def test_a_failed_read_keeps_the_old_one_and_says_it_is_old(self):
        for table, code in (("players", 3), ("managed-clubs", 1)):
            with self.subTest(table):
                lg.fresh(); lg.put_save("old.fm", mtime=1_000_000); update()
                before = reader.current()
                lg.put_save("new.fm", mtime=2_000_000); lg.fail({table: [code, "club table framing is invalid"]})
                with self.assertRaises(Problem): update()
                self.assertEqual(reader.current(), {**before, "stale": True})
                self.assertEqual(reader.last_error()["save"], "new.fm")
                self.assertEqual(len(os.listdir(lg.DATA)), 3)          # the old read, state.json, last_error.json

    def test_a_killed_read_is_never_used(self):
        os.makedirs(os.path.join(lg.DATA, "reading-abc"))
        write_json(os.path.join(lg.DATA, "reading-abc", "meta.json"), {"half": True})
        self.assertEqual(reader.cached(), [])

    def test_a_layout_fmsave_does_not_know_is_not_called_a_busy_save(self):
        lg.put_save(); lg.fail({"players": [3, "club table framing is invalid"]})
        with self.assertRaises(Problem) as e: update()
        self.assertIn("(game build 27.9.9+1: club table framing is invalid)", str(e.exception))
        self.assertIn("--upgrade", str(e.exception)); self.assertNotIn("saving", str(e.exception))
        lg.fail({"players": [1, "the save is truncated"]})
        with self.assertRaises(Problem) as e: update()
        self.assertIn("If the game is saving", str(e.exception)); self.assertNotIn("--upgrade", str(e.exception))

    def test_no_save_says_where_it_looked_and_what_to_do(self):
        with self.assertRaisesRegex(Problem, 'No .fm save found in .*saves. Correct "save_dir"'): update()
        self.assertIn("Correct", fm27.status()["no_save"])
        lg.prefs(save_dir=""); usual, reader.SAVE_DIRS = reader.SAVE_DIRS, [lg.SAVES]
        self.addCleanup(setattr, reader, "SAVE_DIRS", usual)
        with self.assertRaises(Problem) as e: update()
        self.assertIn(lg.SAVES, str(e.exception)); self.assertIn("copy prefs.example.json to prefs.json", str(e.exception))

    def test_a_file_that_is_no_save_does_not_ask_for_a_newer_fmsave(self):
        lg.put_save("broken.fm"); lg.fail({"info": [3, "broken.fm is not a Football Manager save"]})
        with self.assertRaises(Problem) as e: update()
        self.assertIn("broken.fm is not a Football Manager save", str(e.exception))
        self.assertIn("--save", str(e.exception)); self.assertNotIn("upgrade", str(e.exception))

    def test_fmsave_sees_the_save_under_its_own_name(self):
        lg.put_save("mine.fm"); seen = []; real = reader._fmsave
        self.addCleanup(setattr, reader, "_fmsave", real)
        reader._fmsave = lambda build, *args: seen.append(args) or real(build, *args)
        update(); self.assertEqual(os.path.basename(seen[0][-1]), "mine.fm")

    def test_a_save_read_from_elsewhere_is_not_called_unread(self):
        path = lg.put_save(); other = os.path.join(lg.DATA, "other.fm"); shutil.move(path, other); update("--save", other)
        self.assertIn("No .fm save found", fm27.answer(fm27.parser().parse_args(["search"]))["stale_note"])

    def test_no_managed_club(self):
        lg.put_save(club=None)
        with self.assertRaisesRegex(Problem, "no managed club"): update()

    def test_without_season_stats_the_board_still_comes(self):
        lg.put_save(); lg.fail({"player-season-stats": [3, "check failed"]})
        self.assertIn("without player-season-stats", update())
        with self.assertRaisesRegex(Problem, "season stats"): rep.targets(*loaded(), "ST", "moneyball", 5)

    def test_a_table_that_failed_is_read_again_when_that_can_help(self):
        for code, version, read_again in ((1, "99.0", True), (3, "99.1", True), (3, "99.0", False)):
            with self.subTest(code=code, version=version):
                lg.fresh(); lg.put_save(); lg.fail({"player-season-stats": [code, "check failed"]}); update()
                self.assertEqual(list(reader.current()["missing"]), ["player-season-stats"])
                lg.fail({}); lg.fmsave_is(version)
                self.assertIn("Done in" if read_again else "Up to date", update())
                self.assertEqual(reader.current()["missing"] == {}, read_again)

    @unittest.mock.patch.object(reader.time, "strftime", lambda *_: "2026-12-01 12:00:00")       # all within one second
    def test_two_careers_are_kept_apart(self):
        lg.put_save("a.fm", mtime=1_000_000); update()
        lg.put_save("b.fm", club=2, mtime=2_000_000); update()
        self.assertEqual({m["club"] for m in reader.cached()}, {"Club 1", "Club 2"})
        self.assertEqual(reader.current()["club"], "Club 2")
        lg.put_save("a.fm", mtime=3_000_000); update()                 # the first career goes on: its older read goes
        self.assertEqual([m["club"] for m in reader.cached()], ["Club 1", "Club 2"])

    def test_an_old_fmsave_is_refused_with_the_command_to_run(self):
        lg.put_save(); lg.fmsave_is("0.12.0")
        with self.assertRaisesRegex(Problem, r"0\.12\.0 is too old.*uv run fm27\.py"): update()


class Preferences(unittest.TestCase):
    """What a person gets wrong in prefs.json is said in words, with what to write instead."""
    def setUp(self): lg.fresh(); lg.put_save(); self.addCleanup(lg.prefs)

    def write(self, text, encoding="utf-8"):
        with open(lg.MINE, "w", encoding=encoding) as f: f.write(text)

    def test_a_file_that_is_not_json(self):
        for text, said in ((r'{"save_dir": "C:\Users\me\saves"}', "Write folders with /"), ('{"max_age": 24,}', "none after the last")):
            with self.subTest(text):
                self.write(text)
                with self.assertRaisesRegex(Problem, "prefs.json cannot be read.*" + said): update()

    def test_notepads_byte_order_mark_is_no_problem(self):
        self.write('{"max_age": 24}', "utf-8-sig"); self.assertEqual(load_prefs()["max_age"], 24)

    def test_a_value_of_the_wrong_kind(self):
        for mine, said in (({"max_age": "24"}, '"max_age" in prefs.json has to be a number, not "24"'), ({"max_value_m": None}, "a number, not null"),
                           ({"strict_nationality": "yes"}, "true or false"), ({"moneyball": {"min_minutes": "9"}}, '"min_minutes" in "moneyball"'),
                           ({"preferred_nations": ["Portugal"]}, "a group in"), ({"preferred_nations": {"Portugal": "162"}}, "from id to name"),
                           ({"clubs": {"Club 1": {"max_age": "24"}}}, '"clubs" > "Club 1"'), ([], "prefs.json has to be a group")):
            with self.subTest(mine):
                write_json(lg.MINE, mine)
                with self.assertRaises(Problem) as e: load_prefs("Club 1")
                self.assertIn(said, str(e.exception))

    def test_roles_and_pins_that_name_no_slot_or_role(self):
        for roles, said in (({"LB": {"ip": "Wing Back"}}, "Slots: 0 GK, 1 LB"), ({"11": {"ip": "Wing Back"}}, "Slots: 0 GK, 1 LB"),
                            ({"1": "Wing Back"}, "Slots: 0 GK"), ({"1": {"ip": "Wingback"}}, "no ip role \"Wingback\". Use one of: Goalkeeper"),
                            ({"1": {"ip": ["Wing Back"]}}, "no ip role [\"Wing Back\"]")):
            with self.subTest(roles):
                lg.prefs(roles=roles)
                with self.assertRaises(Problem) as e: update()
                self.assertIn(said, str(e.exception))
        lg.prefs(xi_override={"LB": "Player 102"})
        self.assertIn("not placed (not in this squad, or a slot that does not exist): Player 102. Slots: 0 GK, 1 LB", update())


class SeasonStats(unittest.TestCase):
    def totals(self, *rows): return mb.season_totals(pd.DataFrame(rows, columns=mb.COLUMNS))

    def test_friendlies_and_parts_are_not_added_to_the_total(self):
        t = self.totals(lg.season_row(1, 900, goals_per_90=0.5), lg.season_row(1, 800, "league"), lg.season_row(1, 300, "non_competitive", goals_per_90=3.0))
        self.assertEqual((t.minutes[1], t.goals_per_90[1]), (900, 0.5))

    def test_two_clubs_are_weighted_by_minutes(self):
        t = self.totals(lg.season_row(1, 900, goals_per_90=1.0), lg.season_row(1, 300, goals_per_90=0.2))
        self.assertEqual((t.minutes[1], t.goals_per_90[1]), (1200, 0.8))

    def test_missing_stays_missing(self):
        self.assertTrue(np.isnan(self.totals(lg.season_row(1, headers_won_per_90=None)).headers_won_per_90[1]))

    def test_the_invented_numbers_of_an_outline_league_are_not_stats(self):
        t = self.totals(lg.season_row(1, 2000, possession_won=0, interceptions_per_90=0, average_rating=7.6))
        self.assertEqual(t.minutes[1], 2000)
        self.assertTrue(t[mb.RATES].loc[1].isna().all())

    def test_outline_minutes_do_not_make_a_small_sample_bigger(self):
        g, rows = mb.POS_GROUP["stc"], [lg.season_row(i) for i in range(30)]
        real = lg.season_row(99, 90, **{c: 5 for c in mb.RATES})
        groups = pd.DataFrame({"uid": [*range(30), 99], "group": g})
        alone = self.totals(*rows, real)
        moved = self.totals(*rows, real, lg.season_row(99, 2000, possession_won=0))
        self.assertEqual((moved.minutes[99], moved.minutes_with_stats[99]), (2090, 90))
        pd.testing.assert_frame_equal(mb.score_group(moved, groups, g, 900, 900), mb.score_group(alone, groups, g, 900, 900))

    def test_a_full_back_is_not_ranked_among_centre_backs(self):
        rows = [lg.season_row(i, headers_won_per_90=8.0 if i < 30 else 1.0 + i / 1000) for i in range(60)]
        groups = pd.DataFrame({"uid": range(60), "group": [mb.POS_GROUP["dc"]] * 30 + [mb.POS_GROUP["dl"]] * 30})
        self.assertNotIn("headers_won_per_90", [m[0] for m in mb.METRICS[mb.POS_GROUP["dl"]]])
        backs = mb.score_group(self.totals(*rows), groups, mb.POS_GROUP["dl"], 900, 900)
        self.assertAlmostEqual(backs.loc[30:, "prod"].mean(), 50, delta=1)            # average among his own kind

    def test_percentiles(self):
        rows = [lg.season_row(i, 900, average_rating=6 + i / 100) for i in range(21)] + [lg.season_row(99, 900, average_rating=None)]
        g = mb.POS_GROUP["stc"]
        s = mb.score_group(self.totals(*rows), pd.DataFrame({"uid": range(21), "group": g}), g, 900, 900)
        self.assertEqual(s.pct_average_rating[10], 50); self.assertAlmostEqual(s.pct_average_rating[20], 100 * 20.5 / 21)
        self.assertTrue(np.isnan(s.pct_average_rating[99]))


class Ranking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lg.fresh()
        extra = [lg.player(9001, "stc", 138, None, club_name=None, club_short_name=None, transfer_value=None, name="Zoë Łukić", age=21),
                 lg.player(9002, "stc", 138, 3, transfer_value=None, name="No Price", age=21),
                 lg.player(9003, "stc", 139, 3, name="</script><b>x", age=21, transfer_value=1_000_000),
                 lg.player(9004, "stc", 131, 3, name="Second Passport", age=21, second_nation_ids="50;77")]
        lg.put_save(players=lg.league(60) + extra); update()
        cls.df, cls.meta, cls.prefs = loaded()

    def names(self, prefs=None, label="ST", mode="attributes", top=500):
        return [t["name"] for t in rep.targets(self.df, self.meta, {**self.prefs, **(prefs or {})}, label, mode, top)["slots"][0]["targets"]]

    def test_a_free_agent_costs_nothing_and_an_unknown_price_is_counted_not_guessed(self):
        r = rep.targets(self.df, self.meta, {**self.prefs, "max_value_m": 25}, "ST", "attributes", 500)["slots"][0]
        found = {t["name"]: t for t in r["targets"]}
        self.assertEqual((found["Zoë Łukić"]["club"], found["Zoë Łukić"]["valued_at_m"]), ("Free agent", 0.0))
        self.assertNotIn("No Price", found); self.assertEqual(r["left_out_no_price"], 1)
        a = fm27.parser().parse_args(["search", "--free-only", "--max-value", "5"])
        self.assertEqual([p["name"] for p in fr.search(self.df, a)["players"]], ["Zoë Łukić"])

    def test_the_nation_bonus_counts_before_the_cut(self):
        last = self.names()[-1]
        nation = {str(self.df[self.df.name == last].iloc[0].nation_id): "His"}
        self.assertNotEqual(self.names({"preferred_nations": nation, "nation_bonus": 500})[-1], last)
        self.assertEqual(self.names({"preferred_nations": {"77": "Second"}, "nation_bonus": 500})[0], "Second Passport")
        self.assertEqual(self.names({"preferred_nations": {"77": "Second"}, "strict_nationality": True}), ["Second Passport"])

    def test_both_centre_backs_get_the_best_candidates(self):
        prefs = {**self.prefs, "roles": {"2": {"ip": "Central Defender", "oop": "Cover"}, "3": {"ip": "Central Defender", "oop": "Cover"}}}
        one, two = rep.targets(self.df, self.meta, prefs, "cb", "attributes", 500)["slots"]
        self.assertGreater(len({t["name"] for t in one["targets"][:5]} & {t["name"] for t in two["targets"][:30]}), 0)
        self.assertNotIn(one["starter"]["name"], [t["name"] for t in two["targets"]])

    def test_a_pin_from_another_career_is_reported(self):
        prefs = load_prefs(); prefs["xi_override"] = {"10": "Player 119", "0": "Somebody Else"}
        team = rep.lineup(self.df, self.meta, prefs)
        self.assertEqual(team["slots"][10]["starter"]["name"], "Player 119"); self.assertIn("Somebody Else", team["basis"])

    def test_preferences_of_one_club(self):
        lg.prefs(formation="4-4-2", clubs={"Club 2": {"formation": "3-5-2", "moneyball": {"min_minutes": 500}}},
                 moneyball={"min_minutes": 700, "shrink_k": 400}); self.addCleanup(lg.prefs)
        one, two = load_prefs("Club 1"), load_prefs("Club 2")
        self.assertEqual((one["formation"], two["formation"]), ("4-4-2", "3-5-2"))
        self.assertEqual((one["moneyball"]["min_minutes"], two["moneyball"]["min_minutes"]), (700, 500))
        self.assertEqual((two["moneyball"]["shrink_k"], two["moneyball"]["min_minutes_small"]), (400, 300))   # his own, then the default

    def test_moneyball_ranks_on_this_seasons_stats(self):
        r = rep.targets(self.df, self.meta, self.prefs, "ST", "moneyball", 5)
        self.assertTrue(r["slots"][0]["ranked_on_stats"]); self.assertIn("hidden", r["ability_note"])
        self.assertEqual(r["slots"][0]["targets"][0]["minutes_with_stats"], 1800)

    def test_moneyball_ignores_the_production_of_a_few_real_minutes(self):
        uid = int(self.df[self.df.name == self.names(mode="moneyball")[0]].iloc[0].uid)
        season = [lg.season_row(p["uid"]) for p in lg.league(60) if p["uid"] != uid]
        season += [lg.season_row(uid, 90, **{c: 5 for c in mb.RATES}), lg.season_row(uid, 2000, possession_won=0)]
        season = mb.season_totals(pd.DataFrame(season, columns=mb.COLUMNS))
        striker = rep.lineup(self.df, self.meta, self.prefs)["slots"][10]
        pool, _ = rep.money_candidates(self.df, striker, self.prefs, [], self.meta["club_uid"], season, rep.score_season(self.df, season, self.prefs))
        him = pool[pool.uid == uid].iloc[0]
        self.assertEqual((him.minutes_with_stats, him.has_stats), (90, False))

    def page(self, prefs, js, kept=None, mode="attributes", **meta):
        """Runs js after the page's own script, up to where it draws; kept: what the browser kept from an earlier visit."""
        data = rep.page_data(self.df, {**self.meta, **meta}, prefs, fr.load_season(self.meta["dir"]), mode)
        script = next(s for s in re.findall(r"<script>(.*?)</script>", text(lg.HOME, "app", "board_template.html"), re.S) if "function rank" in s)
        script = script[:script.index("/* ---------- render ---------- */")]
        page = """const kept = %s, document = {getElementById: () => ({textContent: %s})};
            const localStorage = {getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; }, removeItem: k => { delete kept[k]; }};\n""" % (
            json.dumps(kept or {}), json.dumps(json.dumps(data)))
        r = subprocess.run(["node", "-"], input=page + script + "\nconsole.log(JSON.stringify(%s))" % js, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[:800])
        return json.loads(r.stdout), data

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_was_set_on_the_page_gives_way_to_changed_preferences(self):
        kept, _ = self.page(self.prefs, "(S.age = 20, S.roles = {1: {ip: 'Full Back'}}, S.mode = 'money', save(), kept)")
        seen = "[S.age, S.mode, Object.keys(S.roles).length]"
        self.assertEqual(self.page(self.prefs, seen, kept)[0], [20, "money", 1])
        self.assertEqual(self.page({**self.prefs, "max_age": 30}, seen, kept)[0], [30, "money", 1])               # the rest stays
        self.assertEqual(self.page({**self.prefs, "formation": "4-4-2"}, seen, kept)[0], [20, "money", 0])
        self.assertEqual(self.page(self.prefs, seen, kept, mode="moneyball")[0], [20, "money", 1])
        both, _ = self.page(self.prefs, "(S.age = 22, save(), kept)", kept, club="Another")
        self.assertEqual(self.page(self.prefs, seen, both, club="Another")[0], [22, "attr", 0])
        self.assertEqual(self.page(self.prefs, seen, both)[0], [20, "money", 1])                 # the first career keeps its own

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_an_older_page_kept_is_taken_over_once(self):
        old = {"fm27board2": json.dumps({"slot": 3, "age": 21, "roles": {"1": {"ip": "Full Back"}}})}
        self.assertEqual(self.page(self.prefs, "[S.age, S.slot, S.roles[1].ip, (save(), Object.keys(kept))]", old)[0], [21, 0, "Full Back", ["fm27board2 Club 1"]])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_club_in_debt(self):
        self.assertEqual(self.page(self.prefs, "[money(-3.2), money(-0.4), money(0.4)]")[0], ["-€3.2M", "-€400K", "€400K"])

    def test_the_moneyball_tab_does_not_restyle_the_whole_page(self):
        """body gets the class "money"; a rule for ".money span" would then reach every span: stars, tags, the Update button."""
        self.assertNotRegex(text(lg.HOME, "app", "board_template.html"), r"(?m)^\.money ")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_page_ranks_like_the_command_line(self):
        """The page's own script, run on the page's own data, with the preferences it opens with."""
        prefs = {**self.prefs, "preferred_nations": {"3": "Three"}, "oop_weight": 0.3}
        for mode, page_mode in (("attributes", "attr"), ("moneyball", "money")):
            (shown_mode, shown), data = self.page(prefs, "[S.mode, D.slots.map(s => rank(s).map(c => [c.name, score(s, c, roleOf(s))]))]", mode=mode)
            self.assertEqual(shown_mode, page_mode)
            labels = [s["label"] for s in data["slots"]]
            for label in dict.fromkeys(labels):
                cli_slots = rep.targets(self.df, self.meta, prefs, label, mode, 5)["slots"]
                for ours, theirs in zip(cli_slots, [n for n, l in zip(shown, labels) if l == label], strict=True):
                    self.assertEqual([t["name"] for t in ours["targets"]], [name for name, _ in theirs])
                    for t, (_, points) in zip(ours["targets"], theirs): self.assertAlmostEqual(t["score"], points, delta=0.6)

    def test_a_name_cannot_end_the_data_script(self):
        html = text(lg.HOME, "output", "recruitment_board.html")
        data = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)[1]
        self.assertIn("</script><b>x", [c["name"] for c in json.loads(data)["slots"][10]["cands"]])


class CommandLine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lg.fresh(); lg.put_save(players=[{**p, "name": f"Łukić {p['uid']}"} for p in lg.league()]); update()

    def test_every_answer_carries_its_age_and_prints_both_ways(self):
        for args, rows in ((["squad"], 20), (["squad", "--club", "Club 2", "--attributes"], 20), (["similar", "Łukić 101"], None),
                           (["search", "--pos", "MC", "--top", "3"], 3), (["targets", "--slot", "DM", "--max-value", "20"], None),
                           (["targets", "--slot", "LB", "--mode", "moneyball"], None)):
            with self.subTest(args):
                found = fm27.answer(fm27.parser().parse_args(args))
                self.assertEqual((found["club"], found["game_date"], found["stale"]), ("Club 1", "2026-12-01", False))
                people = found["players"] if "players" in found else [t for s in found["slots"] for t in s["targets"]]
                self.assertIn(people[0]["name"], quiet(fm27.show, json.loads(json.dumps(found))))
                if rows: self.assertEqual(len(people), rows)

    def test_a_name_gets_through_a_windows_pipe(self):
        code, out = cli("search", "--json"); found = json.loads(out)
        self.assertEqual((code, found["ok"]), (0, True)); self.assertTrue(found["players"][0]["name"].startswith("Łukić"))
        self.assertIn("Łukić", cli("search")[1])

    def test_a_problem_is_json_too(self):
        code, out = cli("targets", "--slot", "XX", "--json")
        self.assertEqual((code, json.loads(out)["ok"]), (1, False)); self.assertIn("Positions: GK, LB", json.loads(out)["error"])

    def test_a_wrong_word_or_an_empty_answer_says_what_to_change(self):
        for args, said in ((["similar", "Lukic"], "accents included"), (["squad", "--club", "Nowhere"], "accents included"),
                           (["search", "--expiring-by", "June"], "a date like 2027-06-30"), (["search", "--expiring-by", "2027-W26-3"], "a date like 2027-06-30")):
            with self.subTest(args), self.assertRaisesRegex(Problem, said): fm27.answer(fm27.parser().parse_args(args))
        self.assertIn("nobody: No player fits. Allow a higher age", cli("targets", "--slot", "ST", "--max-age", "15")[1])
        lg.prefs(strict_nationality=True); self.addCleanup(lg.prefs)
        self.assertIn("set strict_nationality to false", cli("targets", "--slot", "ST")[1])

    def test_status(self):
        found = json.loads(cli("status", "--json")[1])
        self.assertEqual((found["reads"][0]["club"], found["newest_save_read"], found["last_read_error"]), ("Club 1", True, None))

    def test_the_manager_comes_from_the_save(self):
        html = text(lg.HOME, "output", "recruitment_board.html")
        self.assertIn("Alex Example", html)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lg.fresh()
        cls.page = os.path.join(lg.HOME, "output", "recruitment_board.html")
        with open(cls.page, "w") as f: f.write("the last board")
        with socket.socket() as s: s.bind(("127.0.0.1", 0)); cls.port = s.getsockname()[1]
        with contextlib.redirect_stdout(io.StringIO()):
            threading.Thread(target=server.serve, args=(lg.HOME, cls.page, [sys.executable, "-c", "print('ran')"], cls.port, False, "fmsave is too old"), daemon=True).start()
            for _ in range(50):
                try: socket.create_connection(("127.0.0.1", cls.port)).close(); break
                except OSError: time.sleep(0.1)

    def ask(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, headers=headers); r = c.getresponse(); return r.status, r.read().decode()

    def test_a_failed_update_still_shows_the_last_board_and_why(self):
        self.assertEqual(self.ask("GET", "/"), (200, "the last board"))
        s = json.loads(self.ask("GET", "/api/status")[1])
        self.assertEqual((s["ok"], s["message"]), (False, "fmsave is too old"))

    def test_a_port_in_use_is_left_alone(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            threading.Thread(target=server.serve, args=(lg.HOME, self.page, [], self.port, False), daemon=True).start()
            for _ in range(50):
                if "Serving" in out.getvalue(): break
                time.sleep(0.1)
        self.assertIn("Serving", out.getvalue()); self.assertNotIn(f"127.0.0.1:{self.port}/", out.getvalue())

    def test_other_sites_are_refused(self):
        self.assertEqual(self.ask("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/refresh")[0], 403)
        self.assertEqual(self.ask("POST", "/api/refresh", **{"Host": "evil.example", "X-Requested-With": "update-button"})[0], 403)


if __name__ == "__main__":
    unittest.main()
