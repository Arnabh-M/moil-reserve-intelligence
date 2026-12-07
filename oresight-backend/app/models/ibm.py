"""IBM real-data layer: MOIL mines as described by Indian Bureau of Mines
(IBM) MCDR inspection reports.

Source files live in data/ibm/ (see data/ibm/README.md); scripts/load_ibm_data.py
loads them. Every value here was transcribed from a published IBM report and
every row carries that report's URL (`source_url`) and inspection date. Nothing
is estimated: a NULL means the report did not state the value. Derived columns
(`shortfall_pct`, `avg_daily_actual_t_365d`, `suggested_confidence`) are
computed from transcribed values in data/ibm/build_ibm_dataset.py and named as
derived there.

These tables sit ALONGSIDE the synthetic demo tables (production_records,
equipment, reserve_zones ...); nothing here writes to or replaces them.

`site_key` is the CSV's MANGANEX site key ("balaghat", "nagpur", "bhandara",
or NULL for an unassigned mine). `mines.site_id` is that key resolved to a
Postgres `sites.id` by the loader; it stays NULL when the mine is unassigned
or no site matches.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    Float,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

if TYPE_CHECKING:
    from app.models.site import Site

IBM_PROVENANCE = "IBM MCDR inspection report"
_PROVENANCE_DEFAULT = text(f"'{IBM_PROVENANCE}'")


def _provenance() -> Mapped[str]:
    return mapped_column(Text, nullable=False, server_default=_PROVENANCE_DEFAULT)


def _mine_fk() -> Mapped[str]:
    return mapped_column(
        ForeignKey("mines.mine_id", ondelete="CASCADE"), index=True, nullable=False
    )


class Mine(Base):
    __tablename__ = "mines"

    mine_id: Mapped[str] = mapped_column(Text, primary_key=True)
    mine_name: Mapped[str] = mapped_column(Text, nullable=False)
    site_key: Mapped[str | None] = mapped_column(Text, index=True)
    site_id: Mapped[int | None] = mapped_column(
        ForeignKey("sites.id", ondelete="SET NULL"), index=True
    )
    ibm_mine_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    district: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    lease_area_ha: Mapped[float | None] = mapped_column(Float)
    working_type: Mapped[str | None] = mapped_column(Text)
    mining_method: Mapped[str | None] = mapped_column(Text)
    first_opened: Mapped[str | None] = mapped_column(Text)
    ibm_regional_office: Mapped[str | None] = mapped_column(Text)
    # Copied from the repo's own data/moil_sites.json, NOT from IBM (IBM reports
    # give local grid references only). NULL where the repo has no coordinate.
    repo_lat: Mapped[float | None] = mapped_column(Float)
    repo_lon: Mapped[float | None] = mapped_column(Float)
    latest_report_url: Mapped[str] = mapped_column(Text, nullable=False)
    latest_inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()

    site: Mapped["Site | None"] = relationship()


class MineAnnualProduction(Base):
    __tablename__ = "mine_annual_production"
    __table_args__ = (
        UniqueConstraint("mine_id", "fiscal_year", name="uq_mine_annual_production_mine_fy"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    fiscal_year: Mapped[str] = mapped_column(Text, nullable=False)  # Indian FY, e.g. "2023-24"
    rom_proposed_t: Mapped[float | None] = mapped_column(Float)
    rom_actual_t: Mapped[float | None] = mapped_column(Float)
    shortfall_pct: Mapped[float | None] = mapped_column(Float)  # derived
    avg_daily_actual_t_365d: Mapped[float | None] = mapped_column(Float)  # derived
    partial_year: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    column_label: Mapped[str] = mapped_column(Text, nullable=False)  # labelled | inferred_by_match
    note: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()


class MineReserve(Base):
    __tablename__ = "mine_reserves"
    # The same as-on date can appear in two reports with different tonnages
    # (a real conflict kept on purpose), so source_url is part of the key.
    __table_args__ = (
        UniqueConstraint(
            "mine_id", "as_on_date", "category", "source_url",
            name="uq_mine_reserves_natural",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    as_on_date: Mapped[date] = mapped_column(Date, nullable=False)
    unfc_code: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # reserve | resource
    tonnes: Mapped[float | None] = mapped_column(Float)
    suggested_confidence: Mapped[float | None] = mapped_column(Float)  # derived, not IBM's
    note: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()


class MineGradeProduction(Base):
    __tablename__ = "mine_grade_production"
    __table_args__ = (
        UniqueConstraint(
            "mine_id", "fiscal_year", "grade_band_mn_pct", "source_url",
            name="uq_mine_grade_production_natural",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    fiscal_year: Mapped[str] = mapped_column(Text, nullable=False)
    grade_band_mn_pct: Mapped[str] = mapped_column(Text, nullable=False)  # "<25", "25-35", "35-46", ">=46"
    grade_low_pct: Mapped[float | None] = mapped_column(Float)
    grade_high_pct: Mapped[float | None] = mapped_column(Float)
    opening_stock_t: Mapped[float | None] = mapped_column(Float)
    production_t: Mapped[float | None] = mapped_column(Float)
    despatch_t: Mapped[float | None] = mapped_column(Float)
    closing_stock_t: Mapped[float | None] = mapped_column(Float)
    ex_mine_price_inr_per_t: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()


class MineOperations(Base):
    __tablename__ = "mine_operations"
    __table_args__ = (
        UniqueConstraint("mine_id", "fiscal_year", name="uq_mine_operations_mine_fy"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    fiscal_year: Mapped[str] = mapped_column(Text, nullable=False)
    cost_of_production_inr_per_t: Mapped[float | None] = mapped_column(Float)
    saleable_proposed_t: Mapped[float | None] = mapped_column(Float)
    saleable_actual_t: Mapped[float | None] = mapped_column(Float)
    recovery_pct: Mapped[float | None] = mapped_column(Float)
    rejects_proposed_t: Mapped[float | None] = mapped_column(Float)
    rejects_actual_t: Mapped[float | None] = mapped_column(Float)
    overburden_proposed_m3: Mapped[float | None] = mapped_column(Float)
    overburden_actual_m3: Mapped[float | None] = mapped_column(Float)
    sand_stowing_proposed_m3: Mapped[float | None] = mapped_column(Float)
    sand_stowing_actual_m3: Mapped[float | None] = mapped_column(Float)
    boreholes_proposed: Mapped[int | None] = mapped_column(Integer)
    boreholes_actual: Mapped[int | None] = mapped_column(Integer)
    drilling_proposed_m: Mapped[float | None] = mapped_column(Float)
    drilling_actual_m: Mapped[float | None] = mapped_column(Float)
    exploration_spend_proposed_lakh_inr: Mapped[float | None] = mapped_column(Float)
    exploration_spend_actual_lakh_inr: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()


class MineEquipmentRoster(Base):
    __tablename__ = "mine_equipment_roster"
    # A mine can list the same equipment type twice at different capacities
    # (Chikla's two winding engines), and capacity is often NULL. NULLs never
    # collide in a plain UNIQUE constraint, so the loader writes an explicit
    # `row_key` ("mine|type|capacity|unit|source_url") and upserts on that.
    __table_args__ = (UniqueConstraint("row_key", name="uq_mine_equipment_roster_row_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    row_key: Mapped[str] = mapped_column(Text, nullable=False)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    equipment_type: Mapped[str] = mapped_column(Text, nullable=False)
    count: Mapped[int | None] = mapped_column(Integer)
    capacity: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()


class InspectionFinding(Base):
    __tablename__ = "inspection_findings"
    __table_args__ = (
        UniqueConstraint("mine_id", "source_url", "text", name="uq_inspection_findings_natural"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mine_id: Mapped[str] = _mine_fk()
    site_key: Mapped[str | None] = mapped_column(Text)
    finding_type: Mapped[str] = mapped_column(Text, nullable=False)  # violation | observation
    rule: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    provenance: Mapped[str] = _provenance()
