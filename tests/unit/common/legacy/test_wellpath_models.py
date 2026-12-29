"""Tests for wellpath data models and their SQLite databases."""

import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from worldenergydata.common.legacy.wellpath_database import (
    delete_well,
    first_start,
    get_well_surface_data,
    load_all_wells,
    load_survey_data,
)
from worldenergydata.common.legacy.wellpath_models import (
    BASE_EXT,
    NewWell,
    StratigraphyMarker,
    SurveyData,
    Well,
    WellMap,
    WellSurface,
)

INVALID_SCALARS = (
    np.nan,
    None,
    True,
    np.bool_(False),
    np.ma.masked,
    np.ma.array(1, mask=True),
    timedelta(days=1),
    datetime(2020, 1, 1),
    np.timedelta64(1, "ns"),
    np.datetime64("2020-01-01"),
    1 + 0j,
    np.complex128(1),
)


class TestBASEEXT:
    def test_value(self):
        assert BASE_EXT == ".db"


class TestWellSurface:
    def test_fields(self):
        ws = WellSurface(
            name="Well A",
            latitude=29.5,
            longitude=-93.8,
            altitude=10.0,
        )
        assert ws.name == "Well A"
        assert ws.latitude == 29.5
        assert ws.longitude == -93.8
        assert ws.altitude == 10.0


class TestSurveyData:
    def test_defaults(self):
        sd = SurveyData()
        assert sd.depth == 0.0
        assert sd.inc == 0.0
        assert sd.azi == 0.0
        assert sd.tvd == 0.0
        assert sd.north == 0.0
        assert sd.east == 0.0
        assert sd.closure == 0.0
        assert sd.dls == 0.0

    def test_custom(self):
        sd = SurveyData(depth=1000, inc=15.0, azi=120.0, tvd=985.0)
        assert sd.depth == 1000
        assert sd.inc == 15.0
        assert sd.azi == 120.0
        assert sd.tvd == 985.0


class TestStratigraphyMarker:
    def test_required_fields(self):
        sm = StratigraphyMarker(depth=5000, name="Miocene", color="#aabbcc")
        assert sm.depth == 5000
        assert sm.name == "Miocene"
        assert sm.color == "#aabbcc"

    def test_defaults(self):
        sm = StratigraphyMarker(depth=0, name="X", color="red")
        assert sm.tvd == 0.0
        assert sm.inc == 0.0
        assert sm.azi == 0.0
        assert sm.north == 0.0
        assert sm.east == 0.0
        assert sm.altitude == 0.0
        assert sm.latitude == 0.0
        assert sm.longitude == 0.0


class TestWellStr:
    def test_str(self):
        w = Well("WellA", 5000.0, 15.0, 120.0)
        s = str(w)
        assert "WellA" in s
        assert "5000.0" in s
        assert "15.0" in s
        assert "120.0" in s

    def test_initial_lists(self):
        w = Well("W", 0, 0, 0)
        assert w.depthlist == []
        assert w.inclist == []
        assert w.azilist == []


class TestWellMapStr:
    def test_str(self):
        wm = WellMap("WellB", 3000.0, 29.5, -93.8)
        s = str(wm)
        assert "WellB" in s
        assert "3000.0" in s
        assert "29.5" in s

    def test_getName(self):
        wm = WellMap("WellC", 0, 0, 0)
        assert wm.getName() == "WellC"

    def test_initial_lists(self):
        wm = WellMap("W", 0, 0, 0)
        assert wm.tvdlist == []
        assert wm.latlist == []
        assert wm.lonlist == []
        assert wm.strat_altilist == []
        assert wm.strat_latlist == []
        assert wm.strat_lonlist == []
        assert wm.strat_colorlist == []


class TestNewWellInit:
    def test_attributes(self):
        nw = NewWell("TestWell", 29.5, -93.8, 10.0)
        assert nw.newname == "TestWell"
        assert nw.latitude == 29.5
        assert nw.longitude == -93.8
        assert nw.altitude == 10.0


class TestNewWellCreate:
    def _setup_wellnames_db(self, tmp_path):
        """Create the wellnames.db with a wells table."""
        conn = sqlite3.connect(str(tmp_path / "wellnames.db"))
        cursor = conn.cursor()
        cursor.execute(
            "CREATE TABLE wells(name TEXT, latitude REAL, longitude REAL, altitude REAL)"
        )
        conn.commit()
        conn.close()

    def test_create_new_well_db(self, tmp_path):
        """Test creating a new well database with all tables."""
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            self._setup_wellnames_db(tmp_path)
            nw = NewWell("TestWell1", 29.5, -93.8, 10.0)
            nw.create()
            db_path = tmp_path / "TestWell1.db"
            assert db_path.exists()

            # Verify geosurvey table exists with initial row
            conn = sqlite3.connect(str(db_path))
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM geosurvey")
            rows = cursor.fetchall()
            assert len(rows) == 1
            assert rows[0][0] == 0  # Depth = 0

            # Verify stratigraphy table
            cursor.execute("SELECT * FROM stratigraphy")
            strat_rows = cursor.fetchall()
            assert len(strat_rows) == 1
            assert strat_rows[0][1] == "Holocene"
            assert strat_rows[0][8] == 10.0  # Fm_alt = altitude
            assert strat_rows[0][9] == 29.5  # Fm_lat = latitude
            assert strat_rows[0][10] == -93.8  # Fm_lon = longitude

            # Verify wellmap table
            cursor.execute("SELECT * FROM wellmap")
            map_rows = cursor.fetchall()
            assert len(map_rows) == 1
            assert map_rows[0][0] == 10.0  # altitude
            assert map_rows[0][1] == 29.5  # latitude
            assert map_rows[0][2] == -93.8  # longitude
            conn.close()
        finally:
            os.chdir(original_dir)

    def test_duplicate_from_reloaded_registry_fails_explicitly(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        NewWell("A", 29, -93, 10).create(first_start())
        duplicate = NewWell("A", 30, -93, 11)
        with pytest.raises(FileExistsError, match="A"):
            duplicate.create(first_start())
        assert duplicate.newname == "A"
        assert load_all_wells() == [("A", 29, -93, 10)]
        assert not (tmp_path / "A2.db").exists()

    def test_cached_duplicate_never_opens_a_database(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(FileExistsError, match="Existing"):
            NewWell("Existing", 0, 0, 0).create(["Existing"])
        assert not list(tmp_path.glob("*.db"))

    def test_registered_name_without_literal_file_is_taken(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES ('Well.1', 29, -93, 10)")
        with pytest.raises(FileExistsError):
            NewWell("Well.1", 30, -93, 11).create(names)
        assert load_all_wells() == [("Well.1", 29, -93, 10)]
        assert not (tmp_path / "Well.1.db").exists()

    @pytest.mark.parametrize(
        "alias,partial", [("Well_1", "map"), ("well_1", None), ("Well_1", "other")]
    )
    def test_only_legacy_survey_survives(self, tmp_path, monkeypatch, alias, partial):
        monkeypatch.chdir(tmp_path)
        first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.executemany(
                "INSERT INTO wells VALUES (?, ?, -93, 10)",
                [("Well.1", 29), (alias, 30)],
            )
        # The dotted well's survey predates literal filenames. On a case-sensitive
        # test filesystem use the same spelling as the requested deletion.
        with sqlite3.connect(alias + ".db") as con:
            con.execute("CREATE TABLE geosurvey(Depth REAL PRIMARY KEY)")
            con.execute("INSERT INTO geosurvey VALUES (100)")
        if partial == "map":
            WellMap("Well.1", 0, 0, 0).writedata(0, 29, -93)
        elif partial == "other":
            NewWell("Other", 29, -93, 10).create()
            (tmp_path / "Well.1.db").write_bytes((tmp_path / "Other.db").read_bytes())
        before = load_all_wells()
        with pytest.raises(ValueError, match="ambiguous"):
            delete_well(alias)
        assert load_all_wells() == before
        assert load_survey_data(alias) == [(100,)]
        assert (tmp_path / "Well.1.db").exists() == bool(partial)

    def test_two_registrations_cannot_share_one_owner(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        NewWell("A", 29, -93, 10).create(first_start())
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES ('A', 30, -93, 11)")
        with pytest.raises(ValueError, match="ambiguous"):
            delete_well("A")
        assert first_start() == ["A", "A"]
        assert (tmp_path / "A.db").exists()

    @pytest.mark.parametrize("position", range(3))
    def test_invalid_surface_never_creates_a_file(
        self, tmp_path, monkeypatch, position
    ):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        for value in (*INVALID_SCALARS, "29", "bad", np.inf, -np.inf):
            surface = [29, -93, 10]
            surface[position] = value
            with pytest.raises(ValueError):
                NewWell("A", *surface).create(names)
            assert load_all_wells() == []
            assert not (tmp_path / "A.db").exists()

    def test_numpy_surface_and_coordinate_limits(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        for lat, lon in [(91, 0), (-91, 0), (0, 181), (0, -181)]:
            with pytest.raises(ValueError):
                NewWell("A", lat, lon, 0).create(names)
        NewWell("A", np.int32(90), np.int64(-180), np.float32(-5)).create(names)
        assert get_well_surface_data("A") == (-5, 90, -180)
        with sqlite3.connect("A.db") as con:
            assert con.execute("SELECT * FROM wellmap").fetchone() == (-5, 90, -180)
            assert con.execute(
                "SELECT Fm_alt, Fm_lat, Fm_lon FROM stratigraphy"
            ).fetchone() == (-5, 90, -180)

    @pytest.mark.parametrize("operation", ["create", "read", "delete", "names"])
    def test_invalid_identifiers(self, tmp_path, monkeypatch, operation):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        for value in (
            *INVALID_SCALARS,
            123,
            np.int32(123),
            "",
            " ",
            "../a",
            "a\\b",
            "a:b",
            "a\0b",
            "a\nb",
            "wellnames",
        ):
            with pytest.raises(ValueError):
                if operation == "create":
                    NewWell(value, 29, -93, 10).create(names)
                elif operation == "read":
                    get_well_surface_data(value)
                elif operation == "names":
                    NewWell("A", 29, -93, 10).create([value])
                else:
                    delete_well(value)
        assert load_all_wells() == []
        assert list(tmp_path.glob("*.db")) == [tmp_path / "wellnames.db"]

    @pytest.mark.parametrize("operation", ["start", "create"])
    def test_name_cache_must_be_a_list_of_names(self, tmp_path, monkeypatch, operation):
        monkeypatch.chdir(tmp_path)
        first_start()
        for invalid in ("A", False, np.nan, np.ma.masked, [None], [np.timedelta64(1)]):
            with pytest.raises(ValueError):
                if operation == "start":
                    first_start(invalid)
                else:
                    NewWell("A", 29, -93, 10).create(invalid)
        assert load_all_wells() == []

    @pytest.mark.slow
    @pytest.mark.parametrize("legacy", ["", "A/1", "wellnames", "geocolors"])
    def test_legacy_registration_does_not_block_creation(
        self, tmp_path, monkeypatch, legacy
    ):
        monkeypatch.chdir(tmp_path)
        first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES (?, 29, -93, 10)", (legacy,))
        NewWell("B", 30, -93, 11).create(first_start())
        assert load_all_wells() == [(legacy, 29, -93, 10), ("B", 30, -93, 11)]
        assert get_well_surface_data("B") == (11, 30, -93)
        with pytest.raises(ValueError):
            NewWell(legacy, 30, -93, 11).create(first_start())

    @pytest.mark.slow
    @pytest.mark.parametrize("legacy", ["", "A/1", "geocolors", "wellnames"])
    def test_legacy_delete_only_removes_exact_row(self, tmp_path, monkeypatch, legacy):
        monkeypatch.chdir(tmp_path)
        NewWell("B", 30, -93, 11).create(first_start())
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES (?, 29, -93, 10)", (legacy,))
        path = tmp_path / (legacy + ".db")
        if legacy != "wellnames":
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"keep this file")
        delete_well(legacy)
        assert load_all_wells() == [("B", 30, -93, 11)]
        if legacy != "wellnames":
            assert path.read_bytes() == b"keep this file"
        with pytest.raises(ValueError):
            delete_well(legacy)

    @pytest.mark.slow
    def test_duplicate_legacy_rows_survive_ambiguous_delete(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES ('', 29, -93, 10), ('', 30, -93, 11)")
        with pytest.raises(ValueError, match="ambiguous"):
            delete_well("")
        assert load_all_wells() == [("", 29, -93, 10), ("", 30, -93, 11)]

    @pytest.mark.slow
    def test_legacy_surface_requires_exact_registration(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES ('A/1', 29, -93, 10)")
        assert get_well_surface_data("A/1") == (10, 29, -93)
        with pytest.raises(ValueError):
            get_well_surface_data("a/1")
        assert not (tmp_path / "A").exists()

    def test_numeric_delete_cannot_choose_either_text_name(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        NewWell("00123", 29, -93, 10).create(names)
        NewWell("123", 30, -93, 11).create(names)
        with pytest.raises((TypeError, ValueError)):
            delete_well(123)
        assert first_start() == ["00123", "123"]
        assert (tmp_path / "00123.db").exists()
        assert (tmp_path / "123.db").exists()

    @pytest.mark.parametrize(
        "first,second", [("Well.1", "Well_1"), ("Well_1", "Well.1")]
    )
    def test_distinct_well_databases(self, tmp_path, monkeypatch, first, second):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        NewWell(first, 29, -93, 10).create(names)
        NewWell(second, 30, -93, 11).create(names)
        assert len(load_all_wells()) == 2
        for name, latitude in [(first, 29), (second, 30)]:
            assert (tmp_path / f"{name}.db").is_file()
            well = WellMap(name, 0, 0, 0)
            well.lattolist()
            assert well.latlist == [latitude]

        delete_well(second)
        assert not (tmp_path / f"{second}.db").exists()
        assert load_all_wells() == [(first, 29, -93, 10)]
        survivor = WellMap(first, 0, 0, 0)
        survivor.lattolist()
        assert survivor.latlist == [29]

    def test_failed_creation_leaves_registry_unchanged(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        NewWell("Existing", 29, -93, 10).create(names)
        with pytest.raises(FileExistsError):
            NewWell("Existing", 30, -93, 11).create(names)
        assert load_all_wells() == [("Existing", 29, -93, 10)]

    def test_table_failure_rolls_back_registration(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        connect = sqlite3.connect

        def fail_on_wellmap(*args, **kwargs):
            con = connect(*args, **kwargs)
            con.set_authorizer(
                lambda action, table, *_: (
                    sqlite3.SQLITE_DENY
                    if action == sqlite3.SQLITE_CREATE_TABLE and table == "wellmap"
                    else sqlite3.SQLITE_OK
                )
            )
            return con

        monkeypatch.setattr(sqlite3, "connect", fail_on_wellmap)
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            NewWell("Partial", 29, -93, 10).create(names)
        assert load_all_wells() == []
        assert not (tmp_path / "Partial.db").exists()

    def test_delete_refuses_ambiguous_legacy_database(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        NewWell("Well_1", 29, -93, 10).create(first_start())
        # Older versions could register both names against the one file.
        with sqlite3.connect("wellnames.db") as con:
            con.execute("INSERT INTO wells VALUES ('Well.1', 29, -93, 10)")
        with pytest.raises(ValueError, match="ambiguous"):
            delete_well("Well_1")
        assert (tmp_path / "Well_1.db").is_file()
        assert len(load_all_wells()) == 2

    def test_unregistered_file_survives_failed_create_and_delete(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        names = first_start()
        existing = tmp_path / "Well_1.db"
        existing.write_bytes(b"existing data")
        with pytest.raises(FileExistsError):
            NewWell("Well_1", 30, -93, 11).create(names)
        delete_well("Well_1")
        assert existing.read_bytes() == b"existing data"
        assert load_all_wells() == []

    def test_quoted_name_round_trip(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        NewWell("A'1", 29, -93, 10).create(first_start())
        assert get_well_surface_data("A'1") == (10, 29, -93)
        delete_well("A'1")
        assert not (tmp_path / "A'1.db").exists()
        assert load_all_wells() == []

    def test_quoted_name_is_distinct_from_unquoted(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        NewWell("OBrien", 29, -93, 10).create(first_start())
        NewWell("O'Brien", 30, -93, 11).create(first_start())
        assert first_start() == ["OBrien", "O'Brien"]
        assert get_well_surface_data("O'Brien") == (11, 30, -93)


class TestWellGui:
    @pytest.fixture
    def gui(self, monkeypatch, tmp_path):
        from worldenergydata.common.legacy import wellpath3D

        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(wellpath3D, "tk", Mock())
        monkeypatch.setattr(wellpath3D, "ttk", Mock())
        monkeypatch.setattr(wellpath3D, "wellactual", [])
        monkeypatch.setattr(wellpath3D, "wellnames_given", [])
        app = object.__new__(wellpath3D.myApplication)
        app.tab0 = app.tab1 = Mock()
        app.infoLabel = {}
        app.statusActive = {}
        return wellpath3D, app

    @pytest.mark.slow
    def test_legacy_rows_remain_selectable_for_cleanup(self, gui):
        module, app = gui
        first_start()
        with sqlite3.connect("wellnames.db") as con:
            con.executemany(
                "INSERT INTO wells VALUES (?, 29, -93, 10)", [("",), ("A/1",)]
            )
        module.firstStart()
        entries = [Mock() for _ in range(4)]
        module.tk.Entry.side_effect = entries
        app.createWin()
        submit = module.tk.Button.call_args.kwargs["command"]
        for entry, text in zip(entries, ["B", "30", "-93", "11"]):
            entry.get.return_value = text
        submit()
        assert app.infoLabel["text"] == "New borehole created"

        tree = module.ttk.Treeview.return_value
        tree.insert.side_effect = ["blank", "slash", "B", "slash", "B"]
        tree.get_children.return_value = ()
        app.wellsWin()
        buttons = {
            call.kwargs["text"]: call.kwargs["command"]
            for call in module.tk.Button.call_args_list
        }
        tree.focus.return_value = "blank"
        buttons["Delete Well"]()
        assert module.wellnames_given == ["B"]
        tree.focus.return_value = "slash"
        buttons["Load Well"]()
        assert module.wellactual == []
        entries[0].get.return_value = "C"
        submit()
        assert load_all_wells() == [
            ("A/1", 29, -93, 10),
            ("B", 30, -93, 11),
            ("C", 30, -93, 11),
        ]

    def test_numeric_selection_keeps_leading_zeros(self, gui):
        module, app = gui
        NewWell("00123", 29, -93, 10).create(first_start())
        NewWell("123", 30, -93, 11).create(first_start())
        tree = module.ttk.Treeview.return_value
        tree.insert.side_effect = ["I001", "I002", "I003"]
        tree.focus.return_value = "I001"
        tree.get_children.return_value = ()
        tree.item.return_value = {"values": [123, 29, -93, 10]}
        app.wellsWin()
        buttons = {
            call.kwargs["text"]: call.kwargs["command"]
            for call in module.tk.Button.call_args_list
        }
        tree.bind.call_args.args[1](None)
        assert app.infoLabel["text"] == "00123"
        buttons["Load Well"]()
        assert module.wellactual == ["00123"]
        buttons["Delete Well"]()
        assert first_start() == ["123"]
        assert get_well_surface_data("123") == (11, 30, -93)
        assert not Path("00123.db").exists()
        assert Path("123.db").exists()

    def test_submit_reports_invalid_coordinates_and_duplicates(self, gui):
        module, app = gui
        module.wellnames_given = first_start()
        entries = [Mock() for _ in range(4)]
        module.tk.Entry.side_effect = entries
        app.createWin()
        submit = module.tk.Button.call_args.kwargs["command"]
        for entry, text in zip(entries, ["A", "nan", "-93", "10"]):
            entry.get.return_value = text
        submit()
        assert "finite" in app.infoLabel["text"]
        assert first_start() == []
        entries[1].get.return_value = "29"
        submit()
        assert app.infoLabel["text"] == "New borehole created"
        submit()
        assert "already exists" in app.infoLabel["text"]
        assert first_start() == ["A"]


class TestWellDbMethods:
    def _create_test_db(self, tmp_path, well_name):
        """Helper to create a test well database."""
        db_path = tmp_path / (well_name + ".db")
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute(
            "CREATE TABLE geosurvey("
            "Depth REAL PRIMARY KEY, Inc REAL, Azi REAL,"
            "TVD REAL, North REAL, East REAL, Closure, DLS)"
        )
        cursor.execute("INSERT INTO geosurvey VALUES(0, 0, 0, 0, 0, 0, 0, 0)")
        cursor.execute(
            "INSERT INTO geosurvey VALUES(100, 2.5, 45.0, 99.9, 1.0, 0.5, 0, 0)"
        )
        cursor.execute(
            "INSERT INTO geosurvey VALUES(200, 5.0, 90.0, 199.5, 3.0, 2.0, 0, 0)"
        )
        conn.commit()
        conn.close()

    def test_depthtolist(self, tmp_path):
        self._create_test_db(tmp_path, "W1")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            w = Well("W1", 200, 5, 90)
            w.depthtolist()
            assert w.depthlist == [0, 100, 200]
        finally:
            os.chdir(original_dir)

    def test_inctolist(self, tmp_path):
        self._create_test_db(tmp_path, "W2")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            w = Well("W2", 200, 5, 90)
            w.inctolist()
            assert w.inclist == [0, 2.5, 5.0]
        finally:
            os.chdir(original_dir)

    def test_azitolist(self, tmp_path):
        self._create_test_db(tmp_path, "W3")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            w = Well("W3", 200, 5, 90)
            w.azitolist()
            assert w.azilist == [0, 45.0, 90.0]
        finally:
            os.chdir(original_dir)


class TestWellMapDbMethods:
    def _create_wellmap_db(self, tmp_path, name):
        """Helper to create a wellmap database."""
        db_path = tmp_path / (name + ".db")
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute(
            "CREATE TABLE wellmap(geotvd REAL, latitude REAL, longitude REAL)"
        )
        cursor.execute("INSERT INTO wellmap VALUES(10.0, 29.5, -93.8)")
        cursor.execute("INSERT INTO wellmap VALUES(-100.0, 29.6, -93.7)")
        conn.commit()

        # Also create stratigraphy table for strattolist
        cursor.execute(
            "CREATE TABLE stratigraphy("
            "Depth REAL, Fm_Name TEXT, Fm_Color TEXT,"
            "Fm_TVD REAL, Fm_Inc REAL, Fm_Azi REAL,"
            "Fm_North REAL, Fm_East REAL,"
            "Fm_alt REAL, Fm_lat REAL, Fm_lon REAL)"
        )
        cursor.execute(
            "INSERT INTO stratigraphy VALUES"
            "(0, 'Holocene', '#fef2e0', 0, 0, 0, 0, 0, 10.0, 29.5, -93.8)"
        )
        cursor.execute(
            "INSERT INTO stratigraphy VALUES"
            "(5000, 'Miocene', '#aabbcc', 4800, 0, 0, 0, 0, -4790, 29.6, -93.7)"
        )
        conn.commit()
        conn.close()

    def test_tvdtolist(self, tmp_path):
        self._create_wellmap_db(tmp_path, "WM1")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WM1", 0, 29.5, -93.8)
            wm.tvdtolist()
            assert wm.tvdlist == [10.0, -100.0]
        finally:
            os.chdir(original_dir)

    def test_lattolist(self, tmp_path):
        self._create_wellmap_db(tmp_path, "WM2")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WM2", 0, 29.5, -93.8)
            wm.lattolist()
            assert wm.latlist == [29.5, 29.6]
        finally:
            os.chdir(original_dir)

    def test_lontolist(self, tmp_path):
        self._create_wellmap_db(tmp_path, "WM3")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WM3", 0, 29.5, -93.8)
            wm.lontolist()
            assert wm.lonlist == [-93.8, -93.7]
        finally:
            os.chdir(original_dir)

    def test_strattolist(self, tmp_path):
        self._create_wellmap_db(tmp_path, "WM4")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WM4", 0, 29.5, -93.8)
            wm.strattolist()
            assert wm.strat_altilist == [10.0, -4790]
            assert wm.strat_latlist == [29.5, 29.6]
            assert wm.strat_lonlist == [-93.8, -93.7]
            assert wm.strat_colorlist == ["#fef2e0", "#aabbcc"]
        finally:
            os.chdir(original_dir)

    def test_add_coordinates_new_db(self, tmp_path):
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            # add_coordinates creates surface table if DB doesn't exist,
            # but always tries to INSERT into wellmap, so pre-create it
            db_path = tmp_path / "WMNew.db"
            conn = sqlite3.connect(str(db_path))
            cursor = conn.cursor()
            cursor.execute(
                "CREATE TABLE wellmap(geotvd REAL, latitude REAL, longitude REAL)"
            )
            conn.commit()
            conn.close()

            wm = WellMap("WMNew", 0, 0, 0)
            wm.add_coordinates(15.0, 30.0, -90.0)
            assert wm.surface_alt == 15.0
            assert wm.surface_lat == 30.0
            assert wm.surface_lon == -90.0
        finally:
            os.chdir(original_dir)

    def test_add_coordinates_existing_db(self, tmp_path):
        self._create_wellmap_db(tmp_path, "WMExist")
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WMExist", 0, 0, 0)
            wm.add_coordinates(20.0, 31.0, -89.0)
            # DB already existed so new row added to wellmap
            conn = sqlite3.connect(str(tmp_path / "WMExist.db"))
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM wellmap")
            count = cursor.fetchone()[0]
            assert count == 3  # 2 original + 1 new
            conn.close()
        finally:
            os.chdir(original_dir)

    def test_writedata_negates_tvd(self, tmp_path):
        original_dir = os.getcwd()
        os.chdir(tmp_path)
        try:
            wm = WellMap("WMWrite", 0, 0, 0)
            wm.writedata(100.0, 29.5, -93.8)
            # Check that TVD was negated in DB
            db_path = tmp_path / "WMWrite.db"
            conn = sqlite3.connect(str(db_path))
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wellmap")
            row = cursor.fetchone()
            assert row[0] == -100.0  # TVD negated
            assert row[1] == 29.5
            assert row[2] == -93.8
            conn.close()
        finally:
            os.chdir(original_dir)
