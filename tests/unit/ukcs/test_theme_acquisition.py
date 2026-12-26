"""Synthetic ArcGIS item, schema and raw query pages. No network calls."""

import hashlib
import json

import pytest


def _schema(columns):
    return {
        "fields": [
            {"name": k, "type": "esriFieldType" + v} for k, v in columns.items()
        ],
        "maxRecordCount": 1,
    }


@pytest.mark.parametrize(
    "problem",
    [None, "licence", "schema", "missing", "truncated", "omitted_column", "boolean_id"],
)
def test_acquisition_checks_source_and_keeps_all_pages(tmp_path, monkeypatch, problem):
    from worldenergydata.ukcs import theme_acquisition as job

    def page(i, origin, depth):
        attrs = dict(OBJECTID=i, TARGETFLD=" Test ", WELLORIGIN=origin, WATDEP_M=depth)
        return {"features": [{"attributes": attrs}]}

    schema = {
        "OBJECTID": "OID",
        "TARGETFLD": "String",
        "WELLORIGIN": "String",
        "WATDEP_M": "String" if problem == "schema" else "Double",
    }
    replies = [
        {"licenseInfo": "changed" if problem == "licence" else "fixture"},
        _schema(schema),
        {"objectIds": [9, 1]},
        page(1, "A", 100),
        page(9, "B", 120),
    ]
    if problem == "missing":
        replies[-1]["features"] = []
    if problem == "truncated":
        replies[-1]["exceededTransferLimit"] = True
    if problem == "omitted_column":
        del replies[-1]["features"][0]["attributes"]["TARGETFLD"]
    if problem == "boolean_id":
        replies[3]["features"][0]["attributes"].update(OBJECTID=True, TARGETFLD="Other")
    raw = [json.dumps(r, indent=2).encode() for r in replies]
    calls = []

    def fetch(url, remaining, params):
        assert remaining == 10000 - sum(map(len, raw[: len(calls)]))
        calls.append(params)
        return raw[len(calls) - 1]

    monkeypatch.setattr(job, "_read_capped", fetch)
    dest = tmp_path / "snapshot"
    args = dict(
        theme="wells",
        field_name="Test",
        output_dir=dest,
        expected_licence="fixture",
        max_total_bytes=10000,
    )
    if problem:
        with pytest.raises(ValueError):
            job.acquire_theme_metadata(**args)
        assert not dest.exists()
        if problem in ("licence", "schema"):
            assert len(calls) <= 2
        return
    record = job.acquire_theme_metadata(**args)
    assert [p["objectIds"] for p in calls[3:]] == ["1", "9"]
    assert record["water_depth_m"] == 110
    assert record["source"]["licence"] == "fixture"
    for (file, digest), body in zip(
        record["source"]["responses"].items(), raw, strict=True
    ):
        assert (dest / file).read_bytes() == body
        assert digest == hashlib.sha256(body).hexdigest()
    assert json.loads((dest / "metadata.json").read_bytes()) == record


def test_fields_acquisition_retains_projected_columns(tmp_path, monkeypatch):
    from worldenergydata.ukcs import theme_acquisition as job

    columns = dict.fromkeys(
        ("FIELDNAME", "FIELDTYPE", "CURR_OPER", "PROD_DATE", "DISC_DATE", "STATUS"),
        "String",
    )
    for i in range(1, 21):
        for key in ("CURRLIC", "EQUITY"):
            columns[key if i == 1 else key + str(i)] = "String"
    columns["OBJECTID"] = "OID"
    attrs = dict.fromkeys(columns)
    attrs.update(OBJECTID=1, FIELDNAME="X", CURRLIC20="A", EQUITY20="0.50")
    replies = iter(
        [
            {"licenseInfo": "fixture"},
            _schema(columns),
            {"objectIds": [1]},
            {"features": [{"attributes": attrs}]},
        ]
    )

    def fetch(url, remaining, params):
        if "outFields" in params:
            assert set(params["outFields"].split(",")) == columns.keys()
        return json.dumps(next(replies)).encode()

    monkeypatch.setattr(job, "_read_capped", fetch)
    record = job.acquire_theme_metadata(
        theme="fields",
        field_name="x",
        output_dir=tmp_path / "new",
        expected_licence="fixture",
        max_total_bytes=10000,
    )
    assert record["equity"] == [{"slot": 20, "licensee": "A", "equity_raw": "0.50"}]
