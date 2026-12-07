"""Pydantic schemas for the IBM real-data layer (/ibm/*).

Every item carries where it came from: `source_url` (the IBM MCDR inspection
report PDF) and `provenance`. A `None` value means the report did not state
it; the frontend shows "not reported by IBM" for those, never a fill-in.
"""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class _Sourced(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_url: str
    inspection_date: date | None = None
    provenance: str


class MineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    mine_id: str
    mine_name: str
    site_id: int | None
    site_key: str | None
    ibm_mine_code: str
    district: str | None
    state: str | None
    lease_area_ha: float | None
    working_type: str | None
    mining_method: str | None
    first_opened: str | None
    ibm_regional_office: str | None
    repo_lat: float | None = Field(description="From the repo's data/moil_sites.json, not from IBM")
    repo_lon: float | None = Field(description="From the repo's data/moil_sites.json, not from IBM")
    latest_report_url: str
    latest_inspection_date: date | None
    source_url: str = Field(description="Same as latest_report_url")
    provenance: str
    violation_count: int = 0
    observation_count: int = 0


class AnnualProductionOut(_Sourced):
    fiscal_year: str
    rom_proposed_t: float | None
    rom_actual_t: float | None
    shortfall_pct: float | None = Field(description="Derived: (proposed - actual) / proposed x 100; NULL for partial years")
    avg_daily_actual_t_365d: float | None = Field(description="Derived: actual / 365")
    partial_year: bool
    column_label: str = Field(description="labelled | inferred_by_match (see data/ibm/README.md)")
    note: str | None


class ReserveOut(_Sourced):
    as_on_date: date
    unfc_code: str | None
    category: str
    kind: str
    tonnes: float | None
    suggested_confidence: float | None = Field(description="Derived mapping from the UNFC code, not IBM's")
    note: str | None


class GradeOut(_Sourced):
    fiscal_year: str
    grade_band_mn_pct: str
    grade_low_pct: float | None
    grade_high_pct: float | None
    opening_stock_t: float | None
    production_t: float | None
    despatch_t: float | None
    closing_stock_t: float | None
    ex_mine_price_inr_per_t: float | None
    note: str | None


class OperationsOut(_Sourced):
    fiscal_year: str
    cost_of_production_inr_per_t: float | None
    saleable_proposed_t: float | None
    saleable_actual_t: float | None
    recovery_pct: float | None
    rejects_proposed_t: float | None
    rejects_actual_t: float | None
    overburden_proposed_m3: float | None
    overburden_actual_m3: float | None
    sand_stowing_proposed_m3: float | None
    sand_stowing_actual_m3: float | None
    boreholes_proposed: int | None
    boreholes_actual: int | None
    drilling_proposed_m: float | None
    drilling_actual_m: float | None
    exploration_spend_proposed_lakh_inr: float | None
    exploration_spend_actual_lakh_inr: float | None
    note: str | None


class EquipmentOut(_Sourced):
    equipment_type: str
    count: int | None
    capacity: float | None
    capacity_unit: str | None = Field(description="As printed in the report")
    note: str | None


class FindingOut(_Sourced):
    finding_type: str
    rule: str | None
    text: str


class MineDetailOut(BaseModel):
    mine: MineOut
    production: list[AnnualProductionOut]
    reserves: list[ReserveOut]
    grades: list[GradeOut]
    operations: list[OperationsOut]
    equipment: list[EquipmentOut]
    findings: list[FindingOut]
    source_url: str = Field(description="The mine's latest IBM report")
    provenance: str


class SiteYearOut(BaseModel):
    fiscal_year: str
    rom_proposed_t: float
    rom_actual_t: float
    shortfall_pct: float | None = Field(description="Derived from the summed values; NULL if proposed is 0")
    includes_inferred_columns: bool = Field(
        description="True if any mine's row for this year is column_label=inferred_by_match"
    )
    source_urls: list[str]
    provenance: str


class SiteYearExcludedOut(BaseModel):
    fiscal_year: str
    missing_mines: list[str]
    partial_mines: list[str]


class SiteSummaryOut(BaseModel):
    site_id: int
    site_name: str
    mines_included: list[str]
    years: list[SiteYearOut]
    excluded_years: list[SiteYearExcludedOut]
    rule: str
    provenance: str
