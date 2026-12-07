"""Load the IBM real-data layer (data/ibm/*.csv) into Postgres.

Source: Indian Bureau of Mines (IBM) MCDR inspection reports for MOIL mines,
transcribed into data/ibm/ (read data/ibm/README.md for every file, column
and caveat). This script copies those CSVs into the tables added by the
`add ibm real data tables` migration:

    mines.csv               -> mines
    annual_production.csv   -> mine_annual_production
    reserves.csv            -> mine_reserves
    grade_production.csv    -> mine_grade_production
    mine_operations.csv     -> mine_operations
    equipment_roster.csv    -> mine_equipment_roster
    inspection_findings.csv -> inspection_findings

Rules:
  * Blank cells become NULL. Nothing is filled, imputed or recomputed: the
    values in the CSV are the values in the database.
  * Every row is upserted on its natural key, so re-running is a no-op
    (idempotent). A row removed from a CSV is NOT deleted from the DB.
  * It writes only to the seven IBM tables. Synthetic demo data
    (production_records, equipment, reserve_zones, ...) is never touched.
  * `mines.site_id` is the CSV `site_id` key ("balaghat", ...) resolved to
    `sites.id` by case-insensitive match on `sites.name` (then `sites.district`).
    No match, or a blank key, leaves it NULL.

Run from oresight-backend/ (after `alembic upgrade head` and app.seed_dev):

    python -m scripts.load_ibm_data
    python -m scripts.load_ibm_data --dir ../data/ibm
    python -m scripts.load_ibm_data --dry-run   # load in a transaction, print counts, roll back

Neo4j and site notes are separate steps (scripts.sync_ibm_graph,
scripts.seed_ibm_site_notes) so this one needs only Postgres.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import func, or_, select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    InspectionFinding,
    Mine,
    MineAnnualProduction,
    MineEquipmentRoster,
    MineGradeProduction,
    MineOperations,
    MineReserve,
    Site,
)

# MOIL_DATA_DIR overrides the repo-root data/ folder, as in app/services/weather_history.py.
DEFAULT_IBM_DIR = Path(os.environ.get("MOIL_DATA_DIR") or REPO_ROOT / "data") / "ibm"


# --------------------------------------------------------------------------- cell parsing
# Every parser maps a blank cell to None and otherwise converts exactly; a cell
# that does not parse raises, naming the file/row/column, rather than loading
# a guess.


def _blank(v: str | None) -> bool:
    return v is None or v.strip() == ""


def as_text(v: str | None) -> str | None:
    return None if _blank(v) else v.strip()


def as_float(v: str | None) -> float | None:
    return None if _blank(v) else float(v)


def as_int(v: str | None) -> int | None:
    if _blank(v):
        return None
    f = float(v)
    if f != int(f):
        raise ValueError(f"expected a whole number, got {v!r}")
    return int(f)


def as_bool(v: str | None) -> bool | None:
    if _blank(v):
        return None
    s = v.strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    raise ValueError(f"expected True/False, got {v!r}")


def as_date(v: str | None) -> date | None:
    return None if _blank(v) else date.fromisoformat(v.strip())


Parser = Callable[[str | None], object]

# column -> parser, per CSV. The header of each file must contain exactly these
# columns (order free); anything else is a schema drift and stops the load.
MINES_COLS: dict[str, Parser] = {
    "mine_id": as_text, "mine_name": as_text, "site_id": as_text, "district": as_text,
    "state": as_text, "ibm_mine_code": as_text, "lease_area_ha": as_float,
    "working_type": as_text, "mining_method": as_text, "first_opened": as_text,
    "ibm_regional_office": as_text, "repo_lat": as_float, "repo_lon": as_float,
    "latest_report_url": as_text, "latest_inspection_date": as_date,
}
_SRC: dict[str, Parser] = {"source_url": as_text, "inspection_date": as_date}
PRODUCTION_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "fiscal_year": as_text,
    "rom_proposed_t": as_float, "rom_actual_t": as_float, "shortfall_pct": as_float,
    "avg_daily_actual_t_365d": as_float, "partial_year": as_bool,
    "column_label": as_text, "note": as_text, **_SRC,
}
RESERVES_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "as_on_date": as_date, "unfc_code": as_text,
    "category": as_text, "kind": as_text, "tonnes": as_float,
    "suggested_confidence": as_float, "note": as_text, **_SRC,
}
GRADE_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "fiscal_year": as_text,
    "grade_band_mn_pct": as_text, "grade_low_pct": as_float, "grade_high_pct": as_float,
    "opening_stock_t": as_float, "production_t": as_float, "despatch_t": as_float,
    "closing_stock_t": as_float, "ex_mine_price_inr_per_t": as_float, "note": as_text, **_SRC,
}
OPERATIONS_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "fiscal_year": as_text,
    "cost_of_production_inr_per_t": as_float, "saleable_proposed_t": as_float,
    "saleable_actual_t": as_float, "recovery_pct": as_float,
    "rejects_proposed_t": as_float, "rejects_actual_t": as_float,
    "overburden_proposed_m3": as_float, "overburden_actual_m3": as_float,
    "sand_stowing_proposed_m3": as_float, "sand_stowing_actual_m3": as_float,
    "boreholes_proposed": as_int, "boreholes_actual": as_int,
    "drilling_proposed_m": as_float, "drilling_actual_m": as_float,
    "exploration_spend_proposed_lakh_inr": as_float,
    "exploration_spend_actual_lakh_inr": as_float, "note": as_text, **_SRC,
}
EQUIPMENT_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "equipment_type": as_text, "count": as_int,
    "capacity": as_float, "capacity_unit": as_text, "note": as_text, **_SRC,
}
FINDINGS_COLS: dict[str, Parser] = {
    "mine_id": as_text, "site_id": as_text, "finding_type": as_text, "rule": as_text,
    "text": as_text, **_SRC,
}


def read_csv(path: Path, columns: dict[str, Parser]) -> list[dict]:
    """Parse one CSV with the csv module. Blank -> None; header must match."""
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = set(reader.fieldnames or [])
        if header != set(columns):
            missing = sorted(set(columns) - header)
            extra = sorted(header - set(columns))
            raise SystemExit(
                f"{path.name}: header does not match the expected schema "
                f"(missing {missing}, unexpected {extra}). Update load_ibm_data.py "
                "and the migration together if the dataset changed."
            )
        rows = []
        for lineno, raw in enumerate(reader, start=2):
            row = {}
            for col, parse in columns.items():
                try:
                    row[col] = parse(raw[col])
                except ValueError as exc:
                    raise SystemExit(f"{path.name} line {lineno}, column {col}: {exc}") from exc
            rows.append(row)
    return rows


def _site_key(row: dict) -> dict:
    """The CSVs call the MANGANEX site key `site_id`; the tables call it
    `site_key` (sites.id is an integer). Rename, value unchanged."""
    row = dict(row)
    row["site_key"] = row.pop("site_id")
    return row


def equipment_row_key(row: dict) -> str:
    """Natural key for an equipment roster row. Capacity is formatted with
    repr() of the parsed float so '9' and '9.0' give the same key."""
    cap = "" if row["capacity"] is None else repr(float(row["capacity"]))
    return "|".join(
        [row["mine_id"], row["equipment_type"], cap, row["capacity_unit"] or "", row["source_url"]]
    )


# --------------------------------------------------------------------------- site resolution


def _site_id_for(db: Session, key: str | None) -> int | None:
    if key is None:
        return None
    return db.scalar(
        select(Site.id).where(
            or_(func.lower(Site.name) == key.lower(), func.lower(Site.district) == key.lower())
        ).order_by(Site.id).limit(1)
    )


# --------------------------------------------------------------------------- upsert


def _upsert(db: Session, model, rows: list[dict], conflict: list[str] | str) -> int:
    """INSERT ... ON CONFLICT DO UPDATE every non-key column. `conflict` is
    the column list (primary key) or the unique-constraint name."""
    if not rows:
        return 0
    stmt = insert(model).values(rows)
    key_cols = set(conflict) if isinstance(conflict, list) else set()
    update = {c: stmt.excluded[c] for c in rows[0] if c not in key_cols}
    if isinstance(conflict, list):
        stmt = stmt.on_conflict_do_update(index_elements=conflict, set_=update)
    else:
        stmt = stmt.on_conflict_do_update(constraint=conflict, set_=update)
    db.execute(stmt)
    return len(rows)


TABLES = [
    "mines",
    "mine_annual_production",
    "mine_reserves",
    "mine_grade_production",
    "mine_operations",
    "mine_equipment_roster",
    "inspection_findings",
]


def load_ibm_data(db: Session, ibm_dir: Path = DEFAULT_IBM_DIR) -> dict[str, dict[str, int]]:
    """Upsert every IBM CSV. Returns {table: {"upserted": n, "total": n}}.
    Caller owns the transaction (this function commits nothing)."""
    ibm_dir = Path(ibm_dir)
    upserted: dict[str, int] = {}
    warnings: list[str] = []

    # mines -------------------------------------------------------------
    mines = []
    for r in read_csv(ibm_dir / "mines.csv", MINES_COLS):
        r = _site_key(r)
        r["site_id"] = _site_id_for(db, r["site_key"])
        if r["site_key"] is not None and r["site_id"] is None:
            warnings.append(
                f"mine {r['mine_id']}: no Postgres site matches key {r['site_key']!r}; site_id left NULL"
            )
        mines.append(r)
    upserted["mines"] = _upsert(db, Mine, mines, ["mine_id"])
    known_mines = {m["mine_id"] for m in mines} | set(db.scalars(select(Mine.mine_id)))

    def child_rows(filename: str, cols: dict[str, Parser]) -> list[dict]:
        rows = [_site_key(r) for r in read_csv(ibm_dir / filename, cols)]
        unknown = sorted({r["mine_id"] for r in rows} - known_mines)
        if unknown:
            raise SystemExit(f"{filename}: mine_id(s) not in mines.csv: {unknown}")
        return rows

    upserted["mine_annual_production"] = _upsert(
        db, MineAnnualProduction,
        [{**r, "partial_year": bool(r["partial_year"])} for r in child_rows("annual_production.csv", PRODUCTION_COLS)],
        "uq_mine_annual_production_mine_fy",
    )
    upserted["mine_reserves"] = _upsert(
        db, MineReserve, child_rows("reserves.csv", RESERVES_COLS), "uq_mine_reserves_natural"
    )
    upserted["mine_grade_production"] = _upsert(
        db, MineGradeProduction, child_rows("grade_production.csv", GRADE_COLS),
        "uq_mine_grade_production_natural",
    )
    upserted["mine_operations"] = _upsert(
        db, MineOperations, child_rows("mine_operations.csv", OPERATIONS_COLS),
        "uq_mine_operations_mine_fy",
    )
    upserted["mine_equipment_roster"] = _upsert(
        db, MineEquipmentRoster,
        [{**r, "row_key": equipment_row_key(r)} for r in child_rows("equipment_roster.csv", EQUIPMENT_COLS)],
        "uq_mine_equipment_roster_row_key",
    )
    upserted["inspection_findings"] = _upsert(
        db, InspectionFinding, child_rows("inspection_findings.csv", FINDINGS_COLS),
        "uq_inspection_findings_natural",
    )
    db.flush()

    models = {
        "mines": Mine, "mine_annual_production": MineAnnualProduction,
        "mine_reserves": MineReserve, "mine_grade_production": MineGradeProduction,
        "mine_operations": MineOperations, "mine_equipment_roster": MineEquipmentRoster,
        "inspection_findings": InspectionFinding,
    }
    result = {
        t: {"upserted": upserted[t], "total": db.scalar(select(func.count()).select_from(models[t]))}
        for t in TABLES
    }
    for w in warnings:
        print(f"  WARN: {w}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, default=DEFAULT_IBM_DIR, help="folder with the IBM CSVs")
    parser.add_argument("--dry-run", action="store_true", help="load inside a transaction, print counts, roll back")
    args = parser.parse_args(argv)

    from app.config import get_settings
    from app.main import mask_db_url

    print(f"Target database: {mask_db_url(get_settings().DATABASE_URL)}")
    db = SessionLocal()
    try:
        result = load_ibm_data(db, args.dir)
        if args.dry_run:
            db.rollback()
        else:
            db.commit()
    finally:
        db.close()

    verb = "DRY RUN (rolled back), would load" if args.dry_run else "IBM real-data layer loaded"
    print(f"{verb} from {args.dir}")
    print(f"  {'table':<26}{'upserted':>9}{'in table':>10}")
    for table, c in result.items():
        print(f"  {table:<26}{c['upserted']:>9}{c['total']:>10}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
