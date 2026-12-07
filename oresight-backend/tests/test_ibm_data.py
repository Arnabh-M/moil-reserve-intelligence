"""Tests for the IBM real-data layer: loader, API, graph sync, site notes.

Pure tests (CSV parsing, year-summary rule, reserve->zone matching, note
text) need no infra. DB tests SKIP when Postgres is unreachable or the IBM
migration has not been applied.

Loader tests run inside a transaction that is rolled back, so they leave the
dev database as they found it. The API tests need committed IBM rows: their
fixture runs the loader and commits, which is exactly what
`python -m scripts.load_ibm_data` does (idempotent, IBM tables only).
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import (
    IBM_PROVENANCE,
    Mine,
    MineAnnualProduction,
    MineEquipmentRoster,
    MineOperations,
)
from app.routers.ibm import summarize_site_years
from scripts.load_ibm_data import (
    DEFAULT_IBM_DIR,
    EQUIPMENT_COLS,
    MINES_COLS,
    OPERATIONS_COLS,
    PRODUCTION_COLS,
    TABLES,
    as_float,
    as_int,
    equipment_row_key,
    load_ibm_data,
    read_csv,
)
from scripts.seed_ibm_site_notes import note_text, seed_ibm_site_notes
from scripts.sync_ibm_graph import match_reserves, sync_ibm_graph

CSV_ROWS = {
    "mines": ("mines.csv", 10),
    "mine_annual_production": ("annual_production.csv", 44),
    "mine_reserves": ("reserves.csv", 27),
    "mine_grade_production": ("grade_production.csv", 25),
    "mine_operations": ("mine_operations.csv", 12),
    "mine_equipment_roster": ("equipment_roster.csv", 49),
    "inspection_findings": ("inspection_findings.csv", 20),
}


def _raw_rows(filename: str) -> list[dict]:
    with (DEFAULT_IBM_DIR / filename).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# --------------------------------------------------------------------------- pure


def test_blank_cells_parse_to_none_and_numbers_parse_exactly():
    assert as_float("") is None and as_float("  ") is None and as_int("") is None
    assert as_float("38939.59") == 38939.59
    assert as_int("9") == 9 and as_int("9.0") == 9
    with pytest.raises(ValueError):
        as_int("9.5")


def test_csv_row_counts_match_the_readme():
    for _table, (filename, n) in CSV_ROWS.items():
        assert len(_raw_rows(filename)) == n, filename


def test_read_csv_keeps_every_blank_as_none():
    for filename, cols in [
        ("mines.csv", MINES_COLS),
        ("annual_production.csv", PRODUCTION_COLS),
        ("mine_operations.csv", OPERATIONS_COLS),
        ("equipment_roster.csv", EQUIPMENT_COLS),
    ]:
        parsed = read_csv(DEFAULT_IBM_DIR / filename, cols)
        for raw, row in zip(_raw_rows(filename), parsed):
            for col in cols:
                assert (raw[col].strip() == "") == (row[col] is None), (filename, col, raw[col])


def test_equipment_row_keys_are_unique_so_the_upsert_cannot_merge_rows():
    rows = read_csv(DEFAULT_IBM_DIR / "equipment_roster.csv", EQUIPMENT_COLS)
    keys = [equipment_row_key(r) for r in rows]
    assert len(set(keys)) == len(keys)


def _prod(mine_id, fy, p, a, partial=False, label="labelled", url="u"):
    return SimpleNamespace(
        mine_id=mine_id, fiscal_year=fy, rom_proposed_t=p, rom_actual_t=a,
        partial_year=partial, column_label=label, source_url=url,
    )


def test_site_summary_sums_only_years_where_every_mine_has_a_full_row():
    rows = [
        _prod("a", "2020-21", 100, 80), _prod("b", "2020-21", 50, 50, label="inferred_by_match", url="v"),
        _prod("a", "2021-22", 100, 90),                                   # b missing
        _prod("a", "2022-23", 100, 70), _prod("b", "2022-23", 60, 30, partial=True),  # b partial
    ]
    years, excluded = summarize_site_years(["a", "b"], rows)
    assert [y.fiscal_year for y in years] == ["2020-21"]
    y = years[0]
    assert (y.rom_proposed_t, y.rom_actual_t) == (150, 130)
    assert y.shortfall_pct == round(20 / 150 * 100, 2)
    assert y.includes_inferred_columns is True
    assert y.source_urls == ["u", "v"]
    assert {e.fiscal_year: (e.missing_mines, e.partial_mines) for e in excluded} == {
        "2021-22": (["b"], []),
        "2022-23": ([], ["b"]),
    }


def test_reserves_never_link_to_a_zone_that_does_not_name_the_mine():
    r = SimpleNamespace(mine_id="chikla", as_on_date=date(2022, 1, 31), category="c", source_url="u",
                        unfc_code="111", tonnes=1.0, provenance=IBM_PROVENANCE)
    site_zones = [{"zone_id": "oz_bhd_01", "mine_id": None}]  # a site zone, no mine named
    edges, skipped = match_reserves([r], [z for z in site_zones if z["mine_id"]])
    assert edges == [] and skipped == [r]
    edges, skipped = match_reserves([r], [{"zone_id": "oz_x", "mine_id": "chikla"}])
    assert [e["zone_id"] for e in edges] == ["oz_x"] and skipped == []


def test_note_text_has_the_ibm_prefix():
    f = SimpleNamespace(inspection_date=date(2024, 11, 28), finding_type="violation",
                        rule="MCDR 2017 r.11(1)", text="Development lagging.")
    m = SimpleNamespace(mine_name="Balaghat Manganese Mine (Bharveli)")
    assert note_text(f, m).startswith("[IBM 2024-11-28] Balaghat Manganese Mine (Bharveli) - violation")


# --------------------------------------------------------------------------- DB


def _db_ready() -> str | None:
    try:
        engine = create_engine(get_settings().DATABASE_URL, connect_args={"connect_timeout": 3})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            missing = [t for t in TABLES if not inspect(conn).has_table(t)]
        engine.dispose()
    except SQLAlchemyError:
        return "Postgres is not reachable (is `docker compose up -d` running?)"
    if missing:
        return f"IBM tables missing ({missing}); run `alembic upgrade head`"
    return None


@pytest.fixture
def rolled_back_db():
    reason = _db_ready()
    if reason:
        pytest.skip(reason)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


def _snapshot(db):
    out = {}
    for model in (Mine, MineAnnualProduction, MineOperations, MineEquipmentRoster):
        cols = [c for c in model.__table__.columns if c.key != "id"]
        out[model.__tablename__] = sorted(
            tuple(repr(v) for v in row) for row in db.execute(select(*cols))
        )
    return out


def test_loader_is_idempotent(rolled_back_db):
    db = rolled_back_db
    first = load_ibm_data(db)
    snap1 = _snapshot(db)
    second = load_ibm_data(db)
    assert first == second
    assert _snapshot(db) == snap1
    for table, (_f, n) in CSV_ROWS.items():
        assert first[table]["upserted"] == n
        assert first[table]["total"] >= n


def test_loader_keeps_blanks_null(rolled_back_db):
    db = rolled_back_db
    load_ibm_data(db)
    sitapatore = db.get(Mine, "sitapatore")
    assert sitapatore.repo_lat is None and sitapatore.repo_lon is None
    assert sitapatore.site_id is None and sitapatore.site_key is None
    assert sitapatore.provenance == IBM_PROVENANCE

    gum = db.scalar(select(MineAnnualProduction).where(
        MineAnnualProduction.mine_id == "gumgaon", MineAnnualProduction.fiscal_year == "2021-22"))
    assert gum.partial_year is True and gum.shortfall_pct is None and gum.avg_daily_actual_t_365d is None

    # every blank cell of these CSVs is NULL in the DB, column by column
    ops = {(o.mine_id, o.fiscal_year): o for o in db.scalars(select(MineOperations))}
    for raw in _raw_rows("mine_operations.csv"):
        row = ops[(raw["mine_id"], raw["fiscal_year"])]
        for col in OPERATIONS_COLS:
            if col == "site_id":
                continue
            if raw[col].strip() == "":
                assert getattr(row, col) is None, (raw["mine_id"], col)
    eq = {e.row_key: e for e in db.scalars(select(MineEquipmentRoster))}
    for parsed in read_csv(DEFAULT_IBM_DIR / "equipment_roster.csv", EQUIPMENT_COLS):
        row = eq[equipment_row_key(parsed)]
        assert row.count == parsed["count"]  # None where the report printed no count
        assert row.capacity == parsed["capacity"]


def test_shortfall_pct_matches_its_formula_for_full_years(rolled_back_db):
    db = rolled_back_db
    load_ibm_data(db)
    rows = list(db.scalars(select(MineAnnualProduction).where(MineAnnualProduction.partial_year.is_(False))))
    assert len(rows) >= 43
    for r in rows:
        expected = (r.rom_proposed_t - r.rom_actual_t) / r.rom_proposed_t * 100
        assert r.shortfall_pct == pytest.approx(expected, abs=0.005), (r.mine_id, r.fiscal_year)


def test_ibm_site_notes_skip_unassigned_mines(rolled_back_db):
    db = rolled_back_db
    load_ibm_data(db)
    r = seed_ibm_site_notes(db)
    assert r["skipped_no_site"] == 4  # Tirodi 1 + Sitapatore 3
    assert r["created"] + r["refreshed"] == 16


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def data(self):
        return self._rows

    def single(self):
        return {"n": len(self._rows)}


class _FakeSession:
    """Records Cypher; answers like a graph holding the 3 seeded MineSites and
    the 6 seeded OreZones (none of which names a mine)."""

    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, query, **params):
        self.calls.append((query, params))
        rows = params.get("rows", [])
        if "MERGE (m)-[:PART_OF]" in query:
            return _FakeResult([{"mine_id": r["mine_id"]} for r in rows
                                if r["neo4j_site_id"] in {"balaghat", "nagpur", "bhandara"}])
        if "z.mine_id IS NOT NULL" in query:
            return _FakeResult([])
        return _FakeResult(rows)


def test_graph_sync_links_sites_and_logs_every_skip(rolled_back_db):
    db = rolled_back_db
    load_ibm_data(db)
    session = _FakeSession()
    report = sync_ibm_graph(db, SimpleNamespace(session=lambda: session))
    assert report["part_of"] == 8
    assert report["findings"] == 20
    assert report["has_reserve"] == 0
    skipped = "\n".join(report["skipped"])
    assert "PART_OF sitapatore" in skipped and "PART_OF tirodi" in skipped
    assert "HAS_RESERVE chikla: 4 reserve row(s) skipped" in skipped
    assert not any("HAS_RESERVE" in q and "UNWIND" in q for q, _ in session.calls)


# --------------------------------------------------------------------------- API


@pytest.fixture(scope="module")
def client():
    reason = _db_ready()
    if reason:
        pytest.skip(reason)
    db = SessionLocal()
    try:
        load_ibm_data(db)
        db.commit()
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


def _walk_items(obj):
    """Every dict in a response that is an item of a list."""
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                yield item
            yield from _walk_items(item)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_items(v)


def _assert_sourced(item: dict):
    assert item.get("provenance"), item
    urls = [item["source_url"]] if "source_url" in item else item.get("source_urls", [])
    assert urls and all(u.startswith("https://ibm.gov.in/") for u in urls), item


def test_api_returns_source_url_and_provenance_on_every_item(client):
    mines = client.get("/ibm/mines").json()
    assert len(mines) >= 10
    for m in mines:
        _assert_sourced(m)

    for m in mines:
        body = client.get(f"/ibm/mines/{m['mine_id']}").json()
        _assert_sourced(body)
        items = list(_walk_items(body))
        assert items
        for item in items:
            _assert_sourced(item)

    for site_id in (1, 2, 3):
        r = client.get(f"/ibm/sites/{site_id}/summary")
        if r.status_code == 404:
            continue
        body = r.json()
        assert body["provenance"] == IBM_PROVENANCE
        for y in body["years"]:
            _assert_sourced(y)


def test_api_mine_detail_shapes_and_404s(client):
    body = client.get("/ibm/mines/chikla").json()
    assert {len(body[k]) for k in ("production", "reserves", "grades", "equipment", "findings")} != {0}
    assert body["mine"]["ibm_mine_code"] == "40MSH05001"
    assert client.get("/ibm/mines/not-a-mine").status_code == 404
    assert client.get("/ibm/mines", params={"site_id": 99999}).status_code == 404
    assert client.get("/ibm/sites/99999/summary").status_code == 404


def test_api_site_summary_excludes_incomplete_years(client):
    db = SessionLocal()
    try:
        site_id = db.scalar(select(Mine.site_id).where(Mine.mine_id == "ukwa"))
    finally:
        db.close()
    if site_id is None:
        pytest.skip("no Postgres site matched 'balaghat'")
    body = client.get(f"/ibm/sites/{site_id}/summary").json()
    assert set(body["mines_included"]) >= {"balaghat_bharveli", "ukwa"}
    years = {y["fiscal_year"] for y in body["years"]}
    excluded = {e["fiscal_year"] for e in body["excluded_years"]}
    # Ukwa alone has 2017-18; Bharveli alone has 2023-24
    assert "2017-18" in excluded and "2023-24" in excluded
    assert years.isdisjoint(excluded)
    if set(body["mines_included"]) == {"balaghat_bharveli", "ukwa"}:
        assert years == {"2018-19", "2019-20", "2020-21", "2021-22", "2022-23"}
        y = next(y for y in body["years"] if y["fiscal_year"] == "2022-23")
        assert y["rom_proposed_t"] == 349755 + 113470
        assert y["rom_actual_t"] == 328975 + 113946
