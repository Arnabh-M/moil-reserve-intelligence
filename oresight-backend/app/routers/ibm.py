"""IBM real-data layer: MOIL mines as reported in IBM MCDR inspection reports.

Reads the tables filled by scripts/load_ibm_data.py. Read-only. Nothing here
estimates a value: NULL in the DB is `null` in the response, and every item
names the IBM report it came from (`source_url`) and its `provenance`.
"""

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import (
    IBM_PROVENANCE,
    InspectionFinding,
    Mine,
    MineAnnualProduction,
    MineEquipmentRoster,
    MineGradeProduction,
    MineOperations,
    MineReserve,
)
from app.schemas.ibm import (
    AnnualProductionOut,
    EquipmentOut,
    FindingOut,
    GradeOut,
    MineDetailOut,
    MineOut,
    OperationsOut,
    ReserveOut,
    SiteSummaryOut,
    SiteYearExcludedOut,
    SiteYearOut,
)
from app.services.lookups import get_site_or_404

router = APIRouter(prefix="/ibm", tags=["ibm-real-data"])

SUMMARY_RULE = (
    "A fiscal year is summed only when every mine of the site has a full-year row with both "
    "proposed and actual ROM. Years with a missing or partial mine are listed in excluded_years."
)


def _finding_counts(db: Session) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"violation": 0, "observation": 0})
    rows = db.execute(
        select(InspectionFinding.mine_id, InspectionFinding.finding_type, func.count())
        .group_by(InspectionFinding.mine_id, InspectionFinding.finding_type)
    )
    for mine_id, kind, n in rows:
        counts[mine_id][kind] = n
    return counts


def _mine_out(mine: Mine, counts: dict[str, int] | None = None) -> MineOut:
    counts = counts or {}
    return MineOut.model_validate(
        {
            **{c.key: getattr(mine, c.key) for c in Mine.__table__.columns},
            "source_url": mine.latest_report_url,
            "violation_count": counts.get("violation", 0),
            "observation_count": counts.get("observation", 0),
        }
    )


@router.get("/mines", response_model=list[MineOut], summary="List MOIL mines from IBM reports")
def list_mines(
    site_id: int | None = Query(None, description="Only mines of this site (sites.id)"),
    db: Session = Depends(get_db),
) -> list[MineOut]:
    """All mines in the IBM layer, including unassigned ones (site_id null)
    unless `site_id` filters them out."""
    stmt = select(Mine).order_by(Mine.site_id.is_(None), Mine.site_id, Mine.mine_name)
    if site_id is not None:
        get_site_or_404(db, site_id)
        stmt = stmt.where(Mine.site_id == site_id)
    counts = _finding_counts(db)
    return [_mine_out(m, counts.get(m.mine_id)) for m in db.scalars(stmt)]


@router.get(
    "/mines/{mine_id}",
    response_model=MineDetailOut,
    summary="One mine: production, reserves, grades, operations, equipment, findings",
)
def get_mine(mine_id: str, db: Session = Depends(get_db)) -> MineDetailOut:
    mine = db.get(Mine, mine_id)
    if mine is None:
        raise HTTPException(status_code=404, detail=f"Mine {mine_id!r} not found in the IBM data")

    def rows(model, *order):
        return list(db.scalars(select(model).where(model.mine_id == mine_id).order_by(*order)))

    counts = _finding_counts(db).get(mine_id)
    return MineDetailOut(
        mine=_mine_out(mine, counts),
        production=[AnnualProductionOut.model_validate(r) for r in rows(MineAnnualProduction, MineAnnualProduction.fiscal_year)],
        reserves=[ReserveOut.model_validate(r) for r in rows(MineReserve, MineReserve.as_on_date.desc(), MineReserve.unfc_code, MineReserve.id)],
        grades=[GradeOut.model_validate(r) for r in rows(MineGradeProduction, MineGradeProduction.fiscal_year, MineGradeProduction.grade_low_pct)],
        operations=[OperationsOut.model_validate(r) for r in rows(MineOperations, MineOperations.fiscal_year)],
        equipment=[EquipmentOut.model_validate(r) for r in rows(MineEquipmentRoster, MineEquipmentRoster.id)],
        findings=[FindingOut.model_validate(r) for r in rows(InspectionFinding, InspectionFinding.inspection_date.desc(), InspectionFinding.id)],
        source_url=mine.latest_report_url,
        provenance=mine.provenance,
    )


def summarize_site_years(
    mine_ids: list[str], production: list[MineAnnualProduction]
) -> tuple[list[SiteYearOut], list[SiteYearExcludedOut]]:
    """Sum proposed/actual per fiscal year across `mine_ids`, keeping only
    years where every mine has a full-year row with both values."""
    by_year: dict[str, dict[str, MineAnnualProduction]] = defaultdict(dict)
    for r in production:
        by_year[r.fiscal_year][r.mine_id] = r

    years: list[SiteYearOut] = []
    excluded: list[SiteYearExcludedOut] = []
    for fy in sorted(by_year):
        got = by_year[fy]
        missing = [m for m in mine_ids if m not in got]
        partial = [
            m for m in mine_ids
            if m in got and (got[m].partial_year or got[m].rom_proposed_t is None or got[m].rom_actual_t is None)
        ]
        if missing or partial:
            excluded.append(SiteYearExcludedOut(fiscal_year=fy, missing_mines=missing, partial_mines=partial))
            continue
        rs = [got[m] for m in mine_ids]
        proposed = sum(r.rom_proposed_t for r in rs)
        actual = sum(r.rom_actual_t for r in rs)
        years.append(
            SiteYearOut(
                fiscal_year=fy,
                rom_proposed_t=proposed,
                rom_actual_t=actual,
                shortfall_pct=round((proposed - actual) / proposed * 100, 2) if proposed else None,
                includes_inferred_columns=any(r.column_label == "inferred_by_match" for r in rs),
                source_urls=sorted({r.source_url for r in rs}),
                provenance=IBM_PROVENANCE,
            )
        )
    return years, excluded


@router.get(
    "/sites/{site_id}/summary",
    response_model=SiteSummaryOut,
    summary="Site plan-vs-actual ROM per fiscal year, complete years only",
)
def site_summary(site_id: int, db: Session = Depends(get_db)) -> SiteSummaryOut:
    site = get_site_or_404(db, site_id)
    mine_ids = list(db.scalars(select(Mine.mine_id).where(Mine.site_id == site_id).order_by(Mine.mine_id)))
    production = (
        list(db.scalars(select(MineAnnualProduction).where(MineAnnualProduction.mine_id.in_(mine_ids))))
        if mine_ids
        else []
    )
    years, excluded = summarize_site_years(mine_ids, production)
    return SiteSummaryOut(
        site_id=site.id,
        site_name=site.name,
        mines_included=mine_ids,
        years=years,
        excluded_years=excluded,
        rule=SUMMARY_RULE,
        provenance=IBM_PROVENANCE,
    )
