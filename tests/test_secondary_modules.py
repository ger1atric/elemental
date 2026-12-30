"""Targeted unit tests for secondary pure/low-dependency addon modules."""

from __future__ import annotations

import datetime
import pathlib
import sys

import pytest

from tests.helpers import load_addon_module, make_fake_col


class TestLowPower:
    def test_on_motion_blur_and_into(self):
        lp = load_addon_module("lowpower")
        lp.setup(lambda: {"low_power": True, "glass_blur": 20, "animations": "on"})
        assert lp.on() is True
        assert lp.motion({"low_power": True, "animations": "on"}) == "off"
        assert lp.motion({"low_power": False, "animations": "on"}) == "on"
        assert lp.glass_blur({"glass_blur": 99}) == lp.GLASS_BLUR_MAX
        assert lp.glass_blur({"glass_blur": -5}) == 0
        assert lp.blur_css(0) == ""
        assert "blur(10px)" in lp.blur_css(10)

        html = "<html><head><title>Hi</title></head><body>ok</body></html>"
        out = lp.into(html)
        assert lp.CSS in out
        assert out.index("<style>") < out.index("</head>")

        lp.setup(lambda: {"low_power": False})
        assert lp.into(html) == html


class TestSky:
    def test_sun_midlat_and_polar_extremes(self):
        sky = load_addon_module("sky")
        rise, sett = sky.sun(datetime.date(2026, 6, 21), 40.0, 0.0)
        assert rise < sett
        assert 12 * 3600 < sett - rise < 17 * 3600

        # Polar summer and winter are clamped between 2 and 22 hours.
        r_sum, s_sum = sky.sun(datetime.date(2026, 6, 21), 80.0, 0.0)
        assert s_sum - r_sum == pytest.approx(22 * 3600, abs=1.0)
        r_win, s_win = sky.sun(datetime.date(2026, 12, 21), 80.0, 0.0)
        assert s_win - r_win == pytest.approx(2 * 3600, abs=1.0)

    def test_schedule_scenes_and_now_wrap(self):
        sky = load_addon_module("sky")
        frames = [
            ("dawn.jpg", "rise", -0.5),
            ("day.jpg", "day", 0.5),
            ("dusk.jpg", "set", 0.5),
            ("night.jpg", "night", 0.5),
        ]
        now_ts = datetime.datetime(2026, 5, 1, 23, 50).timestamp()
        sched = sky.schedule(frames, now_ts, (40.0, 0.0))
        assert [t for t, _ in sched] == sorted(t for t, _ in sched)

        sc = sky.scenes(frames)
        assert len(sc) == 4
        assert set(sc) <= {"dawn.jpg", "day.jpg", "dusk.jpg", "night.jpg"}

        a, b, frac = sky.now(frames, places={"UTC": (40.0, 0.0)}, at=now_ts, name="UTC")
        assert isinstance(a, str) and isinstance(b, str)
        assert 0.0 <= frac <= 1.0


class TestExamPlan:
    def test_clean_link_and_lead(self):
        ep = load_addon_module("exam_plan")
        assert ep.clean_link({"tag": "::Topic::"}) == {"tag": "Topic"}
        assert ep.clean_link({"deck": "42"}) == {"deck": 42}
        assert ep.clean_link({"deck": 0}) is None
        assert ep.clean_link("bad") is None
        assert ep.clean_lead(0) == 1
        assert ep.clean_lead(999) == 365
        assert ep.clean_lead("bad") == ep.LEAD

    def test_plan_and_pace(self):
        ep = load_addon_module("exam_plan")
        today = datetime.date(2026, 5, 1)
        exam = datetime.date(2026, 5, 21)

        assert ep.plan({"new": 0, "today": 0}, today, exam, 7) is None
        assert ep.plan({"new": 10, "today": 0}, exam, exam, 7) is None

        p = ep.plan({"new": 100, "today": 0}, today, exam, 7)
        assert p is not None and p["per"] > 0 and p["left"] == p["per"]

        pc = ep.pace({"week": 70, "last6": 60, "today": 10, "new": 70}, today)
        assert pc["week"] == 70
        assert pc["end"] is not None

        assert ep.pace({"week": 0, "last6": 0, "today": 0, "new": 10}, today)["end"] is None

    def test_left_today_and_recall(self, tmp_path: pathlib.Path):
        ep = load_addon_module("exam_plan")
        cutoff = 1_700_086_400
        col = make_fake_col(tmp_path, filename="exam.anki2", day_cutoff=cutoff)
        col.decks.name_if_exists = lambda did: col.decks.name(did) or None
        col.decks.deck_and_child_ids = lambda did: [did]
        try:
            col.conn.execute("INSERT INTO notes (id, guid, mid, mod, tags) VALUES (1, 'g1', 1, 0, ' med::cardio ')")
            col.conn.execute("INSERT INTO cards (id, nid, did, type, queue) VALUES (1, 1, 1, 0, 0)")
            col.conn.execute("INSERT INTO cards (id, nid, did, type, queue) VALUES (2, 1, 1, 2, 2)")
            t_ms = (cutoff - 86400) * 1000 + 5000
            col.conn.execute(
                "INSERT INTO revlog (id, cid, ease, ivl, lastIvl, factor, time, type) VALUES (?, 2, 3, 10, 5, 2500, 4000, 1)",
                (t_ms,),
            )
            col.conn.commit()

            today = datetime.date(2026, 5, 1)
            exam = datetime.date(2026, 5, 2)
            left, done = ep.left_today(col, [{"link": {"deck": 1}, "lead": 7}], today, exam)
            assert left == 1 and done == 1

            rec = ep.recall(col, {"deck": 1})
            assert rec is not None and rec["recall"] == pytest.approx(1.0)
        finally:
            col.close()

    def test_deck_tree_helpers(self):
        ep = load_addon_module("exam_plan")
        assert ep.deck_ancestors("A::B::C") == ["A::B", "A"]
        assert ep.deck_ancestors("A") == []
        assert ep.tree_ancestors("A::B::C") == ["A::B", "A"]
        assert ep.tree_ancestors("A") == []
        assert ep.tree_ancestors("") == []

        decks = [(1, "A"), (2, "A::B"), (3, "A::B::C"), (4, "Standalone")]
        assert ep.deck_parents(decks) == {"A", "A::B"}
        assert ep.deck_parents([(1, "A"), (3, "A::B::C")]) == {"A"}
        assert ep.deck_parents([]) == set()

        assert ep.tree_parents(["A", "A::B", "A::B::C", "Standalone"]) == {"A", "A::B"}
        assert ep.tree_parents(["A", "A::B::C"]) == {"A"}
        assert ep.tree_parents([]) == set()

        assert ep.tree_descendant_counts(["A", "A::B", "A::B::C", "Standalone"]) == {"A": 2, "A::B": 1}
        assert ep.tree_descendant_counts(["A", "A::B::C"]) == {"A": 1}
        assert ep.tree_descendant_counts([]) == {}

        assert ep.visible_decks(decks, set()) == decks
        assert ep.visible_decks(decks, {"A"}) == [(1, "A"), (4, "Standalone")]
        assert ep.visible_decks(decks, {"A::B"}) == [(1, "A"), (2, "A::B"), (4, "Standalone")]
        assert ep.visible_decks(decks, set()) == decks

        tags = ["med", "med::cardio", "med::cardio::ecg", "surg", "surg::ortho"]
        assert ep.visible_tags(tags, set()) == tags
        assert ep.visible_tags(tags, {"med"}) == ["med", "surg", "surg::ortho"]
        assert ep.visible_tags(tags, {"med::cardio"}) == ["med", "med::cardio", "surg", "surg::ortho"]
        assert ep.visible_tags(["med", "med::cardio::ecg"], {"med"}) == ["med"]
        assert ep.visible_tags(["med", "med::cardio::ecg"], {"med::cardio"}) == ["med"]
        assert ep.visible_tags([], {"med"}) == []
        assert ep.visible_tags([], set()) == []

        tree = [(1, "A"), (2, "A::B"), (3, "A::B::C"), (4, "D"), (5, "D::E")]
        collapsed = set(ep.deck_parents(tree)) - set(ep.deck_ancestors("A::B::C"))
        assert collapsed == {"D"}
        assert ep.visible_decks(tree, collapsed) == [(1, "A"), (2, "A::B"), (3, "A::B::C"), (4, "D")]


class TestForecastCheckAndBand:
    def test_forecast_check_summary_and_stats(self):
        fc = load_addon_module("forecast_check")
        assert fc._summary([]) is None
        assert fc._summary([(10, 0)]) is None
        s = fc._summary([(90, 100), (110, 100), (100, 100)])
        assert s["n"] == 3
        assert s["miss"] == pytest.approx(0.1)
        assert s["within10"] == pytest.approx(1.0)

        days = [
            {"new": 0, "pred": 100, "actual": 100, "saved": 95},
            {"new": 5, "pred": 110, "actual": 100, "saved": None},
        ]
        st = fc.stats(days)
        assert st["rebuilt"]["plain"]["n"] == 1
        assert st["rebuilt"]["new"]["n"] == 1
        assert st["saved"]["plain"]["n"] == 1
        assert st["saved"]["new"] is None

    def test_forecast_band_helpers_and_log(self, monkeypatch, tmp_path: pathlib.Path):
        fb = load_addon_module("forecast_band")
        monkeypatch.setattr(fb, "LOG_PATH", str(tmp_path / "forecast_log.json"))

        assert fb.clean_days([5, 0, 5, 9, -1]) == [0, 5]
        assert fb.clean_days("bad") == list(fb.ALL_DAYS)
        assert fb.days_label(list(range(7))) == "every day"
        assert fb.scope_key([3, 1, 2]) == "1,2,3"
        assert fb.scope_key(None) == "all"

        assert fb.spread_backlog([10, 0, 0], backlog=10, rate=0.5) == pytest.approx([5.0, 2.5, 1.25])
        assert fb.add_learning([10, 0, 0], [2.0, 1.0]) == [20.0, 10.0, 0.0]

        today = datetime.date(2026, 5, 1)
        fb.log_forecast("all", today, [999, 10, 20, 30])
        loaded = fb._load_log()
        assert loaded["scopes"]["all"][today.isoformat()] == [10, 20, 30]


class TestFocusLogAndMoments:
    def test_focus_log_write_and_read(self, monkeypatch, tmp_path: pathlib.Path):
        fl = load_addon_module("focus_log")
        monkeypatch.setattr(fl, "_dir", str(tmp_path / "uf"))
        monkeypatch.setattr(fl, "_today", [])
        db_path = str(tmp_path / "uf" / "focus_log_test.sqlite")
        (tmp_path / "uf").mkdir(parents=True, exist_ok=True)
        fl._write(db_path, (42, 1000, 3.5, 2.0, 0.0, 0))
        fl._today.append((42, 1000, 3.5, 2.0, 0.0, 0))
        idx = fl.today_index()
        assert 42 in idx and idx[42][0][1] == 3.5

    def test_moments_milestone_and_persistence(self, monkeypatch, tmp_path: pathlib.Path):
        mm = load_addon_module("moments")
        monkeypatch.setattr(mm, "_STATE", str(tmp_path / "moments.json"))
        monkeypatch.setattr(mm, "_state", None)
        assert mm.milestone(365) == "year"
        assert mm.milestone(500) == "500"
        assert mm.milestone(100) == "100"
        assert mm.milestone(3) is None

        assert mm.played("done", "2026-05-01") is False
        mm.mark("done", "2026-05-01")
        assert mm.played("done", "2026-05-01") is True
        assert "365" in mm.milestone_label(365) or "year" in mm.milestone_label(365)


class TestPomodoro:
    def test_formatting_and_state_machine(self, monkeypatch):
        pm = load_addon_module("pomodoro")
        pm.setup(lambda: {"pomo_enabled": True, "review_pill_enabled": True, "pomo_focus_min": 25, "pomo_break_min": 5, "pomo_long_min": 15, "pomo_long_every": 4})
        assert pm.mmss(125) == "2:05"
        assert pm.mmss(-3) == "0:00"
        assert pm.fmt_focused(3600 + 300) == "1h 05m"
        assert pm.fmt_focused(600) == "10m"

        pm.stop()
        assert pm.state()["phase"] == "off"
        pm.start()
        assert pm.state()["phase"] == "idle"
        pm._start_block()
        assert pm.state()["phase"] == "focus"
        pm.start_break(chime=False)
        assert pm.state()["phase"] == "brk"
        pm.end_break()
        assert pm.state()["phase"] in ("focus", "over")


class TestGreetingsAndTouch:
    def test_greetings_history_and_hour(self):
        gr = load_addon_module("greetings")
        today = datetime.date(2026, 5, 1)
        facts = {
            "on": today.isoformat(),
            "first": "2024-01-01",
            "days": 300,
            "known": 2000,
            "known_year": 1000,
            "best": ["2025-10-01", 500],
            "hours": 100,
            "new_month": 250,
            "good": 5000,
        }
        hist = gr.history(facts, today, studied_yesterday=True)
        assert "known" in hist and "best" in hist and "hours" in hist
        assert all(isinstance(v, str) and v for v in hist.values())

        late = gr._hour(datetime.datetime(2026, 5, 1, 23, 30), today, sunrise=None)
        assert late and late[0][0] == "late"
        noon = gr._hour(datetime.datetime(2026, 5, 1, 12, 0), today, sunrise=None)
        assert noon == []

    def test_touch_phone_detection(self, monkeypatch):
        tc = load_addon_module("touch")
        monkeypatch.setattr(sys, "platform", "win32")
        assert tc.phone() is False
        monkeypatch.setattr(sys, "platform", "ios")
        assert tc.phone() is True
        monkeypatch.setattr(sys, "platform", "android")
        assert tc.phone() is True


class TestDeviceSyncPureHelpers:
    def test_kind_items_of_fits_and_put(self):
        ds = load_addon_module("device_sync")
        defaults = {"cell_size": 12, "heatmap_theme": "classic", "enable_glass": True}

        assert ds.kind("note/2026-05-01") == ds.RECORDS
        assert ds.kind("set/heatmap_theme") == ds.THEME
        assert ds.kind("set/cell_size") == ds.SETTINGS

        raw = {
            "daily_notes": {"2026-05-01": "hello"},
            "exam_days": {"2026-06-01": [{"label": "Midterm", "color": "#e74c3c"}]},
            "tag_colors": {"med": "#112233"},
            "heatmap_theme": "ocean",
            "cell_size": 14,  # local -> excluded
        }
        items = ds.items_of(raw, defaults, {ds.RECORDS, ds.SETTINGS, ds.THEME})
        assert items["note/2026-05-01"] == "hello"
        assert "exam/2026-06-01/Midterm" in items
        assert items["tag/med"] == "#112233"
        assert items["set/heatmap_theme"] == "ocean"
        assert "set/cell_size" not in items

        assert ds.fits("note/2026-05-01", "hi", defaults) is True
        assert ds.fits("note/bad-date", "hi", defaults) is False
        assert ds.fits("set/enable_glass", False, defaults) is True
        assert ds.fits("set/enable_glass", "yes", defaults) is False
        assert ds.fits("tag/med", "#fff", defaults) is True
        assert ds.fits("tag/med", "nothex", defaults) is False

        updated = ds.put(raw, {"note/2026-05-01": "updated", "tag/med": None, "set/heatmap_theme": "nord"})
        assert updated["daily_notes"]["2026-05-01"] == "updated"
        assert "med" not in updated.get("tag_colors", {})
        assert updated["heatmap_theme"] == "nord"

    def test_newer_merge_changed_join_valid_and_to_apply(self):
        ds = load_addon_module("device_sync")
        defaults = {"heatmap_theme": "classic", "enable_glass": True}

        # Commutative newer() and note conflict preservation on join.
        a = [10, "note A", "dev1"]
        b = [12, "note B", "dev2"]
        m1 = ds.newer("note/2026-05-01", a, b)
        m2 = ds.newer("note/2026-05-01", b, a)
        assert m1 == m2
        assert "note A" in m1[1] and "note B" in m1[1]

        # seen/ merges as sorted union.
        s = ds.newer("seen/all/2026-05-01", [1, ["a", "b"]], [2, ["b", "c"]])
        assert s == [2, ["a", "b", "c"]]

        merged = ds.merge({"note/2026-05-01": [1, "old"]}, {"note/2026-05-01": [5, "new"]})
        assert merged["note/2026-05-01"] == [5, "new"]

        view, here = ds.changed({}, {}, {"note/2026-05-01": "hi", "set/heatmap_theme": "classic"}, {ds.RECORDS, ds.THEME}, 100, defaults)
        assert view["note/2026-05-01"] == [100, "hi"]
        assert "set/heatmap_theme" not in view  # default value not pushed

        joined = ds.join({"note/2026-05-01": [10, "remote", "d1"]}, {"note/2026-05-01": "local"}, ds.RECORDS, 20, "d2", defaults)
        assert "local" in joined["note/2026-05-01"][1] and "remote" in joined["note/2026-05-01"][1]

        cleaned = ds.valid({"note/2026-05-01": [1, "ok"], "bad": "nope", "x/y": [True, "bool-ts"]})
        assert list(cleaned.keys()) == ["note/2026-05-01"]

        todo = ds.to_apply(
            {"note/2026-05-01": [10, "new"], "set/heatmap_theme": [10, "missing_theme"]},
            {"note/2026-05-01": "old"},
            {ds.RECORDS, ds.THEME},
            defaults,
            has_theme=lambda t, s, e: t != "missing_theme",
        )
        assert todo == {"note/2026-05-01": "new"}


class TestLinkPopupLogic:
    """Tests for LinkPopup tree state, toggling, search, and selection."""

    @staticmethod
    def _make_popup(
        monkeypatch,
        decks,
        tags,
        *,
        current=None,
        collapsed_decks=None,
        collapsed_tags=None,
        all_decks=False,
    ):
        ew = load_addon_module("exam_window")
        ep = load_addon_module("exam_plan")

        class FakeItem:
            def __init__(self, text=""):
                self._text = text
                self._data = {}
                self._flags = None
                self._tooltip = ""

            def data(self, role=0):
                return self._text if role == 0 else self._data.get(role)

            def setData(self, role, value):
                self._data[role] = value

            def setFlags(self, flags):
                self._flags = flags

            def setToolTip(self, tip):
                self._tooltip = tip

        class FakeScrollBar:
            def __init__(self):
                self._value = 0
                self._max = 100

            def value(self):
                return self._value

            def setValue(self, val):
                self._value = val

            def maximum(self):
                return self._max

        class FakeList:
            def __init__(self):
                self._items = []
                self._row = -1
                self._sb = FakeScrollBar()

            def clear(self):
                self._items.clear()
                self._row = -1

            def addItem(self, it):
                self._items.append(it)

            def count(self):
                return len(self._items)

            def item(self, idx):
                return self._items[idx]

            def currentRow(self):
                return self._row

            def setCurrentRow(self, row):
                self._row = row

            def verticalScrollBar(self):
                return self._sb

            def scrollToTop(self):
                self._sb.setValue(0)

        class FakeFind:
            def __init__(self, text=""):
                self._text = text

            def text(self):
                return self._text

            def setText(self, text):
                self._text = text

        monkeypatch.setattr(ew, "QListWidgetItem", FakeItem)

        popup = ew.LinkPopup.__new__(ew.LinkPopup)
        popup.decks = decks
        popup.tags = tags
        popup._deck_names = [n for _d, n in decks]
        popup._all_decks = all_decks
        popup._deck_counts = ep.tree_descendant_counts(popup._deck_names)
        popup._parents = set(popup._deck_counts)
        popup._collapsed = collapsed_decks if collapsed_decks is not None else set(popup._parents)
        popup._collapsed.intersection_update(popup._parents)
        popup._tag_counts = ep.tree_descendant_counts(tags)
        popup._tag_parents = set(popup._tag_counts)
        popup._collapsed_tags = collapsed_tags if collapsed_tags is not None else set(popup._tag_parents)
        popup._collapsed_tags.intersection_update(popup._tag_parents)
        if isinstance(current, dict) and current.get("deck") is not None:
            cur_name = next((n for did, n in decks if did == current["deck"]), None)
            if cur_name:
                popup._collapsed.difference_update(ep.tree_ancestors(cur_name))
        elif isinstance(current, dict) and "tag" in current:
            popup._collapsed_tags.difference_update(ep.tree_ancestors(current["tag"]))
        popup.find = FakeFind()
        popup.list = FakeList()
        popup.fill("", select_link=current)
        return ew, ep, popup

    @staticmethod
    def _rows(ew, popup):
        return [
            (
                popup.list.item(i).data(),
                popup.list.item(i).data(ew._ROLE_LINK),
                popup.list.item(i).data(ew._ROLE_TREE),
            )
            for i in range(popup.list.count())
        ]

    def test_initial_collapsed_trees_and_descendant_counts(self, monkeypatch):
        decks = [(1, "A"), (2, "A::B"), (3, "A::B::C"), (4, "D")]
        tags = ["Bio", "Bio::Cell", "Bio::Cell::Mito", "Chem"]
        ew, ep, popup = self._make_popup(monkeypatch, decks, tags)

        assert popup._collapsed == {"A", "A::B"}
        assert popup._collapsed_tags == {"Bio", "Bio::Cell"}
        assert ep.visible_decks(decks, popup._collapsed) == [(1, "A"), (4, "D")]
        assert ep.visible_tags(tags, popup._collapsed_tags) == ["Bio", "Chem"]

        rows = self._rows(ew, popup)
        assert rows == [
            ("Decks", None, {"kind": "decks_hdr", "action": "Expand all"}),
            ("A", {"deck": 1}, {"kind": "deck", "name": "A", "parent": True, "collapsed": True, "count": 2}),
            ("D", {"deck": 4}, {"kind": "deck", "name": "D", "parent": False, "collapsed": False, "count": 0}),
            ("Tags", None, {"kind": "tags_hdr", "action": "Expand all"}),
            ("Bio", {"tag": "Bio"}, {"kind": "tag", "name": "Bio", "parent": True, "collapsed": True, "count": 2}),
            ("Chem", {"tag": "Chem"}, {"kind": "tag", "name": "Chem", "parent": False, "collapsed": False, "count": 0}),
            ("Type to find more tags", None, None),
        ]

    def test_toggle_deck_preserves_set_identity_and_nested_collapse(self, monkeypatch):
        decks = [(1, "A"), (2, "A::B"), (3, "A::B::C"), (4, "D")]
        collapsed_decks = {"A", "A::B"}
        ew, ep, popup = self._make_popup(monkeypatch, decks, [], collapsed_decks=collapsed_decks)

        popup._toggle("deck", "A")
        assert popup._collapsed is collapsed_decks
        assert collapsed_decks == {"A::B"}
        assert ep.visible_decks(decks, collapsed_decks) == [(1, "A"), (2, "A::B"), (4, "D")]

        rows = self._rows(ew, popup)
        assert [r[0] for r in rows] == ["Decks", "A", "B", "D"]
        assert rows[1][2] == {"kind": "deck", "name": "A", "parent": True, "collapsed": False, "count": 2}
        assert rows[2][2] == {"kind": "deck", "name": "A::B", "parent": True, "collapsed": True, "count": 1}
        assert popup.list.item(popup.list.currentRow()).data(ew._ROLE_TREE)["name"] == "A"

        popup._toggle("deck", "A")
        assert popup._collapsed is collapsed_decks
        assert collapsed_decks == {"A", "A::B"}

    def test_toggle_tag_preserves_set_identity_and_deck_state(self, monkeypatch):
        decks = [(1, "A"), (2, "A::B")]
        tags = ["Bio", "Bio::Cell", "Bio::Cell::Mito", "Chem"]
        collapsed_decks = {"A"}
        collapsed_tags = {"Bio", "Bio::Cell"}
        ew, ep, popup = self._make_popup(
            monkeypatch,
            decks,
            tags,
            collapsed_decks=collapsed_decks,
            collapsed_tags=collapsed_tags,
        )

        popup._toggle("tag", "Bio")
        assert popup._collapsed_tags is collapsed_tags
        assert collapsed_tags == {"Bio::Cell"}
        assert popup._collapsed is collapsed_decks
        assert collapsed_decks == {"A"}
        assert ep.visible_tags(tags, collapsed_tags) == ["Bio", "Bio::Cell", "Chem"]

        tag_rows = [r for r in self._rows(ew, popup) if r[2] and r[2]["kind"].startswith("tag")]
        assert [r[0] for r in tag_rows] == ["Tags", "Bio", "Cell", "Chem"]
        assert tag_rows[2][2] == {"kind": "tag", "name": "Bio::Cell", "parent": True, "collapsed": True, "count": 1}
        assert popup.list.item(popup.list.currentRow()).data(ew._ROLE_TREE)["name"] == "Bio"

    def test_toggle_all_decks_and_tags(self, monkeypatch):
        decks = [(1, "A"), (2, "A::B"), (3, "A::B::C")]
        tags = ["Bio", "Bio::Cell", "Bio::Cell::Mito"]
        collapsed_decks = {"A", "A::B"}
        collapsed_tags = {"Bio", "Bio::Cell"}
        ew, _ep, popup = self._make_popup(
            monkeypatch,
            decks,
            tags,
            collapsed_decks=collapsed_decks,
            collapsed_tags=collapsed_tags,
        )

        popup._toggle_all("deck")
        assert popup._collapsed is collapsed_decks and collapsed_decks == set()
        assert collapsed_tags == {"Bio", "Bio::Cell"}
        rows = self._rows(ew, popup)
        assert rows[0][2] == {"kind": "decks_hdr", "action": "Collapse all"}
        assert any(r[1] == {"deck": 3} for r in rows)

        popup._toggle_all("deck")
        assert popup._collapsed is collapsed_decks and collapsed_decks == {"A", "A::B"}
        rows = self._rows(ew, popup)
        assert rows[0][2] == {"kind": "decks_hdr", "action": "Expand all"}
        assert not any(r[1] == {"deck": 3} for r in rows)

        popup._toggle_all("tag")
        assert popup._collapsed_tags is collapsed_tags and collapsed_tags == set()
        assert collapsed_decks == {"A", "A::B"}
        rows = self._rows(ew, popup)
        tags_hdr = next(r for r in rows if r[2] and r[2]["kind"] == "tags_hdr")
        assert tags_hdr[2]["action"] == "Collapse all"
        assert any(r[1] == {"tag": "Bio::Cell::Mito"} for r in rows)

        popup._toggle_all("tag")
        assert popup._collapsed_tags is collapsed_tags and collapsed_tags == {"Bio", "Bio::Cell"}
        rows = self._rows(ew, popup)
        tags_hdr = next(r for r in rows if r[2] and r[2]["kind"] == "tags_hdr")
        assert tags_hdr[2]["action"] == "Expand all"
        assert not any(r[1] == {"tag": "Bio::Cell::Mito"} for r in rows)

    def test_search_flat_results_and_clear_preserves_collapse_state(self, monkeypatch):
        decks = [(1, "A"), (2, "A::SubDeck"), (3, "A::SubDeck::Deep")]
        tags = ["Bio", "Bio::SubTag"]
        ew, _ep, popup = self._make_popup(monkeypatch, decks, tags)

        popup._toggle("deck", "A")
        assert popup._collapsed == {"A::SubDeck"}
        assert popup._collapsed_tags == {"Bio"}

        popup.fill("sub")
        search_rows = self._rows(ew, popup)
        assert all(r[2] is None for r in search_rows)
        assert [r[1] for r in search_rows if r[1]] == [
            {"deck": 2},
            {"deck": 3},
            {"tag": "Bio::SubTag"},
        ]

        popup.fill("")
        assert popup._collapsed == {"A::SubDeck"}
        assert popup._collapsed_tags == {"Bio"}
        restored_links = [r[1] for r in self._rows(ew, popup) if r[1]]
        assert restored_links == [{"deck": 1}, {"deck": 2}, {"tag": "Bio"}]

    def test_all_decks_query_matching(self, monkeypatch):
        decks = [(1, "Alpha")]
        tags = ["Bio"]
        ew, _ep, popup = self._make_popup(monkeypatch, decks, tags, all_decks=True)

        assert self._rows(ew, popup)[0][:2] == ("All decks", {"deck": None})

        popup.fill("all")
        all_rows = self._rows(ew, popup)
        assert all_rows[0][:2] == ("All decks", {"deck": None})

        popup.fill("zzz")
        miss_rows = self._rows(ew, popup)
        assert not any(r[1] == {"deck": None} for r in miss_rows)
        assert miss_rows == [("Nothing found", None, None)]

    def test_select_link_on_flat_decks(self, monkeypatch):
        decks = [(1, "Alpha"), (2, "Beta"), (3, "Gamma")]
        ew, _ep, popup = self._make_popup(monkeypatch, decks, [], current={"deck": 2})

        assert popup._parents == set()
        rows = self._rows(ew, popup)
        assert all(r[2] is None for r in rows)
        assert popup.list.item(popup.list.currentRow()).data(ew._ROLE_LINK) == {"deck": 2}

